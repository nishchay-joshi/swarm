# Swarm

A backend traffic simulator and load testing engine. It aims to answer one question:
what happens to your backend when real-world traffic hits it?

**Status:** every planned feature is built and tested, and it has been tried on [four real APIs](#tested-on-real-apis).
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

## Tested on real APIs

I load tested local copies of four real APIs with a mix of read requests:

| API | Built with | Comfortable up to | Most completed |
|---|---|---|---|
| [FinTrack-API](https://github.com/nishchay-joshi/FinTrack-API) (mine) | Python, FastAPI, PostgreSQL | 100/s | about 170/s |
| [microblog-api](https://github.com/miguelgrinberg/microblog-api) | Python, Flask, SQLite | 80/s | about 125/s |
| [json-server](https://github.com/typicode/json-server) | Node.js, JSON file | 250/s | about 600/s |
| [PocketBase](https://github.com/pocketbase/pocketbase) | Go, SQLite | 1,000/s | about 1,400/s |

This is not a ranking: the APIs do different work and ran on small machines that they shared with Swarm.
When I compared the writes Swarm counted with what three of the APIs had stored, they matched exactly.
[docs/case-studies.md](docs/case-studies.md) has the full results, conditions and spike tests.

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

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[MIT](LICENSE)
