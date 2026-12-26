# AURA backend

AURA is a student sleep and burnout-awareness app. The backend combines a FastAPI API,
PostgreSQL check-in history, a scikit-learn risk model, weather data, and the Miku AI companion.

## What is implemented

- Account registration/login with bcrypt password hashing and 24-hour JWTs.
- Email verification is enabled by default; users may explicitly skip it at signup, in which
  case their email remains unverified.
- One saved check-in per user per date, calendar-month history, CSV export, and risk estimates.
- A private, metadata-only account activity history with 90-day retention.
- What-if predictions, sleep recovery guidance, personal insights, and bedtime guidance.
- Miku's personalized analysis uses Gemini by default, with OpenAI and loopback Ollama as
  fallbacks, or Ollama-only mode for local processing. Her context includes all-time averages
  and up to 30 recent check-ins; online providers may receive this history.
- Recommendations aim to give a few distinct, actionable ideas grounded in the check-in,
  varying across relevant sleep, screen, caffeine, and study habits instead of repeating
  generic bedtime advice.
- Miku rejects repeated-pattern claims without three dated records and recommendations that
  introduce unsupported time limits or screen-time thresholds.
- Optional Fish Audio speech synthesis. If voice is unavailable, text replies still work.
- Seven-day risk outlook using recent habits and Open-Meteo weather. If weather is
  unavailable, the outlook uses an assumed 30°C and reports that the forecast is not live.
- The dashboard can search locations and show live current weather alongside the date and
  time in the selected location's time zone. This uses Open-Meteo and needs no API key.
- Miku's longer replies are formatted in short paragraphs and receive the user's local time
  context so time-of-day references can be accurate.
- Optional star-schema analytics, loaded from the check-in history.

The burnout model is an awareness aid, not a clinical assessment. Its labels are based on
heuristic rules, and the training data is not a validated measure of real-world burnout.

## Requirements

- Python 3.11, 3.12, or 3.13
- Node.js 20.19+ or 22.12+ for the React frontend
- PostgreSQL (the project has been set up to use Neon)
- Gemini API key for the default Miku provider
- Optional: Ollama for local-only analysis, plus Fish Audio key and voice ID

## Setup on Windows

From the repository root, create a Neon database and run the core SQL migrations in order:

1. `db/01_schema.sql`
2. `db/02_auth.sql`
3. `db/03_insights_columns.sql`
4. `db/06_daily_checkin_affection.sql` (also apply to existing databases)
5. `db/07_email_verification.sql` (also apply to existing databases)
6. `db/08_productivity_features.sql` (also apply to existing databases)
7. `db/09_profile_customization.sql` (also apply to existing databases)
8. `db/10_companion_actions.sql` (also apply to existing databases)
9. `db/11_profile_picture_cloudinary.sql` (also apply to existing databases)
10. `db/12_optional_email_verification.sql` (also apply to existing databases)
11. `db/13_user_activity.sql` (also apply to existing databases)

`db/04_star_schema.sql` and `db/05_warehouse_etl.sql` are optional; run them only when enabling
warehouse analytics. If profile picture uploads already save their Cloudinary URL in this Neon
database, migration 11 has already been applied.

In PowerShell, set up the backend:

```powershell
cd backend
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
Copy-Item .env.example .env
```

Edit `backend/.env` and set `DATABASE_URL` and a strong `JWT_SECRET`. For deployed email,
configure a Resend API key and verified sender; local development can use Gmail SMTP instead.
Add Cloudinary credentials for profile picture uploads and AI settings from `.env.ai.example`
as needed:

```dotenv
DATABASE_URL=your_neon_connection_string
JWT_SECRET=a-long-random-secret
# Recommended for deployed verification email delivery:
RESEND_API_KEY=your-resend-api-key
EMAIL_FROM=AURA <verify@your-domain.example>
# Local Gmail fallback:
SMTP_USER=your-verification-email
SMTP_APP_PASSWORD=your-email-provider-app-password
CLOUDINARY_CLOUD_NAME=your-cloud-name
CLOUDINARY_API_KEY=your-cloudinary-api-key
CLOUDINARY_API_SECRET=your-cloudinary-api-secret
```

Keep the `.env` file private; do not commit real credentials. It can also contain optional
settings for Ollama, Gemini, Fish Audio, and the frontend origin. If you already have a
`.env`, update it rather than replacing it.
The Render deployment uses Resend's HTTPS API for verification emails; configure
`RESEND_API_KEY` and a sender allowed by your Resend account as `EMAIL_FROM`. Gmail SMTP remains
available for local development but may not work from a free hosted service.
Existing Base64 profile pictures are preserved until the user next saves their profile; that
save uploads the picture to Cloudinary and replaces the database value with its secure URL.
New selections are uploaded immediately. The Cloudinary API secret must never be exposed to
the frontend.

