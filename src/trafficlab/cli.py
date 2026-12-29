"""Command-line interface for TrafficLab."""

from typing import Annotated

import typer

from trafficlab import __version__
from trafficlab.commands.benchmark import benchmark
from trafficlab.commands.report import report
from trafficlab.commands.run import run

app = typer.Typer(
    name="trafficlab",
    help="Simulate realistic traffic against HTTP APIs you own or may test.",
    no_args_is_help=True,
    # Local variables in tracebacks could include tokens from the environment.
    pretty_exceptions_show_locals=False,
)
app.command()(run)
app.command()(report)
app.command()(benchmark)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"trafficlab {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_print_version,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Root command; subcommands are registered on ``app``."""
