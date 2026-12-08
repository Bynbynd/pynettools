import random

import pytest

from nettools import Delimited, FixedLength, FramingError, LengthPrefixed, Raw

MESSAGES = [b"hello", b"", b"x" * 1000, bytes(range(256)), b"last"]


def chunks(data, sizes):
    i = 0
    for n in sizes:
        if i >= len(data):
            break
        yield data[i:i + n]
        i += n
    if i < len(data):
        yield data[i:]


def feed_all(framer, pieces):
    out = []
    for p in pieces:
        out.extend(framer.feed(p))
    return out


@pytest.mark.parametrize("framer", [LengthPrefixed(), LengthPrefixed("!H"), LengthPrefixed("<I")])
def test_length_prefixed_any_chunking(framer):
    stream = b"".join(framer.encode(m) for m in MESSAGES)
    # All at once, one byte at a time, and random chunk sizes give the same messages.
    assert feed_all(framer.new(), [stream]) == MESSAGES
    assert feed_all(framer.new(), [stream[i:i + 1] for i in range(len(stream))]) == MESSAGES
    rng = random.Random(1)
    for _ in range(20):
        sizes = [rng.randint(1, 50) for _ in range(len(stream))]
        assert feed_all(framer.new(), chunks(stream, sizes)) == MESSAGES


def test_length_prefixed_partial_message_is_kept():
    f = LengthPrefixed()
    data = f.encode(b"abcdef")
    assert f.feed(data[:5]) == []
    assert f.pending == 5
    assert f.feed(data[5:]) == [b"abcdef"]
    assert f.pending == 0


def test_length_prefixed_limits():
    f = LengthPrefixed(max_size=10)
    with pytest.raises(FramingError):
        f.encode(b"x" * 11)
    with pytest.raises(FramingError):
        f.feed(LengthPrefixed().encode(b"x" * 11))
    with pytest.raises(FramingError):
        LengthPrefixed("!B").encode(b"x" * 256)
    with pytest.raises(ValueError):
        LengthPrefixed("!II")


@pytest.mark.parametrize("delim", [b"\n", b"\r\n", "||"])
def test_delimited_any_chunking(delim):
    f = Delimited(delim)
    msgs = [b"one", b"", b"three is longer", b"4"]
    stream = b"".join(f.encode(m) for m in msgs)
    assert feed_all(f.new(), [stream]) == msgs
    assert feed_all(f.new(), [stream[i:i + 1] for i in range(len(stream))]) == msgs


def test_delimited_errors():
    with pytest.raises(FramingError):
        Delimited(b"\n").encode(b"two\nlines")
    with pytest.raises(FramingError):
        Delimited(b"\n", max_size=8).feed(b"no delimiter here")
    with pytest.raises(ValueError):
        Delimited(b"")


def test_fixed_length():
    f = FixedLength(4)
    assert feed_all(f, [b"abcdefg", b"h", b"ij"]) == [b"abcd", b"efgh"]
    assert f.pending == 2
    assert f.encode(b"wxyz") == b"wxyz"
    with pytest.raises(FramingError):
        f.encode(b"abc")
    with pytest.raises(FramingError):
        f.encode(b"abcde")
    assert FixedLength(4, pad=b"\x00").encode(b"ab") == b"ab\x00\x00"


def test_raw_passes_chunks_through():
    f = Raw()
    assert f.encode(b"abc") == b"abc"
    assert f.feed(b"abc") == [b"abc"]
    assert f.feed(b"") == []


def test_new_gives_independent_buffers():
    f = FixedLength(4)
    a, b = f.new(), f.new()
    a.feed(b"ab")
    assert a.pending == 2 and b.pending == 0 and f.pending == 0
    assert a.size == b.size == 4
