# AURA Data Architecture

## Data flow

```text
User input / Pomodoro / profile
        |
        v
Pydantic API validation
        |
        v
PostgreSQL application tables
  users, sleep_logs, focus_sessions, user_activity_events
        |
        v
Triggers and application calculations
  sleep debt, mood state, affection points, risk level
        |
        v
Star-schema transformation
  dim_date, dim_user, dim_weather_band, fact_daily_checkin
        |
        v
API summaries and analytics
  dashboard, history, trends, insights, weather analytics
        |
        v
React dashboard and optional Miku insight
```

## Operational zones

### Application database

- PostgreSQL, designed for Neon in deployment
- One `sleep_logs` row per user and date
- Foreign keys cascade account deletion from child user data
- Database pool configuration and request timeouts are controlled through environment
  variables

### Raw and source data

- User-entered check-ins
- Profile and preference data
- Pomodoro/focus sessions
- Activity event metadata
- Optional live weather from Open-Meteo
- A 500-row CSV used for model experimentation and evaluation

Live and simulated sources must not be presented as equivalent evidence. The student
sleep CSV and demo account are synthetic or experimental sources; saved production
check-ins are self-reported.

### Transformations

- PostgreSQL triggers calculate seven-day sleep debt and companion state.
- The API predicts risk and stores the resulting class.
- The star-schema ETL loads facts and dimensions and supports repeat-safe upserts.
- The optional weather lookup adds current temperature to the check-in.
- Personal insights calculate averages and differences from recent or all-time rows.

## Star schema

- **Dimension:** `dim_date`
- **Dimension:** `dim_user` (target-sleep band and worst habit)
- **Dimension:** `dim_weather_band`
- **Fact:** `fact_daily_checkin`
- **Source:** `sleep_logs`

The fact uses `sleep_id` as a unique source-key reference so repeated loads update rather
than duplicate fact records.

## ETL process

The star schema can be loaded from `backend/`:

```powershell
python load_star.py
```

The loader applies `db/04_star_schema.sql` and then `db/05_warehouse_etl.sql`. The ETL:

1. Adds or refreshes dimensions.
2. Reads eligible `sleep_logs`.
3. Rejects rows with no `risk_level`.
4. Resolves date, user segment, and weather dimensions.
5. Upserts each fact using `sleep_id`.
6. Writes success or failure details to `etl_run_log`.

Run `SELECT run_etl();` for a logged ETL execution after the schema is installed.

## Scheduling status

No external scheduler is currently configured in the repository. The ETL is repeat-safe
and currently runs manually or when invoked for analytics setup. A deployed schedule
should be responsible for a nightly run and failed-run notification.

## Failure handling

- `run_etl()` records running, success, or failed status.
- Rejected fact rows are those without `risk_level`.
- Rows that change after the last successful run are eligible for incremental reload.
- API database failures return a 503 response.
- A pool timeout is converted to a database-unavailable response.

## Data freshness

Application check-ins are available immediately after a successful database commit.
Star-schema facts are only as fresh as the latest ETL run. Future analytics and dashboards
must show the latest ETL timestamp or label warehouse-derived figures as not live.
