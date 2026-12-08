"""One open TCP connection that sends and receives whole messages."""
from __future__ import annotations

import collections
import logging
import select
import socket
import threading
import time
from typing import Any, Iterator

from .codecs import Codec
from .framing import Framer, FramingError

log = logging.getLogger("nettools")

_DEFAULT = object()


class ConnectionClosed(ConnectionError):
    """The connection was closed, by the peer or by this side."""


class Connection:
    """A connected socket plus the framing and codec used on it.

    ``Client`` creates one when it connects; ``Server`` creates one for each
    client and passes it to the handler. ``send`` and ``recv`` may be called
    from different threads.
    """

    def __init__(self, sock: socket.socket, framing: Framer, codec: Codec,
                 timeout: float | None = None, bufsize: int = 65536) -> None:
        sock.settimeout(None)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.socket = sock
        try:
            self.address = sock.getpeername()
        except OSError:
            self.address = None
        self.framing = framing.new()
        self.codec = codec
        self.timeout = timeout
        self.bufsize = bufsize
        self._messages: collections.deque[bytes] = collections.deque()
        self._send_lock = threading.Lock()
        self._recv_lock = threading.Lock()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def send(self, obj: Any) -> None:
        """Encode, frame and send one message."""
        data = self.framing.encode(self.codec.encode(obj))
        with self._send_lock:
            if self._closed:
                raise ConnectionClosed(f"connection to {self.address} is closed")
            try:
                self.socket.sendall(data)
            except OSError as e:
                self.close()
                raise ConnectionClosed(f"send to {self.address} failed: {e}") from e

    def recv(self, timeout: Any = _DEFAULT) -> Any:
        """Wait for the next whole message and return it decoded.

        ``timeout`` is in seconds; ``None`` waits forever. It defaults to the
        connection's ``timeout``. Raises ``TimeoutError`` if no complete
        message arrives in time (bytes of a partial message are kept for the
        next call), and ``ConnectionClosed`` when the connection ends.
        """
        if timeout is _DEFAULT:
            timeout = self.timeout
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._recv_lock:
            while not self._messages:
                self._receive_more(deadline)
            frame = self._messages.popleft()
        return self.codec.decode(frame)

    def _receive_more(self, deadline: float | None) -> None:
        if self._closed:
            raise ConnectionClosed(f"connection to {self.address} is closed")
        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        try:
            ready, _, _ = select.select([self.socket], [], [], remaining)
            if not ready:
                raise TimeoutError(f"no message from {self.address} within the timeout")
            data = self.socket.recv(self.bufsize)
        except (OSError, ValueError) as e:
            if isinstance(e, TimeoutError):
                raise
            # ValueError: the socket was closed by another thread.
            self.close()
            raise ConnectionClosed(f"connection to {self.address} lost: {e}") from e
        if not data:
            partial = self.framing.pending
            self.close()
            if partial:
                raise ConnectionClosed(
                    f"{self.address} closed the connection in the middle of a message "
                    f"({partial} bytes received)")
            raise ConnectionClosed(f"{self.address} closed the connection")
        try:
            self._messages.extend(self.framing.feed(data))
        except FramingError:
            # The stream can't be resynchronised, so the connection is unusable.
            self.close()
            raise

    def __iter__(self) -> Iterator[Any]:
        """Yield messages until the connection closes."""
        while True:
            try:
                yield self.recv()
            except ConnectionClosed:
                return

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            # shutdown wakes up a recv() blocked in another thread.
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()

    def __enter__(self) -> "Connection":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "closed" if self._closed else "open"
        return f"<Connection {self.address} {state} {self.framing!r} {self.codec!r}>"
