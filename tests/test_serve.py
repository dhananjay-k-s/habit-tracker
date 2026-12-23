from lifemanager.serve import redirect_response


def test_redirect_keeps_host_port_and_path():
    head = b"GET /habits?x=1 HTTP/1.1\r\nHost: laptop.local:8443\r\n\r\n"
    r = redirect_response(head, "localhost:8443").decode()
    assert r.startswith("HTTP/1.1 301")
    assert "Location: https://laptop.local:8443/habits?x=1\r\n" in r


def test_redirect_without_host_and_bad_input():
    r = redirect_response(b"GET http://evil/ HTTP/1.1\r\n\r\n", "localhost:8443").decode()
    assert "Location: https://localhost:8443/\r\n" in r
    r = redirect_response(b"GET / HTTP/1.1\r\nHost: a.local\r\nX: y\r\n\r\n", "localhost:8443").decode()
    assert "Location: https://a.local/\r\n" in r


# The public port closing while the process keeps running (WinError 64, 2026-12-23).
import asyncio
import socket

import pytest

from lifemanager import serve


class FakeSock:
    def __init__(self):
        self.open = True

    def fileno(self):
        return 5 if self.open else -1


class FakeFront:
    def __init__(self):
        self.sockets = [FakeSock()]
        self.closed = False

    def close(self):
        self.closed = True


def test_listening_notices_a_closed_socket():
    front = FakeFront()
    assert serve.listening(front)
    front.sockets[0].open = False
    assert not serve.listening(front)
    front.sockets = []
    assert not serve.listening(front)


def test_guard_reopens_a_closed_port():
    async def go():
        made = []

        async def start():
            made.append(FakeFront())
            return made[-1]

        first = FakeFront()
        guard = asyncio.create_task(serve.keep_listening(start, first, interval=0.01))
        await asyncio.sleep(0.05)
        assert made == []  # nothing happens while the port is open
        first.sockets[0].open = False
        await asyncio.sleep(0.05)
        assert first.closed and len(made) == 1 and serve.listening(made[0])
        guard.cancel()

    asyncio.run(go())


def test_guard_gives_up_so_the_process_restarts():
    async def go():
        async def start():
            raise OSError("port in use")

        first = FakeFront()
        first.sockets[0].open = False
        with pytest.raises(RuntimeError, match="could not be opened again"):
            await serve.keep_listening(start, first, interval=0.01, tries=3)

    asyncio.run(go())


def test_guard_reopens_a_real_port():
    """Close a real listening socket underneath asyncio, as the Windows error does."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    async def echo(reader, writer):
        writer.write(await reader.read(5))
        await writer.drain()
        writer.close()

    async def go():
        def start():
            return asyncio.start_server(echo, "127.0.0.1", port)

        first = await start()
        guard = asyncio.create_task(serve.keep_listening(start, first, interval=0.05))
        first.sockets[0]._sock.close()
        assert not serve.listening(first)
        await asyncio.sleep(0.4)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"hello")
        assert await reader.read(5) == b"hello"
        writer.close()
        guard.cancel()

    asyncio.run(go())
