"""Traffic patterns. Each one validates its own settings and compiles to segments.

To add a pattern, write a class with a unique ``type`` and a ``segments`` method, and add
it to ``Profile``. Segments must add up to ``duration_s``. Raise ``ValueError`` when the
settings do not fit the given rate or duration.
"""

from typing import Annotated, Literal

from pydantic import Field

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


def _ramp_length(ramp_s: float | None, duration_s: float) -> float:
    if ramp_s is None:
        return duration_s
    if ramp_s > duration_s:
        raise ValueError("ramp_s must not be longer than test.duration_s")
    return ramp_s


Profile = Annotated[
    ConstantProfile | RampUpProfile | RampDownProfile,
    Field(discriminator="type"),
]
