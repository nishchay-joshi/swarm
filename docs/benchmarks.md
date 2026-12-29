# Generator benchmarks

These measure TrafficLab itself, not any backend. Measured 29 December 2026.

## Environment

- Linux VM (kernel 6.8, glibc 2.35), 4 vCPUs on an Intel Core Ultra 5 125H, 3.9 GB RAM
- Python 3.12.16, aiohttp 3.14.5, hdrhistogram 0.10.8, pydantic 2.14.4
- Client and server share the machine. **Windows has not been measured.**

## Method

`python benchmarks/generator.py {null,loopback,delayed}`. Open-loop, one GET endpoint,
2-byte response, no TLS, 1 s warmup, default `max_in_flight` (2 x concurrency), `drop_new`.
Each sample is a fresh process; figures are medians of 3. CPU is one process, so 100% is one
core. Achieved rps counts completed requests. The delayed server waits 50 ms per response.

- **null**: no network (5 s per sample). Cost of scheduler, queue and statistics.
- **loopback**: real HTTP to a minimal server in another process (3 s).
- **delayed**: concurrency-bound behaviour (3 s).

## Results

### null transport
| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 1000 rps | 1000 (1000-1000) | 0.0 | 0.55 / 1.60 | 1.8 | 19 | 52 | - |
| 5000 rps | 4999 (4998-5000) | 0.0 | 0.46 / 1.33 | 1.7 | 32 | 52 | - |
| 10000 rps | 9997 (9996-9998) | 0.0 | 0.35 / 1.25 | 1.8 | 41 | 52 | - |
| 20000 rps | 19998 (19993-19999) | 0.0 | 0.32 / 2.21 | 3.9 | 58 | 52 | - |
| 40000 rps | 39988 (39984-39995) | 0.0 | 0.07 / 6.28 | 10.1 | 93 | 52 | - |

### loopback

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 500 rps uniform | 500 (500-500) | 0.0 | 0.67 / 1.54 | 2.9 | 30 | 52 | 5 |
| 500 rps poisson | 518 (518-518) | 0.0 | 0.52 / 1.63 | 4.4 | 29 | 52 | 5 |
| 2000 rps uniform | 2000 (1998-2000) | 0.0 | 0.24 / 1.66 | 4.3 | 70 | 52 | 11 |
| 2000 rps poisson | 1971 (1971-1972) | 0.0 | 0.34 / 2.24 | 6.3 | 63 | 53 | 11 |
| 5000 rps | 4566 (4350-4591) | 7.6 | 8.65 / 22.72 | 54.2 | 100 | 54 | 13 |
| 10000 rps | 4284 (4245-4418) | 56.7 | 10.55 / 23.17 | 64.4 | 100 | 54 | 14 |

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| overload c=10 | 3745 (3660-3749) | 81.2 | 1.12 / 3.23 | 9.3 | 100 | 52 | 12 |
| overload c=100 | 3883 (3828-3894) | 80.3 | 10.73 / 23.18 | 74.4 | 100 | 54 | 12 |
| overload c=500 | 3211 (3074-3384) | 75.0 | 745.47 / 1412.10 | 1696.8 | 100 | 60 | 18 |
| overload c=1000 | 3170 (2992-3458) | 50.0 | 3993.60 / 6164.48 | 6492.2 | 100 | 68 | 20 |

In the overload rows the offered rate is 20,000 rps.

### delayed server (offered 20,000 rps)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| c=10 | 187 (185-188) | 99.0 | 0.60 / 2.08 | 111.1 | 34 | 52 | 2 |
| c=100 | 1863 (1862-1864) | 90.4 | 0.52 / 2.83 | 112.1 | 75 | 54 | 12 |
| c=500 | 3434 (3382-3517) | 81.6 | 38.78 / 101.63 | 367.6 | 100 | 60 | 18 |
| c=1000 | 3168 (3152-3214) | 55.1 | 2953.22 / 5103.61 | 5525.5 | 100 | 68 | 21 |

### Single operations (`python benchmarks/micro.py`)

Scheduling one arrival: 0.54 us (uniform), 0.68 us (Poisson).

## What this shows

- **Up to 2,000 rps over loopback** the offered rate is met with no drops and p99 scheduler
  lag under 2.3 ms.
- **The ceiling is about 3,900-4,600 rps** on one core here. The server used under 25% of a
  core, so the client is the limit.
- **50 ms backend:** concurrency 10 and 100 reach about 93% of the theoretical 200 and
  2,000 rps.
- **Concurrency 500 and 1,000 under overload is not trustworthy.** Scheduler lag reaches
  seconds, so the offered rate is not being honoured. The report warns when this happens.
- Peak memory was 52-68 MB and followed concurrency, not request count.

## Bottlenecks

- A bare closed-loop aiohttp client on the same VM managed 5,600 and 8,200 rps (two runs, a
  wide spread). TrafficLab's own per-request work accounts for the gap; it is not yet profiled.
- Fixed: releasing only 100 overdue arrivals per event-loop turn gave 2.8 s of lag under
  overload at concurrency 100. The cap is now 1,000, which gave about 10 ms.
- Open: cost per loop turn grows with concurrency. Candidates to profile are socket handling
  in one process and the size of each release batch. Multiple processes would raise the ceiling.
