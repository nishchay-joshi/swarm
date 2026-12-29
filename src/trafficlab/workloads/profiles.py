"""Traffic patterns. Each one validates its own settings and compiles to segments.

To add a pattern, write a class with a unique ``type`` and a ``segments`` method, and add
it to ``Profile``. Segments must add up to ``duration_s``. Raise ``ValueError`` when the
settings do not fit the given rate or duration.
"""

import itertools
from typing import Annotated, Literal

from pydantic import Field, field_validator

from trafficlab.models.strict import NonNegativeFloat, PositiveFloat, StrictModel
from trafficlab.workloads.segment import Segment


class ConstantProfile(StrictModel):
    type: Literal["constant"] = "constant"

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        return [Segment(duration_s, rate_rps, rate_rps)]


class RampUpProfile(StrictModel):
    """Rise from ``from_rps`` to the configured rate, then hold it."""

    type: Literal["ramp_up"]
    from_rps: NonNegativeFloat = 0.0
    ramp_s: PositiveFloat | None = None  # default: the whole duration

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        if self.from_rps >= rate_rps:
            raise ValueError("ramp_up needs from_rps below test.rate_rps")
        ramp_s = _ramp_length(self.ramp_s, duration_s)
        ramp = Segment(ramp_s, self.from_rps, rate_rps)
        hold_s = duration_s - ramp_s
        return [ramp, Segment(hold_s, rate_rps, rate_rps)] if hold_s else [ramp]


class RampDownProfile(StrictModel):
    """Hold the configured rate, then fall to ``to_rps`` at the end."""

    type: Literal["ramp_down"]
    to_rps: NonNegativeFloat = 0.0
    ramp_s: PositiveFloat | None = None  # default: the whole duration

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        if self.to_rps >= rate_rps:
            raise ValueError("ramp_down needs to_rps below test.rate_rps")
        ramp_s = _ramp_length(self.ramp_s, duration_s)
        ramp = Segment(ramp_s, rate_rps, self.to_rps)
        hold_s = duration_s - ramp_s
        return [Segment(hold_s, rate_rps, rate_rps), ramp] if hold_s else [ramp]


class SpikeProfile(StrictModel):
    """The configured rate, with one sudden jump to ``peak_rps``."""

    type: Literal["spike"]
    peak_rps: PositiveFloat
    start_s: NonNegativeFloat
    length_s: PositiveFloat

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        if self.peak_rps <= rate_rps:
            raise ValueError("spike needs peak_rps above test.rate_rps")
        after_s = duration_s - self.start_s - self.length_s
        if after_s < 0:
            raise ValueError("spike must end (start_s + length_s) within test.duration_s")
        pieces = [
            Segment(self.start_s, rate_rps, rate_rps),
            Segment(self.length_s, self.peak_rps, self.peak_rps),
            Segment(after_s, rate_rps, rate_rps),
        ]
        return [piece for piece in pieces if piece.duration_s > 0]


class BurstyProfile(StrictModel):
    """Alternate between the configured rate and ``high_rps``, starting with the former."""

    type: Literal["bursty"]
    high_rps: PositiveFloat
    high_s: Annotated[float, Field(ge=0.1, allow_inf_nan=False)]
    low_s: Annotated[float, Field(ge=0.1, allow_inf_nan=False)]

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        if self.high_rps <= rate_rps:
            raise ValueError("bursty needs high_rps above test.rate_rps")
        if self.low_s >= duration_s:
            raise ValueError("bursty needs low_s below test.duration_s, or no burst would happen")
        cycle_s = self.low_s + self.high_s
        edges = [0.0]
        cycle = 0
        while edges[-1] < duration_s:  # computed from the cycle number, so errors cannot add up
            edges += [cycle * cycle_s + self.low_s, (cycle + 1) * cycle_s]
            cycle += 1
        rates = itertools.cycle((rate_rps, self.high_rps))
        return [
            Segment(min(end, duration_s) - start, rate, rate)
            for (start, end), rate in zip(itertools.pairwise(edges), rates, strict=False)
            if start < duration_s
        ]


class SchedulePoint(StrictModel):
    at_s: NonNegativeFloat
    multiplier: NonNegativeFloat


class CustomProfile(StrictModel):
    """Straight lines between points; each multiplier scales the configured rate.

    The first point must be at 0 and the last level is held to the end. Two points at the
    same time make an instant jump.
    """

    type: Literal["custom"]
    points: list[SchedulePoint] = Field(min_length=1)

    @field_validator("points")
    @classmethod
    def _check_order(cls, points: list[SchedulePoint]) -> list[SchedulePoint]:
        if points[0].at_s != 0:
            raise ValueError("the first point must have at_s: 0")
        if any(b.at_s < a.at_s for a, b in itertools.pairwise(points)):
            raise ValueError("points must be in order of at_s")
        if all(point.multiplier == 0 for point in points):
            raise ValueError("at least one multiplier must be above 0")
        return points

    def segments(self, rate_rps: float, duration_s: float) -> list[Segment]:
        last = self.points[-1]
        if last.at_s > duration_s:
            raise ValueError("custom points must lie within test.duration_s")
        end = SchedulePoint(at_s=duration_s, multiplier=last.multiplier)
        return [
            Segment(b.at_s - a.at_s, a.multiplier * rate_rps, b.multiplier * rate_rps)
            for a, b in itertools.pairwise([*self.points, end])
            if b.at_s > a.at_s
        ]


def _ramp_length(ramp_s: float | None, duration_s: float) -> float:
    if ramp_s is None:
        return duration_s
    if ramp_s > duration_s:
        raise ValueError("ramp_s must not be longer than test.duration_s")
    return ramp_s


Profile = Annotated[
    ConstantProfile
    | RampUpProfile
    | RampDownProfile
    | SpikeProfile
    | BurstyProfile
    | CustomProfile,
    Field(discriminator="type"),
]
