"""TCP client that sends and receives whole messages."""
from __future__ import annotations

import logging
import socket
import threading
from typing import Any, Iterator

from .codecs import Codec, Json
from .connection import _DEFAULT, Connection, ConnectionClosed
from .framing import Framer, LengthPrefixed

log = logging.getLogger("nettools")


class Client:
    """Connect to a TCP server and exchange messages.

    ``framing`` defaults to ``LengthPrefixed()`` and ``codec`` to ``Json()``,
    which suits two Python programs. For a PLC, match its program, e.g.
    ``framing=FixedLength(8), codec=Struct(">hhf")``.

    ``timeout`` is the default for ``recv()``, in seconds (``None`` waits
    forever). ``connect_timeout`` limits each connection attempt.

    With ``reconnect=True`` the client keeps retrying a failed connection,
    waiting ``reconnect_delay`` seconds and doubling the wait up to
    ``max_reconnect_delay``; ``max_retries`` (``None`` = unlimited) caps the
    attempts. A dropped connection is then re-established automatically:
    ``send()`` retries once on the new connection and ``recv()`` carries on
    waiting on it. Messages in transit when the connection dropped are lost.

    The client connects when created unless ``autoconnect=False``.
    """

    def __init__(self, host: str, port: int, framing: Framer | None = None,
                 codec: Codec | None = None, *, timeout: float | None = None,
                 connect_timeout: float | None = 10.0, reconnect: bool = False,
                 reconnect_delay: float = 0.5, max_reconnect_delay: float = 10.0,
                 max_retries: int | None = None, autoconnect: bool = True) -> None:
        self.host = host
        self.port = port
        self.framing = framing if framing is not None else LengthPrefixed()
        self.codec = codec if codec is not None else Json()
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.reconnect = reconnect
        self.reconnect_delay = reconnect_delay
        self.max_reconnect_delay = max_reconnect_delay
        self.max_retries = max_retries
        self._conn: Connection | None = None
        self._closing = threading.Event()
        self._connect_lock = threading.Lock()
        if autoconnect:
            self.connect()

    @property
    def connected(self) -> bool:
        return self._conn is not None and not self._conn.closed

    @property
    def connection(self) -> Connection | None:
        """The current ``Connection``, or ``None`` before the first connect."""
        return self._conn

    def connect(self) -> "Client":
        """Open the connection, retrying if ``reconnect`` is enabled."""
        self._closing.clear()
        with self._connect_lock:
            self._connect()
        return self

    def _connect(self) -> None:
        delay = self.reconnect_delay
        attempts = 0
        while True:
            try:
                sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            except OSError as e:
                attempts += 1
                where = f"{self.host}:{self.port}"
                if not self.reconnect:
                    raise ConnectionError(f"could not connect to {where}: {e}") from e
                if self.max_retries is not None and attempts > self.max_retries:
                    raise ConnectionError(
                        f"could not connect to {where} after {attempts} attempts: {e}") from e
                log.warning("could not connect to %s (%s); retrying in %.1f s", where, e, delay)
                if self._closing.wait(delay):
                    raise ConnectionError("client was closed while reconnecting") from e
                delay = min(delay * 2, self.max_reconnect_delay)
                continue
            self._conn = Connection(sock, self.framing, self.codec, self.timeout)
            log.info("connected to %s:%s", self.host, self.port)
            return

    def _reconnect(self, failed: Connection | None) -> Connection:
        with self._connect_lock:
            # Another thread may already have reconnected.
            if self._conn is not None and self._conn is not failed and not self._conn.closed:
                return self._conn
            log.warning("connection to %s:%s lost; reconnecting", self.host, self.port)
            self._connect()
            return self._conn  # type: ignore[return-value]

    def _current(self) -> Connection:
        conn = self._conn
        if conn is None:
            raise ConnectionError("not connected; call connect() first")
        if conn.closed:
            if self.reconnect and not self._closing.is_set():
                return self._reconnect(conn)
            raise ConnectionClosed(f"connection to {self.host}:{self.port} is closed")
        return conn

    def send(self, obj: Any) -> None:
        """Send one message."""
        conn = self._current()
        try:
            conn.send(obj)
        except ConnectionClosed:
            if not self.reconnect or self._closing.is_set():
                raise
            self._reconnect(conn).send(obj)

    def recv(self, timeout: Any = _DEFAULT) -> Any:
        """Wait for the next message. See ``Connection.recv`` for ``timeout``."""
        while True:
            conn = self._current()
            try:
                return conn.recv(timeout)
            except ConnectionClosed:
                if not self.reconnect or self._closing.is_set():
                    raise
                self._reconnect(conn)

    def request(self, obj: Any, timeout: Any = _DEFAULT) -> Any:
        """Send a message and return the next message received."""
        self.send(obj)
        return self.recv(timeout)

    def __iter__(self) -> Iterator[Any]:
        """Yield received messages until the connection is closed for good."""
        while True:
            try:
                yield self.recv()
            except ConnectionClosed:
                return

    def close(self) -> None:
        """Close the connection and stop any reconnect attempts."""
        self._closing.set()
        if self._conn is not None:
            self._conn.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "connected" if self.connected else "not connected"
        return f"<Client {self.host}:{self.port} {state}>"
