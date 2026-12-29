"""Transport protocol and value types. Requests are built once and reused."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Request:
    method: str
    url: str
    timeout_s: float
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    params: dict[str, str] = field(default_factory=dict, repr=False)
    body: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    bytes_received: int
    server_timing_ms: float | None = None


class TransportError(Exception):
    """No complete response. ``kind`` is safe to report; it carries no request data."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class TransportTimeoutError(TransportError):
    def __init__(self) -> None:
        super().__init__("timeout")


class Transport(Protocol):
    async def send(self, request: Request) -> Response:
        """Send once, with no retries or redirects, and read the whole body."""
        ...
