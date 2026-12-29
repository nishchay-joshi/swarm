"""``${ENV_VAR}`` expansion at run time, and redaction for anything that gets written."""

import re
from collections.abc import Mapping
from typing import Any

from trafficlab.errors import ConfigError

REDACTED = "[REDACTED]"
_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_SENSITIVE_NAME = re.compile(
    r"authorization|cookie|token|secret|passw|api[-_]?key|credential|session", re.IGNORECASE
)
# A value made only of references (optionally after an auth scheme) reveals nothing.
_SAFE_VALUE = re.compile(r"(?:(?:Bearer|Basic|Token) )?(?:\$\{[A-Za-z_][A-Za-z0-9_]*\})+")


def expand(value: Any, env: Mapping[str, str]) -> Any:
    """Replace references in every string value. Expansion is textual, never evaluated."""

    def lookup(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in env:
            raise ConfigError(f"environment variable {name} is not set")
        return env[name]

    if isinstance(value, str):
        return _REFERENCE.sub(lookup, value)
    if isinstance(value, dict):
        return {key: expand(item, env) for key, item in value.items()}
    if isinstance(value, list):
        return [expand(item, env) for item in value]
    return value


def redact(value: Any, secret_names: frozenset[str] = frozenset()) -> Any:
    """Hide values stored under sensitive or explicitly listed keys, at any depth."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            sensitive = key in secret_names or _SENSITIVE_NAME.search(str(key))
            if sensitive and not (isinstance(item, str) and _SAFE_VALUE.fullmatch(item)):
                result[key] = REDACTED
            else:
                result[key] = redact(item, secret_names)
        return result
    if isinstance(value, list):
        return [redact(item, secret_names) for item in value]
    return value
