# TrafficLab architecture

I'm building TrafficLab to answer one question: **what happens to my backend when real-world
traffic hits it?** This document records how I designed it and why. For how the code works
today, what is finished and how to use it, read [workflow.md](workflow.md).

## 1. What drives the design

1. **Honest measurement.** A load tester that slows down when the server slows down hides the
   tail latency it is meant to find. This is called coordinated omission.
2. **The generator is usually the first bottleneck.** In Python, that mostly means the HTTP
   client.
3. **Effects caused by my tool must never look like backend behaviour.** That covers queueing,
   injected faults and scheduler lag.

## 2. Why aiohttp and not httpx

I originally specified httpx. A throwaway spike on 29 December 2026 changed my mind. It was a
closed loop with a 2-byte response and no TLS, with client and server sharing a 2-vCPU Linux
container, on Python 3.13, 5 s per case. Requests per second:

| In flight | httpx 0.29.0 | httpx2 2.18.4 | aiohttp 3.14.5 |
|---|---|---|---|
| 10 | 1,243 | 3,253 | 11,960 |
| 100 | 136 | 2,602 | 12,823 |
| 500 | 67 | 1,177 | 9,245 |
| 1,000 | 56 | 835 | 9,121 |

A repeat of the 100 and 500 cases agreed within about 20%, and httpx 0.28.1 behaved like 0.29.0.
These are relative figures from one machine, not a claim about TrafficLab's own throughput
(that is in [benchmarks.md](benchmarks.md)).

| Option | For | Against |
|---|---|---|
| **aiohttp (chosen)** | Fastest by a wide margin, stable under concurrency | No HTTP/2, different API |
| httpx2 | httpx API, HTTP/2 possible, maintained | 4x to 11x slower here, falls as concurrency rises |
| httpx | My original choice | Collapses under concurrency |

The client sits behind a small `Transport` protocol, so I can add an HTTP/2 transport later.

## 3. Decisions

| # | Question | Decision |
|---|---|---|
| 1 | Open loop (arrivals ignore responses) or closed loop (users wait for replies)? | Open loop by default, because it exposes overload. Closed-loop virtual users are a separate mode. |
| 2 | `concurrency` vs `max_in_flight` | `concurrency` is requests on the wire. `max_in_flight` is admitted and unfinished, so it also bounds the queue. |
| 3 | What does `rate_rps` mean for a changing rate? | Constant: the rate. Ramp-up: the final rate. Ramp-down: the initial rate. Spike and bursty: the baseline. Custom: the value that each point's multiplier scales. |
| 4 | Is Poisson a traffic pattern? | No, it is an arrival process. The rate **profile** says how many requests are due; the **arrival process** says how they are spaced. Any pair works. |
| 5 | What happens on overload? | `drop_new` (default), `drop_oldest` or `block`. Drops are counted apart from failures. |
| 6 | Token bucket vs leaky bucket | Token bucket allows bursts up to its capacity. Leaky bucket is a shaper: evenly spaced, no bursts. |
| 7 | Is warmup part of the duration? | No. It runs first and is left out of the statistics. |
| 8 | What counts as success? | 2xx and 3xx, overridable per endpoint. Redirects are not followed. |
| 9 | Do injected faults reach the server? | No. An injected failure, timeout, connection error or HTTP error is never sent. |
| 10 | Where does injected latency show up? | Not in backend latency. A separate "experienced" figure includes it. |
| 11 | How are secrets kept out of reports? | `${ENV_VAR}` references are stored unexpanded, sensitive names are redacted, and other fields can be listed in `secret_fields`. |
| 12 | When does a run need confirmation? | When the target is not local and the run is above 100 req/s, longer than 10 minutes, or closed loop (its rate cannot be known in advance). |
| 13 | Hard limits | 1,000 req/s and 1 hour by default, raised only explicitly in the file. |
| 14 | Out of scope | Retries, request chaining, per-request data templates, distributed generation. |

## 4. Architecture

```
workload.yaml -> validated Config
                      |
        +-------------+--------------+
        | open loop                  | closed loop
  profile -> segments          virtual users
  -> arrival process           (send, wait, think)
        +-------------+--------------+
                      |  Job (intended time, endpoint, planned fault)
          bounded queue + overload policy
                      |
                rate limiter
                      |
           fixed pool of workers
        fault injection -> Transport (aiohttp)
                      |  Outcome
     Recorder: histograms, counters, 1 s timeline
                      |
             console summary, JSON report
```

### Key choices

- **Every traffic pattern compiles to piecewise-linear segments.** The scheduler integrates the
  rate over time. Uniform arrivals step that integral by 1, Poisson arrivals by an Exp(1) draw.
  A new pattern only has to emit segments, so the generator never changes.
