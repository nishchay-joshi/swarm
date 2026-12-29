"""Minimal keep-alive HTTP server for GET requests: ``PORT [DELAY_MS]``; port 0 picks one."""

import asyncio
import os
import sys

RESPONSE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nContent-Type: text/plain\r\n\r\nok"


class Responder(asyncio.Protocol):
    def __init__(self, delay_s: float) -> None:
        self.delay_s = delay_s
        self.buffer = b""

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.Transport)
        self.transport = transport

    def data_received(self, data: bytes) -> None:
        *complete, self.buffer = (self.buffer + data).split(b"\r\n\r\n")
        if not complete:
            return
        payload = RESPONSE * len(complete)
        if self.delay_s:
            asyncio.get_running_loop().call_later(self.delay_s, self._reply, payload)
        else:
            self._reply(payload)

    def _reply(self, payload: bytes) -> None:
        if not self.transport.is_closing():
            self.transport.write(payload)


async def main(port: int, delay_s: float) -> None:
    server = await asyncio.get_running_loop().create_server(
        lambda: Responder(delay_s), "127.0.0.1", port, backlog=4096
    )
    # The parent needs this pid: in a Windows venv it only knows the pid of a launcher.
    port = server.sockets[0].getsockname()[1]
    print(f"ready {os.getpid()} {port}", flush=True)
    await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]), float(sys.argv[2]) / 1000 if len(sys.argv) > 2 else 0.0))
