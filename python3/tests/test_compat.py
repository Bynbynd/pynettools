"""The original peer/node API and the command-line demo still work."""
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from nettools import node, peer

PROJECT = Path(__file__).resolve().parent.parent


def test_node_and_peer_loopback():
    srv = node("127.0.0.1")
    srv.bind(0)
    srv.listen()
    port = srv.socket.getsockname()[1]
    t = threading.Thread(target=lambda: srv.accept().loopback())
    t.start()
    c = node("localhost")
    c.connect(port)
    assert c.connected
    assert c.receiveData() == b"Welcome to the party!\r\n"
    c.sendData("héllo")
    assert c.receiveData() == "Received: héllo\r\n".encode()
    c.sendData(b"exit\r\n")
    t.join(2)
    assert not t.is_alive()
    c.close()
    srv.close()


def test_failed_connect_sets_flag():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    n = node("127.0.0.1")
    n.connect(port)
    assert not n.connected


def free_ports(n):
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


def connect_retry(port, timeout=5):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return socket.create_connection(("127.0.0.1", port))
        except ConnectionRefusedError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)


def test_demo_end_to_end():
    send_port, recv_port = free_ports(2)
    proc = subprocess.Popen(
        [sys.executable, "-m", "nettools", "127.0.0.1",
         "--send-port", str(send_port), "--recv-port", str(recv_port)],
        cwd=PROJECT, stdout=subprocess.PIPE, text=True)
    try:
        out_sock = connect_retry(send_port)
        in_sock = connect_retry(recv_port)
        out_sock.settimeout(5)
        for _ in range(3):
            in_sock.sendall(b"go")
            msg = out_sock.recv(1024)
            assert len(msg) == 53 and set(msg) <= set(b"01"), msg
        in_sock.close()
        stdout, _ = proc.communicate(timeout=5)
        assert proc.returncode == 0
        assert stdout.strip().splitlines()[-1].startswith("3 ")
        out_sock.close()
    finally:
        if proc.poll() is None:
            proc.kill()
