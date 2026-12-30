# AURA Data Quality Report

## Automated database checks

The warehouse SQL includes `v_etl_quality_checks` for:

- `hours_slept` outside 0–24
- `sleep_quality` outside 1–10
- `study_hours` or `screen_time` outside 0–24
- Negative caffeine cups
- Temperature outside 10–45 °C
- Missing risk level
- Future check-in dates
- Orphan `sleep_logs` users
- Missing source fields

Inspect results with:

```sql
SELECT * FROM v_etl_quality_checks;
SELECT * FROM etl_run_log ORDER BY run_id DESC LIMIT 20;
```

Expected evidence: every `bad_rows` value is zero before a successful star-schema load.

## Application validation

The API Pydantic models enforce:

- Sleep duration: 0–24
- Study and screen time: 0–24
- Caffeine: 0–20
- Sleep quality: 1–10
- Future `log_date`: rejected
- One saved check-in per user/date

The database also enforces key ranges and foreign-key relationships.

## Recommended report format

Run the SQL checks in a disposable or production database and record:

| Check | Bad row count | Result |
|---|---:|---|
| Sleep duration outside 0–24 |  | Pass/Fail |
| Sleep quality outside 1–10 |  | Pass/Fail |
| Study/screen outside 0–24 |  | Pass/Fail |
| Caffeine below zero |  | Pass/Fail |
| Temperature outside 10–45 °C |  | Pass/Fail |
| Missing risk level |  | Pass/Fail |
| Duplicate user/date check-ins |  | Pass/Fail |
| Future check-in dates |  | Pass/Fail |
| Orphan user or source-key records |  | Pass/Fail |
| Star fact missing its source `sleep_id` |  | Pass/Fail |

## Duplicate and reference checks

The `UNIQUE (user_id, log_date)` constraint prevents duplicate application check-ins.
Use this query to verify orphan application records:

```sql
SELECT sl.*
FROM sleep_logs sl
LEFT JOIN users u ON u.user_id = sl.user_id
WHERE u.user_id IS NULL;
```

Use this query to identify future dates:

```sql
SELECT *
FROM sleep_logs
WHERE log_date > current_date;
```

Use this query to compare fact rows with source rows:

```sql
SELECT sl.sleep_id
FROM sleep_logs sl
LEFT JOIN fact_daily_checkin f ON f.sleep_id = sl.sleep_id
WHERE f.sleep_id IS NULL
  AND sl.risk_level IS NOT NULL;
```

## Current evidence status

- Database range constraints: implemented
- ETL quality view: implemented
- ETL run logging: implemented
- API input validation: implemented
- Automated unit/integration data-quality tests: partially implemented
- Production row counts and pass/fail results: environment-dependent and should be recorded
  at evaluation time
- External-scheduler monitoring: not implemented
