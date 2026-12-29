# Generator benchmarks

These measure Swarm itself, not any backend. Measured 29 December 2026, after phase 3.

## Environment

- Linux VM (kernel 6.8, glibc 2.35), 4 vCPUs on an Intel Core Ultra 5 125H, 3.9 GB RAM
- Python 3.12.16, aiohttp 3.14.5, pydantic 2.14.4
- Client and server share the machine. Windows results are in their own section below.

## Method

`swarm benchmark`. One GET endpoint, 2-byte response, no TLS, 3 s per sample after 1 s of
warmup, default `max_in_flight` (2 x concurrency), `drop_new`. Each sample is a fresh process; figures
are medians of 3. CPU is one process, so 100% is one core. Achieved rps counts requests completed by
the backend, so injected failures are not in it. The layers were run one after another.

- **null**: no network. Cost of the scheduler, queue and statistics.
- **features**: no network, one row per feature, to compare their cost.
- **loopback**: real HTTP to a minimal server in another process.
- **delayed**: the same server, waiting 50 ms before each response.

## Results

### null

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 1000 rps | 1000 (1000-1000) | 0.0 | 0.56 / 1.22 | 1.4 | 13 | 53 | - |
| 5000 rps | 4998 (4997-5000) | 0.0 | 0.49 / 1.18 | 1.4 | 23 | 53 | - |
| 10000 rps | 9999 (9994-9999) | 0.0 | 0.39 / 1.23 | 1.8 | 35 | 53 | - |
| 20000 rps | 19965 (19952-19992) | 0.1 | 0.36 / 6.16 | 7.7 | 50 | 55 | - |
| 40000 rps | 37548 (32665-37853) | 6.1 | 0.47 / 9.13 | 13.8 | 86 | 55 | - |
| 80000 rps, over capacity | 41590 (41416-43650) | 47.9 | 1.12 / 8.70 | 17.6 | 100 | 55 | - |
| 80000 rps, live dashboard | 43667 (41365-46707) | 45.4 | 1.08 / 11.98 | 18.3 | 100 | 55 | - |

### features (offered 10,000 rps unless the name says otherwise)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| constant | 9994 (9994-9999) | 0.0 | 0.40 / 1.32 | 2.3 | 33 | 53 | - |
| constant, live dashboard | 9990 (9836-9991) | 0.0 | 0.41 / 1.27 | 1.7 | 32 | 53 | - |
| poisson | 9897 (9895-9898) | 0.0 | 0.40 / 2.34 | 3.5 | 34 | 54 | - |
| ramp_up (mean 5000) | 4999 (4998-5000) | 0.0 | 0.44 / 1.20 | 1.5 | 19 | 53 | - |
| ramp_down (mean 5000) | 5000 (5000-5000) | 0.0 | 0.43 / 1.19 | 1.5 | 26 | 53 | - |
| spike 5000/15000 | 6663 (6661-6667) | 0.0 | 0.42 / 2.13 | 3.7 | 27 | 53 | - |
| custom 5000/15000 | 13325 (13323-13328) | 0.0 | 0.36 / 1.79 | 3.4 | 36 | 54 | - |
| bursty 5000/15000 | 9994 (9993-9995) | 0.0 | 0.36 / 1.22 | 1.8 | 31 | 53 | - |
| injection on | 9469 (9468-9469) | 0.0 | 0.37 / 1.67 | 2.6 | 40 | 54 | - |
| token bucket, not limiting | 9993 (9990-10000) | 0.0 | 0.25 / 1.53 | 3.0 | 43 | 54 | - |
| leaky bucket 1000 | 889 (888-909) | 52.5 | 0.01 / 2.55 | 232.3 | 100 | 53 | - |
| 1000 virtual users | 9890 (9884-9899) | 0.0 | 0.08 / 1.32 | 4.0 | 44 | 56 | - |

The leaky bucket row offers 2,000 rps to a limit of 1,000. Virtual users set their own rate: 1,000 users
thinking for 0.1 s can reach 10,000 rps at most.

