# Performance tests (k6)

Performance and stress tests for the AURA `/api/bedtime` workflow.

## Requirements
- k6 installed (`k6 version`)
- Backend running: from `backend`, activate the venv and run `uvicorn main_ai:app --port 8000`
- Demo account `demo` verified and able to log in (see `backend/seed_demo.py`)
- Internet access (the endpoint calls Open-Meteo)

## Run (PowerShell, from the project root)
```
k6 run -e VUS=1  -e DURATION=60s tests\performance\performance-test.js 2>&1 | Tee-Object tests\performance\results\baseline-results.txt
k6 run -e VUS=5  -e DURATION=60s tests\performance\performance-test.js 2>&1 | Tee-Object tests\performance\results\load-results.txt
k6 run -e VUS=10 -e DURATION=60s tests\performance\performance-test.js 2>&1 | Tee-Object tests\performance\results\stress-results.txt
```
Run them one at a time and wait about a minute between runs. The script accepts local targets only and at most 10 VUs.

## Files
- `performance-test.js`: k6 script (login in setup, then GET /api/bedtime with checks and thresholds)
- `test-plan.md`: environment, targets and plan
- `results/`: raw k6 output and `performance-summary.csv`
- `evidence/screenshots/`: k6 and Task Manager screenshots
- `evidence/graphs/`: comparison graphs
- `../../docs/performance-analysis.md`: results, bottleneck analysis and conclusions