The backend needs `burnout_model.pkl` beside `main.py`. If it is not there, train or copy the
model before starting the API. From `backend/`, for example:

```powershell
python ..\csv\train_model.py
Copy-Item ..\csv\burnout_model.pkl .\burnout_model.pkl
```

Set `MIKU_PROVIDER=gemini` (the default) to send personalized analysis to Gemini first, then
OpenAI (`gpt-4o-mini`) if Gemini fails, and finally an available loopback Ollama model. Set
`MIKU_PROVIDER=ollama` to keep analysis on a loopback Ollama service with no Gemini fallback.
In Gemini mode, the user's check-in history may be sent to Google's Gemini API and OpenAI's API
if Gemini fails; keep both API keys on the backend and disclose these data flows to users. Configure
`OPENAI_API_KEY` and `OPENAI_MODEL=gpt-4o-mini` in `backend/.env`. For Ollama mode, install Ollama,
pull the configured model, and start it locally:

```powershell
ollama pull llama3.2:latest
ollama serve
```

In another backend terminal, activate the virtual environment and start the app:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn main_ai:app --reload
```

Use `main_ai:app` for the current frontend and Miku routes. It includes the existing API
and adds `/api/miku/*`. The older `main:app` entry point does not include Miku.

The dashboard's weekly recap and saved plans/experiments use `/api/insights` and
`/api/companion/actions`. Apply migration 10 before using those features.

Open <http://127.0.0.1:8000/docs> for interactive API documentation.

### Optional star-schema analytics

After the database setup above, run this once from `backend/`:

```powershell
python load_star.py
```

It installs/refreshes the star schema using `db/04_star_schema.sql`. The weather analytics
endpoint reports that the schema is not installed until this step has completed.

## Frontend

Configure `frontend/.env`:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
```

Then run:

```powershell
cd frontend
npm install
npm run dev
```

The frontend currently uses the Miku dashboard. For Gemini mode, set `MIKU_PROVIDER=gemini`,
`GEMINI_API_KEY`, `GEMINI_MODEL=gemini-flash-lite-latest`, `OPENAI_API_KEY`, and
`OPENAI_MODEL=gpt-4o-mini` in `backend/.env`. OpenAI is used only when Gemini fails. Set
`FRONTEND_ORIGINS` to the frontend's origin if it differs from the default local Vite addresses.
Fish Audio voice requires both `FISH_API_KEY` and `FISH_VOICE_ID`; `/api/miku/status` reports
whether both are configured. Fish Audio is an external voice service, so avoid sending
personalized text to it unless that data transfer is acceptable for your deployment. The
default `FISH_MODEL=s3-pro` supports expressive delivery cues; existing deployments can set
`FISH_MODEL=s3-pro` in `backend/.env` to use them.

## Deployment

GitHub Pages hosts only the static frontend; the API needs a separate Python host and managed
PostgreSQL database. Follow [the deployment guide](../docs/deployment.md) for the staging
workflow, environment variables, health checks, and pre-release verification.

## API overview

All endpoints require a valid login token except registration, login, email verification,
verification resend, and health checks.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Unauthenticated API liveness check |
| `GET /health/ready` | Unauthenticated readiness check (includes database connectivity) |
| `POST /api/auth/register`, `POST /api/auth/login` | Create an account and obtain a token |
| `POST /api/auth/verify` | Verify a new account's email and obtain a token |
| `POST /api/auth/resend-verification` | Request a fresh email code for a pending account |
| `GET /api/me` | Return the logged-in user's profile |
| `GET /api/me/activity` | Read the authenticated user's metadata-only activity history |
| `PATCH /api/me` | Save study-goal and reminder preferences |
| `PATCH /api/me/profile` | Save profile name, nickname, picture, and city/region |
| `POST /api/history/reset` | Permanently clear personal check-in and focus history after password confirmation |
| `DELETE /api/me` | Permanently delete the account after password and typed confirmation |
| `GET /api/dashboard` | Today's status and recent check-ins |
| `GET /api/calendar?year=2026&month=12` | This user's check-ins for a calendar month |
| `GET /api/history/export` | Download this user's check-in history as CSV |
| `GET /api/history/trends?from_date=2026-01-01&to_date=2026-01-31` | Read date-filtered personal trends |
| `PATCH /api/checkin/{log_date}` | Edit an existing check-in without changing its saved weather |
| `DELETE /api/checkin/{log_date}` | Delete one dated check-in |
| `POST /api/checkin` | Save or update that date's check-in and return risk details |
| `GET, POST /api/focus-sessions` | List or save completed focus sessions |
| `POST /api/predict` | Estimate risk without saving a check-in |
| `POST /api/whatif` | Estimate risk for changed inputs |
| `GET /api/recovery` | Sleep recovery guidance |
| `GET /api/insights` | Personal recap and patterns |
| `GET /api/bedtime` | Bedtime recommendation |
| `POST /api/sleep` | Legacy, smaller sleep-log endpoint |
| `POST /api/miku/react` | Generate Miku's check-in response |
| `POST /api/miku/ask` | Ask Miku a question |
| `POST /api/miku/speak` | Convert supplied text to audio |
| `GET /api/miku/outlook` | Build a seven-day risk outlook |
| `GET /api/miku/weather/locations?q=Manila` | Search for places to show current weather |
| `GET /api/miku/weather/current?latitude=14.6&longitude=120.98` | Read live current weather for a location |
| `POST /api/miku/outlook/comment` | Get Miku's explanation of the outlook |
| `GET /api/miku/analytics/weather` | Read weather-band analytics |
| `GET /api/miku/knowledge` | Read the model facts supplied to Miku |
| `GET /api/miku/status` | Check AI, voice, and model status |

Login is limited to 10 failed attempts per client IP in a 15-minute window. The limiter is
in-memory and applies per backend process. Check-in endpoints reject future `log_date` values.
HTTP request logs include a generated request ID, method, path, status, and elapsed time; request
bodies, query strings, and credentials are not logged. The host must retain and monitor stdout
logs. These operational logs are not a persistent user-facing audit history.
If registration succeeds but SMTP delivery fails, the pending account remains and can request
a new verification code from the registration screen. Resend requests are limited per client IP.
AI-generating Miku endpoints are rate-limited per user. `MIKU_RATE_LIMIT` sets the limit
(20 calls per minute by default). The frontend saves a check-in through `/api/checkin` and
then requests Miku's configured-AI reaction separately through `/api/miku/react`. The database's
`(user_id, log_date)` uniqueness rule makes repeat submissions update that day's row rather
than create duplicate daily records; affection points are adjusted only when that day's
healthy/unhealthy status changes. The calendar adapter in `frontend/src/api/calendar.js`
exposes month retrieval, dated saves, history export, and bedtime guidance for the UI.
The dashboard's History and Focus tabs provide calendar editing/export, date-filtered trends,
and a 25/5-minute Pomodoro with a 15-minute long break every four completed focus sessions.
Study-goal reminders are browser/in-app notifications while the dashboard is open; browser
notifications also require permission. History reset removes check-ins, completed focus sessions,
and history-based dashboard totals after the current password and exact confirmation text
`RESET HISTORY`; the profile and preferences remain. Account deletion requires the current
password and the exact confirmation text `DELETE`. Check-in edits and deletions recalculate later
rolling sleep debt and mood values.

## Demo account

To seed synthetic demo history, run from `backend/`:

```powershell
python seed_demo.py
```

This creates/resets the `demo` account with generated data. Credentials are printed by the
script; do not use this demo account for real or deployed environments.

## Tests

From `backend/`, with the virtual environment active. The complete suite includes database
integration tests; use a disposable migrated database and seed the synthetic demo account first.
The GitHub Actions workflow creates its own PostgreSQL service, applies migrations, and seeds it.

```powershell
python -m pytest tests -q
```

The tests do not require live Gemini, Fish Audio, or Open-Meteo. Ollama is not needed for tests.

## Limitations

- The model learns heuristic labels derived from the training dataset; its scores do not
  establish real-world or clinical burnout accuracy.
- Check-in data is self-reported, and weather/bedtime guidance uses simplified rules.
- Browser location is opt-in per check-in and used only for that session's weather requests;
  precise coordinates are not stored. Geolocation requires permission and HTTPS in deployment.
- If no location is shared, a neutral 30°C value is used only inside the risk model; it is not
  saved as an observation. If a location's live current-weather request fails, its last
  successful reading is reused for the model and marked non-live; it is not saved as a new
  observation.
- Miku uses the configured Gemini provider by default, or local Ollama when selected; there
  is no scripted response fallback.
- If live weather is unavailable, the outlook reports that fact and labels model fallbacks clearly.
- Reminders are not push notifications and cannot fire while the dashboard is closed.
- Public deployment is not configured. Before deployment, set restrictive frontend origins,
  protect secrets, and review the security and privacy setup.
