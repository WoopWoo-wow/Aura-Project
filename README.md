# AURA backend

AURA is a student sleep and burnout-awareness app. The backend combines a FastAPI API,
PostgreSQL check-in history, a scikit-learn risk model, weather data, and an optional AI
companion called Miku.

## What is implemented

- Account registration/login with bcrypt password hashing and 24-hour JWTs. Email verification
  is enabled by default, with an explicit signup option to skip it.
- Daily check-ins, burnout-risk estimates, and a dashboard with recent history.
- What-if predictions, sleep recovery guidance, personal insights, and bedtime guidance.
- Miku's history-aware responses use the configured provider (Gemini by default, or local
  Ollama). Provider failures return an error rather than scripted advice.
- Optional Fish Audio speech synthesis. If voice is unavailable, text replies still work.
- Seven-day risk outlook using recent habits and Open-Meteo weather. If weather is
  unavailable, the outlook uses an assumed 30°C and reports that the forecast is not live.
- Dashboard header shows the current date and time, with live Open-Meteo temperature for a
  selected location or searched city. The header clock follows that place's time zone.
- Miku's longer replies are separated into short paragraphs and use the user's local time context.
- Optional star-schema analytics, loaded from the check-in history.

The burnout model is an awareness aid, not a clinical assessment. Its labels are based on
heuristic rules, and the training data is not a validated measure of real-world burnout.

## Requirements

- Python 3.11, 3.12, or 3.13
- Node.js 20.19+ or 22.12+ for the React frontend
- PostgreSQL (the project has been set up to use Neon)
- Gemini API key for the default personalized Miku provider
- Optional: Ollama for local-only analysis, and Fish Audio for voice

## Setup on Windows

From the repository root, create a Neon database and run the SQL files in order:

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

In PowerShell, set up the backend:

```powershell
cd backend
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
Copy-Item .env.example .env
```

Edit `backend/.env` and set `DATABASE_URL` and a strong `JWT_SECRET`. Add Cloudinary
credentials for profile picture uploads and optional AI settings from `.env.ai.example`:

```dotenv
DATABASE_URL=your_neon_connection_string
JWT_SECRET=a-long-random-secret
SMTP_USER=your-verification-email
SMTP_APP_PASSWORD=your-email-provider-app-password
CLOUDINARY_CLOUD_NAME=your-cloud-name
CLOUDINARY_API_KEY=your-cloudinary-api-key
CLOUDINARY_API_SECRET=your-cloudinary-api-secret
```

Keep the `.env` file private; do not commit real credentials. It can also contain optional
settings for Ollama, Gemini, Fish Audio, and the frontend origin. If you already have a
`.env`, update it rather than replacing it.

The backend needs `burnout_model.pkl` beside `main.py`. If it is not there, train or copy the
model before starting the API. From `backend/`, for example:

```powershell
python ..\csv\train_model.py
Copy-Item ..\csv\burnout_model.pkl .\burnout_model.pkl
```

For local AI responses, install Ollama, then download the configured model and start Ollama:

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

The frontend currently uses the Miku dashboard. Set `FRONTEND_ORIGINS` in `backend/.env`
to the frontend's origin if it differs from the default local Vite addresses.

## API overview

All endpoints require a valid login token except registration, login, and the liveness check.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Unauthenticated API liveness check |
| `POST /api/auth/register`, `POST /api/auth/login` | Create an account and obtain a token |
| `GET /api/me` | Return the logged-in user's profile |
| `GET /api/me/activity` | Read this user's 90-day activity history |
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
AI-generating Miku endpoints are rate-limited per user. `MIKU_RATE_LIMIT` sets the limit
(20 calls per minute by default). The frontend saves a check-in through `/api/checkin` and
then requests Miku's reaction separately through `/api/miku/react`. Personal analysis uses
all-time averages and up to 30 recent check-ins. Gemini mode tries Gemini, then OpenAI
(`gpt-4o-mini`), then loopback Ollama if a provider fails; this history may be sent to both
online providers. Select `MIKU_PROVIDER=ollama` to keep processing local.
The Settings page includes a per-account activity list for sign-ins, account changes, and
check-in actions. It stores event names and timestamps only (no check-in values, chat text,
tokens, or secrets), and entries expire after 90 days. Account deletion also deletes activity.

