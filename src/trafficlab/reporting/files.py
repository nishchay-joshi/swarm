"""Read and write report files."""

import csv
import io
import json
from dataclasses import fields
from pathlib import Path
from typing import Any

from trafficlab.errors import ReportError
from trafficlab.metrics import TimelineRow
from trafficlab.reporting.json_report import SCHEMA_VERSION

_SECTIONS: dict[str, type] = {
    "summary": dict,
    "latency": dict,
    "load": dict,
    "injection": dict,
    "config": dict,
    "environment": dict,
    "timeline": list,
    "endpoints": list,
    "latency_histogram": list,
    "warnings": list,
}


def write_text(text: str, path: Path) -> None:
    """Write to a temporary file first so a crash cannot leave a truncated report."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)


def write_report(report: dict[str, Any], path: Path) -> None:
    write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", path)


def load_report(path: Path) -> dict[str, Any]:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ReportError(f"cannot read {path}: {type(error).__name__}") from error
    except (ValueError, RecursionError) as error:
        raise ReportError(f"{path} is not valid JSON") from error
    if not isinstance(report, dict) or "schema_version" not in report:
        raise ReportError(f"{path} is not a TrafficLab report")
    if report["schema_version"] != SCHEMA_VERSION:
        raise ReportError(
            f"{path} has report version {report['schema_version']}, "
            f"but this version of TrafficLab reads version {SCHEMA_VERSION}"
        )
    for name, kind in _SECTIONS.items():
        if not isinstance(report.get(name), kind):
            raise ReportError(f"{path} is damaged: section '{name}' is missing or malformed")
    return report


def timeline_csv(report: dict[str, Any]) -> str:
    """One row per second. Empty cells are seconds without any latency sample."""
    buffer = io.StringIO()
    columns = [field.name for field in fields(TimelineRow)]
    writer = csv.DictWriter(buffer, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(report["timeline"])
    return buffer.getvalue()
