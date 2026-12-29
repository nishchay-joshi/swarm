# Swarm

A backend traffic simulator and load testing engine. It aims to answer one question:
what happens to your backend when real-world traffic hits it?

**Status:** every planned feature is built and tested, and it has been tried on [a real API](#tested-on-a-real-api).
[docs/summary.md](docs/summary.md) is a one-page overview and [docs/workflow.md](docs/workflow.md) the full
documentation. The design and its reasons are in [docs/architecture.md](docs/architecture.md).

Use it only against systems you own or are explicitly authorised to test.

## Setup

Requires Python 3.12 or newer.

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
swarm --version
```

Linux or macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
swarm --version
```

## Run a test

Edit `configs/example.yaml` to point at your API, then:

```bash
swarm run configs/example.yaml
swarm run configs/example.yaml --duration 30 --rate 200 --concurrency 50 -o results.json
swarm report results.json --html report.html --csv timeline.csv
```

- Latency is measured from when a request was *meant* to be sent, so queueing is included.
- Write secrets as `${ENV_VAR}`. Sensitive headers and fields are redacted in reports; list any
  other secret keys of a body or query in the endpoint's `secret_fields`.
- Non-local targets above 100 req/s or 10 minutes ask for confirmation (`--yes` for CI).
- `safety.max_rate_rps` (1000) and `safety.max_duration_s` (3600) are hard limits.
- Ctrl+C stops scheduling and waits for requests in flight; press it again to cancel them.

## Tested on a real API

I load tested [FinTrack-API](https://github.com/nishchay-joshi/FinTrack-API), my personal finance backend
built with FastAPI and PostgreSQL. The traffic was a mix of six read endpoints (dashboard, transactions,
wallets, analytics, categories and profile) with Poisson arrivals, for 10 seconds at each rate.

| Offered req/s | Completed req/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| 24 | 24 | 13 | 39 | 88 |
| 52 | 52 | 13 | 51 | 85 |
| 100 | 100 | 13 | 62 | 133 |
| 155 | 153 | 51 | 282 | 422 |
| 206 | 168 | 1,356 | 2,871 | 3,916 |

It was comfortable up to 100 req/s and levelled off at about 150 to 170, where its single Python process
had filled one CPU core. Swarm's own scheduler lag stayed at 4 ms or less at p99, so the limit was the
API's. The API ran locally with one worker on a 4-vCPU Linux VM, with 20 users of 500 transactions each;
other hardware will give other numbers.

## Performance

On one CPU core, the generator met 5,000 req/s against a local server on Linux. On Windows 11 it managed
about 3,000 reliably and 5,000 at times. See [docs/benchmarks.md](docs/benchmarks.md).

```bash
swarm benchmark loopback
```

## Checks

```bash
pytest
ruff check .
ruff format --check .
mypy
```
