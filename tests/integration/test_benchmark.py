from pathlib import Path

import psutil
from typer.testing import CliRunner

from trafficlab.benchmark.scenarios import SCENARIOS
from trafficlab.cli import app
from trafficlab.config.models import WorkloadConfig


def test_benchmark_measures_client_and_server_and_cleans_up(tmp_path: Path) -> None:
    output = tmp_path / "bench.md"
    arguments = ["benchmark", "loopback", "--duration", "1", "--repeats", "1"]
    arguments += ["--only", "500 rps uniform", "-o", str(output)]

    result = CliRunner().invoke(app, arguments)

    assert result.exit_code == 0, result.output
    [row] = [line for line in output.read_text().splitlines() if line.startswith("| 500")]
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert 400 < float(cells[1].split()[0]) < 600
    assert "FAILED" not in cells[0]
    assert cells[-1] != "-"
    commands = [" ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])]
    assert not any("trafficlab.benchmark" in command for command in commands)


def test_unknown_scenario_is_an_error() -> None:
    result = CliRunner().invoke(app, ["benchmark", "--only", "nonsense"])

    assert result.exit_code == 2
    assert "nonsense" in result.output


def test_every_traffic_pattern_and_the_required_concurrency_levels_are_covered() -> None:
    patterns = {
        scenario.workload.get("profile", {"type": "constant"})["type"]
        for scenario in SCENARIOS["features"]
    }
    schema = WorkloadConfig.model_json_schema()

    assert patterns == set(schema["properties"]["profile"]["discriminator"]["mapping"])
    for layer in ("loopback", "delayed"):
        assert {10, 100, 500, 1_000} <= {s.concurrency for s in SCENARIOS[layer]}
