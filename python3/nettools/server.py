"""TCP server that serves several clients at once, one thread each."""
from __future__ import annotations

import logging
import queue
import socket
import threading
from typing import Any, Callable

from .codecs import Codec, Json
from .connection import Connection, ConnectionClosed
from .framing import Framer, FramingError, LengthPrefixed

log = logging.getLogger("nettools")

Handler = Callable[[Connection, Any], None]
ConnCallback = Callable[[Connection], None]


class Server:
    """Accept TCP clients and receive their messages.

    Messages are delivered in one of two ways:

    * with a ``handler``, ``handler(conn, message)`` is called on that
      client's thread; reply with ``conn.send(...)``.
    * without one, messages are queued; take them with ``recv()``, which
      returns ``(conn, message)``.

    ``framing`` and ``codec`` default to length-prefixed JSON, as in
    ``Client``. ``idle_timeout`` (seconds) disconnects a client that sends
    nothing for that long. ``on_connect(conn)`` and ``on_disconnect(conn)``
    are called as clients come and go.

    If the handler raises, the error is logged and that client is
    disconnected; other clients are unaffected. A message that can't be
    decoded is logged and skipped.

    ``port=0`` picks a free port; read it from ``server.port`` after
    ``start()``.
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 0, handler: Handler | None = None,
                 framing: Framer | None = None, codec: Codec | None = None, *,
                 idle_timeout: float | None = None, backlog: int = 5,
                 on_connect: ConnCallback | None = None,
                 on_disconnect: ConnCallback | None = None) -> None:
        self.host = host
        self.requested_port = port
        self.handler = handler
        self.framing = framing if framing is not None else LengthPrefixed()
        self.codec = codec if codec is not None else Json()
        self.idle_timeout = idle_timeout
        self.backlog = backlog
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.address: tuple | None = None
        self._sock: socket.socket | None = None
        self._clients: set[Connection] = set()
        self._cond = threading.Condition()
        self._inbox: queue.Queue = queue.Queue()
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []

    @property
    def port(self) -> int | None:
        return self.address[1] if self.address else None

    @property
    def running(self) -> bool:
        return self._sock is not None and not self._stopping.is_set()

    @property
    def clients(self) -> list[Connection]:
        """The clients connected right now."""
        with self._cond:
            return list(self._clients)

    def start(self) -> "Server":
        """Start listening and accepting clients in the background."""
        if self.running:
            return self
        self._stopping.clear()
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        self._sock = socket.create_server((self.host, self.requested_port), family=family,
                                          backlog=self.backlog)
        # A short accept timeout lets the accept thread notice stop().
        self._sock.settimeout(0.2)
        self.address = self._sock.getsockname()
        t = threading.Thread(target=self._accept_loop, name=f"nettools-accept-{self.port}",
                             daemon=True)
        t.start()
        self._threads = [t]
        log.info("listening on %s:%s", self.host, self.port)
        return self

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while not self._stopping.is_set():
            try:
                sock, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError as e:
                if not self._stopping.is_set():
                    log.error("accept failed on port %s: %s", self.port, e)
                break
            conn = Connection(sock, self.framing, self.codec, self.idle_timeout)
            with self._cond:
                self._clients.add(conn)
                self._cond.notify_all()
            log.info("client connected: %s", conn.address)
            t = threading.Thread(target=self._serve_client, args=(conn,),
                                 name=f"nettools-client-{conn.address}", daemon=True)
            t.start()
            self._threads = [th for th in self._threads if th.is_alive()] + [t]

    def _serve_client(self, conn: Connection) -> None:
        try:
            if self.on_connect is not None:
                self.on_connect(conn)
            while True:
                try:
                    msg = conn.recv()
                except ConnectionClosed:
                    break
                except TimeoutError:
                    log.info("client %s idle for %s s; disconnecting", conn.address, self.idle_timeout)
                    break
                except FramingError as e:
                    log.warning("framing error from %s: %s; disconnecting", conn.address, e)
                    break
                except ValueError as e:
                    log.warning("could not decode message from %s: %s", conn.address, e)
                    continue
                if self.handler is None:
                    self._inbox.put((conn, msg))
                else:
                    self.handler(conn, msg)
        except Exception:
            log.exception("error while serving %s; disconnecting", conn.address)
        finally:
            conn.close()
            with self._cond:
                self._clients.discard(conn)
                self._cond.notify_all()
            log.info("client disconnected: %s", conn.address)
            if self.on_disconnect is not None:
                try:
                    self.on_disconnect(conn)
                except Exception:
                    log.exception("on_disconnect failed for %s", conn.address)

    def recv(self, timeout: float | None = None) -> tuple[Connection, Any]:
        """Return the next ``(conn, message)`` from any client.

        Only for servers without a handler. Raises ``TimeoutError`` if
        nothing arrives within ``timeout`` seconds (``None`` waits forever).
        """
        if self.handler is not None:
            raise RuntimeError("this server passes messages to its handler; recv() is unused")
        try:
            return self._inbox.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError("no message within the timeout") from None

    def wait_for_clients(self, count: int = 1, timeout: float | None = None) -> bool:
        """Wait until at least ``count`` clients are connected.

        Returns ``False`` if the timeout ran out first.
        """
        with self._cond:
            return self._cond.wait_for(lambda: len(self._clients) >= count, timeout)

    def broadcast(self, obj: Any) -> int:
        """Send a message to every connected client; return how many got it."""
        sent = 0
        for conn in self.clients:
            try:
                conn.send(obj)
                sent += 1
            except ConnectionClosed as e:
                log.info("broadcast skipped %s: %s", conn.address, e)
        return sent

    def stop(self, timeout: float = 2.0) -> None:
        """Stop accepting, disconnect every client and wait for the threads."""
        self._stopping.set()
        if self._sock is not None:
            self._sock.close()
        for conn in self.clients:
            conn.close()
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout)
        self._sock = None
        log.info("stopped server on port %s", self.port)

    def serve_forever(self) -> None:
        """Start (if needed) and block until ``stop()`` or Ctrl+C."""
        self.start()
        try:
            while not self._stopping.wait(0.5):
                pass
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def __enter__(self) -> "Server":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    def __repr__(self) -> str:
        state = f"listening on port {self.port}" if self.running else "stopped"
        return f"<Server {self.host} {state}, {len(self._clients)} clients>"
