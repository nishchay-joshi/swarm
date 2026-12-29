from typer.testing import CliRunner

from trafficlab import __version__
from trafficlab.cli import app


def test_version_flag_prints_version_and_exits_cleanly() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"trafficlab {__version__}"
