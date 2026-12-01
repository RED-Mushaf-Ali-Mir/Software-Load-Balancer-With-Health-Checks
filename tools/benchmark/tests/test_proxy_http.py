"""Small, loopback-only checks for the project's HTTP contract."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
from proxy import Backend, RoundRobin, make_handler


class ProxyHTTP(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reply = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"
        self.delay = 0

        async def backend(reader, writer):
            try:
                await reader.readuntil(b"\r\n\r\n")
                await asyncio.sleep(self.delay)
                writer.write(self.reply)
                await writer.drain()
            finally:
                writer.close()

        upstream = await self.server(backend)
        self.node = Backend("127.0.0.1", upstream)
        opts = dict(idle_timeout=.15, upstream_timeout=.15, quiet=True, alpha=.3)
        self.port = await self.server(make_handler(RoundRobin([self.node]), opts))

    async def server(self, handler):
        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        self.addCleanup(server.close)
        return server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        await asyncio.sleep(self.delay)

    async def connect(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.addCleanup(writer.close)
        return reader, writer

    async def status(self, request=b"GET / HTTP/1.1\r\nConnection: close\r\n\r\n"):
        reader, writer = await self.connect()
        writer.write(request)
        return (await asyncio.wait_for(reader.readline(), 1)).split()[1]

    async def test_two_requests_one_connection(self):
        reader, writer = await self.connect()
        for _ in range(2):
            writer.write(b"GET / HTTP/1.1\r\nHost: lab\r\n\r\n")
            head = await reader.readuntil(b"\r\n\r\n")
            self.assertIn(b"200 OK", head)
            self.assertEqual(await reader.readexactly(2), b"OK")

    async def test_incomplete_upstream_response(self):
        self.reply = self.reply[:-1]
        self.assertEqual(await self.status(), b"502")

    async def test_timeout_waiting_for_request_body(self):
        self.assertEqual(await self.status(b"POST / HTTP/1.1\r\nContent-Length: 4\r\n\r\na"), b"408")

    async def test_complete_and_incomplete_chunked_responses(self):
        self.reply = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nOK\r\n0\r\n\r\n"
        self.assertEqual(await self.status(), b"200")
        self.reply = self.reply[:-2]
        self.assertEqual(await self.status(), b"502")

    async def test_head_with_representation_length(self):
        self.reply = b"HTTP/1.1 200 OK\r\nContent-Length: 42\r\n\r\n"
        self.assertEqual(await self.status(b"HEAD / HTTP/1.1\r\nConnection: close\r\n\r\n"), b"200")

    async def test_upstream_timeout(self):
        self.delay = .3
        self.assertEqual(await self.status(), b"504")

    async def test_all_down(self):
        self.node.healthy = False
        self.assertEqual(await self.status(), b"503")
