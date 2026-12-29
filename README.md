# TrafficLab

A backend traffic simulator and load testing engine. It aims to answer one question:
what happens to your backend when real-world traffic hits it?

**Status:** early development. Constant-rate tests (uniform or Poisson arrivals) work and
write a JSON report. Other traffic patterns, rate limiters and failure injection are not built yet.
Start with [docs/workflow.md](docs/workflow.md), the full documentation. The design and its reasons
are in [docs/architecture.md](docs/architecture.md).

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

## Run a test

Edit `configs/example.yaml` to point at your API, then:

```bash
trafficlab run configs/example.yaml
trafficlab run configs/example.yaml --duration 30 --rate 200 --concurrency 50 -o results.json
```

- Latency is measured from when a request was *meant* to be sent, so queueing is included.
- Write secrets as `${ENV_VAR}`. Sensitive headers and fields are redacted in reports; list any
  other secret keys of a body or query in the endpoint's `secret_fields`.
- Non-local targets above 100 req/s or 10 minutes ask for confirmation (`--yes` for CI).
- `safety.max_rate_rps` (1000) and `safety.max_duration_s` (3600) are hard limits.
- Ctrl+C stops scheduling and waits for requests in flight; press it again to cancel them.

## Performance

On a 4-vCPU Linux VM the generator met rates up to 2,000 req/s over loopback and topped out
near 4,000 req/s. Windows has not been measured. See [docs/benchmarks.md](docs/benchmarks.md).

```bash
python benchmarks/generator.py loopback
```

## Checks

```bash
pytest
ruff check .
ruff format --check .
mypy
```
