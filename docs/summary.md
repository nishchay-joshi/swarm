# Swarm in brief

Swarm sends realistic HTTP traffic to a backend and shows how it copes. You describe the traffic
in a YAML file, run one command and get a report.

```bash
swarm run configs/example.yaml
swarm report results.json --html report.html
```

## What it can do

- **Shape traffic**: constant, ramps, spikes, bursts or a custom schedule, evenly spaced or random
  (Poisson), spread over weighted endpoints. Or simulate a fixed number of users who wait for each
  response.
- **Apply backpressure**: limit concurrency and queue size, choose what happens on overload, and add a
  token or leaky bucket rate limiter.
- **Inject faults**: failures, timeouts and heavy-tailed delays, always reported apart from the
  backend's own errors.
- **Measure honestly**: latency counts from when a request *should* have been sent, so a slow backend
  can't hide its delays. Reports warn when a result shouldn't be trusted.
- **Show results**: a live view while running, then a terminal summary, JSON, CSV and an HTML report with
  charts.
- **Stay safe**: hard limits on rate and duration, confirmation for remote targets, no secrets in
  reports.

## How it works

```
YAML -> schedule -> bounded queue -> rate limiter -> workers -> your backend
                                                        |
                                         statistics -> report
```

It is Python 3.12+ with asyncio and aiohttp, in one process on one CPU core. A fixed set of workers
sends the requests, so memory depends on the configuration and not on how long a test runs.

## What to expect

One process kept up with 5,000 requests per second against a local server on Linux. On Windows 11 it
managed about 3,000 reliably and 5,000 at times. Above that Swarm becomes the bottleneck, and its report
says so.

## Tried on real APIs

It has load tested local copies of four real APIs, written in Python, Node.js and Go. They handled from
about 125 to 1,400 requests per second, and Swarm's counts matched what the servers had stored.

## Where to go next

| Document | For |
|---|---|
| [workflow.md](workflow.md) | Everything: usage, settings, reading results, code tour, feature log |
| [architecture.md](architecture.md) | Why it is designed this way, and the roadmap |
| [benchmarks.md](benchmarks.md) | How fast Swarm itself is |
| [case-studies.md](case-studies.md) | Load tests of four real APIs |
