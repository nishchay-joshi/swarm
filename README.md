# TrafficLab

A backend traffic simulator and load testing engine. It aims to answer one question:
what happens to your backend when real-world traffic hits it?

**Status:** early development. Only the project scaffold exists, so no traffic can be sent yet.
See [docs/architecture.md](docs/architecture.md) for the design and feature plan.

Use it only against systems you own or are explicitly authorised to test.

## Setup

Requires Python 3.12 or newer.

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
trafficlab --version
```

Linux or macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
trafficlab --version
```

## Checks

```bash
pytest
ruff check .
ruff format --check .
mypy
```
