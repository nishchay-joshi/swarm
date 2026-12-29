# TrafficLab: design and plan

Status: **approved 29 December 2026.** Features are built in the order of section 6.
F1-F8 are done. F9 is done except the Windows measurement (see benchmarks.md).

## 1. Assessment

The requirements are sound and buildable. Three things shape the design more than anything else:

1. **Measurement honesty.** A load tester that slows down when the server slows down hides the tail latency it is meant to find (coordinated omission).
2. **The generator is usually the first bottleneck.** In Python this means the HTTP client.
3. **Client-caused effects must never look like backend behaviour**: queueing, injected faults, scheduler lag.

## 2. A stack change I recommend: aiohttp instead of httpx

Throwaway spike, 29 December 2026. Closed loop, 2-byte response, no TLS, client and server sharing a 2-vCPU Linux container, Python 3.13, 5 s per case. Requests per second:

| In flight | httpx 0.29.0 | httpx2 2.18.4 | aiohttp 3.14.5 |
|---|---|---|---|
| 10 | 1,243 | 3,253 | 11,960 |
| 100 | 136 | 2,602 | 12,823 |
| 500 | 67 | 1,177 | 9,245 |
| 1,000 | 56 | 835 | 9,121 |

A repeat of the 100 and 500 cases agreed within about 20%. httpx 0.28.1 behaved like 0.29.0. The client used 100% of one core in every case. These are relative figures from one machine, not a claim about what TrafficLab will reach.

With httpx, your example config (rate 300, concurrency 100) could not be delivered on this machine.

| Option | For | Against |
|---|---|---|
| **aiohttp (recommended)** | Fastest by a wide margin, stable under concurrency | No HTTP/2, different API |
| httpx2 | httpx API, HTTP/2 possible, maintained | 4x to 11x slower here, falls as concurrency rises |
| httpx | Matches the spec | Collapses under concurrency |

The client sits behind a small `Transport` protocol, so an HTTP/2 transport can be added later.

## 3. Ambiguities, with proposed answers

Each proposal applies unless you change it.

| # | Question | Proposal |
|---|---|---|
| 1 | Open loop (arrivals ignore responses) or closed loop (N users wait for replies)? | Open loop in the MVP. Closed-loop virtual users with think time come in phase 2. |
| 2 | `concurrency` vs `max_in_flight` | `concurrency` = requests on the wire (workers and pool size). `max_in_flight` = admitted and unfinished, so queue capacity is the difference. |
| 3 | What does `rate` mean for non-constant profiles? | Constant: the rate. Ramp: the end (up) or start (down) rate. Spike and bursty: the baseline, with the peak set explicitly. |
| 4 | Poisson is listed beside ramp and bursty | Split in two: a rate **profile** (constant, ramp, spike, bursty, custom) and an **arrival process** (uniform, poisson). Any pair works. |
| 5 | Overload behaviour | `drop_new` (default), `drop_oldest`, `block`. Drops are counted apart from failures. |
| 6 | Leaky bucket: meter or shaper? | Shaper: evenly spaced output, no burst. Token bucket allows bursts. |
| 7 | Is warmup part of `duration`? | No. It runs first and is excluded from statistics. |
| 8 | What counts as success? | 2xx and 3xx, overridable per endpoint. Redirects are not followed by default. |
| 9 | Do injected errors reach the server? | No. Injected timeout, connection and HTTP errors are not sent. |
| 10 | Injected latency in percentiles? | Excluded from backend percentiles, shown in a separate "as experienced" figure. |
| 11 | Heavy-tailed latency | Injected delay can be fixed, lognormal or Pareto. |
| 12 | Secrets vs reproducible reports | `${ENV_VAR}` references are stored unexpanded. Sensitive headers are redacted. Body and query values can be marked secret. |
| 13 | When to ask for confirmation | Non-loopback target and peak rate over 100 rps or duration over 10 min. `--yes` for CI. |
| 14 | Hard limits | Defaults of 1,000 rps and 1 hour, raised only explicitly. |
| 15 | Not in scope | Retries, request chaining, per-request data templates, distributed generation. |

## 4. Architecture

```
YAML -> config (Pydantic) -> RateProfile (piecewise-linear segments)
                                  |
                          Scheduler + arrival process + injected Clock
                                  |  (intended_time, endpoint)
                          bounded queue + overload policy
                                  |
                          N fixed workers
                            rate limiter -> failure injector -> Transport (aiohttp)
                                  |  Outcome
                          Recorder: HDR histograms + counters, 1 s snapshots
                                  |
                     live dashboard | JSON | CSV | HTML
```

### Critical decisions

- **All profiles compile to piecewise-linear segments.** A new distribution only has to emit segments, so the generator never changes. The scheduler integrates the rate over time; uniform arrivals step that integral by 1, Poisson by an Exp(1) draw.
- **A fixed pool of workers**, never one task per request. Task count and memory stay bounded by configuration.
- **Latency is measured from the intended start time.** Also recorded: service time (send to last byte), queue wait, scheduler lag, and `Server-Timing` when the server sends it.
- **Every outcome has an origin**: `server`, `transport`, `client_timeout`, `injected`, `dropped`, `cancelled`. Backend error rate uses only the first three.
- **HDR histograms** (`hdrhistogram`, 3 significant figures), mergeable. The spike measured about 0.5 µs per record and 0.4 ms per p99.9 query, so percentiles are computed once per second, not per request.
- **One summary row per second** is kept, not one histogram per second. Percentiles with too few samples are flagged (p99.9 needs at least 10,000).
- **Time and randomness are injected** (virtual clock, seeded RNG), so tests need no sleeps and runs can be repeated.
- **Shutdown**: stop scheduling, drain up to the request timeout, then cancel and count what was cancelled. A second Ctrl+C forces exit.

