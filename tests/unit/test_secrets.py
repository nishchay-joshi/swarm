import pytest

from trafficlab.config.secrets import REDACTED, expand, redact
from trafficlab.errors import ConfigError
from trafficlab.transport.server_timing import parse_server_timing


def test_missing_variable_is_an_error_naming_only_the_variable() -> None:
    with pytest.raises(ConfigError, match="MISSING"):
        expand({"a": ["${MISSING}"]}, {})


def test_expansion_is_textual_and_single_pass() -> None:
    assert expand("${A}-$(rm)-${A}", {"A": "${B}"}) == "${B}-$(rm)-${B}"


def test_redaction_covers_sensitive_and_listed_keys_but_keeps_references() -> None:
    data = {
        "Authorization": "Bearer literal",
        "x-api-key": "${KEY}",
        "body": [{"password": "p", "pin": "1234", "name": "n"}],
    }

    assert redact(data, frozenset({"pin"})) == {
        "Authorization": REDACTED,
        "x-api-key": "${KEY}",
        "body": [{"password": REDACTED, "pin": REDACTED, "name": "n"}],
    }


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("cache;desc=hit", None),
        ("db;dur=2, total;dur=9", 9.0),
        ("db;dur=2", 2.0),
        ("a;dur=x, b;dur=nan", None),
    ],
)
def test_server_timing_parsing(header: str | None, expected: float | None) -> None:
    assert parse_server_timing(header) == expected
