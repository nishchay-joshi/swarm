"""Injectable time source, so scheduling can be tested without real waiting."""

import asyncio
import time
from typing import Protocol

from swarm.engine.timers import COARSE_SLACK_S


class Clock(Protocol):
    def now(self) -> float: ...

    async def sleep_until(self, deadline: float) -> None: ...

    async def sleep_until_precisely(self, deadline: float) -> None: ...


class MonotonicClock:
    """``perf_counter`` based: ``loop.time()`` is too coarse on Windows for latency."""

    def __init__(self, timer_slack_s: float = COARSE_SLACK_S) -> None:
        self._timer_slack_s = timer_slack_s

    def now(self) -> float:
        return time.perf_counter()

    async def sleep_until(self, deadline: float) -> None:
        # A timer loop, not event polling: asyncio may wake slightly before the deadline.
        while (delay := deadline - time.perf_counter()) > 0:  # noqa: ASYNC110
            await asyncio.sleep(delay)

    async def sleep_until_precisely(self, deadline: float) -> None:
        """Poll for the last stretch. Costs CPU time, but other tasks still run meanwhile."""
        await self.sleep_until(deadline - self._timer_slack_s)
        while time.perf_counter() < deadline:  # noqa: ASYNC110
            await asyncio.sleep(0)
