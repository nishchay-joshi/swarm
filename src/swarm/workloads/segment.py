"""The common language of all traffic patterns: linear pieces of rate over time."""

import math
from dataclasses import dataclass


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
