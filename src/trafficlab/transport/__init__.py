"""HTTP transport behind a small protocol, so the client library can be swapped."""

from trafficlab.transport.base import (
    Request,
    Response,
    Transport,
    TransportError,
    TransportTimeoutError,
)

__all__ = ["Request", "Response", "Transport", "TransportError", "TransportTimeoutError"]