### Layout

Your suggested tree, plus `transport/` (protocol and aiohttp) and `engine/clock.py`.

### Configuration changes to your example

```yaml
workload:
  profile: {type: bursty, high_rate: 900, high_seconds: 5, low_seconds: 15}
  arrivals: poisson
  seed: 42
queue: {overload: drop_new}
```

Also: `timeout` per test and per endpoint, `expected_status`, and explicit units in field names. Unknown keys are rejected.

## 5. Performance pitfalls

1. **HTTP client overhead** (section 2).
2. **Windows timers.** Your folder path shows Windows, where asyncio wake-ups can be around 15 ms apart. At 500 rps that turns a "constant" rate into bursts of about 8. The scheduler must be measured natively on Windows; `uvloop` is not available there.
3. **Coordinated omission**, avoided by intended-time latency.
4. **A single core.** Scheduling, I/O, statistics and the dashboard share it. The dashboard redraws at most 4 times a second, and the report warns when scheduler lag shows the generator was saturated.
5. **Connection churn and port exhaustion**, avoided by sizing the pool to `concurrency` and reading every response body.
6. **Per-request cost**: Pydantic models, logging and closures stay off the hot path. Pydantic is for configuration only.
7. **Large response bodies**: stream and count, do not keep.
8. **GC pauses** can look like backend tail latency. Measure them in benchmarks.

## 6. Features in dependency order

"Done" for every feature also means: tests pass, Ruff and mypy (strict) are clean, one commit.

### MVP: run a safe constant or Poisson test and get trustworthy numbers

| # | Feature | Acceptance criteria |
|---|---|---|
| F1 | Project scaffold | `pip install -e .[dev]` works on Python 3.12+; `trafficlab --version` prints; pytest, Ruff, mypy pass |
| F2 | Config models and loader | Spec example (adapted) loads; unknown keys, negative values and bad URLs name the field; YAML uses safe loading; Hypothesis: invalid input never yields a config |
| F3 | Clock and constant/Poisson scheduler | Virtual clock: constant count exact to ±1; Poisson mean within 3 standard errors over 100k arrivals; same seed gives same schedule; no drift over 1 simulated hour |
| F4 | Weighted endpoint selection | 100k draws within 1 percentage point of weights; seeded |
| F5 | Transport (aiohttp) | All 5 methods, headers, query, body against a local server; timeouts and connection errors classified; connections reused |
| F6 | Executor: queue, workers, shutdown | Hypothesis: in flight never exceeds limits; offered = completed + dropped + cancelled; no leaked tasks or sockets |
| F7 | Statistics | Percentiles within 0.1% of exact on 1M samples; merge equals single recording; memory independent of request count |
| F8 | JSON report and `run` with safeguards | Target shown; confirmation rules enforced; secrets absent from output (test greps for them); report holds config, seed, versions, platform |
| F9 | Generator benchmark | Null-transport and loopback results recorded with hardware; scheduling lag p50/p99 reported on your Windows machine |

### Phase 2: realistic traffic and stress

| # | Feature | Acceptance criteria |
|---|---|---|
| F10-F12 | Ramp; spike and bursty; custom schedule | Per-second counts on a virtual clock within ±1 of the integral of the profile |
| F13 | Token bucket | Hypothesis: admits at most `capacity + rate × t` in any window |
| F14 | Leaky bucket | Spacing never below `1/rate` |
| F15 | Overload policies and queue metrics | Each policy tested at 2x capacity; depth, wait and saturation time reported |
| F16 | Failure injection | 100k trials within 3 standard errors; injected never counted as backend failure |
| F17 | Closed-loop virtual users | Active users never exceed N |

### Phase 3: reporting and hardening

| # | Feature | Acceptance criteria |
|---|---|---|
| F18 | Live dashboard | Costs under 5% of throughput in benchmark |
| F19 | CSV export and `report` command | Round trip from JSON matches |
| F20 | HTML report | Self-contained file with all section F charts |
| F21 | `benchmark` command and full suite | Concurrency 10/100/500/1000, each distribution, injection on/off |
| F22 | Soak test and docs | 30 min run: memory growth after warmup under 10 MB; task count flat |

## 7. Testing and benchmarking

**Tests:** unit and property tests on the virtual clock; integration tests against a local server with controllable delay, status and disconnects; a regression test for every bug.

**Benchmarks, in three layers**, so network cost is not mistaken for generator cost:

1. **Null transport**: scheduler, queue and statistics only.
2. **Loopback** against a minimal server in a separate process, after checking the server has headroom.
3. **Fixed-delay server** (for example 50 ms): does throughput follow concurrency / latency?

Each records achieved vs target rate, CPU, peak memory, scheduling lag, hardware, OS, Python and library versions, and the config. Three runs, median and spread. Numeric performance targets are set after the first baseline rather than guessed.

## 8. F1, project scaffold

`pyproject.toml` (src layout, dependencies, Ruff, mypy, pytest settings), an empty package, `trafficlab --version`, one smoke test, `.gitignore`, a short README, and this document. One commit: `Initialize project structure`.
