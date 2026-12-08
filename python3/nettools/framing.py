"""Ways of splitting a TCP byte stream into messages.

TCP delivers a continuous stream of bytes: a single ``recv()`` can return
part of a message, or several messages run together. A framer adds message
boundaries when sending and collects received bytes until whole messages
are available.

A framer holds the bytes of a partly received message between calls, so
each connection needs its own. ``Client`` and ``Server`` call ``new()`` for
every connection, so passing one framer instance to them is fine.
"""
from __future__ import annotations

import copy
import struct


class FramingError(ValueError):
    """Data could not be framed or unframed (wrong size, bad delimiter...)."""


class Framer:
    """Base class. Subclasses implement ``encode`` and ``feed``."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def new(self) -> "Framer":
        """Return a copy with the same settings and an empty buffer."""
        f = copy.copy(self)
        f._buf = bytearray()
        return f

    @property
    def pending(self) -> int:
        """Number of received bytes waiting for the rest of their message."""
        return len(self._buf)

    def encode(self, payload: bytes) -> bytes:
        """Return ``payload`` with whatever framing this framer adds."""
        raise NotImplementedError

    def feed(self, data: bytes) -> list[bytes]:
        """Add received bytes; return every message completed so far."""
        raise NotImplementedError


class LengthPrefixed(Framer):
    """Each message is preceded by its length.

    ``header`` is a ``struct`` format with one unsigned integer field:
    ``"!I"`` (4 bytes, big-endian; the default), ``"!H"`` (2 bytes),
    ``"<I"`` (little-endian) and so on. ``max_size`` guards against a
    misconfigured peer announcing an enormous message.
    """

    def __init__(self, header: str = "!I", max_size: int = 16 * 1024 * 1024) -> None:
        super().__init__()
        self._header = struct.Struct(header)
        try:
            self._header.pack(0)
        except struct.error as e:
            raise ValueError(f"header {header!r} must hold exactly one integer") from e
        self.header = header
        self.max_size = max_size

    def encode(self, payload: bytes) -> bytes:
        if len(payload) > self.max_size:
            raise FramingError(f"message of {len(payload)} bytes exceeds max_size {self.max_size}")
        try:
            return self._header.pack(len(payload)) + payload
        except struct.error as e:
            raise FramingError(f"message of {len(payload)} bytes is too long for header {self.header!r}") from e

    def feed(self, data: bytes) -> list[bytes]:
        self._buf += data
        out = []
        hsize = self._header.size
        while len(self._buf) >= hsize:
            (n,) = self._header.unpack_from(self._buf)
            if n > self.max_size:
                raise FramingError(f"peer announced a {n}-byte message; max_size is {self.max_size}")
            if len(self._buf) < hsize + n:
                break
            out.append(bytes(self._buf[hsize:hsize + n]))
            del self._buf[:hsize + n]
        return out

    def __repr__(self) -> str:
        return f"LengthPrefixed(header={self.header!r}, max_size={self.max_size})"


class Delimited(Framer):
    """Each message ends with ``delimiter`` (default ``b"\\n"``).

    Use ``b"\\r\\n"`` for devices that end lines with CR LF. The delimiter is
    removed from received messages. ``max_size`` limits how many bytes may
    arrive without a delimiter.
    """

    def __init__(self, delimiter: bytes | str = b"\n", max_size: int = 1024 * 1024) -> None:
        super().__init__()
        if isinstance(delimiter, str):
            delimiter = delimiter.encode()
        if not delimiter:
            raise ValueError("delimiter must not be empty")
        self.delimiter = bytes(delimiter)
        self.max_size = max_size

    def encode(self, payload: bytes) -> bytes:
        if self.delimiter in payload:
            raise FramingError(f"message contains the delimiter {self.delimiter!r}")
        return payload + self.delimiter

    def feed(self, data: bytes) -> list[bytes]:
        # Only search the newly added bytes (plus a delimiter's worth of overlap).
        start = max(0, len(self._buf) - len(self.delimiter) + 1)
        self._buf += data
        out = []
        while True:
            i = self._buf.find(self.delimiter, start)
            if i < 0:
                break
            out.append(bytes(self._buf[:i]))
            del self._buf[:i + len(self.delimiter)]
            start = 0
        if len(self._buf) > self.max_size:
            raise FramingError(f"more than {self.max_size} bytes received without a delimiter")
        return out

    def __repr__(self) -> str:
        return f"Delimited(delimiter={self.delimiter!r}, max_size={self.max_size})"


class FixedLength(Framer):
    """Every message is exactly ``size`` bytes, as with most PLC socket blocks.

    Sending a message of the wrong size raises ``FramingError``, unless
    ``pad`` is given (e.g. ``b"\\x00"``), in which case shorter messages are
    padded to ``size``.
    """

    def __init__(self, size: int, pad: bytes | None = None) -> None:
        super().__init__()
        if size < 1:
            raise ValueError("size must be at least 1")
        if pad is not None and len(pad) != 1:
            raise ValueError("pad must be a single byte")
        self.size = size
        self.pad = pad

    def encode(self, payload: bytes) -> bytes:
        n = len(payload)
        if n == self.size:
            return bytes(payload)
        if n < self.size and self.pad is not None:
            return bytes(payload) + self.pad * (self.size - n)
        raise FramingError(f"message is {n} bytes; this connection sends exactly {self.size}")

    def feed(self, data: bytes) -> list[bytes]:
        self._buf += data
        count = len(self._buf) // self.size
        out = [bytes(self._buf[i * self.size:(i + 1) * self.size]) for i in range(count)]
        del self._buf[:count * self.size]
        return out

    def __repr__(self) -> str:
        return f"FixedLength({self.size}, pad={self.pad!r})"


class Raw(Framer):
    """No framing: each chunk the network delivers is treated as a message.

    This is how the original library behaved. Message boundaries are not
    preserved, so only use it when the other side has no framing either.
    """

    def encode(self, payload: bytes) -> bytes:
        return bytes(payload)

    def feed(self, data: bytes) -> list[bytes]:
        return [bytes(data)] if data else []

    def __repr__(self) -> str:
        return "Raw()"
