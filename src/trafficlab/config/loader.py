"""Safe YAML loading with command-line overrides."""

from collections.abc import Hashable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from trafficlab.config.models import Config
from trafficlab.errors import ConfigError


@dataclass(frozen=True, slots=True)
class Overrides:
    """Values from the command line that replace ``test`` settings (``seed``: ``workload``)."""

    duration_s: float | None = None
    rate_rps: float | None = None
    concurrency: int | None = None
    seed: int | None = None


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of silently keeping the last one."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[str] = set()
        for key, _ in node.value:
            if isinstance(key, yaml.ScalarNode):
                if key.value in seen:
                    line = key.start_mark.line + 1
                    raise ConfigError(f"duplicate key '{key.value}' on line {line}")
                seen.add(key.value)
        return super().construct_mapping(node, deep=deep)


def load_config(path: Path, overrides: Overrides | None = None) -> Config:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {type(error).__name__}") from error
    return parse_config(text, overrides)


def parse_config(text: str, overrides: Overrides | None = None) -> Config:
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)  # a SafeLoader subclass
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        raise ConfigError(f"invalid YAML{where}") from error
    except RecursionError as error:
        raise ConfigError("YAML is nested too deeply") from error
    if not isinstance(data, dict):
        raise ConfigError("the configuration must be a YAML mapping")
    _apply_overrides(data, overrides or Overrides())
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        lines = [
            f"  {'.'.join(str(part) for part in item['loc']) or '(config)'}: {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        ]
        raise ConfigError("invalid configuration:\n" + "\n".join(lines)) from error
    except RecursionError as error:
        raise ConfigError("configuration is nested too deeply or refers to itself") from error


def _apply_overrides(data: dict[Any, Any], overrides: Overrides) -> None:
    for name, value in asdict(overrides).items():
        if value is None:
            continue
        section_name = "workload" if name == "seed" else "test"
        section = data.get(section_name)
        if section is None:
            section = {}
        if isinstance(section, dict):  # otherwise validation reports the bad section
            data[section_name] = {**section, name: value}
