"""Rate limiter settings. Each one describes itself to the shared algorithm."""

from typing import Annotated, Literal

from pydantic import Field

from trafficlab.limits.gcra import Gcra
from trafficlab.models.strict import PositiveFloat, StrictModel


class TokenBucketConfig(StrictModel):
    """Bursts of up to ``capacity``, then ``refill_rps`` on average."""

    algorithm: Literal["token_bucket"]
    capacity: int = Field(ge=1)
    refill_rps: PositiveFloat

    @property
    def rate_rps(self) -> float:
        return self.refill_rps

    def build(self) -> Gcra:
        return Gcra(self.refill_rps, self.capacity)


class LeakyBucketConfig(StrictModel):
    """Evenly spaced output: at least ``1 / leak_rps`` between any two requests."""

    algorithm: Literal["leaky_bucket"]
    leak_rps: PositiveFloat

    @property
    def rate_rps(self) -> float:
        return self.leak_rps

    def build(self) -> Gcra:
        return Gcra(self.leak_rps, burst=1)


RateLimiter = Annotated[TokenBucketConfig | LeakyBucketConfig, Field(discriminator="algorithm")]
