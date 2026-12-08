"""Talking to a device that has its own fixed message format, as a PLC does.

The fake devices here use plain sockets so they don't depend on nettools.
"""
import socket
import struct
import threading

import pytest

from nettools import Client, Delimited, FixedLength, Server, Struct, Text

LAYOUT = ">hhf"   # two INTs and a REAL, big-endian, as a Siemens TSEND block would send them


@pytest.fixture
def device():
    """A listening socket plus a helper to accept the client's connection."""
    ls = socket.create_server(("127.0.0.1", 0))
    yield ls
    ls.close()


def test_read_fixed_length_frames_sent_in_odd_chunks(device):
    frames = [(1, -2, 1.5), (300, 7, -0.25), (0, 0, 100.0)]
    stream = b"".join(struct.pack(LAYOUT, *f) for f in frames)
    codec = Struct(LAYOUT)
    with Client("127.0.0.1", device.getsockname()[1], FixedLength(codec.size), codec,
                timeout=2) as plc:
        raw, _ = device.accept()
        # Deliberately split frames across sends.
        for piece in (stream[:3], stream[3:11], stream[11:]):
            raw.sendall(piece)
        assert [plc.recv() for _ in frames] == frames
        raw.close()


def test_write_command_frame_to_device(device):
    codec = Struct(">HH?x")   # command, setpoint, enable, one pad byte
    with Client("127.0.0.1", device.getsockname()[1], FixedLength(codec.size), codec) as plc:
        raw, _ = device.accept()
        plc.send((5, 1200, True))
        assert raw.recv(64) == b"\x00\x05\x04\xb0\x01\x00"
        raw.close()


def test_53_bits_as_one_frame(device):
    codec = Struct(">53?")
    bits = tuple(i % 7 != 0 for i in range(53))
    with Client("127.0.0.1", device.getsockname()[1], FixedLength(codec.size), codec,
                timeout=2) as c:
        raw, _ = device.accept()
        raw.sendall(codec.encode(bits) * 2)
        assert c.recv() == bits and c.recv() == bits
        raw.close()


def test_ascii_line_device(device):
    """Many instruments and some PLC programs use CR LF terminated text."""
    def run_device():
        raw, _ = device.accept()
        buf = b""
        while not buf.endswith(b"\r\n"):
            buf += raw.recv(64)
        raw.sendall(b"VAL=" + buf[:-2] + b"\r\n")
        raw.close()

    t = threading.Thread(target=run_device)
    t.start()
    with Client("127.0.0.1", device.getsockname()[1], Delimited(b"\r\n"), Text("ascii"),
                timeout=2) as dev:
        assert dev.request("READ 3") == "VAL=READ 3"
    t.join(2)


def test_python_acting_as_the_plcs_server():
    """A PLC configured as a TCP client connects to Python and sends frames."""
    codec = Struct(LAYOUT)
    with Server("127.0.0.1", 0, framing=FixedLength(codec.size), codec=codec) as srv:
        plc = socket.create_connection(("127.0.0.1", srv.port))
        plc.sendall(struct.pack(LAYOUT, 4, 5, 6.5))
        conn, values = srv.recv(timeout=2)
        assert values == (4, 5, 6.5)
        conn.send((9, 9, 0.5))
        assert plc.recv(64) == struct.pack(LAYOUT, 9, 9, 0.5)
        plc.close()
