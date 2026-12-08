"""Easy TCP messaging between Python programs, PLCs and other devices.

``Client`` and ``Server`` send whole messages over TCP. How messages are
separated on the wire is set by a framer (``LengthPrefixed``, ``Delimited``,
``FixedLength``, ``Raw``); how values become bytes is set by a codec
(``Json``, ``Text``, ``Bytes``, ``Struct``). The defaults, length-prefixed
JSON, suit two Python programs; for a PLC socket block, match the framing
and layout its program uses, e.g. ``FixedLength(8)`` with ``Struct(">hhf")``.

The original ``peer`` and ``node`` classes are still available.
"""
import logging

from .client import Client
from .codecs import Bytes, Codec, Json, Struct, Text
from .compat import node, peer
from .connection import Connection, ConnectionClosed
from .framing import Delimited, FixedLength, Framer, FramingError, LengthPrefixed, Raw
from .server import Server

__version__ = "0.2.0"

__all__ = [
    "Client", "Server", "Connection", "ConnectionClosed",
    "Bytes", "Codec", "Json", "Struct", "Text",
    "Delimited", "FixedLength", "Framer", "FramingError", "LengthPrefixed", "Raw",
    "node", "peer",
]

logging.getLogger(__name__).addHandler(logging.NullHandler())
