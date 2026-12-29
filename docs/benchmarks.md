# Generator benchmarks

These measure TrafficLab itself, not any backend. Measured 29 December 2026, after the phase 2
features (F10 to F17) were added.

## Environment

- Linux VM (kernel 6.8, glibc 2.35), 4 vCPUs on an Intel Core Ultra 5 125H, 3.9 GB RAM
- Python 3.12.16, aiohttp 3.14.5, hdrhistogram 0.10.8, pydantic 2.14.4
- Client and server share the machine. Windows results are in their own section below.

## Method

`python benchmarks/generator.py {null,features,loopback,delayed} --duration 3`. One GET endpoint,
2-byte response, no TLS, 1 s warmup, default `max_in_flight` (2 x concurrency), `drop_new`. Each
sample is a fresh process; figures are medians of 3. CPU is one process, so 100% is one core.
Achieved rps counts requests completed by the backend, so injected failures are not in it.

- **null**: no network. Cost of the scheduler, queue and statistics.
- **features**: no network, one row per feature, to compare their cost.
- **loopback**: real HTTP to a minimal server in another process.
- **delayed**: the same server, waiting 50 ms before each response.

## Results

### null

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 1000 rps | 1000 (999-1000) | 0.0 | 0.61 / 1.57 | 1.9 | 24 | 53 | - |
| 5000 rps | 4996 (4994-5000) | 0.0 | 0.46 / 1.29 | 1.6 | 27 | 53 | - |
| 10000 rps | 9993 (9949-9995) | 0.0 | 0.34 / 1.21 | 1.8 | 41 | 53 | - |
| 20000 rps | 19994 (19866-19999) | 0.0 | 0.25 / 2.33 | 4.2 | 62 | 53 | - |
| 40000 rps | 39642 (39339-39871) | 0.9 | 0.09 / 3.34 | 6.3 | 90 | 53 | - |

### features (offered 10,000 rps unless the name says otherwise)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| constant | 9999 (9999-10000) | 0.0 | 0.34 / 1.15 | 1.5 | 39 | 53 | - |
| poisson | 9902 (9893-9903) | 0.0 | 0.37 / 1.63 | 2.9 | 36 | 53 | - |
| ramp_up (mean 5000) | 4999 (4997-4999) | 0.0 | 0.41 / 1.21 | 1.6 | 21 | 53 | - |
| bursty 5000/15000 | 10000 (9996-10000) | 0.0 | 0.35 / 1.83 | 3.4 | 35 | 53 | - |
| injection on | 9466 (9465-9468) | 0.0 | 0.34 / 1.27 | 2.1 | 42 | 53 | - |
| token bucket, not limiting | 9995 (9994-9997) | 0.0 | 0.21 / 1.16 | 1.9 | 45 | 53 | - |
| leaky bucket 1000 | 909 (905-909) | 51.5 | 0.01 / 1.42 | 217.0 | 100 | 53 | - |
| 1000 virtual users | 9862 (9832-9916) | 0.0 | 0.07 / 1.18 | 3.7 | 46 | 55 | - |

The leaky bucket row offers 2,000 rps to a limit of 1,000. Virtual users set their own rate: 1,000
users thinking for 0.1 s can reach 10,000 rps at most.

### loopback

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 500 rps uniform | 500 (500-500) | 0.0 | 0.64 / 1.19 | 2.2 | 29 | 53 | 4 |
| 500 rps poisson | 518 (518-518) | 0.0 | 0.49 / 1.25 | 2.7 | 27 | 53 | 3 |
| 2000 rps uniform | 2000 (2000-2000) | 0.0 | 0.30 / 1.66 | 3.5 | 55 | 53 | 8 |
| 2000 rps poisson | 1972 (1971-1972) | 0.0 | 0.38 / 2.96 | 7.0 | 53 | 54 | 7 |
| 3000 rps | 2999 (2998-3000) | 0.0 | 0.31 / 2.58 | 7.6 | 71 | 55 | 10 |
| 5000 rps | 4993 (4796-4997) | 0.0 | 0.44 / 8.64 | 29.8 | 98 | 54 | 13 |
| 10000 rps | 5482 (4872-5861) | 44.5 | 8.42 / 29.90 | 84.0 | 100 | 55 | 15 |
| overload c=10 | 5417 (5015-5424) | 72.9 | 0.80 / 4.82 | 11.8 | 99 | 53 | 13 |
| overload c=100 | 4746 (4378-4999) | 75.9 | 8.77 / 23.82 | 70.7 | 100 | 55 | 13 |
| overload c=500 | 3617 (3248-4136) | 75.1 | 368.13 / 828.93 | 1067.0 | 100 | 61 | 12 |
| overload c=1000 | 3014 (1783-4721) | 50.9 | 1745.92 / 2336.77 | 2602.2 | 100 | 69 | 14 |

