# AURA deployment guide

## Architecture

GitHub Pages hosts the built React frontend only. It does not run Python, PostgreSQL, or
background services. Deploy the FastAPI application separately and point the frontend at its
HTTPS API URL:

```text
Browser -> GitHub Pages frontend -> HTTPS -> FastAPI backend -> PostgreSQL
                                             |-> Gemini / optional Ollama
                                             |-> Fish Audio (optional)
                                             |-> Open-Meteo
```

The GitHub Pages workflow is manual so it cannot publish a frontend before an API URL is
configured. Pages sites are public by default; do not treat one as a private staging site.

## Stage 1: prepare the Render backend

The root `render.yaml` defines a **free staging web service** named `aura-api-staging`; it
does not create a database and does not automatically deploy each push. Free Render services
can spin down when idle and cold-start slowly, so this is for staging, not a production
availability guarantee.

In Render, create a Blueprint from this repository and provide the requested environment values.
Create a separate staging PostgreSQL database (for example, a separate Neon branch/database);
do not point staging at production data. The backend start command is:

```text
uvicorn main_ai:app --host 0.0.0.0 --port $PORT
```

Use the platform's required port syntax if it differs. Deploy the full `backend/` directory,
including `burnout_model.pkl`, and install `backend/requirements_ai.txt`. The model artifact
expects the pinned scikit-learn version in that requirements file.

Set these as backend-host environment variables, never as frontend variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Managed PostgreSQL connection string |
| `JWT_SECRET` | Random secret of at least 32 characters |
| `FRONTEND_ORIGINS` | Exact frontend origin, e.g. `https://OWNER.github.io` |
| `MIKU_PROVIDER` | `gemini` or `ollama` |
| `GEMINI_API_KEY` | Required for Gemini |
| `GEMINI_MODEL` | For example, `gemini-flash-lite-latest` |
| `OPENAI_API_KEY` | Optional secondary online provider when Gemini fails |
| `OPENAI_MODEL` | OpenAI model; defaults to `gpt-4o-mini` |
| `DB_POOL_MIN_SIZE`, `DB_POOL_MAX_SIZE`, `DB_POOL_TIMEOUT_SECONDS` | PostgreSQL pool sizing (defaults: 1, 10, 10 seconds); size for the database plan and total app workers |
| `RESEND_API_KEY`, `EMAIL_FROM` | Resend API key and a verified sender for verification email |
| `FISH_API_KEY`, `FISH_VOICE_ID` | Optional voice service |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Required for profile picture uploads; keep these on the backend |

Verification email uses Resend's HTTPS API on Render rather than Gmail SMTP, avoiding dependence
on outbound SMTP ports that may be restricted by the hosting plan. Verify a sender domain/address
with Resend, then set `EMAIL_FROM` to that permitted sender (for example,
`AURA <verify@your-domain.example>`). Keep the API key only in Render's backend environment.
Local development can still use the Gmail SMTP fallback configured with `SMTP_USER` and
`SMTP_APP_PASSWORD`.

In Gemini mode, provider fallback order is Gemini, OpenAI, then loopback Ollama. Ollama must be
installed and running on the backend host to provide the final local fallback. User history may
be sent to OpenAI if Gemini fails; disclose this data flow and keep both provider keys on the
backend. Verify `/api/miku/status` after deployment. Fish Audio receives text for speech
synthesis; explain these external data flows to users.

Apply the core migrations to the staging database, in numeric order:
`01_schema.sql`, `02_auth.sql`, `03_insights_columns.sql`, and `06_daily_checkin_affection.sql`
through `13_user_activity.sql`. Migration 11 adds the Cloudinary public ID alongside
the profile image URL; if profile-picture uploads already work against this database, that
migration has already been applied. Migration 12 records accounts that explicitly skip email
verification; run it before deploying code that supports the signup option. Migration 13 adds a
user-visible activity history. Apply `04_star_schema.sql`
and `05_warehouse_etl.sql` only when enabling warehouse analytics; they are not prerequisites for
the app. Take a backup before applying migrations to any database with real data.

The signup checkbox defaults to requiring verification. Users who opt out can log in immediately,
but their email remains unverified.

Configure the host's health checks:

- `/health` is a liveness check and does not contact the database.
- `/health/ready` checks PostgreSQL and returns HTTP 503 if it is unavailable.

## Stage 2: configure GitHub Pages

1. In repository **Settings → Pages**, select **GitHub Actions** as the build source.
2. Add repository variable `AURA_API_URL` with the Render service's HTTPS base URL, without a
   trailing slash. It is public configuration, not a secret.
3. Ensure the backend's `FRONTEND_ORIGINS` contains the exact site origin. For a project site,
   the origin is `https://OWNER.github.io`; do not include `/REPOSITORY/`.
4. Run **Actions → Deploy frontend to GitHub Pages → Run workflow**.

The workflow builds `frontend/` and publishes `frontend/dist/`. The Vite API URL is embedded at
build time, so update `AURA_API_URL` and rerun the workflow after changing API hosts.
The existing relative Vite base and React `HashRouter` support GitHub Pages project paths.
The workflow maps `AURA_API_URL` to `VITE_API_URL` and checks `/health/ready` before building
and publishing; no production frontend `.env` file is needed.

Do not add API keys, database URLs, SMTP passwords, or JWT secrets to GitHub Pages variables or
frontend `.env` files. Anything prefixed `VITE_` is included in browser-delivered JavaScript.

## Stage 3: verify before inviting users

- Confirm Pages can load, register, receive verification email, log in, and reach the backend.
- Test resending verification after an email-delivery failure using a pending synthetic account.
- Complete one check-in and verify Miku, weather, history, calendar, export, and account deletion.
- Confirm denied location permission does not prevent check-in and does not save coordinates.
- Check `/health/ready`, backend logs, CORS behavior, and provider status.
- Test database backup restoration and account deletion on staging.
- Run k6 only against a controlled staging service. The included script targets local HTTP and
  has a p95 threshold; do not aim it at production or an unapproved external host.
- Before release, repeat the 10-VU, 60-second run at least twice and require p95 below 2 seconds,
  zero HTTP errors, and passing response checks. The recorded retests missed the p95 target, so
  do not treat the earlier performance results as a production capacity guarantee.
- Keep synthetic demo data out of production and do not use real student data during initial
  verification.

The repository includes CI for backend tests and frontend lint/build. CI is not a substitute
for an externally hosted staging test, backups, privacy review, or monitoring.

The backend writes request logs to standard output. Configure the host to retain these logs for
a documented period, restrict access, and alert on repeated 5xx responses or readiness failures.
Request logs intentionally omit bodies, query strings, and credentials; they are not an audit
record of every user action. The Settings page also provides an authenticated, per-user activity
history covering account security, profile/preferences, exports/resets, and check-in actions.
It stores event types and timestamps only, excludes check-in values and chat content, purges
events after 90 days, and is removed with the account. Run migration 13 before deploying this
version. This lightweight product activity history is not an administrator audit trail.

The current request limiter and forecast cache are process-local. For multi-instance production,
move rate limiting and shared caching to a shared store. A bounded PostgreSQL connection pool is
now used; configure its maximum with the database plan and worker count. The recorded performance
runs predate this pool, so measure it in staging and monitor database connection saturation before
making capacity claims.
