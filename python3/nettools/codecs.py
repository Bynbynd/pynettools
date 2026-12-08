"""Conversion between Python values and the bytes of one message."""
from __future__ import annotations

import json
import struct
from typing import Any


class Codec:
    """Base class. Subclasses implement ``encode`` and ``decode``."""

    def encode(self, obj: Any) -> bytes:
        raise NotImplementedError

    def decode(self, data: bytes) -> Any:
        raise NotImplementedError


class Bytes(Codec):
    """Messages are ``bytes`` in both directions."""

    def encode(self, obj: Any) -> bytes:
        if isinstance(obj, (bytes, bytearray, memoryview)):
            return bytes(obj)
        raise TypeError(f"Bytes codec sends bytes, not {type(obj).__name__}; use Text() for str")

    def decode(self, data: bytes) -> bytes:
        return bytes(data)

    def __repr__(self) -> str:
        return "Bytes()"


class Text(Codec):
    """Messages are ``str``, encoded with ``encoding`` (default UTF-8)."""

    def __init__(self, encoding: str = "utf-8", errors: str = "strict") -> None:
        self.encoding = encoding
        self.errors = errors

    def encode(self, obj: Any) -> bytes:
        if not isinstance(obj, str):
            raise TypeError(f"Text codec sends str, not {type(obj).__name__}")
        return obj.encode(self.encoding, self.errors)

    def decode(self, data: bytes) -> str:
        return data.decode(self.encoding, self.errors)

    def __repr__(self) -> str:
        return f"Text({self.encoding!r})"


class Json(Codec):
    """Messages are JSON values (dicts, lists, numbers, strings...)."""

    def encode(self, obj: Any) -> bytes:
        return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def decode(self, data: bytes) -> Any:
        return json.loads(data.decode("utf-8"))

    def __repr__(self) -> str:
        return "Json()"


class Struct(Codec):
    """Messages are fixed binary layouts described by a ``struct`` format.

    Start the format with a byte-order character: ``">"`` for big-endian
    (Siemens and most other PLCs) or ``"<"`` for little-endian. Examples:
    ``">hhf"`` is two 16-bit INTs and a 32-bit REAL; ``">53?"`` is 53 bools,
    one byte each.

    ``encode`` takes a tuple/list of values, or a single value when the
    format has one field. ``decode`` always returns a tuple. ``size`` gives
    the message length in bytes, for use with ``FixedLength(codec.size)``.
    """

    def __init__(self, fmt: str) -> None:
        self._struct = struct.Struct(fmt)
        self.format = fmt

    @property
    def size(self) -> int:
        return self._struct.size

    def encode(self, obj: Any) -> bytes:
        values = tuple(obj) if isinstance(obj, (tuple, list)) else (obj,)
        try:
            return self._struct.pack(*values)
        except struct.error as e:
            raise ValueError(f"cannot pack {obj!r} as {self.format!r}: {e}") from e

    def decode(self, data: bytes) -> tuple:
        if len(data) != self.size:
            raise ValueError(f"expected {self.size} bytes for {self.format!r}, got {len(data)}")
        return self._struct.unpack(data)

    def __repr__(self) -> str:
        return f"Struct({self.format!r})"
