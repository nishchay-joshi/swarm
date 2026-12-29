"""``swarm report``."""

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from swarm.errors import ReportError, SwarmError
from swarm.reporting import load_report, render_html, timeline_csv, write_text
from swarm.reporting.console import print_summary


def report(
    results: Annotated[Path, typer.Argument(help="JSON report from a run.")],
    csv: Annotated[Path | None, typer.Option(help="Write the timeline as CSV.")] = None,
    html: Annotated[Path | None, typer.Option(help="Write an HTML report with charts.")] = None,
) -> None:
    """Show a saved report, and optionally export it."""
    console = Console()
    try:
        data = load_report(results)
        try:
            console.print(
                f"Target: {data['config']['target']['base_url']}\nStarted: {data['started_at']}",
                markup=False,
            )
            print_summary(data, console)
            exports = [(csv, timeline_csv(data))] if csv else []
            if html:
                exports.append((html, render_html(data)))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ReportError(f"{results} is damaged: {type(error).__name__}") from error
        for path, text in exports:
            write_text(text, path)
            console.print(f"Written to {path}", markup=False)
    except (SwarmError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(2) from error
