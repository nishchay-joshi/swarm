import json

import pytest

from tests.conftest import Server
from trafficlab.config import parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.transport import Request, TransportError, TransportTimeoutError
from trafficlab.transport.aiohttp_transport import AiohttpTransport


def get(server: Server, path: str, timeout_s: float = 2.0) -> Request:
    return Request("GET", server.url + path, timeout_s)


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
async def test_methods_headers_query_and_body_reach_the_server(server: Server, method: str) -> None:
    config = parse_config(
        json.dumps(
            {
                "target": {"base_url": server.url, "headers": {"Authorization": "Bearer ${TOKEN}"}},
                "workload": {
                    "endpoints": [
                        {
                            "path": "/x",
                            "method": method,
                            "query": {"page": 2, "full": True},
                            "body": {"id": "${TOKEN}"},
                        }
                    ]
                },
            }
        )
    )
    [request] = build_requests(config, {"TOKEN": "abc"})

    async with AiohttpTransport(1) as transport:
        response = await transport.send(request)

    seen_method, path, query, headers, body = server.seen[0]
    assert (seen_method, path, query) == (method, "/x", {"page": "2", "full": "true"})
    assert headers["Authorization"] == "Bearer abc"
    assert json.loads(body) == {"id": "abc"}
    assert (response.status, response.bytes_received, response.server_timing_ms) == (200, 2, 1.5)
    assert "abc" not in repr(request)


async def test_connections_are_reused(server: Server) -> None:
    async with AiohttpTransport(1) as transport:
        for _ in range(20):
            await transport.send(get(server, "/a"))

    assert len(server.connections) == 1


async def test_redirects_are_not_followed(server: Server) -> None:
    async with AiohttpTransport(1) as transport:
        response = await transport.send(get(server, "/redirect"))

    assert response.status == 302
    assert len(server.seen) == 1


async def test_timeout_is_classified(server: Server) -> None:
    async with AiohttpTransport(1) as transport:
        with pytest.raises(TransportTimeoutError):
            await transport.send(get(server, "/slow", timeout_s=0.05))


async def test_refused_connection_is_classified() -> None:
    async with AiohttpTransport(1) as transport:
        with pytest.raises(TransportError) as caught:
            # Windows retries for about 2 s before it reports a refused connection.
            await transport.send(Request("GET", "http://127.0.0.1:1/", 15.0))

    assert caught.value.kind == "connect"


async def test_dropped_reused_connection_is_never_retried(server: Server) -> None:
    async with AiohttpTransport(1) as transport:
        await transport.send(get(server, "/drop-reused"))
        with pytest.raises(TransportError) as caught:
            await transport.send(get(server, "/drop-reused"))

    assert caught.value.kind == "disconnect"
    assert len(server.seen) == 2
