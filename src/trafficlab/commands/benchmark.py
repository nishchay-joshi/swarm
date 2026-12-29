"""``trafficlab benchmark``."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from trafficlab.errors import TrafficLabError
from trafficlab.reporting import write_text


class Layer(StrEnum):
    ALL = "all"
    NULL = "null"
    FEATURES = "features"
    LOOPBACK = "loopback"
    DELAYED = "delayed"


def benchmark(
    layer: Annotated[Layer, typer.Argument(help="Which group of scenarios to run.")] = Layer.ALL,
    duration: Annotated[float, typer.Option(min=1, help="Seconds per sample.")] = 3.0,
    repeats: Annotated[int, typer.Option(min=1, help="Samples per scenario.")] = 3,
    only: Annotated[str, typer.Option(help="Run scenarios whose name contains this.")] = "",
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Markdown file.")] = None,
) -> None:
    """Measure how fast TrafficLab itself is on this machine. Uses only local servers."""
    try:
        from trafficlab.benchmark import harness
    except ModuleNotFoundError as error:
        if error.name != "psutil":
            raise
        typer.echo("Error: install psutil first: pip install 'trafficlab[benchmark]'", err=True)
        raise typer.Exit(2) from error

    layers = [item.value for item in Layer if item is not Layer.ALL]
    if layer is not Layer.ALL:
        layers = [layer.value]
    minutes = harness.estimated_s(layers, duration, repeats, only) / 60
    if not minutes:
        typer.echo(f"Error: no scenario name contains '{only}'", err=True)
        raise typer.Exit(2)
    typer.echo(f"This takes about {minutes:.0f} min. Close other programs for steadier results.\n")
    lines = []
    try:
        for line in harness.run_layers(layers, duration, repeats, only):
            typer.echo(line)
            lines.append(line)
        if output is not None:
            write_text("\n".join(lines) + "\n", output)
    except (TrafficLabError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(2) from error
