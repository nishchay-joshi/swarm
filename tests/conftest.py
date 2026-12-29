import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
from aiohttp import web
from hypothesis import settings

# Generous enough for a busy machine, but still catches operations that are far too slow.
settings.register_profile("trafficlab", deadline=1000)
settings.load_profile("trafficlab")


class VirtualClock:
    """Time advances only when something sleeps."""

    def __init__(self) -> None:
        self.time = 0.0

    def now(self) -> float:
        return self.time

    async def sleep_until(self, deadline: float) -> None:
        self.time = max(self.time, deadline)
        await asyncio.sleep(0)

    async def sleep_until_precisely(self, deadline: float) -> None:
        await self.sleep_until(deadline)


@dataclass
class Server:
    """A local HTTP server whose behaviour is chosen by the path."""

    url: str
    seen: list[tuple[str, str, dict[str, str], dict[str, str], bytes]] = field(default_factory=list)
    connections: set[object] = field(default_factory=set)


@pytest.fixture
async def server() -> AsyncIterator[Server]:
    state = Server("")

    async def handle(request: web.Request) -> web.StreamResponse:
        body = await request.read()
        state.seen.append(
            (request.method, request.path, dict(request.query), dict(request.headers), body)
        )
        assert request.transport is not None
        state.connections.add(request.transport)
        if request.path == "/slow":
            await asyncio.sleep(0.5)
        if request.path.startswith("/delay/"):
            await asyncio.sleep(int(request.path.removeprefix("/delay/")) / 1000)
        if request.path == "/drop-reused" and len(state.seen) > 1:
            request.transport.close()
        if request.path == "/redirect":
            raise web.HTTPFound("/elsewhere")
        status = int(request.path.removeprefix("/status/")) if "/status/" in request.path else 200
        return web.Response(status=status, text="ok", headers={"Server-Timing": "total;dur=1.5"})

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handle)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    state.url = f"http://127.0.0.1:{runner.addresses[0][1]}"
    yield state
    await runner.cleanup()
