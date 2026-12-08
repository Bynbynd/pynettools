"""Demo: python -m nettools [host] [--send-port N] [--recv-port N]

Listens on two ports. Each time a client sends anything to the receive
port (default 42002), a random 53-character string of 0s and 1s (each 1
with 98% probability) is sent to the client on the send port (default
42001). Data is raw and unframed, as in the original library. Stops when
the receiving client disconnects.
"""
import argparse
import random
import threading

from . import Bytes, Raw, Server, Text


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m nettools", description=__doc__.splitlines()[0])
    parser.add_argument("host", nargs="?", default="0.0.0.0")
    parser.add_argument("--send-port", type=int, default=42001)
    parser.add_argument("--recv-port", type=int, default=42002)
    args = parser.parse_args(argv)

    done = threading.Event()
    with Server(args.host, args.send_port, framing=Raw(), codec=Text()) as tx, \
            Server(args.host, args.recv_port, framing=Raw(), codec=Bytes(),
                   on_disconnect=lambda conn: done.set()) as rx:
        print(f"Waiting for clients on ports {args.send_port} (send) and {args.recv_port} (receive)",
              flush=True)
        tx.wait_for_clients(1)
        rx.wait_for_clients(1)
        count = 0
        while True:
            try:
                rx.recv(timeout=0.2)
            except TimeoutError:
                if done.is_set():
                    break
                continue
            count += 1
            message = "".join(str(int(random.random() < 0.98)) for _ in range(53))
            print(count, message, flush=True)
            tx.broadcast(message)


if __name__ == "__main__":
    main()
