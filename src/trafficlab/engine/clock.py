"""Injectable time source, so scheduling can be tested without real waiting."""

import asyncio
import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...

    async def sleep_until(self, deadline: float) -> None: ...


class MonotonicClock:
    """``perf_counter`` based: ``loop.time()`` is too coarse on Windows for latency."""

    def now(self) -> float:
        return time.perf_counter()

    async def sleep_until(self, deadline: float) -> None:
        # A timer loop, not event polling: asyncio may wake slightly before the deadline.
        while (delay := deadline - time.perf_counter()) > 0:  # noqa: ASYNC110
            await asyncio.sleep(delay)
