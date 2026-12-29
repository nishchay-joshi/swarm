# Case studies: Swarm against real APIs

I load tested four real APIs to check that Swarm works outside its own test suite. They use different
languages, frameworks and databases on purpose.

**This is not a ranking.** The APIs do different work, ran on small machines with little tuning, and
shared those machines with Swarm. The figures show how each one behaved in one setup. Every API was a
local copy with made-up data. No public server was load tested.

| API | Built with | Comfortable up to | Most completed | What it ran out of |
|---|---|---|---|---|
| [FinTrack-API](https://github.com/nishchay-joshi/FinTrack-API) | Python, FastAPI, PostgreSQL | 100/s | about 170/s | One CPU core (single process) |
| [microblog-api](https://github.com/miguelgrinberg/microblog-api) | Python, Flask, SQLite | 80/s | about 125/s | Its single worker |
| [json-server](https://github.com/typicode/json-server) | Node.js, JSON file | 250/s | about 600/s | One CPU core (single process) |
| [PocketBase](https://github.com/pocketbase/pocketbase) | Go, SQLite | 1,000/s | about 1,400/s | The whole machine, shared with Swarm |

"Comfortable" is the highest rate tested at which p99 latency stayed close to its level at low load. All
figures are for mixed read requests.

## Conditions

| | FinTrack-API | The other three |
|---|---|---|
| Machine | Linux VM, 4 vCPUs | Linux cloud machine, 2 vCPUs (Xeon, 2.1 GHz), 7.8 GB RAM |
| Samples | 1 per rate | 3 per rate, medians shown |
| Traffic | Poisson arrivals, 10 s after 2 s of warmup | The same |

Limits were 100 requests on the wire, 500 in flight and a 10 s timeout. Latency counts from when each
request should have been sent, so time spent queueing is included. Swarm and the API shared the machine.

Versions: microblog-api `e250d71` with Python 3.13, and with SQLAlchemy 2.0.59 and greenlet 3.5.6 because
the pinned versions predate that Python; PocketBase 0.40.6; json-server 1.0.0-beta.15 on Node.js 22.

## FinTrack-API

My personal finance backend. Six read endpoints (dashboard, transactions, wallets, analytics, categories
and profile), 20 users with 500 transactions each, one Uvicorn worker.

| Offered/s | Completed/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| 24 | 24 | 13 | 39 | 88 |
| 52 | 52 | 13 | 51 | 85 |
| 100 | 100 | 13 | 62 | 133 |
| 155 | 153 | 51 | 282 | 422 |
| 206 | 168 | 1,356 | 2,871 | 3,916 |

## microblog-api

A Flask API with token login and paged lists. 100 users, 2,000 posts, one Gunicorn worker as in the
project's own start script. Six read endpoints: posts, one post, feed, users, one user and the profile.

| Offered/s | Completed/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| 22 | 22 | 12 | 24 | 35 |
| 42 | 42 | 13 | 29 | 35 |
| 58 | 58 | 15 | 38 | 56 |
| 79 | 79 | 15 | 35 | 48 |
| 117 | 117 | 36 | 158 | 189 |
| 150 | 127 | 1,075 | 1,749 | 1,853 |
| 200 | 124 | 2,841 | 3,930 | 3,957 |

- **Logins** are expensive, as secure password hashing should be. With about 5 a second, mixed with
  profile requests, a login took 87 ms at p50. With about 10 the worker was full and p50 passed 500 ms.
- **Writes**: creating 58 posts a second had a p99 of 42 ms.
- **HTTPS** worked. At 42/s, p50 was 21 ms instead of 13 ms and p99 was 71 ms instead of 35 ms. This
  worker closes each connection after one response, so every request pays for a new handshake.

## json-server

A quick fake API that keeps its data in one JSON file. 1,000 posts; reads of one post, a page of 30, and a
sorted page of 30.

| Offered/s | Completed/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| 249 | 249 | 6 | 16 | 21 |
| 498 | 497 | 12 | 56 | 120 |
| 998 | 607 | 727 | 916 | 957 |
| 1,497 | 590 | 777 | 906 | 947 |

At the last two rates Swarm's queue was full and it dropped the excess, as configured.

- **Large responses**: the full list is about 200 KB. At 98 a second, roughly 20 MB/s, p99 was 7 ms.
- **Writes**: 58 a second had a p99 of 19 ms.

## PocketBase

A backend in one Go program with SQLite inside. 2,000 posts; reads of one post, a page of 30, and a
filtered and sorted page of 30.

| Offered/s | Completed/s | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| 249 | 249 | 2 | 5 | 7 |
| 498 | 498 | 2 | 6 | 10 |
| 998 | 998 | 3 | 12 | 19 |
| 1,497 | 1,413 | 290 | 460 | 587 |
| 1,996 | 1,404 | 326 | 493 | 610 |

- **The ceiling belongs to the machine, not only to PocketBase.** At 1,500/s it used 154% CPU and Swarm 39%,
  out of 200% available. On its own machine it would probably go higher.
- **Logins**: 22 a second took 179 ms at p50 and used most of the machine. At 42 a second it completed 25,
  and waits grew to several seconds.
- **Writes**: 299 a second had a p99 of 5 ms.

## Sudden spikes

Each API got normal traffic, a 3 s spike, then normal traffic again. Three samples each.

| API | Traffic per second | Worst p95 in any second | Back to normal after |
|---|---|---|---|
| microblog-api | 40, spike to 200 | 1.0 to 1.5 s | 2 to 3 s |
| json-server | 200, spike to 1,500 | 0.8 to 4.0 s | 1 to 2 s |
| PocketBase | 300, spike to 2,000 | 0.8 to 1.0 s | 1 s |

"Back to normal" means p95 below three times its level before the spike. The timeline has one row per
second, so it is only accurate to about a second.

## What this says about Swarm

- **Its counts are right.** I compared the writes Swarm counted as successful with what each API had stored.
  They matched exactly at every rate tried: up to 100 a second for microblog-api and json-server, and 1,000
  a second (9,965 records) for PocketBase.
- **It stayed out of the way.** Its p99 scheduler lag was below 10 ms in every run against the three cloud
  APIs, and 4 ms or less in the FinTrack-API runs shown here.
- **It coped with variety**: Python, Go and Node.js servers, reused and single-use connections, HTTPS, token
  and basic authentication, and large responses.
- **The three cloud APIs** received 381,479 measured requests in more than 100 runs without an error
  response or a timeout.
- **It exposed one rough edge.** Endpoints that differ only in their query looked the same in reports, so
  endpoints can now have a `name`.

## Not tested

- The RealWorld example for Node.js with Express and Prisma was planned, but one of its components could not
  be downloaded in the test environment. json-server took its place.
- Anything over a real network, HTTP/2, streaming responses, or APIs with several server processes.

## Try it yourself

Start your own copy of an API, then describe the traffic. This is close to the PocketBase test:

```yaml
target: {base_url: "http://127.0.0.1:8090"}
test: {duration_s: 10, warmup_s: 2, rate_rps: 500, concurrency: 100, max_in_flight: 500}
workload:
  arrivals: poisson
  endpoints:
    - {name: One page, path: /api/collections/posts/records, weight: 80, query: {perPage: 30}}
    - {name: Sorted page, path: /api/collections/posts/records, weight: 20, query: {perPage: 30, sort: -views}}
```
