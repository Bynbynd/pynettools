# nettools (Python 3)

Easy TCP messaging between Python programs, PLCs and other devices.
Standard library only; Python 3.9 or later.

TCP delivers a continuous stream of bytes, not separate messages: one
receive can return half a message, or two run together. `nettools` sends and
receives **whole messages**. You choose how messages are separated on the
wire (the **framing**) and how values are turned into bytes (the **codec**).

## Install

    pip install ./python3            # from the repository root
    pip install "./python3[test]"    # with pytest, to run the tests

## Python to Python

The defaults, length-prefixed JSON, work as long as both ends use nettools.

```python
from nettools import Server, Client

def handle(conn, msg):
    conn.send({"echo": msg})

with Server("0.0.0.0", 9000, handler=handle) as srv:
    with Client("localhost", 9000, timeout=5) as c:
        c.send({"cmd": "start", "speed": 1200})
        print(c.recv())                       # {'echo': {'cmd': 'start', 'speed': 1200}}
        print(c.request("ping"))              # send, then wait for the reply
```

## PLC socket blocks and other devices

Match the format the device's program uses. Most PLC socket blocks (Siemens
TSEND/TRCV, Rockwell socket objects...) exchange fixed-size binary frames:

```python
from nettools import Client, FixedLength, Struct

layout = Struct(">hhf")          # two 16-bit INTs and a REAL, big-endian
plc = Client("10.0.0.5", 2000, framing=FixedLength(layout.size), codec=layout,
             timeout=2, reconnect=True)
plc.send((5, 1200, 0.5))
count, status, temperature = plc.recv()
```

If the PLC connects to Python instead, use a `Server` with the same framing
and codec.

## Framing

| Framer | Use for |
|---|---|
| `LengthPrefixed()` | Default. A 4-byte big-endian length before each message. `LengthPrefixed("!H")` for a 2-byte length, `"<I"` for little-endian. |
| `Delimited(b"\r\n")` | Text lines, e.g. instruments and ASCII protocols. Default delimiter `b"\n"`. |
| `FixedLength(n)` | Every message exactly `n` bytes, as with most PLC socket blocks. `pad=b"\x00"` pads shorter messages. |
| `Raw()` | No framing; each chunk received is a message. Only when the other side has no framing either. |

## Codecs

| Codec | Messages are |
|---|---|
| `Json()` | Default. Dicts, lists, numbers, strings. |
| `Text("utf-8")` | `str` |
| `Bytes()` | `bytes` |
| `Struct(">hhf")` | Tuples packed with a [`struct`](https://docs.python.org/3/library/struct.html) format. Start with `>` (big-endian, most PLCs) or `<`. `Struct(">53?")` is 53 bools. `.size` gives the frame length. |

## Client

`Client(host, port, framing=None, codec=None, *, timeout=None, connect_timeout=10, reconnect=False, reconnect_delay=0.5, max_reconnect_delay=10, max_retries=None, autoconnect=True)`

- `send(obj)`, `recv(timeout=...)`, `request(obj)`; iterate with `for msg in client`.
- `recv()` raises `TimeoutError` when nothing arrives in time; the connection
  stays usable and a partly received message is kept.
- `ConnectionClosed` (a `ConnectionError`) when the connection ends; the
  message says if it ended part way through a message.
- `reconnect=True` retries failed connections with a doubling delay, and
  re-establishes dropped ones: `send()` retries once, `recv()` keeps waiting.
  Messages in transit when the connection dropped are lost.
- Works with `with`; `close()` also stops reconnect attempts.

## Server

`Server(host="0.0.0.0", port=0, handler=None, framing=None, codec=None, *, idle_timeout=None, backlog=5, on_connect=None, on_disconnect=None)`

- Each client gets its own thread. With a `handler`, `handler(conn, msg)` is
  called for each message; reply with `conn.send(...)`. Without one, take
  messages with `server.recv(timeout)`, which returns `(conn, msg)`.
- `broadcast(obj)` sends to every client; `clients` lists them;
  `wait_for_clients(n, timeout)` waits for connections.
- A handler that raises disconnects only that client; the error is logged.
  A message that can't be decoded is logged and skipped.
- `start()` / `stop()`, `serve_forever()`, or `with Server(...) as srv:`.
  `port=0` picks a free port: read `srv.port`.

## Logging

Messages go to the `nettools` logger and are silent unless you configure
logging, e.g. `logging.basicConfig(level=logging.INFO)`.

## Original API

The original `peer` and `node` classes still work and send raw, unframed
bytes. New code should use `Client` and `Server`.

## Demo

    python -m nettools [host] [--send-port 42001] [--recv-port 42002]

Each message received on the receive port triggers a random 53-character
string of 0s and 1s sent to the client on the send port (raw, unframed).

## Tests

    cd python3 && python -m pytest
