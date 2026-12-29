"""Rate profiles compile to piecewise-linear segments; the scheduler only sees segments."""

import math
from dataclasses import dataclass

from trafficlab.config.models import Config


@dataclass(frozen=True, slots=True)
class Segment:
    """A stretch of time over which the rate changes linearly."""

    duration_s: float
    start_rps: float
    end_rps: float

    @property
    def area(self) -> float:
        """Expected number of requests in this segment."""
        return (self.start_rps + self.end_rps) / 2 * self.duration_s

    def time_at(self, count: float) -> float:
        """Offset within the segment at which ``count`` requests have become due."""
        if count <= 0:
            return 0.0
        half_slope = (self.end_rps - self.start_rps) / (2 * self.duration_s)
        root = math.sqrt(max(0.0, self.start_rps**2 + 4 * half_slope * count))
        # Numerically stable root of half_slope*t^2 + start_rps*t - count = 0.
        return min(self.duration_s, 2 * count / (self.start_rps + root))


def build_segments(config: Config) -> list[Segment]:
    """Warmup (at the profile's starting rate) followed by the measured profile."""
    rate = config.test.rate_rps
    measured = [Segment(config.test.duration_s, rate, rate)]  # constant profile
    if config.test.warmup_s == 0:
        return measured
    first = measured[0].start_rps
    return [Segment(config.test.warmup_s, first, first), *measured]
