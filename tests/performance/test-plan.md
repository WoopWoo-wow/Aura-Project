# Performance Test Plan: AURA /api/bedtime

## 1. Objective
Measure the responsiveness, reliability and workload handling of one integrated AURA workflow under three workload conditions (baseline, expected load, controlled stress), find bottlenecks, and validate one improvement.

## 2. Testing environment
| Item | Value |
|---|---|
| Application name | AURA (Productivity-Companion) |
| Application version / Git commit | 704cf59 (cache improvement added afterwards, not yet committed at test time) |
| Operating system | Windows 11 Home Single Language |
| Processor | Intel Core i5-13420H |
| RAM | 7.7 GB |
| Web server | Uvicorn 0.54.0 (`uvicorn main_ai:app --port 8000`) |
| Language and runtime | Python 3.15.2 |
| Application framework | FastAPI 0.163.1 |
| Database | PostgreSQL on Neon (cloud-hosted) |
| Database record count | Not recorded (demo account with seeded demo data) |
| Testing tool and version | Grafana k6 v2.4.0 |
| Testing environment URL | http://127.0.0.1:8000 |
| External dependency | Open-Meteo forecast API, live (not mocked) |
| Load generator location | Same PC as the application server |
| Date of testing | 2026-12-10 |

Limitation: k6, the app, VS Code and the browser share one PC with 7.7 GB RAM, so they compete for resources.

## 3. Tool selection
k6 was chosen because it is script-based and reproducible, supports virtual users, checks and thresholds, and prints p95/p99 and throughput without extra setup. Limitation: it has no graphical interface and does not monitor CPU or memory, so Task Manager was used for resource observations.

## 4. Workflow under test
`POST /api/auth/login` (once, in k6 `setup()`), then `GET /api/bedtime?latitude=7.19&longitude=125.46` with a JWT.

| Component | Role | Possible performance concern |
|---|---|---|
| Frontend / client | k6 simulates the client | None (k6 only) |
| Application service | FastAPI validates the JWT and computes the bedtime | Request handling under concurrency |
| Custom API | `/api/bedtime` | Combines several steps per request |
| Middleware | Not applicable (no separate middleware layer) | |
| Operational database | Neon PostgreSQL (sleep debt, profile) | New connection per request, network latency |
| External API | Open-Meteo hourly forecast | Latency, rate limits, availability |
| AI / analytics | Not used in this endpoint | |

## 5. Performance requirements (group-defined)
| Metric | Target |
|---|---|
| p95 response time | below 2,000 ms |
| HTTP error rate | below 1% |
| Business correctness checks | at least 99% |
| Expected workload | 5 virtual users |
| Recovery after stress | back to baseline behavior |

Correctness checks: HTTP 200, response has `bedtime`, `forecast.live` is true.

## 6. Test plan
| Component | Response |
|---|---|
| Test objective | Compare behavior at 1, 5 and 10 virtual users and validate one improvement |
| Selected workflow | Login, then bedtime recommendation with live forecast |
| Target endpoint | GET /api/bedtime?latitude=7.19&longitude=125.46 |
| Expected business response | 200 with `bedtime`, sleep debt and `forecast.live = true` |
| Workload justification | 5 VUs chosen by the group as a small-class demo load; 10 VUs is double that |
| Test data | Demo account with seeded synthetic data |
| External dependency mode | Live Open-Meteo, kept small to avoid flooding the free API |
| Acceptance criteria | See section 5 |
| Maximum approved workload | 10 virtual users (script rejects more) |
| Stopping conditions | Stop with Ctrl+C if errors rise or the app stops responding |
| Recovery procedure | Wait 1 minute, run a 1-VU test, compare with baseline |

## 7. Test runs
| Run | VUs | Duration | Output file |
|---|---|---|---|
| Smoke | 1 | 10 s | (screenshot) |
| Baseline | 1 | 60 s | results/baseline-results.txt |
| Expected load | 5 | 60 s | results/load-results.txt |
| Controlled stress | 10 | 60 s | results/stress-results.txt |
| Recovery | 1 | 60 s | results/recovery-results.txt |
| Retest after improvement | 10 | 60 s | results/retest-results.txt, results/retest2-results.txt |

Think time between requests: 1 second. Request timeout: 10 seconds.