The overload rows offer 20,000 rps.

### delayed (offered 20,000 rps)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| c=10 | 187 (185-187) | 99.0 | 0.58 / 2.87 | 111.2 | 32 | 54 | 2 |
| c=100 | 1866 (1848-1874) | 90.4 | 0.54 / 3.34 | 113.0 | 58 | 55 | 9 |
| c=500 | 4241 (4170-4947) | 77.4 | 34.59 / 113.41 | 338.2 | 99 | 61 | 17 |
| c=1000 | 4236 (3841-4552) | 62.3 | 695.81 / 1380.35 | 1703.9 | 100 | 68 | 18 |

## Windows

Windows 11 (build 26300) on the same computer, natively, 18 logical CPUs, Python 3.14.3. Loopback
layer, 5 s per sample. **Measured before two fixes** that these numbers led to: 1 ms timers, and
cheaper statistics.

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB |
|---|---|---|---|---|---|---|
| 500 rps uniform | 500 (499-500) | 0.0 | 4.63 / 14.46 | 23.6 | 19 | 61 |
| 500 rps poisson | 507 (507-508) | 0.0 | 4.10 / 16.56 | 28.7 | 20 | 62 |
| 2000 rps uniform | 1997 (1996-1999) | 0.0 | 1.79 / 13.36 | 19.3 | 55 | 64 |
| 2000 rps poisson | 1948 (1948-1949) | 0.0 | 2.29 / 13.47 | 20.7 | 46 | 64 |
| 3000 rps | 2994 (2992-2998) | 0.0 | 2.08 / 13.10 | 21.2 | 54 | 66 |
| 5000 rps | 4999 (4993-5000) | 0.0 | 0.32 / 10.38 | 18.1 | 83 | 68 |
| 10000 rps | 5909 (5908-6422) | 40.5 | 7.89 / 19.39 | 49.2 | 97 | 68 |
| overload c=10 | 5263 (5247-6125) | 73.7 | 0.82 / 2.40 | 8.0 | 97 | 61 |
| overload c=100 | 5480 (5256-5973) | 72.5 | 7.89 / 19.77 | 57.1 | 94 | 68 |
| overload c=500 | 4678 (4611-5077) | 74.9 | 97.47 / 256.38 | 444.4 | 95 | 102 |
| overload c=1000 | 4175 (3531-5676) | 50.4 | 1961.98 / 3092.48 | 3364.9 | 97 | 143 |

- Throughput is as good as on Linux: 5,000 rps is met without drops.
- Pacing was worse. p99 lag of 10 to 17 ms at rates it could easily sustain is the 15.6 ms Windows
  timer tick, not load. The fix has not been measured on Windows yet.

## What this shows

- **Up to 3,000 rps over loopback** the offered rate is met without drops, with p99 scheduler lag
  under 3 ms. At 5,000 rps the core is full: one of the three runs fell short and p99 lag was 9 ms.
- **The ceiling is roughly 4,000 to 5,500 rps** on one core. It varies between runs on this VM: an
  earlier session the same day measured 3,900 to 4,600. The server never used more than 18% of a
  core, so the client is the limit.
- **Patterns, Poisson arrivals, an idle token bucket and failure injection cost little**: 35% to 45%
  CPU at 10,000 rps, against 39% for a constant rate. Differences of a few points are within the
  noise.
- **The leaky bucket uses a whole core.** Strict spacing needs it to poll the clock, and it reached
  909 of 1,000 rps here. Prefer the token bucket unless even spacing matters.
- **50 ms backend:** concurrency 10 and 100 reach about 93% of the theoretical 200 and 2,000 rps.
- **Concurrency 500 and 1,000 under overload is not trustworthy.** Scheduler lag reaches hundreds of
  milliseconds or seconds, and at 1,000 the three runs ranged from 1,783 to 4,721 rps. Reports warn
  when lag is high.
- Peak memory was 53 to 69 MB and followed concurrency, not request count.

## Bottlenecks

- A bare closed-loop aiohttp client on the same VM managed 5,600 and 8,200 rps (two runs, a wide
  spread). TrafficLab's own per-request work is part of the gap; it is not yet profiled.
- Fixed: releasing only 100 overdue arrivals per event-loop turn gave 2.8 s of lag under overload at
  concurrency 100. The cap is now 1,000, which gave about 10 ms.
- Fixed: late timers cost the leaky bucket 40% of its rate at 1,000 rps.
- Open: cost per loop turn grows with concurrency. Candidates to profile are socket handling in one
  process and the size of each release batch. Multiple processes would raise the ceiling.
