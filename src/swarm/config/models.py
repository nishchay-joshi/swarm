"""Pydantic models for the workload file. Used for configuration only, never per request."""

from enum import StrEnum
from typing import Annotated, Self
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, field_validator, model_validator

from swarm.failures.config import FailureInjectionConfig
from swarm.limits.config import RateLimiter
from swarm.models.strict import NonNegativeFloat, PositiveFloat, StrictModel
from swarm.workloads import ConstantProfile, Profile, Segment

DEFAULT_RATE_RPS = 10.0
QueryValue = str | int | float | bool


class HttpMethod(StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class OverloadPolicy(StrEnum):
    DROP_NEW = "drop_new"
    DROP_OLDEST = "drop_oldest"
    BLOCK = "block"


class ArrivalProcess(StrEnum):
    UNIFORM = "uniform"
    POISSON = "poisson"


class ThinkDistribution(StrEnum):
    FIXED = "fixed"
    EXPONENTIAL = "exponential"


class TargetConfig(StrictModel):
    base_url: str
    headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("base_url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("must be an absolute http:// or https:// URL")
        if parts.username or parts.password:
            raise ValueError("must not contain credentials; use a header with ${ENV_VAR}")
        if parts.query or parts.fragment:
            raise ValueError("must not contain a query string or fragment")
        _ = parts.port  # raises ValueError for an invalid port
        return value.rstrip("/")


class TestConfig(StrictModel):
    duration_s: PositiveFloat = 30.0
    warmup_s: NonNegativeFloat = 0.0
    rate_rps: PositiveFloat | None = None  # 10 unless virtual users set the pace
    concurrency: int = Field(default=50, ge=1, le=10_000)
    max_in_flight: int | None = Field(default=None, ge=1, le=1_000_000)
    timeout_s: PositiveFloat = 10.0

    @model_validator(mode="after")
    def _check_limits(self) -> Self:
        if self.max_in_flight is not None and self.max_in_flight < self.concurrency:
            raise ValueError("max_in_flight must be greater than or equal to concurrency")
        return self

    @property
    def effective_max_in_flight(self) -> int:
        return self.max_in_flight if self.max_in_flight is not None else 2 * self.concurrency


class EndpointConfig(StrictModel):
    path: str
    name: str | None = Field(default=None, min_length=1, max_length=80)  # for reports
    method: HttpMethod = HttpMethod.GET
    weight: PositiveFloat = 1.0
    headers: dict[str, str] = Field(default_factory=dict)
    query: dict[str, QueryValue] = Field(default_factory=dict)
    body: JsonValue = None
    secret_fields: frozenset[str] = frozenset()
    expected_status: frozenset[Annotated[int, Field(ge=100, le=599)]] | None = Field(
        default=None, min_length=1
    )
    timeout_s: PositiveFloat | None = None

    @property
    def label(self) -> str:
        return self.name or f"{self.method.value} {self.path}"

    @field_validator("path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("must start with '/'")
        if "?" in value or "#" in value:
            raise ValueError("must not contain '?' or '#'; use 'query'")
        return value


class VirtualUsersConfig(StrictModel):
    """Closed loop: ``count`` users who each wait for a response before the next request."""

    count: int = Field(ge=1, le=100_000)
    think_time_s: NonNegativeFloat = 1.0
    think_distribution: ThinkDistribution = ThinkDistribution.FIXED


class WorkloadConfig(StrictModel):
    profile: Profile = Field(default_factory=ConstantProfile)
    arrivals: ArrivalProcess = ArrivalProcess.UNIFORM
    virtual_users: VirtualUsersConfig | None = None
    seed: int | None = Field(default=None, ge=0)
    endpoints: list[EndpointConfig] = Field(min_length=1)


class QueueConfig(StrictModel):
    overload: OverloadPolicy = OverloadPolicy.DROP_NEW


class SafetyConfig(StrictModel):
    """Hard ceilings. A run that exceeds them is rejected, not clamped."""

    max_rate_rps: PositiveFloat = 1_000.0
    max_duration_s: PositiveFloat = 3_600.0


class Config(StrictModel):
    target: TargetConfig
    test: TestConfig = Field(default_factory=TestConfig)
    workload: WorkloadConfig
    queue: QueueConfig = Field(default_factory=QueueConfig)
    rate_limiter: RateLimiter | None = None
    failure_injection: FailureInjectionConfig | None = None
    safety: SafetyConfig = Field(default_factory=SafetyConfig)

    @model_validator(mode="after")
    def _check_safety(self) -> Self:
        if self.test.duration_s + self.test.warmup_s > self.safety.max_duration_s:
            raise ValueError("test.duration_s plus warmup_s exceeds safety.max_duration_s")
        if self.workload.virtual_users is not None:
            self._check_virtual_users(self.workload.virtual_users)
        elif max(max(s.start_rps, s.end_rps) for s in self.segments()) > self.safety.max_rate_rps:
            raise ValueError("the peak rate exceeds safety.max_rate_rps")
        return self

    def _check_virtual_users(self, users: VirtualUsersConfig) -> None:
        if self.test.rate_rps is not None:
            raise ValueError("test.rate_rps cannot be combined with virtual_users")
        if self.workload.profile.type != "constant":
            raise ValueError("workload.profile cannot be combined with virtual_users")
        if self.workload.arrivals is not ArrivalProcess.UNIFORM:
            raise ValueError("workload.arrivals cannot be combined with virtual_users")
        if users.count > self.test.effective_max_in_flight:
            raise ValueError(
                "test.max_in_flight must be at least virtual_users.count, "
                "because every user can have a request waiting"
            )
        if self.rate_limiter and self.rate_limiter.rate_rps > self.safety.max_rate_rps:
            raise ValueError("the rate limiter's rate exceeds safety.max_rate_rps")

    def segments(self) -> list[Segment]:
        """Warmup, at the profile's starting rate, followed by the measured profile."""
        rate_rps = self.test.rate_rps or DEFAULT_RATE_RPS
        measured = self.workload.profile.segments(rate_rps, self.test.duration_s)
        if self.test.warmup_s == 0:
            return measured
        first = measured[0].start_rps
        return [Segment(self.test.warmup_s, first, first), *measured]

    def peak_rps(self) -> float | None:
        """None for virtual users, whose rate depends on how fast the backend answers."""
        if self.workload.virtual_users is not None:
            return None
        return max(max(s.start_rps, s.end_rps) for s in self.segments())
