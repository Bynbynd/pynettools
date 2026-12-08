# pynettools
A wrapper library for easy socket communications in python

## Versions

- **`python3/`** — the current library: whole-message TCP client and server
  with configurable framing (length-prefixed, delimited, fixed-length, raw),
  codecs (JSON, text, bytes, `struct` layouts for PLCs), timeouts,
  reconnecting and multi-client servers. See [`python3/README.md`](python3/README.md).

      pip install ./python3

- **`nettools.py`** — the original Python 2 module, with bug fixes only.
  It is not developed further.
