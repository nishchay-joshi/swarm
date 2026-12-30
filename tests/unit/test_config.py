from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swarm.config import Overrides, load_config, parse_config
from swarm.errors import ConfigError

EXAMPLE = Path(__file__).parents[2] / "configs" / "example.yaml"
MINIMAL = """
target: {base_url: "http://localhost:8000/"}
workload: {endpoints: [{path: /a}]}
"""


def test_example_file_loads() -> None:
    config = load_config(EXAMPLE)

    assert config.test.rate_rps == 100
    assert [e.weight for e in config.workload.endpoints] == [70, 20, 10]


def test_every_config_in_the_repository_is_valid() -> None:
    files = sorted(EXAMPLE.parent.glob("*.yaml"))

    assert len(files) >= 2
    for file in files:
        load_config(file)


def test_defaults_and_url_normalisation() -> None:
    config = parse_config(MINIMAL)

    assert config.target.base_url == "http://localhost:8000"
    assert config.test.effective_max_in_flight == 2 * config.test.concurrency


def test_overrides_replace_file_values() -> None:
    config = parse_config(MINIMAL, Overrides(rate_rps=25, concurrency=3, seed=9))

    assert (config.test.rate_rps, config.test.concurrency, config.workload.seed) == (25, 3, 9)


@pytest.mark.parametrize(
    ("snippet", "field"),
    [
        ("test: {rate_rps: -1}", "test.rate_rps"),
        ("test: {rate_rps: .inf}", "test.rate_rps"),
        ("test: {concurrency: 0}", "test.concurrency"),
        ("test: {concurrency: 10, max_in_flight: 5}", "max_in_flight"),
        ("test: {rate: 10}", "test.rate"),
        ("test: {rate_rps: 5000}", "safety.max_rate_rps"),
        ("test: {duration_s: 7200}", "safety.max_duration_s"),
        ("queue: {overload: explode}", "queue.overload"),
        ("rate_limiter: {algorithm: sieve}", "rate_limiter"),
        ("rate_limiter: {algorithm: token_bucket, refill_rps: 5}", "capacity"),
        ("rate_limiter: {algorithm: leaky_bucket, leak_rps: 0}", "leak_rps"),
    ],
)
def test_bad_values_name_the_field(snippet: str, field: str) -> None:
    with pytest.raises(ConfigError, match=field.replace(".", r"\.")):
        parse_config(MINIMAL + snippet)


@pytest.mark.parametrize(
    "url",
    ["localhost:8000", "ftp://host", "http://", "http://u:p@host", "http://h?x=1", "http://h:x"],
)
def test_unsafe_or_malformed_urls_are_rejected(url: str) -> None:
    with pytest.raises(ConfigError, match=r"target\.base_url"):
        parse_config(f"target: {{base_url: '{url}'}}\nworkload: {{endpoints: [{{path: /a}}]}}")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "- a list",
        "a: [",
        "target: {}\ntarget: {}",
        "!!python/object/apply:os.system ['echo unsafe']",
        "a: &a [*a]",
    ],
)
def test_malformed_or_hostile_yaml_is_rejected(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_config(text)


def test_error_messages_do_not_echo_values() -> None:
    with pytest.raises(ConfigError) as caught:
        parse_config(MINIMAL + "test: {rate_rps: hunter2-secret}")

    assert "hunter2" not in str(caught.value)


def test_missing_file_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "nope.yaml")


@given(st.text(max_size=200))
def test_arbitrary_text_never_raises_anything_but_config_error(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_config(text)


@given(st.floats(max_value=0) | st.just(float("nan")))
def test_non_positive_rates_never_produce_a_config(rate: float) -> None:
    with pytest.raises(ConfigError):
        parse_config(MINIMAL, Overrides(rate_rps=rate))