## Demo account

To seed synthetic demo history, run from `backend/`:

```powershell
python seed_demo.py
```

This creates/resets the `demo` account with generated data. Credentials are printed by the
script; do not use this demo account for real or deployed environments.

## Tests

From `backend/`, with the virtual environment active:

```powershell
python -m pytest tests -q
```

The complete suite includes database integration tests; use a disposable migrated database and
seed the synthetic demo account first. GitHub Actions creates its own PostgreSQL service for CI.
Tests do not require live Gemini, Fish Audio, or Open-Meteo. Ollama is not needed for tests.

## Deployment

GitHub Pages can host the React frontend, but not the FastAPI backend or PostgreSQL. The
backend must run on a separate Python host. See [docs/deployment.md](./docs/deployment.md) for
staging setup, required environment variables, and verification steps. Deployment is not
automatic until the backend host and its secrets are configured.

## Limitations

- The model learns heuristic labels derived from the training dataset; its scores do not
  establish real-world or clinical burnout accuracy.
- Check-in data is self-reported, and weather/bedtime guidance uses simplified rules.
- Each user has one saved check-in per date; saving the same date again updates that entry.
- The History and Focus tabs provide calendar editing/export, date-filtered trends, and a
  25/5-minute Pomodoro with a 15-minute long break every four completed focus sessions.

## Data and insights documentation

The project documents and implements the following Data and Insights surfaces:

- [Data dictionary](./docs/data-dictionary.md): fields, units, constraints, and sources
- [KPI definitions](./docs/kpi-definitions.md): formulas, refresh scope, and interpretation
- [Data architecture](./docs/data-architecture.md): source-to-dashboard flow and star schema
- [Data-quality report](./docs/data-quality-report.md): validation checks and evidence format
- [Privacy and security](./docs/privacy-and-security.md): collection, retention, deletion, and provider disclosure
- [Operations](./docs/operations.md): ETL, monitoring, backup, and restore procedures
- [AI evaluation](./docs/ai-evaluation.md): model metrics, limitations, and reproducibility

The analytical story is:

```text
self-reported or demo data
  -> validated check-in and Pomodoro records
  -> PostgreSQL calculations and star-schema facts
  -> user trends, KPIs, and risk predictions
  -> transparent dashboard and companion insights
```

For this category, all dashboards and model scores should be accompanied by their unit,
source, refresh state, and known limitations. Production host backup and external alerting
remain deployment responsibilities and are not implied by the repository alone.
- Daily study-goal reminders are browser/in-app notifications while the dashboard is open;
  notifications also require browser permission. Account deletion requires the current
  password and the exact confirmation text `DELETE`.
- Profile city/region is optional descriptive information, separate from the opt-in precise
  location used for local weather. History reset removes check-ins, completed focus sessions,
  and history-based dashboard totals after the current password and exact confirmation text
  `RESET HISTORY`; profile and preferences remain.
- Fish Audio is an external text-to-speech service. Avoid enabling it for personalized
  responses if sending that generated text to an external provider is not acceptable.
- Browser location is opt-in for local weather and is not saved with account data. Geolocation
  requires permission and HTTPS in deployment.
- Without a shared location, a neutral 30°C fallback is used only inside the risk model and is
  not stored as an observation. If a location's live current-weather request fails, its last
  successful reading is reused for the model and marked non-live; it is not stored as a new
  observation.
- Miku's personalized responses use Gemini by default, with OpenAI and loopback Ollama as
  provider-error fallbacks; there is no scripted response fallback. Gemini mode may send the
  user's history to Google and, if Gemini fails, OpenAI. `MIKU_PROVIDER=ollama` keeps analysis local.
- If live weather is unavailable, the outlook uses assumed weather and reports that fact.
- Performance results are documented in `docs/performance-analysis.md`; the stress p95 target
  was not consistently met.
