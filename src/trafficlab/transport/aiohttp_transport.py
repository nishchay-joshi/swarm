"""aiohttp implementation of :class:`~trafficlab.transport.base.Transport`."""

from types import TracebackType
from typing import Self

import aiohttp

from trafficlab.transport.base import Request, Response, TransportError, TransportTimeoutError
from trafficlab.transport.server_timing import parse_server_timing

# Ordered from most to least specific.
_ERROR_KINDS: tuple[tuple[type[Exception], str], ...] = (
    (aiohttp.ClientSSLError, "tls"),
    (aiohttp.ClientConnectorError, "connect"),
    (aiohttp.ServerDisconnectedError, "disconnect"),
    (aiohttp.ClientPayloadError, "payload"),
    (aiohttp.ClientOSError, "network"),
    (aiohttp.ClientError, "protocol"),
    (OSError, "network"),
)


class AiohttpTransport:
    """Pooled connections sized to the worker count. Use as an async context manager."""

    def __init__(self, max_connections: int) -> None:
        self._max_connections = max_connections
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> Self:
        session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=self._max_connections),
            cookie_jar=aiohttp.DummyCookieJar(),  # virtual requests must not share cookies
        )
        # aiohttp silently resends idempotent requests when a reused connection drops,
        # which would hide backend failures. No public switch exists; a test guards this.
        session._retry_connection = False
        self._session = session
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def send(self, request: Request) -> Response:
        if self._session is None:
            raise RuntimeError("AiohttpTransport used outside its context")
        try:
            async with self._session.request(
                request.method,
                request.url,
                params=request.params or None,
                headers=request.headers,
                data=request.body,
                allow_redirects=False,
                # ceil_threshold: aiohttp otherwise rounds long timeouts up to whole seconds.
                timeout=aiohttp.ClientTimeout(total=request.timeout_s, ceil_threshold=1e9),
            ) as response:
                received = 0
                async for chunk in response.content.iter_any():
                    received += len(chunk)
                return Response(
                    response.status,
                    received,
                    parse_server_timing(response.headers.get("Server-Timing")),
                )
        except TimeoutError as error:
            raise TransportTimeoutError from error
        except (aiohttp.ClientError, OSError) as error:
            kind = next(name for cls, name in _ERROR_KINDS if isinstance(error, cls))
            raise TransportError(kind) from error
