import socket
import threading
import time

import pytest

from nettools import (Client, ConnectionClosed, Delimited, FixedLength, LengthPrefixed, Raw,
                      Server, Text)


def echo(conn, msg):
    conn.send({"echo": msg})


@pytest.fixture
def echo_server():
    with Server("127.0.0.1", 0, handler=echo) as srv:
        yield srv


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_round_trip_json(echo_server):
    with Client("127.0.0.1", echo_server.port, timeout=2) as c:
        assert c.request({"cmd": "start", "speed": 1200}) == {"echo": {"cmd": "start", "speed": 1200}}
        assert c.request("héllo") == {"echo": "héllo"}


def test_burst_of_messages_arrive_separately(echo_server):
    # The original library could merge or split these; framing keeps them apart.
    with Client("127.0.0.1", echo_server.port, timeout=2) as c:
        msgs = [{"n": i, "pad": "x" * (i * 37 % 500)} for i in range(200)]
        for m in msgs:
            c.send(m)
        assert [c.recv() for _ in msgs] == [{"echo": m} for m in msgs]


def test_several_clients_at_once(echo_server):
    results = {}

    def run(i):
        with Client("127.0.0.1", echo_server.port, timeout=2) as c:
            results[i] = [c.request(f"{i}-{j}") for j in range(20)]

    threads = [threading.Thread(target=run, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert results == {i: [{"echo": f"{i}-{j}"} for j in range(20)] for i in range(8)}


def test_inbox_mode_and_broadcast():
    with Server("127.0.0.1", 0) as srv:
        clients = [Client("127.0.0.1", srv.port, timeout=2) for _ in range(3)]
        assert srv.wait_for_clients(3, timeout=2)
        clients[1].send({"hi": 1})
        conn, msg = srv.recv(timeout=2)
        assert msg == {"hi": 1}
        conn.send("reply")
        assert clients[1].recv() == "reply"
        assert srv.broadcast("all") == 3
        assert [c.recv() for c in clients] == ["all"] * 3
        with pytest.raises(TimeoutError):
            srv.recv(timeout=0.1)
        for c in clients:
            c.close()


def test_recv_timeout_keeps_connection_usable():
    with Server("127.0.0.1", 0) as srv:
        with Client("127.0.0.1", srv.port, timeout=0.2) as c:
            assert srv.wait_for_clients(1, timeout=2)
            start = time.monotonic()
            with pytest.raises(TimeoutError):
                c.recv()
            assert 0.15 < time.monotonic() - start < 1.5
            srv.broadcast("later")
            assert c.recv() == "later"


def test_partial_message_survives_timeout():
    with socket.create_server(("127.0.0.1", 0)) as ls:
        with Client("127.0.0.1", ls.getsockname()[1], Delimited(), Text(), timeout=0.2) as c:
            raw, _ = ls.accept()
            raw.sendall(b"hel")
            with pytest.raises(TimeoutError):
                c.recv()
            raw.sendall(b"lo\n")
            assert c.recv() == "hello"
            raw.close()


def test_connect_refused_raises():
    with pytest.raises(ConnectionError):
        Client("127.0.0.1", free_port())


def test_connect_gives_up_after_max_retries():
    start = time.monotonic()
    with pytest.raises(ConnectionError, match="after 3 attempts"):
        Client("127.0.0.1", free_port(), reconnect=True, reconnect_delay=0.05, max_retries=2)
    assert time.monotonic() - start < 2


def test_closed_mid_message_is_reported():
    with socket.create_server(("127.0.0.1", 0)) as ls:
        with Client("127.0.0.1", ls.getsockname()[1], timeout=2) as c:
            raw, _ = ls.accept()
            raw.sendall(LengthPrefixed().encode(b'"complete"') + b"\x00\x00\x00\x10abc")
            raw.close()
            assert c.recv() == "complete"
            with pytest.raises(ConnectionClosed, match="middle of a message"):
                c.recv()


def test_iteration_stops_when_server_closes():
    with Server("127.0.0.1", 0) as srv:
        c = Client("127.0.0.1", srv.port, timeout=2)
        assert srv.wait_for_clients(1, timeout=2)
        srv.broadcast(1)
        srv.broadcast(2)
        srv.stop()
        assert list(c) == [1, 2]
        assert not c.connected


def test_reconnect_after_server_restart():
    port = free_port()
    srv = Server("127.0.0.1", port, handler=echo).start()
    c = Client("127.0.0.1", port, timeout=2, reconnect=True, reconnect_delay=0.05)
    assert c.request("first") == {"echo": "first"}
    srv.stop()
    # The old connection is dead; recv() notices and reconnects once a new server is up.
    restarted = []
    threading.Timer(0.3, lambda: restarted.append(Server("127.0.0.1", port, handler=echo).start())).start()
    try:
        with pytest.raises(ConnectionClosed):
            c.connection.recv(timeout=2)
        assert c.request("second") == {"echo": "second"}
    finally:
        c.close()
        for s in restarted:
            s.stop()


def test_close_from_another_thread_unblocks_recv(echo_server):
    c = Client("127.0.0.1", echo_server.port)
    errors = []

    def wait():
        try:
            c.recv()
        except ConnectionClosed as e:
            errors.append(e)

    t = threading.Thread(target=wait)
    t.start()
    time.sleep(0.1)
    c.close()
    t.join(2)
    assert not t.is_alive() and errors


def test_handler_error_drops_only_that_client():
    def handler(conn, msg):
        if msg == "boom":
            raise RuntimeError("handler failed")
        conn.send(msg)

    with Server("127.0.0.1", 0, handler=handler) as srv:
        good = Client("127.0.0.1", srv.port, timeout=2)
        bad = Client("127.0.0.1", srv.port, timeout=2)
        bad.send("boom")
        with pytest.raises(ConnectionClosed):
            bad.recv()
        assert good.request("still here") == "still here"
        good.close()


def test_undecodable_message_is_skipped():
    with Server("127.0.0.1", 0, handler=echo) as srv:
        with Client("127.0.0.1", srv.port, codec=Text(), timeout=2) as c:
            c.send("{not json")
            c.send('"ok"')
            assert c.recv() == '{"echo":"ok"}'


def test_idle_timeout_and_callbacks():
    events = []
    with Server("127.0.0.1", 0, idle_timeout=0.2,
                on_connect=lambda conn: events.append("connect"),
                on_disconnect=lambda conn: events.append("disconnect")) as srv:
        c = Client("127.0.0.1", srv.port, timeout=2)
        with pytest.raises(ConnectionClosed):
            c.recv()
        deadline = time.monotonic() + 2
        while len(events) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert events == ["connect", "disconnect"]
        assert srv.clients == []


def test_framing_mismatch_disconnects():
    with Server("127.0.0.1", 0, handler=echo, framing=LengthPrefixed(max_size=100)) as srv:
        with Client("127.0.0.1", srv.port, framing=Raw(), codec=Text(), timeout=2) as c:
            c.send("this text is read as a huge length prefix")
            with pytest.raises(ConnectionClosed):
                c.recv()


def test_server_on_ipv6_loopback():
    if not socket.has_ipv6:
        pytest.skip("no IPv6")
    try:
        srv = Server("::1", 0, handler=echo).start()
    except OSError:
        pytest.skip("IPv6 loopback unavailable")
    with srv, Client("::1", srv.port, timeout=2) as c:
        assert c.request(1) == {"echo": 1}


def test_fixed_length_between_client_and_server():
    with Server("127.0.0.1", 0, handler=lambda conn, m: conn.send(m[::-1]),
                framing=FixedLength(4), codec=Text("ascii")) as srv:
        with Client("127.0.0.1", srv.port, FixedLength(4), Text("ascii"), timeout=2) as c:
            assert [c.request(m) for m in ["abcd", "1234"]] == ["dcba", "4321"]