### loopback

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 500 rps uniform | 500 (500-500) | 0.0 | 0.66 / 1.59 | 2.9 | 25 | 54 | 4 |
| 500 rps poisson | 518 (518-518) | 0.0 | 0.52 / 1.32 | 2.3 | 21 | 54 | 3 |
| 2000 rps uniform | 2000 (1999-2000) | 0.0 | 0.39 / 1.15 | 2.2 | 45 | 54 | 7 |
| 2000 rps poisson | 1973 (1972-1973) | 0.0 | 0.36 / 1.21 | 2.8 | 47 | 54 | 7 |
| 3000 rps | 2998 (2998-3000) | 0.0 | 0.25 / 1.12 | 2.5 | 54 | 54 | 9 |
| 5000 rps | 4998 (4997-4998) | 0.0 | 0.23 / 1.59 | 4.9 | 74 | 55 | 12 |
| 10000 rps | 8459 (7767-8857) | 15.0 | 5.50 / 13.36 | 35.0 | 100 | 56 | 14 |
| overload c=10 | 7535 (7309-8346) | 62.3 | 0.59 / 2.42 | 6.4 | 100 | 54 | 13 |
| overload c=100 | 8668 (8007-8685) | 56.4 | 5.18 / 12.48 | 36.5 | 100 | 55 | 15 |
| overload c=500 | 6381 (4924-7427) | 65.8 | 44.32 / 189.95 | 352.0 | 100 | 62 | 17 |
| overload c=1000 | 5149 (4615-5601) | 49.9 | 932.86 / 1594.37 | 1844.2 | 100 | 69 | 16 |

The overload rows offer 20,000 rps.

### delayed (offered 20,000 rps)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| c=10 | 187 (181-188) | 99.0 | 0.58 / 2.16 | 109.6 | 29 | 53 | 2 |
| c=100 | 1851 (1844-1853) | 90.5 | 0.56 / 10.34 | 133.4 | 54 | 55 | 9 |
| c=500 | 5364 (4850-5922) | 70.5 | 14.48 / 89.79 | 345.9 | 99 | 61 | 22 |
| c=1000 | 5342 (5227-5364) | 66.0 | 278.01 / 644.61 | 926.7 | 100 | 69 | 21 |

## Windows

Windows 11 (build 26300) on the same computer, natively, 18 logical CPUs, Python 3.14.3. Loopback
layer, 5 s per sample. The numbers led to several fixes, so there are three runs.

### First run: default timers, slow histogram (5 s per sample)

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

### Second run: 1 ms timers requested, fast histogram (3 s per sample)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 500 rps uniform | 498 (461-498) | 0.0 | 0.93 / 72.96 | 154.0 | 26 | 65 | 6 |
| 500 rps poisson | 518 (518-518) | 0.0 | 0.84 / 15.13 | 21.8 | 23 | 62 | 5 |
| 2000 rps uniform | 1998 (1995-1999) | 0.0 | 0.35 / 2.25 | 5.7 | 57 | 64 | 13 |
| 2000 rps poisson | 1971 (1870-1972) | 0.1 | 0.59 / 27.49 | 88.2 | 48 | 69 | 12 |
| 3000 rps | 3000 (2999-3000) | 0.0 | 0.18 / 1.75 | 2.9 | 72 | 65 | 16 |
| 5000 rps | 4423 (3972-5000) | 11.5 | 0.27 / 50.05 | 113.9 | 85 | 69 | 19 |
| 10000 rps | 4798 (4471-5123) | 51.5 | 9.70 / 125.31 | 195.3 | 87 | 69 | 23 |
| overload c=10 | 5435 (5337-5532) | 72.8 | 0.81 / 2.54 | 7.7 | 98 | 61 | 26 |
| overload c=100 | 4350 (4276-5416) | 77.9 | 9.89 / 87.74 | 208.9 | 89 | 69 | 25 |
| overload c=500 | 4147 (3247-4438) | 75.0 | 216.96 / 529.41 | 725.5 | 91 | 102 | 20 |
| overload c=1000 | 4479 (583-4907) | 51.3 | 1217.54 / 1795.07 | 2012.2 | 91 | 143 | 25 |

- **Typical lag improved.** At 500 rps the median fell from 4.6 to 0.9 ms, and at 3,000 rps p99 fell from
  13 to 1.8 ms.
- **It was not reliable.** Several rates had p99 lag of 15 to 125 ms, and samples of the same scenario
  differed widely (583 to 4,907 rps in the last row). The timer test failed too: Windows appears to have
  ignored the request for fine timers in that process. The third
  run opts out of that.
- **Throughput did not improve**, and 5,000 rps was met in only some of the samples. With this much
  variation, the run says little about the faster histogram.

### Third run: 1 ms timers that Windows may not ignore (3 s per sample)

