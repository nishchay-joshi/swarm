"""Rate limiter settings. Each one describes itself to the shared algorithm."""

from typing import Literal

from pydantic import Field

from trafficlab.limits.gcra import Gcra
from trafficlab.models.strict import PositiveFloat, StrictModel


class TokenBucketConfig(StrictModel):
    """Bursts of up to ``capacity``, then ``refill_rps`` on average."""

    algorithm: Literal["token_bucket"]
    capacity: int = Field(ge=1)
    refill_rps: PositiveFloat

    def build(self) -> Gcra:
        return Gcra(self.refill_rps, self.capacity)


RateLimiter = TokenBucketConfig
