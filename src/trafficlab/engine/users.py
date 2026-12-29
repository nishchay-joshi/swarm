"""Closed-loop arrivals: each virtual user sends, waits for the outcome, thinks, repeats."""

import asyncio
import heapq
import random
from collections.abc import AsyncGenerator

from trafficlab.config.models import ThinkDistribution, VirtualUsersConfig
from trafficlab.engine.clock import Clock


class VirtualUsers:
    """Users are entries in a heap of due times rather than tasks, so thousands are cheap.

    ``completed`` must be called once for every arrival, whatever its outcome.
    """

    def __init__(
        self,
        config: VirtualUsersConfig,
        rng: random.Random,
        clock: Clock,
        *,
        start: float,
        until: float,
    ) -> None:
        self._config = config
        self._rng = rng
        self._clock = clock
        self._until = until
        self._changed = asyncio.Event()
        # Spread first requests over one think time, so that users do not move in step.
        self._due = [start + rng.random() * config.think_time_s for _ in range(config.count)]
        heapq.heapify(self._due)

    async def arrivals(self) -> AsyncGenerator[float, None]:
        while (now := self._clock.now()) < self._until:
            if self._due and self._due[0] <= now:
                yield heapq.heappop(self._due)
                continue
            self._changed.clear()
            wake_at = min(self._due[0], self._until) if self._due else self._until
            await self._wait_for_change(wake_at - now)

    def completed(self) -> None:
        heapq.heappush(self._due, self._clock.now() + self._think_s())
        self._changed.set()

    def _think_s(self) -> float:
        mean = self._config.think_time_s
        if mean and self._config.think_distribution is ThinkDistribution.EXPONENTIAL:
            return self._rng.expovariate(1 / mean)
        return mean

    async def _wait_for_change(self, timeout_s: float) -> None:
        try:
            async with asyncio.timeout(timeout_s):
                await self._changed.wait()
        except TimeoutError:
            pass  # the next user is due
