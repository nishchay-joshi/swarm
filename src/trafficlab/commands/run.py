"""``trafficlab run``."""

import asyncio
import logging
import os
import signal
from collections.abc import Sequence
from pathlib import Path
from types import FrameType
from typing import Annotated

import typer
from rich.console import Console

from trafficlab.config import Config, Overrides, load_config
from trafficlab.engine.requests import build_requests
from trafficlab.engine.runner import OnTick, RunResult, run_test
from trafficlab.engine.safety import needs_confirmation
from trafficlab.errors import TrafficLabError
from trafficlab.reporting import build_report, write_report
from trafficlab.reporting.console import print_summary
from trafficlab.reporting.dashboard import Dashboard
from trafficlab.transport.base import Request


def _describe_load(config: Config) -> str:
    users = config.workload.virtual_users
    if users is not None:
        return f"{users.count} virtual users, at most {config.safety.max_rate_rps:g} req/s,"
    return f"Profile {config.workload.profile.type}, peak {config.peak_rps():g} req/s"


async def _run_interruptible(
    config: Config, requests: Sequence[Request], on_tick: OnTick | None
) -> RunResult:
    """First Ctrl+C stops scheduling and drains; a second one cancels what is left.

    ``signal.signal`` is used because Windows event loops lack ``add_signal_handler``.
    """
    loop = asyncio.get_running_loop()
    stop, force = asyncio.Event(), asyncio.Event()

    def interrupt(signum: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe((force if stop.is_set() else stop).set)

    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        return await run_test(config, requests, stop=stop, force=force, on_tick=on_tick)
    finally:
        signal.signal(signal.SIGINT, previous)


def run(
    workload: Annotated[Path, typer.Argument(help="Workload YAML file.")],
    duration: Annotated[float | None, typer.Option(help="Seconds to measure.")] = None,
    rate: Annotated[float | None, typer.Option(help="Requests per second.")] = None,
    concurrency: Annotated[int | None, typer.Option(help="Requests on the wire.")] = None,
    seed: Annotated[int | None, typer.Option(help="Seed for a repeatable schedule.")] = None,
    output: Annotated[Path, typer.Option("--output", "-o", help="JSON report.")] = Path(
        "results.json"
    ),
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the confirmation.")] = False,
    live: Annotated[
        bool, typer.Option("--live/--no-live", help="Show progress while running.")
    ] = True,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Log progress.")] = False,
) -> None:
    """Run a load test. Only target systems you own or are authorised to test."""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="time=%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
    )
    console = Console()
    try:
        config = load_config(workload, Overrides(duration, rate, concurrency, seed))
        requests = build_requests(config, os.environ)
        if not output.parent.is_dir():
            raise TrafficLabError(f"output folder does not exist: {output.parent}")
        console.print(
            f"Target: {config.target.base_url}\n"
            f"{_describe_load(config)} "
            f"for {config.test.duration_s:g}s "
            f"(+{config.test.warmup_s:g}s warmup), concurrency {config.test.concurrency}, "
            f"{len(requests)} endpoint(s)",
            markup=False,
        )
        if needs_confirmation(config) and not yes:
            typer.confirm(
                "This target is not on this machine. Are you authorised to load test it?",
                abort=True,
            )
        if live and console.is_terminal:
            with Dashboard(config, console) as dashboard:
                result = asyncio.run(_run_interruptible(config, requests, dashboard.update))
        else:
            result = asyncio.run(_run_interruptible(config, requests, None))
        report = build_report(config, result)
        write_report(report, output)
    except (TrafficLabError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(2) from error
    print_summary(report, console)
    console.print(f"Report written to {output}", markup=False)
    if result.interrupted:
        raise typer.Exit(130)