- **A fixed pool of workers**, never one task per request. Configuration bounds memory and
  task count.
- **Latency runs from the intended send time.** Service time, queue wait and scheduler lag are
  recorded separately, plus `Server-Timing` when the server sends it.
- **Every outcome has an origin**: `server`, `transport`, `client_timeout`, `injected`, `dropped`
  or `cancelled`. Only the first three count towards the backend's error rate.
- **A sparse HDR histogram** at 3 significant figures. I first used the `hdrhistogram` library, but
  its dense arrays froze the event loop for about 8 ms every second, which shows up as latency.
  Mine keeps the same bucket layout and stores only occupied buckets.
- **Percentiles with too few samples are flagged.** p99.9 needs at least 10,000.
- **Both rate limiters share one algorithm (GCRA).** A leaky bucket used as a shaper is a token
  bucket with a capacity of 1, so I don't maintain two implementations.
- **Faults are planned when a request is scheduled**, not when it runs, so the same seed gives
  the same faults whatever the timing.
- **Time and randomness are injected**, so tests don't depend on real waiting and schedules
  can be repeated.
- **Shutdown** stops scheduling, drains, then cancels and counts what is left. A second Ctrl+C
  cancels immediately.

## 5. Performance pitfalls I'm designing around

1. **HTTP client overhead** (section 2).
2. **Windows timers.** I develop on Windows, where asyncio wake-ups can be around 15 ms apart.
   At 500 req/s that would turn a steady rate into bursts of about 8. `uvloop` is not available
   there, so this has to be measured natively.
3. **Coordinated omission**, avoided by measuring from the intended send time.
4. **One core.** Scheduling, I/O and statistics share it. Reports warn when scheduler lag shows
   that the generator was the bottleneck.
5. **Connection churn and port exhaustion**, avoided by sizing the pool to the concurrency and
   reading every response body.
6. **Per-request cost.** Pydantic is for configuration only, and nothing logs per request.
7. **Large responses** are counted as they stream, not kept.
8. **Garbage collection pauses** can look like backend tail latency.

## 6. Roadmap

Every feature is done only when its tests, Ruff and strict mypy pass, its documentation is
updated and it has its own commit. Progress is tracked in [workflow.md](workflow.md).

### MVP: trustworthy numbers from a constant or Poisson test

| # | Feature | Acceptance criteria |
|---|---|---|
| F1 | Project scaffold | Installs on Python 3.12+; `trafficlab --version` prints |
| F2 | Configuration | Invalid input names the field; safe YAML only; invalid input never yields a config |
| F3 | Scheduler | Constant count exact to ±1; Poisson mean within 3 standard errors over 100k arrivals; no drift over a simulated hour |
| F4 | Weighted endpoints | 100k draws within 1 percentage point of the weights |
| F5 | Transport | All 5 methods against a local server; timeouts and connection errors classified; connections reused |
| F6 | Executor | In flight never exceeds the limits; every request accounted for; no leaked tasks |
| F7 | Statistics | Percentiles within 0.1% of exact on 1M samples; memory independent of request count |
| F8 | `run` command and JSON report | Target shown; confirmation enforced; no secrets in output; config, seed and versions included |
| F9 | Generator benchmarks | Results recorded with hardware, including on Windows |

### Phase 2: realistic traffic and stress

| # | Feature | Acceptance criteria |
|---|---|---|
| F10 | Ramp-up and ramp-down | Per-second counts within ±1 of the integral of the rate |
| F11 | Spike and bursty | Same |
| F12 | Custom schedules | Same |
| F13 | Token bucket | Never admits more than `capacity + rate x time` in any window |
| F14 | Leaky bucket | Spacing never below `1 / rate` |
| F15 | Queue metrics | Every overload policy tested at twice capacity; depth, wait and saturation reported |
| F16 | Failure injection | Frequencies within 3 standard errors over 100k trials; injected faults never counted as backend failures |
| F17 | Virtual users | Active users never exceed the configured count |

### Phase 3: reporting and hardening

| # | Feature | Acceptance criteria |
|---|---|---|
| F18 | Live dashboard | Costs under 5% of throughput |
| F19 | CSV export and `report` command | Round trip from JSON matches |
| F20 | HTML report | One self-contained file with all charts |
| F21 | `benchmark` command | Concurrency 10 to 1,000, every pattern, injection on and off |
| F22 | Soak test | 30 minutes; memory growth after warmup under 10 MB; flat task count |

## 7. Testing and benchmarking strategy

Unit and property tests cover the logic, integration tests run against a real local server, and
every bug gets a regression test before its fix.

Benchmarks come in layers so that network cost is never mistaken for generator cost: a null
transport (overall and per feature), real loopback HTTP against a server in another process, and a server with a fixed
delay. I set performance targets from measured baselines rather than guesses.