| scenario | achieved rps (min-max) | dropped % | lag p50 / p99 ms | response p99 ms | CPU % | peak RSS MB | server CPU % |
|---|---|---|---|---|---|---|---|
| 500 rps uniform | 500 (453-500) | 0.0 | 0.69 / 29.70 | 84.5 | 21 | 63 | 4 |
| 500 rps poisson | 518 (518-518) | 0.0 | 0.61 / 13.15 | 21.1 | 22 | 61 | 3 |
| 2000 rps uniform | 1995 (121-1998) | 0.1 | 0.39 / 27.86 | 99.4 | 46 | 68 | 10 |
| 2000 rps poisson | 1898 (1884-1970) | 1.9 | 0.59 / 48.51 | 149.0 | 55 | 69 | 14 |
| 3000 rps | 2991 (2979-3000) | 0.3 | 0.23 / 4.09 | 63.8 | 72 | 69 | 22 |
| 5000 rps | 4796 (4670-5000) | 4.0 | 0.19 / 36.06 | 95.4 | 87 | 69 | 23 |
| 10000 rps | 5915 (3223-6480) | 40.3 | 7.23 / 21.34 | 54.7 | 93 | 69 | 24 |
| overload c=10 | 5495 (4986-5702) | 72.5 | 0.78 / 3.55 | 9.9 | 93 | 62 | 23 |
| overload c=100 | 6134 (5874-6201) | 69.0 | 7.20 / 19.49 | 59.4 | 95 | 69 | 26 |
| overload c=500 | 5336 (4088-5534) | 71.7 | 53.44 / 113.09 | 314.6 | 93 | 102 | 25 |
| overload c=1000 | 4147 (3887-4212) | 50.7 | 1460.22 / 1922.05 | 2203.6 | 90 | 143 | 30 |

`python benchmarks/timers.py`, lateness of a 3 ms sleep:

| | median ms | p99 ms |
|---|---|---|
| asyncio, system default | 13.11 | 64.06 |
| thread, system default | 0.90 | 35.18 |
| asyncio, with Swarm's fine timers | 0.93 | 36.92 |
| thread, with Swarm's fine timers | 0.70 | 78.37 |

- **The timer fix works.** A typical sleep is now 0.9 ms late instead of 13 ms, and the timer test passes.
- **Occasional long pauses remain**, and p99 lag with them. They are not specific to Swarm: a plain thread
  that only sleeps, without Swarm's timers, was also 35 ms late at p99. The cause on this machine is not
  known. Other programs, power saving and the mix of fast and slow cores are all possible.
- **Expect about 3,000 rps on this machine.** It averaged 2,991 with 0.3% dropped here and lost nothing in
  the other two runs. 5,000 rps was met in every sample of the first run only.
- One 2,000 rps sample completed only 121 per second, so a single short run can be badly off. Repeat
  tests, and check scheduler lag in the report before trusting one.

## Soak test

`python benchmarks/soak.py 30`, on a separate 2-vCPU Linux container with Python 3.13. Bursts between 300
and 1,000 rps with a token bucket and failure injection, for 30 minutes.

| | Result | Limit |
|---|---|---|
| Requests | 1,170,650, none failed, every one accounted for | |
| Memory after 1, 10, 20 and 30 min | 55.5, 57.3, 57.8 and 58.4 MB | |
| Memory growth after the first minute | 2.6 MB | 10 MB |
| Growth in tasks | 0 (105 at most) | 0 |
| Tasks left over at the end | 0 | 0 |
| Most connections | 24 | 100 |

Memory still rises very slowly because the timeline keeps one row per second.

## What this shows

- **5,000 rps over loopback** is met without drops, with p99 scheduler lag under 2 ms and a quarter of
  the core to spare.
- **The ceiling is roughly 7,500 to 8,700 rps** on one core, at up to 100 concurrent requests. The server
  never used more than 22% of a core, so the client is the limit.
- Earlier the same day the ceiling was 4,700 to 5,500 rps. The cheaper histogram accounts for part of
  the gain, but this VM also varies between sessions, so don't read it as an exact speed-up.
- **Patterns, Poisson arrivals, injection, an idle token bucket and the dashboard cost little**: 31% to
  43% CPU at about 10,000 rps, against 33% for a plain constant rate.
- **The live dashboard costs nothing measurable.** With the generator saturated, runs with it were 5%
  faster in this session and 4% slower in an earlier one, so any effect is within the noise.
- **The leaky bucket uses a whole core.** Strict spacing needs it to poll the clock, and it reached 889
  of 1,000 rps here. Prefer the token bucket unless even spacing matters.
- **50 ms backend:** concurrency 10 and 100 reach about 93% of the theoretical 200 and 2,000 rps.
- **Concurrency 500 and 1,000 under overload is not trustworthy.** Scheduler lag reaches hundreds of
  milliseconds or more. Reports warn when lag is high.
- Peak memory was 53 to 69 MB and followed concurrency, not request count.

## Bottlenecks

- Fixed: closing each timeline second blocked the event loop for about 8 ms, because the histogram
  library allocated and scanned large arrays.
- Fixed: releasing only 100 overdue arrivals per event-loop turn gave 2.8 s of lag under overload at
  concurrency 100. The cap is now 1,000.
- Fixed: late timers cost the leaky bucket 40% of its rate at 1,000 rps.
- Open: cost per loop turn grows with concurrency. Candidates to profile are socket handling in one
  process and the size of each release batch. Multiple processes would raise the ceiling.
