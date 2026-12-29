"""Turn validated endpoints into ready-to-send requests, once, before the run."""

import json
from collections.abc import Mapping

from trafficlab.config.models import Config, EndpointConfig
from trafficlab.config.secrets import expand
from trafficlab.errors import ConfigError
from trafficlab.transport.base import Request


def build_requests(config: Config, env: Mapping[str, str]) -> list[Request]:
    return [_build(config, endpoint, env) for endpoint in config.workload.endpoints]


def _build(config: Config, endpoint: EndpointConfig, env: Mapping[str, str]) -> Request:
    headers: dict[str, str] = expand({**config.target.headers, **endpoint.headers}, env)
    if any("\r" in v or "\n" in v for v in headers.values()):
        raise ConfigError("header values must not contain line breaks")
    body = None
    if endpoint.body is not None:
        body = json.dumps(expand(endpoint.body, env)).encode()
        if not any(name.lower() == "content-type" for name in headers):
            headers["Content-Type"] = "application/json"
    query = expand(endpoint.query, env)
    params = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in query.items()}
    return Request(
        method=endpoint.method.value,
        url=config.target.base_url + endpoint.path,
        timeout_s=endpoint.timeout_s or config.test.timeout_s,
        headers=headers,
        params=params,
        body=body,
    )
