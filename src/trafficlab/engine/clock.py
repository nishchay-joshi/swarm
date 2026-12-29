"""Injectable time source, so scheduling can be tested without real waiting."""

import asyncio
import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...

    async def sleep_until(self, deadline: float) -> None: ...

    async def sleep_until_precisely(self, deadline: float) -> None: ...


# Timers can fire this late: about 1 ms on Linux and one 15.6 ms tick on Windows.
_TIMER_SLACK_S = max(0.002, time.get_clock_info("monotonic").resolution)


class MonotonicClock:
    """``perf_counter`` based: ``loop.time()`` is too coarse on Windows for latency."""

    def now(self) -> float:
        return time.perf_counter()

    async def sleep_until(self, deadline: float) -> None:
        # A timer loop, not event polling: asyncio may wake slightly before the deadline.
        while (delay := deadline - time.perf_counter()) > 0:  # noqa: ASYNC110
            await asyncio.sleep(delay)

    async def sleep_until_precisely(self, deadline: float) -> None:
        """Poll for the last stretch. Costs CPU time, but other tasks still run meanwhile."""
        await self.sleep_until(deadline - _TIMER_SLACK_S)
        while time.perf_counter() < deadline:  # noqa: ASYNC110
            await asyncio.sleep(0)
