"""Generic cell rate algorithm: a token bucket stored as one timestamp.

Instead of counting tokens, it tracks when the bucket would be full again. That avoids
refill timers and accumulated rounding, and gives the exact time of the next token.
"""


class Gcra:
    """Allows at most ``burst + rate_rps * t`` requests in any window of ``t`` seconds."""

    def __init__(self, rate_rps: float, burst: int) -> None:
        if not rate_rps > 0 or burst < 1:
            raise ValueError("require rate_rps > 0 and burst >= 1")
        self._interval = 1.0 / rate_rps
        self._tolerance = (burst - 1) * self._interval
        self._full_at = float("-inf")
        # Without a burst allowance, time lost to a late wake-up can never be caught up.
        self.needs_precise_timing = burst == 1

    def ready_at(self) -> float:
        """Earliest time at which one request may pass."""
        return self._full_at - self._tolerance

    def consume(self, now: float) -> None:
        """Take one token. The caller must have waited until ``ready_at``."""
        self._full_at = max(now, self._full_at) + self._interval
