"""What was asked for, and what happened to it."""

from dataclasses import dataclass
from enum import StrEnum


class Origin(StrEnum):
    """Who is responsible for an outcome. Only the first three describe the backend."""

    SERVER = "server"
    TRANSPORT = "transport"
    CLIENT_TIMEOUT = "client_timeout"
    INJECTED = "injected"
    DROPPED = "dropped"
    CANCELLED = "cancelled"


class FaultKind(StrEnum):
    """All but ``LATENCY`` replace the request; ``LATENCY`` delays it."""

    REQUEST_FAILURE = "request_failure"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    HTTP_ERROR = "http_error"
    LATENCY = "latency"


@dataclass(frozen=True, slots=True)
class Fault:
    kind: FaultKind
    delay_s: float = 0.0
    status: int | None = None


@dataclass(frozen=True, slots=True)
class Job:
    endpoint: int
    intended: float  # when the workload wanted it sent
    released: float  # when the scheduler actually released it
    fault: Fault | None = None


@dataclass(frozen=True, slots=True)
class Outcome:
    job: Job
    origin: Origin
    started: float | None = None  # None if it never reached a worker
    finished: float | None = None
    status: int | None = None
    success: bool = False
    bytes_received: int = 0
    error_kind: str | None = None
    server_timing_ms: float | None = None
    injected_delay_s: float = 0.0  # deliberate delay between started and sending
