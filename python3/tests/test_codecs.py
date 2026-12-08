import pytest

from nettools import Bytes, FixedLength, Json, Struct, Text


def test_bytes():
    c = Bytes()
    assert c.decode(c.encode(b"\x00\xff")) == b"\x00\xff"
    assert c.encode(bytearray(b"ab")) == b"ab"
    with pytest.raises(TypeError):
        c.encode("text")


def test_text():
    c = Text()
    assert c.decode(c.encode("héllo")) == "héllo"
    assert Text("latin-1").encode("é") == b"\xe9"
    with pytest.raises(TypeError):
        c.encode(b"bytes")


def test_json():
    c = Json()
    obj = {"cmd": "start", "speed": 1200, "bits": [True, False], "name": "ünï"}
    assert c.decode(c.encode(obj)) == obj
    with pytest.raises(ValueError):
        c.decode(b"{not json")


def test_struct_big_endian_plc_layout():
    c = Struct(">hhf")
    assert c.size == 8
    data = c.encode((1, -2, 1.5))
    assert data == b"\x00\x01\xff\xfe\x3f\xc0\x00\x00"
    assert c.decode(data) == (1, -2, 1.5)
    assert c.encode([1, -2, 1.5]) == data


def test_struct_single_value_and_bools():
    assert Struct(">H").encode(258) == b"\x01\x02"
    bits = tuple(i % 3 == 0 for i in range(53))
    c = Struct(">53?")
    assert c.decode(c.encode(bits)) == bits


def test_struct_errors():
    c = Struct(">hh")
    with pytest.raises(ValueError):
        c.encode((1,))
    with pytest.raises(ValueError):
        c.decode(b"\x00\x01")


def test_struct_size_matches_fixed_length():
    c = Struct("<iI")
    f = FixedLength(c.size)
    assert f.feed(c.encode((-1, 7)) * 2) == [c.encode((-1, 7))] * 2
