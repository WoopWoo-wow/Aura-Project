# Performance Analysis: AURA /api/bedtime

All numbers come from the k6 output files in `tests/performance/results/`. Total requests include one login request made in k6 `setup()`.

## 1. Results
| Metric | Baseline (1 VU) | Load (5 VUs) | Stress (10 VUs) | Recovery (1 VU) |
|---|---|---|---|---|
| Total HTTP requests | 23 | 111 | 245 | 23 |
| Failed requests | 0 | 0 | 0 | 0 |
| Average (ms) | 1710 | 1730 | 1500 | 1730 |
| Minimum (ms) | 823 | 869 | 688 | 822 |
| Maximum (ms) | 1860 | 1990 | 3260 | 2170 |
| p50 (ms) | 1760 | 1750 | 1440 | 1760 |
| p95 (ms) | 1860 | 1870 | 2020 | 1880 |
| p99 (ms) | 1860 | 1990 | 2650 | 2110 |
| Throughput (req/s) | 0.37 | 1.81 | 3.89 | 0.37 |
| HTTP error rate | 0% | 0% | 0% | 0% |
| Correctness checks | 100% | 100% | 100% | 100% |
| CPU (Task Manager) | 6% | 6% | 7% | 2% |
| Memory (Task Manager) | 84% | 87% | 86% | 84% |
| Threshold (p95 < 2000 ms) | Pass | Pass | **Fail (2.02 s)** | Pass |

Graphs: `evidence/graphs/` (response time, throughput, error rate, before/after). Database observations: Not Monitored.

## 2. Bottleneck analysis
| Issue | Supporting evidence | Suspected cause | Component | Proposed improvement |
|---|---|---|---|---|
| About 1 s of each request is the forecast step | With forecast: 1.5 to 1.8 s. Without forecast (3 calls): 584, 527, 509 ms. Direct Open-Meteo calls: 987, 223, 219 ms | The app calls Open-Meteo on every request and does not reuse the connection (`httpx.get` each time) | External API adapter | Cache the forecast for 15 minutes (implemented) |
| Unstable slowest requests after the cache | Retest p95 2.68 s and 4.93 s, max 3.33 s and 6.64 s | Suspected: repeated database connection setup to a cloud database. Not proven | Operational database | Connection pool (implemented since these runs; not yet benchmarked) |
| High memory use on the test PC | Memory 84% to 90% during all runs | Shared 7.7 GB RAM between app, k6 and other programs. Not verified as a cause | Test environment | Close other programs or use a separate load generator machine |

No bottleneck is claimed as conclusively proven.

## 3. Improvement and retest
**Implemented:** a 15-minute in-memory cache of the Open-Meteo forecast in `backend/main.py`. Check: first call 1481 ms, next calls 507, 494 and 545 ms.

**Retest (same 10 VUs, 60 s, same machine and data):**
| Metric | Before | Retest 1 | Retest 2 |
|---|---|---|---|
| Average (ms) | 1500 | 836 (-44%) | 1150 (-23%) |
| p50 (ms) | 1440 | 547 (-62%) | 702 (-51%) |
| p95 (ms) | 2020 | 2680 (+33%) | 4930 (+144%) |
| Maximum (ms) | 3260 | 3330 | 6640 |
| Throughput (req/s) | 3.89 | 5.39 (+38%) | 4.57 (+17%) |
| Error rate | 0% | 0% | 0% |
| Correctness checks | 100% | 100% | 100% |
| CPU / Memory | 7% / 86% | 7% / 90% | Not Monitored |

The cache made the typical request faster, but the p95 target was still not met and p95 was worse and unstable. The improvement is only partly effective.

**Implemented after the recorded runs, not yet benchmarked:** the API now uses a bounded
`psycopg_pool` connection pool (default maximum 10 connections, 10-second acquisition timeout).
The results above predate the pool and must not be presented as pool results. Validate by
repeating the same 10-VU, 60-second test at least twice against controlled staging, comparing
average/p95/max and monitoring database connections. The expected benefit is less repeated
connection setup; improvement has not yet been demonstrated.

Note: the cache was already warm when the retest started, and the test machine's resources were shared.

## 4. Answers to the lab questions
**A. Environment and design**
1. k6 was chosen because it is script-based, repeatable, and reports p95/p99, throughput, checks and thresholds.
2. The expected workload (5 VUs) was a group assumption for a small demo, not measured from real users.
3. The 10 VU run is double the expected workload and is the maximum approved, so it tests behavior beyond normal demand. It did not cause failures.
4. Limitations: k6 and the app share one PC with 7.7 GB RAM; the database is in the cloud; live Open-Meteo traffic; short 60 s runs; one run per condition (two for the retest); the database record count was not recorded; Retest 2 CPU and memory were not monitored.

**B. Performance analysis**
1. Average response time stayed about 1.5 to 1.7 s across all workloads; the slowest requests grew at 10 VUs (max 1.99 s to 3.26 s).
2. Averages stayed near 1.7 s but p95 rose from 1.86 s to 2.02 s at 10 VUs, so p95 showed the slowdown earlier.
3. Throughput rose from 0.37 to 1.81 to 3.89 req/s. Each virtual user waits one second between requests, so throughput rises with users.
4. Requirements met at baseline and load. At stress, errors and checks passed but p95 (2.02 s) missed the 2 s target.
5. Error rate stayed at 0% in every run.
6. Yes. The recovery run matched the baseline (avg 1.73 s, p95 1.88 s, 0% errors).

**C. Integration analysis**
1. The Open-Meteo forecast step contributed most (about 1 s per request). The database step is a suspected contributor to unstable p95.
2. There is no separate middleware. The external dependency added the largest delay; caching removed most of it for repeated requests.
3. Evidence: timings with and without the forecast, direct Open-Meteo timings, and the retest results (see section 2).
4. By design, if the forecast fails the endpoint returns `live: false` and ignores weather instead of erroring. This was not tested by injecting a failure.
5. Possibly. A connection pool, a reused HTTP client, or refreshing the forecast in the background could reduce delay. The connection pool was implemented after these runs but has not been benchmarked; the other options were not tested.

**D. Continuous improvement**
1. Implemented: forecast cache and a database connection pool. The pool has not yet been benchmarked.
2. The retest shows lower average (-23% to -44%), lower median (-51% to -62%) and higher throughput (+17% to +38%), but p95 got worse.
3. Before real deployment: longer and higher-load tests, a separate load generator, database monitoring, tests with several locations, failure tests (Open-Meteo down, slow database), and tests on the deployed host.

## 5. Technical conclusion
AURA handled up to 10 virtual users with no errors and recovered normally. The slowest part of the tested workflow was the external forecast call, and caching it improved typical response times. The p95 target was missed under stress and remained unstable after the improvement. The connection pool still needs controlled staging benchmarks; further p95 investigation and testing are recommended.
