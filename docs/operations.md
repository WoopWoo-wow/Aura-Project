# AURA Operations and Monitoring

## Database setup

Apply SQL migrations in the repository order documented in the root README. Migrate a
disposable database before testing a change. Production migrations should be reviewed,
backed up, and applied once.

## Star-schema load

From `backend/`:

```powershell
python load_star.py
```

After the schema and ETL functions are installed:

```sql
SELECT run_etl();
SELECT * FROM etl_run_log ORDER BY run_id DESC LIMIT 20;
SELECT * FROM v_etl_quality_checks;
```

## Health monitoring

Monitor:

| Signal | Source | Current behavior |
|---|---|---|
| API availability | `/health` | Liveness endpoint |
| Database availability | FastAPI database error handler | 503 response |
| Database pool exhaustion | Pool timeout handler | 503 response |
| Request latency | `request_complete` log | Duration in milliseconds |
| Request failures | `request_failed` log | Logged with request ID |
| AI provider status | `/api/miku/status` | Reports provider/voice/model state |
| ETL result | `etl_run_log` | Running, success, or failed |
| Bad warehouse rows | `v_etl_quality_checks` | Bad row count per check |
| Activity retention | Retention worker | Purges records older than 90 days |

The repository currently has application logs and ETL logs. External uptime, alerting,
dashboards, and log aggregation are deployment-dependent.

## Model monitoring

At every model replacement or retraining:

1. Reproduce `csv/evaluate_model.py`.
2. Compare accuracy, macro F1, per-class metrics, and confusion matrix.
3. Verify the model feature names and `n_estimators`.
4. Copy or deploy the artifact only after the expected metrics are reviewed.
5. Record model artifact hash, training date, dataset version, and evaluation date.

Prediction drift and real-world outcome monitoring are not currently implemented because
the project has no validated real burnout outcome label.

## Backups

Neon/PostgreSQL backup behavior depends on the selected database host. The deployment
operator should document:

- Backup schedule
- Retention period
- Encryption and access control
- Point-in-time recovery capability
- Restore owner and approval process
- Last restore-test date
- Recovery time objective
- Recovery point objective

Before a migration or ETL change, export or snapshot the database if the host supports it.
The project also exposes account history reset and personal CSV export, but these are not
substitutes for a full database backup.

## Restore procedure

1. Stop application writes or place the backend in maintenance mode.
2. Create a database snapshot of the current state.
3. Restore the selected backup to a separate recovery database.
4. Verify table counts and migration order.
5. Run read-only smoke queries for users and recent check-ins.
6. Run a disposable test account through login and dashboard operations.
7. Promote the restored database and update `DATABASE_URL` only after validation.
8. Record the restore result, timestamp, operator, and missing or changed data.

## Operational runbooks

### Database unavailable

- Check `/health` and database host status.
- Verify `DATABASE_URL`, network access, and pool settings.
- Review request and pool timeout logs.
- Restart the backend process only after the database is reachable.

### ETL failure

- Read the latest `etl_run_log`.
- Check quality view failures.
- Fix or quarantine invalid source rows.
- Run `run_etl()` again.
- Confirm that fact rows match the latest source state.

### AI provider failure

- Check `/api/miku/status`.
- Verify provider key and network access.
- The system may fall back from Gemini to OpenAI and then loopback Ollama.
- If none are available, API routes report provider failure rather than invented replies.
