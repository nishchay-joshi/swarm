"""Injectable time source, so scheduling can be tested without real waiting."""

import asyncio
import ctypes
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

_log = logging.getLogger(__name__)


class Clock(Protocol):
    def now(self) -> float: ...

    async def sleep_until(self, deadline: float) -> None: ...

    async def sleep_until_precisely(self, deadline: float) -> None: ...


# How late a timer may fire.
_FINE_SLACK_S = 0.002
_COARSE_SLACK_S = 0.016  # one default Windows tick


@contextmanager
def fine_timers() -> Iterator[float]:
    """Ask Windows for 1 ms timers instead of 15.6 ms ones; yield the slack to allow for.

    Without this a steady rate leaves in clumps, once per tick. Other systems already have
    fine timers. The request is undone on exit, because it costs battery life.
    """
    if sys.platform != "win32":
        yield _FINE_SLACK_S
        return
    winmm = ctypes.WinDLL("winmm")
    if winmm.timeBeginPeriod(1) != 0:
        _log.warning("windows_fine_timers_unavailable expect up to 16 ms of scheduler lag")
        yield _COARSE_SLACK_S
        return
    try:
        yield _FINE_SLACK_S
    finally:
        winmm.timeEndPeriod(1)


class MonotonicClock:
    """``perf_counter`` based: ``loop.time()`` is too coarse on Windows for latency."""

    def __init__(self, timer_slack_s: float = _COARSE_SLACK_S) -> None:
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
