# pynettools
A wrapper library for easy socket communications in python

## Versions

- `nettools.py` — the original Python 2 module.
- `python3/nettools.py` — the Python 3 port. Same `peer` and `node` classes
  and method names, with these differences:
  - Send methods accept `str` (encoded as UTF-8) or `bytes`; receive methods
    return `bytes`.
  - `node.listen()` and `node.accept()` (returns a `peer`) helpers.
  - `peer` and `node` work as context managers (`with node(host) as n: ...`).

In both versions, errors are raised to the caller instead of exiting the
program, and `close()` is available on `peer` and `node`.

## Demo

    python3 python3/nettools.py [host]

Listens on ports 42001 and 42002; each message received on 42002 triggers a
random 53-bit string sent to the client on 42001.
