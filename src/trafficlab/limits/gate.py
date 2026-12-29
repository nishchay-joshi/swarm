"""Asynchronous wrapper around a limiter. Used by one waiter at a time."""

from trafficlab.engine.clock import Clock
from trafficlab.limits.gcra import Gcra


class RateGate:
    def __init__(self, limiter: Gcra, clock: Clock) -> None:
        self._limiter = limiter
        self._clock = clock

    async def ready(self) -> None:
        """Wait until a request may pass, without using up the allowance."""
        ready_at = self._limiter.ready_at()
        if ready_at <= self._clock.now():
            return
        if self._limiter.needs_precise_timing:
            await self._clock.sleep_until_precisely(ready_at)
        else:
            await self._clock.sleep_until(ready_at)

    def consume(self) -> None:
        self._limiter.consume(self._clock.now())
