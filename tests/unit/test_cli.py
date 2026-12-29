from typer.testing import CliRunner

from swarm import __version__
from swarm.cli import app


def test_version_flag_prints_version_and_exits_cleanly() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"swarm {__version__}"
