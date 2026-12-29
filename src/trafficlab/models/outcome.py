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


@dataclass(frozen=True, slots=True)
class Job:
    endpoint: int
    intended: float  # when the workload wanted it sent
    released: float  # when the scheduler actually released it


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
