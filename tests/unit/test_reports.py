import asyncio
import csv
import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from trafficlab.cli import app
from trafficlab.config import parse_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import run_test
from trafficlab.errors import ReportError
from trafficlab.reporting import build_report, load_report, write_report
from trafficlab.transport.base import Request, Response, TransportError


class FlakyBackend:
    """No network; every tenth request fails and paths ending in 500 return that status."""

    def __init__(self, max_connections: int) -> None:
        self.sent = 0

    async def __aenter__(self) -> "FlakyBackend":
        return self

    async def __aexit__(self, *error: object) -> None:
        pass

    async def send(self, request: Request) -> Response:
        self.sent += 1
        await asyncio.sleep(0.002)
        if self.sent % 10 == 0:
            raise TransportError("connect")
        return Response(500 if request.url.endswith("500") else 200, 2, 1.0)


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> Path:
    config = parse_config(
        """
target: {base_url: "http://localhost"}
test: {duration_s: 2.2, rate_rps: 200}
failure_injection: {http_error_probability: 0.1}
workload:
  seed: 1
  endpoints: [{path: /ok, weight: 9}, {path: "/<script>alert(1)</script>/500"}]
"""
    )
    result = asyncio.run(
        run_test(
            config,
            build_requests(config, {}),
            stop=asyncio.Event(),
            force=asyncio.Event(),
            transport_factory=FlakyBackend,
        )
    )
    path = tmp_path_factory.mktemp("report") / "results.json"
    write_report(build_report(config, result), path)
    return path


def test_csv_holds_the_same_timeline_as_the_json(saved: Path, tmp_path: Path) -> None:
    output = tmp_path / "timeline.csv"

    result = CliRunner().invoke(app, ["report", str(saved), "--csv", str(output)])

    assert result.exit_code == 0, result.output
    assert "Offered 440" in result.output
    with output.open(encoding="utf-8", newline="") as file:
        rows = [
            {key: float(value) if value else None for key, value in row.items()}
            for row in csv.DictReader(file)
        ]
    assert rows == load_report(saved)["timeline"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "not valid JSON"),
        ("[]", "not a TrafficLab report"),
        ('{"schema_version": 99}', "version 99"),
        ('{"schema_version": 1}', "damaged"),
    ],
)
def test_unusable_files_are_explained(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "bad.json"
    path.write_text(text)

    with pytest.raises(ReportError, match=message):
        load_report(path)


def test_damage_inside_a_section_is_an_error_not_a_crash(saved: Path, tmp_path: Path) -> None:
    data: dict[str, Any] = json.loads(saved.read_text(encoding="utf-8"))
    del data["summary"]["offered"]
    path = tmp_path / "damaged.json"
    path.write_text(json.dumps(data))

    result = CliRunner().invoke(app, ["report", str(path)])

    assert result.exit_code == 2
    assert "damaged" in result.output
