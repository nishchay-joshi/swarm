# Swarm workflow

This is the documentation for the whole project: what Swarm does, how a run flows through
the code, how to configure and extend it, and what each feature added. It is updated in the same
commit as every feature. For the reasoning behind the design, see
[architecture.md](architecture.md). For performance figures, see [benchmarks.md](benchmarks.md), and for tests of
real APIs, [case-studies.md](case-studies.md).

**Contents**

1. [Status](#1-status)
2. [Using it](#2-using-it)
3. [How a run works](#3-how-a-run-works)
4. [Repository map](#4-repository-map)
5. [Configuration reference](#5-configuration-reference)
6. [Reading the results](#6-reading-the-results)
7. [Development workflow](#7-development-workflow)
8. [Extending it](#8-extending-it)
9. [Feature log](#9-feature-log)

## 1. Status

| Feature | State |
|---|---|
| F1 Project scaffold | Done |
| F2 Configuration | Done |
| F3 Scheduler (uniform and Poisson arrivals) | Done |
| F4 Weighted endpoints | Done |
| F5 HTTP transport | Done |
| F6 Executor and overload policies | Done |
| F7 Statistics | Done |
| F8 `run` command and JSON report | Done |
| F9 Generator benchmarks | Done on Linux and Windows |
| F10 Ramp-up and ramp-down | Done |
| F11 Spike and bursty | Done |
| F12 Custom schedules | Done |
| F13 Token bucket | Done |
| F14 Leaky bucket | Done |
| F15 Queue metrics | Done |
| F16 Failure injection | Done |
| F17 Virtual users | Done |
| F18 Live dashboard | Done |
| F19 CSV export and `report` command | Done |
| F20 HTML report | Done |
| F21 `benchmark` command | Done |
| F22 Soak test | Done |

## 2. Using it

Only test systems you own or are authorised to test.

To see Swarm working before you point it at anything, follow the two commands at the top of
`configs/demo.yaml`. It runs a traffic spike against a small server that comes with Swarm.

1. Install it as described in the [README](../README.md).
2. Copy `configs/example.yaml` and set `target.base_url` and the endpoints.
3. Run it:

   ```bash
   swarm run my-workload.yaml
   ```

4. Read the summary in the terminal, or the full report in `results.json`.

| Option | Effect |
|---|---|
| `--duration`, `--rate`, `--concurrency`, `--seed` | Replace the value in the file |
| `--output`, `-o` | Where to write the JSON report (default `results.json`) |
| `--yes`, `-y` | Skip the confirmation, for CI |
| `--no-live` | Don't show the live view. It is also off when the output is not a terminal |
| `--verbose`, `-v` | Log progress |

While a test runs, a live view shows throughput, latency for the last second, request counts and load.
The final summary replaces it.

To look at a saved report again, or to export its timeline for a spreadsheet:

```bash
swarm report results.json
swarm report results.json --csv timeline.csv
swarm report results.json --html report.html
```

The HTML report is one file that works offline. Hover over a chart, or focus it and use the arrow keys,
to read values. The same numbers are in tables at the end, with the configuration and environment.

To measure how fast Swarm itself is on your machine:

```bash
swarm benchmark                  # everything, about 9 minutes
swarm benchmark loopback -o results/loopback.md
```

It needs `psutil`, which comes with the `dev` and `benchmark` extras.

Ctrl+C stops sending new requests, waits for those in flight and still writes the report. A
second Ctrl+C cancels the remaining requests. Exit codes: 0 finished, 1 declined at the
confirmation, 2 configuration, report or file error, 130 interrupted.

## 3. How a run works

```
workload.yaml
  -> config/loader.py       parse safely, apply overrides, validate
  -> engine/requests.py     expand ${ENV_VARS}, build one Request per endpoint
  -> engine/safety.py       confirm if the target is remote and the run is large
  -> engine/runner.py       wire everything below together
       workloads/           what rate is wanted, and which endpoint
       engine/scheduler.py  turn the rate into send times
       engine/users.py      or let virtual users decide the send times
       engine/source.py     turn send times into jobs until the test ends
       engine/executor.py   bounded queue, overload policy, worker pool
       limits/              hold requests back to a maximum rate
       failures/            carry out planned faults around the real request
       engine/handler.py    send one request and describe the outcome
       transport/           the HTTP client
       metrics/recorder.py  histograms, counters, timeline
       metrics/load.py      how full the queue and workers are
  -> reporting/             JSON report and terminal summary
```

The two objects that travel through the engine are in `models/outcome.py`:

- **`Job`**: a request that is due. It has the endpoint, the *intended* send time, the time the
  scheduler actually released it, and any fault planned for it.
- **`Outcome`**: what happened to a job. Every job produces exactly one, including jobs that were
  dropped or cancelled.

Step by step:

1. The rate is described as **segments**, each with a duration, start rate and end rate. Warmup is
   an extra segment in front.
2. `arrival_offsets` turns segments into send times by following the integral of the rate.
   Uniform arrivals fall exactly one request apart. Poisson arrivals are randomly spaced around
   the same average.
3. `pace` waits for each send time and releases the job. If it is behind, it releases overdue
   jobs back to back and never skips one. It does not look at responses: this is an *open loop*.
   With virtual users, `engine/users.py` replaces steps 1 to 3 and *does* wait for outcomes.
4. The executor admits the job if fewer than `max_in_flight` are unfinished. Otherwise the
   overload policy decides.
5. If a rate limiter is configured, the next job leaves the queue only when the limiter allows it.
   One of `concurrency` workers takes the job and sends it. Workers are created once, so load
   never increases the number of tasks.
6. The outcome goes to the recorder, which updates counters and histograms. Once a second it
   closes a timeline row.
7. When the time is up, scheduling ends, even if it is behind (with half a second of grace).
8. At the end the executor drains what is in flight. Anything unfinished after the longest
   request timeout plus one second (plus the longest injected delay) is cancelled and counted.

## 4. Repository map

| Path | Purpose |
|---|---|
| `src/swarm/cli.py`, `commands/` | Command line; one module per subcommand |
| `src/swarm/config/` | Configuration models, YAML loader, secret expansion and redaction |
| `src/swarm/workloads/` | Rate segments and weighted endpoint selection |
| `src/swarm/engine/` | Clock, scheduler, executor, request handler, runner, safety checks |
| `src/swarm/failures/` | Failure injection settings, planner and handler |
| `src/swarm/limits/` | Rate limiter settings, algorithm and the gate that waits for it |
| `src/swarm/transport/` | `Transport` protocol, aiohttp implementation, `Server-Timing` parser |
| `src/swarm/models/` | `Job`, `Outcome` and `Origin` |
| `src/swarm/metrics/` | Latency histogram and recorder |
| `src/swarm/reporting/` | JSON report and terminal summary |
| `src/swarm/errors.py` | Errors shown to the user |
| `configs/` | Example workload files |
| `tests/unit/`, `tests/integration/` | Tests; integration tests start a real local server |
| `src/swarm/benchmark/` | The `benchmark` command: scenarios, harness and local server |
| `benchmarks/` | Benchmarks of single operations, and the soak test |
| `docs/` | This file, a summary, the architecture, benchmark results and case studies |

## 5. Configuration reference

Unknown keys, duplicate keys and invalid values are rejected with the name of the field. Only
`target.base_url` and one endpoint `path` are required.

### `target`

| Field | Default | Meaning |
|---|---|---|
| `base_url` | required | `http://` or `https://` URL, without credentials or query |
| `headers` | none | Sent with every request |

### `test`

| Field | Default | Meaning |
|---|---|---|
| `duration_s` | 30 | Measured time |
| `warmup_s` | 0 | Extra time before measurement, at the starting rate, not in the statistics |
| `rate_rps` | 10 | Requests per second. Not allowed with `virtual_users` |
| `concurrency` | 50 | Requests on the wire at once, and connection pool size |
| `max_in_flight` | 2 x concurrency | On the wire plus queued. The queue can use all of it while workers are idle, for example behind a rate limiter |
| `timeout_s` | 10 | Per request, from sending to the last byte |

### `workload`

| Field | Default | Meaning |
|---|---|---|
| `profile` | `{type: constant}` | How the rate changes over time |
| `arrivals` | `uniform` | `uniform` (evenly spaced) or `poisson` (random spacing) |
| `virtual_users` | none | Closed-loop mode, see below |
| `seed` | random | Repeats the same schedule; the seed used is always in the report |
| `endpoints` | required | One or more, see below |

Each endpoint has `path` (required), `name` (shown in reports; default the method and path, so set it when
two endpoints share a path), `method` (`GET`), `weight` (1), `headers`, `query`, `body`
(sent as JSON), `timeout_s`, `expected_status` (a list; default any 2xx or 3xx) and
`secret_fields`.

#### Traffic patterns (`profile`)

| `type` | Shape | Fields |
|---|---|---|
| `constant` | `rate_rps` throughout | none |
| `ramp_up` | Rises to `rate_rps`, then holds it | `from_rps` (0), `ramp_s` (whole duration) |
| `ramp_down` | Holds `rate_rps`, then falls at the end | `to_rps` (0), `ramp_s` (whole duration) |
| `spike` | `rate_rps`, with one sudden jump | `peak_rps`, `start_s`, `length_s` (all required) |
| `bursty` | Alternates `rate_rps` for `low_s` and `high_rps` for `high_s` | `high_rps`, `high_s`, `low_s` (all required) |
| `custom` | Straight lines between your own points | `points`: list of `at_s` and `multiplier` |

```yaml
test: {duration_s: 60, rate_rps: 200}
workload:
  profile: {type: ramp_up, from_rps: 10, ramp_s: 45}   # 10 to 200 in 45 s, then 15 s at 200
```

```yaml
test: {duration_s: 90, rate_rps: 100}
workload:
  profile:
    type: custom
    points:
      - {at_s: 0, multiplier: 0.2}    # start at 20/s
      - {at_s: 30, multiplier: 1}     # climb to 100/s
      - {at_s: 60, multiplier: 1}
      - {at_s: 60, multiplier: 3}     # same time twice: jump to 300/s and hold it
```

A custom schedule multiplies `rate_rps`, so `--rate` scales the whole shape. Set `rate_rps: 1` to
write multipliers as plain requests per second.

Every pattern works with both kinds of `arrivals`. Warmup runs at the pattern's *starting* rate, so
a ramp from 0 has a silent warmup.

#### Virtual users (`virtual_users`)

By default Swarm is an open loop: requests arrive at the configured rate however slow the
backend is. With `virtual_users`, a fixed number of users each send a request, wait for the outcome,
pause to think, and repeat.

| Field | Default | Meaning |
|---|---|---|
| `count` | required | Number of users |
| `think_time_s` | 1 | Pause between an outcome and the next request |
| `think_distribution` | `fixed` | Or `exponential`, with `think_time_s` as the average |

```yaml
test: {duration_s: 60, concurrency: 200}
workload:
  virtual_users: {count: 200, think_time_s: 2, think_distribution: exponential}
```

Users set the pace, so `rate_rps`, `profile` and `arrivals` can't be used with them, and
`max_in_flight` must be at least `count`. Users beyond `concurrency` wait in the queue.

**Which to use?** Use the open loop to find out what happens when more traffic arrives than the
backend can take. In a closed loop a slow backend receives fewer requests, which hides overload. Use
virtual users when the real clients behave that way, such as a fixed pool of workers.

### `queue`

`overload` decides what happens when `max_in_flight` is reached:

| Value | Effect |
|---|---|
| `drop_new` (default) | Discard the new request |
| `drop_oldest` | Discard the request that has waited longest |
| `block` | Pause scheduling; the delay shows up as scheduler lag |

### `rate_limiter`

Off by default. Limits how fast requests leave the queue, whatever rate the workload asks for. Use
it to model a client or gateway with a rate limit, and to see how backpressure affects latency.

| `algorithm` | Behaviour | Fields |
|---|---|---|
| `token_bucket` | Lets a burst of `capacity` through, then `refill_rps` on average | `capacity`, `refill_rps` |
| `leaky_bucket` | Evenly spaced, never closer than `1 / leak_rps`, no bursts | `leak_rps` |

```yaml
rate_limiter: {algorithm: token_bucket, capacity: 100, refill_rps: 300}
```

Requests held back by the limiter stay in the queue: they add to `queue_wait`, count towards
`max_in_flight` and can be dropped. The limiter also applies during warmup, and to the drain at the
end, so a long queue may be cancelled before it empties.

### `failure_injection`

Off by default. Simulates faults on the client side, to see how a system built around the backend
would experience them. `enabled: false` keeps the settings but switches them off.

| Field | Default | Effect on a request |
|---|---|---|
| `request_failure_probability` | 0 | Fails at once, for no particular reason |
| `connection_error_probability` | 0 | Fails at once as a connection error |
| `http_error_probability` | 0 | Fails at once with a status from `http_error_statuses` (500, 502, 503) |
| `timeout_probability` | 0 | Occupies a worker for the request's timeout, then fails |
| `latency` | none | Delays some requests, then sends them normally |
| `latency_spikes` | none | Delays *every* request during the last `length_s` of each `every_s` by `delay_ms` |

The four probabilities are exclusive and must not add up to more than 1. Requests that fail this way
are **never sent**. `latency` applies to the others and has these fields:

| Field | Default | Meaning |
|---|---|---|
| `probability` | required | Share of requests to delay |
| `delay_ms` | required | The delay (`fixed`), its median (`lognormal`) or its minimum (`pareto`) |
| `distribution` | `fixed` | `lognormal` and `pareto` are heavy-tailed: most delays are short, a few very long |
| `shape` | 1 / 1.5 | Lognormal sigma (higher is wilder) or Pareto alpha (lower is wilder) |
| `max_ms` | 10000 | Longest possible delay |

```yaml
failure_injection:
  timeout_probability: 0.01
  http_error_probability: 0.02
  latency: {probability: 0.05, delay_ms: 200, distribution: lognormal}
  latency_spikes: {every_s: 30, length_s: 3, delay_ms: 500}
```

### `safety`

`max_rate_rps` (1000) and `max_duration_s` (3600, warmup included). A run whose peak rate or
length is above them is rejected. The rate of
virtual users can't be known in advance, so for them `max_rate_rps` is enforced while running, with
bursts of up to 50 ms.

### Secrets

Write `${API_TOKEN}` in a header, query or body and set the environment variable. Reports keep the
reference, not the value. Values under names such as `Authorization` or `password` are redacted;
list any other secret query or body keys in `secret_fields`.

## 6. Reading the results

### Counts

`offered = successful + failed + injected + dropped + cancelled`.

| Field | Meaning |
|---|---|
| `offered` | Requests the workload called for, excluding warmup |
| `failed` | `unexpected_status + transport_errors + timeouts` |
| `completed` | `successful + failed`; `error_rate` and `timeout_rate` are shares of this |
| `injected` | Made to fail by failure injection. Never sent, never part of `failed` or `error_rate` |
| `unreleased` | Due during the test, but scheduling was still behind when time ran out. Never sent and not part of `offered` |
| `dropped` | Discarded by the overload policy, never sent |
| `cancelled` | Unfinished at shutdown |

### Latency

| Section | Measures |
|---|---|
| `response` | Intended send time to last byte. **The main figure**, because it includes waiting |
| `service_time` | Actual send to last byte |
| `queue_wait` | Release to actual send |
| `scheduler_lag` | Intended send time to release. High values mean the generator was the bottleneck |
| `server_reported` | The server's own `Server-Timing` value, if it sends one |

Timeouts are included in `response`. Fast connection failures are not, because they would make the
backend look quicker than it is. `low_sample_percentiles` lists percentiles with fewer than 10
samples above them; don't rely on those.

### Injected faults

`injection` is kept apart from everything above. `faults` counts each kind, `delay` describes the
delays added, and `experienced_latency` is `response` latency with those delays and injected timeouts
included. All other latency figures have a request's own injected delay subtracted.

One effect can't be separated: delayed and timed-out requests occupy workers, so other requests may
wait longer. Compare `queue_wait` with a run without injection if that matters.

### On Windows

- Python 3.13 or newer gives steadier pacing. Swarm asks Windows for 1 ms timers during a run, but
  asyncio in Python 3.12 still reads a clock that only moves every 15.6 ms.
- Windows retries for about 2 s before it reports a refused connection. With a `timeout_s` of 2 or
  less, a backend that is down shows up as timeouts rather than as `connect` errors.

### Load

`load` shows how full the client was, averaged over time across the measured window. Warmup and the
final drain are left out.

| Field | Meaning |
|---|---|
| `in_flight_mean`, `in_flight_peak` | Requests on the wire |
| `queue_mean`, `queue_peak` | Requests waiting |
| `admitted_peak`, `max_in_flight` | Most requests on the wire and waiting at once, and the limit |
| `saturated_s`, `saturated_fraction` | Time spent at `max_in_flight`, when the overload policy acts |

How overload looks under each policy: `drop_new` and `drop_oldest` show drops with bounded latency.
`block` shows no drops, but growing `scheduler_lag` and `response` latency.

### Other sections

`timeline` has one row per second, `latency_histogram` has counts per latency band, `endpoints`
repeats the figures per endpoint, and `warnings` explains anything that makes the result less
trustworthy. `config`, `seed` and `environment` hold what is needed to repeat the run.

## 7. Development workflow

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
ruff format --check .
mypy
```

GitHub Actions runs the same checks on Linux and Windows, with Python 3.12 and 3.14, after every push
(`.github/workflows/ci.yml`). Benchmarks don't run there, because shared machines are too uneven to time.

For every feature: implement it, test it, run all four checks, update this file, then make one
commit. For every bug: write a test that fails, fix the bug, keep the test.

- Pure logic is tested with property tests (Hypothesis) and a virtual clock.
- Anything that touches HTTP is tested against a local server in `tests/conftest.py`.
- `benchmarks/soak.py` runs a long mixed workload and fails if memory or tasks grow.
- `benchmarks/timers.py` shows how late timers fire on a machine.
- `benchmarks/micro.py` times single operations. `swarm benchmark` measures whole runs in
  four layers: `null`, `features`, `loopback` and `delayed`.

## 8. Extending it

- **A new traffic pattern**: add a class to `workloads/profiles.py` with a unique `type` and a
  `segments` method that returns linear pieces adding up to the duration, then add it to `Profile`.
  Nothing in `engine/` changes. Add it to `PROFILES` in `tests/unit/test_profiles.py` to get the
  shared checks.
- **A different HTTP client**: implement `Transport.send` from `transport/base.py`, raise
  `TransportError` for failures, and pass it to `run_test` as `transport_factory`.

## 9. Feature log

### F1 Project scaffold

Packaging in `pyproject.toml`, the `swarm` command with `--version`, and the pytest, Ruff and
mypy setup.

### F2 Configuration

Pydantic models in `config/models.py` and a loader in `config/loader.py`. YAML is loaded with a safe
loader that also rejects duplicate keys, so a workload file cannot run code. Error messages name the
field but never repeat its value, which might be a secret.
Tests: `tests/unit/test_config.py`.

### F3 Scheduler

`workloads/segment.py` describes the rate as linear segments. `engine/scheduler.py` turns them into
send times and paces them. `engine/clock.py` lets tests replace real time.
Tests: `tests/unit/test_scheduler.py`.

### F4 Weighted endpoints

`workloads/selector.py` picks endpoints in proportion to their weights, from its own seeded random
generator. Tests: `tests/unit/test_selector.py`.

### F5 HTTP transport

`transport/aiohttp_transport.py` sends requests over pooled connections and classifies errors.
Redirects are not followed, cookies are not shared, and aiohttp's silent retry of dropped connections
is switched off because it would hide backend failures. `config/secrets.py` expands and redacts
secrets. Tests: `tests/integration/test_transport.py`, `tests/unit/test_secrets.py`.

### F6 Executor

`engine/executor.py` runs a fixed worker pool behind a bounded queue, applies the overload policy and
drains on shutdown. Bug found and fixed: queue depth counted the internal markers that stop workers.
Tests: `tests/unit/test_executor.py`.

### F7 Statistics

`metrics/histogram.py` is a high dynamic range histogram (1 µs to 1 hour, 3 significant figures).
It replaced the `hdrhistogram` library, which paused the event loop for about 8 ms every second.
`metrics/recorder.py` keeps totals, per-endpoint figures and a one-second timeline, so memory does not
grow with the number of requests. Tests: `tests/unit/test_metrics.py`.

### F8 Run command and JSON report

`engine/runner.py` wires a run together, `commands/run.py` handles the terminal and Ctrl+C,
`engine/safety.py` decides when to ask for confirmation, and `reporting/` writes the results.
Tests: `tests/integration/test_run.py`.

### F9 Generator benchmarks

The harness, now `src/swarm/benchmark/`, measures the generator itself. Results are in [benchmarks.md](benchmarks.md). Bug found
and fixed: the scheduler released too few overdue requests per event-loop turn and fell seconds behind
under overload. After phase 2, a `features` layer was added to compare the cost of each pattern, limiter,
failure injection and virtual users.

### F10 Ramp-up and ramp-down

Traffic patterns became classes in `workloads/profiles.py`, each with its own settings and a
`segments` method. Ramps are the first patterns whose peak differs from their start, so the safety
limit and the confirmation now use the pattern's peak rate. Settings that don't fit the rate or
duration are rejected when the file is loaded. Tests: `tests/unit/test_profiles.py`.

### F11 Spike and bursty

**Spike**: a baseline of `rate_rps` with one jump to `peak_rps`. The change is instant, because a
gradual one is what the ramps are for. A spike that doesn't fit inside the duration is rejected
rather than cut short, so shortening a run with `--duration` can't silently remove it.
Tests: `tests/unit/test_profiles.py`.

**Bursty**: repeats a quiet period at `rate_rps` and a burst at `high_rps`, starting quiet and cut off
at the end of the run. Combine it with `arrivals: poisson` for traffic that is irregular at both
scales.

### F12 Custom schedules

A schedule made of points joined by straight lines. Points are multipliers of `rate_rps` rather than
absolute rates, so `--rate` still does something sensible and there is never a second, conflicting
rate in the file. Tests: `tests/unit/test_profiles.py`.

### F13 Token bucket

`limits/gcra.py` implements the bucket with the generic cell rate algorithm, which stores one
timestamp instead of a token count. `limits/gate.py` waits for it. The executor checks the gate
*before* taking a job off the queue, so waiting requests are still counted as queued and can still be
dropped. Tests: `tests/unit/test_limits.py`, including a property test that no time window ever
exceeds `capacity + rate x time`.

### F14 Leaky bucket

A shaper: requests leave at even intervals. It is the token bucket algorithm with a burst of 1, so
there is no second implementation. Problem found and fixed: strict spacing means a late timer can
never be made up for, and only 597 of 1,000 requests per second got through. The gate now polls the
clock for the last stretch before each release (about 2 ms on Linux, one timer tick on Windows),
which gave 978 of 1,000 at the cost of extra CPU time. The token bucket doesn't need this.
Tests: `tests/unit/test_limits.py`.

### F15 Queue metrics

`metrics/load.py` integrates requests in flight and queued over time. The executor reports each
change to it, so short queues that the once-a-second timeline would miss still count. The report has
a new `load` section and warns when the queue was full for more than 1% of the test. Every overload
policy is tested against a real server at twice its capacity. Bug found and fixed: the report first gave
the queue a fixed capacity, but it can use all of `max_in_flight` while a limiter holds requests back.
Tests: `tests/unit/test_load.py`, `tests/integration/test_run.py`.

Bug found and fixed: with `block`, scheduling kept going until every overdue request had been sent, so
an overloaded 2 s test ran for 10 s and could have passed the safety limit on duration. Scheduling now
ends with the test, and the requests it never got to are reported as `unreleased`.

### F16 Failure injection

`failures/planner.py` decides on a fault when a request is scheduled, in arrival order, so a seed gives
the same faults on every run. `failures/handler.py` wraps the real request handler to carry them out.
Injected failures have their own origin, so they can't be mistaken for backend failures, and injected
delays are measured and subtracted from backend latency.
Tests: `tests/unit/test_failures.py`, `tests/integration/test_run.py`.

### F17 Virtual users

`engine/users.py` keeps each user as an entry in a queue of due times rather than as a task, so
thousands of users cost little. A user becomes due again when their request has an outcome of any kind.
The safety ceiling is enforced by a token bucket while the test runs, and remote targets always ask for
confirmation. Job creation moved from the runner to `engine/source.py`.
Tests: `tests/integration/test_virtual_users.py`.

### Windows fixes

Found by running the tests and benchmarks on Windows 11 with Python 3.14.

- Timers fired up to 15.6 ms late, so a steady 500 requests per second left in clumps of about 8.
  `fine_timers` in `engine/timers.py` now requests 1 ms timers for the length of a run.
  A second run showed that Windows 11 can ignore that request when it considers a window hidden, so
  Swarm also opts out of that throttling, and of reduced processor speed. `benchmarks/timers.py` shows
  the effect on a machine: here a typical 3 ms sleep went from 13 ms late to 0.9 ms. Tests: `tests/unit/test_timers.py`.
- The benchmark reported 0% server CPU because a Windows virtual environment starts Python through a
  launcher, and the launcher was being measured. The server now reports its own process id.
- Two tests assumed Linux behaviour: how quickly a refused connection is reported, and how often the
  queue is completely full.

### F18 Live dashboard

`reporting/dashboard.py` redraws once a second from the same figures that go into the timeline. It is
plain text because a Rich table took 2 to 15 ms to draw, which would have paused the generator and
distorted the results; the text takes about 0.2 ms. With the generator saturated, medians were 4% lower
with the dashboard on, which is within the variation between runs. Tests: `tests/unit/test_dashboard.py`.

### F19 CSV export and report command

`commands/report.py` prints the summary of a saved report and exports its timeline.
`reporting/files.py` holds all reading and writing of report files. Files are checked before use, so a
damaged or foreign file gives a clear message. Reports carry a `schema_version`, which must be raised
when their layout changes incompatibly. Tests: `tests/unit/test_reports.py`.

### F20 HTML report

`reporting/html_report.py` lays out the page, `charts.py` draws the charts as inline SVG and
`html_assets.py` holds the styles and script. matplotlib wasn't needed. Everything that comes from the
report is escaped, and a content security policy stops the page from loading anything. Seconds without
data leave gaps in the lines instead of dropping to zero. Latency bands in reports became finer, about
12% wide, because the first version squeezed a typical run into 3 bars.
Tests: `tests/unit/test_reports.py`.

### F21 Benchmark command

The harness moved into the package, so `swarm benchmark` works after a normal install. It starts a
local server on a free port, runs every sample in a fresh process and prints Markdown tables with the
environment. The scenarios cover every traffic pattern, both limiters, injection, virtual users and 10 to
1,000 concurrent requests; a test fails if a new pattern is added without a scenario.
Tests: `tests/integration/test_benchmark.py`.

### F22 Soak test

`benchmarks/soak.py` runs bursty traffic with a rate limiter and failure injection, and watches memory,
tasks and connections every second. Thirty minutes and 1.17 million requests grew memory by 2.6 MB, with
no growth in tasks. It is not part of `pytest` because of its length.

### Continuous integration

`.github/workflows/ci.yml` runs Ruff, mypy and pytest on Linux and Windows after every push and on pull
requests. It has read-only access to the repository.

### Endpoint names

Found while testing real APIs: endpoints that differ only in their query or body looked the same in
reports. An endpoint can now have a `name`. Tests: `tests/unit/test_reports.py`.

### Case studies

Swarm was run against local copies of FinTrack-API, microblog-api, json-server and PocketBase: stepped
read loads, logins, writes, spikes, large responses and HTTPS. Results and conditions are in
[case-studies.md](case-studies.md).
