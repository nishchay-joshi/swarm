"""Command-line interface for TrafficLab."""

from typing import Annotated

import typer

from trafficlab import __version__

app = typer.Typer(
    name="trafficlab",
    help="Simulate realistic traffic against HTTP APIs you own or may test.",
    no_args_is_help=True,
)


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
