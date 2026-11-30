# Miku AI layer: setup (Windows)

Everything in this zip is a NEW file. Nothing in it overwrites a teammate's file.
Their `main.py`, `train_model.py`, `compare_models.py`, `client.js`, `DashboardPage.jsx` and `db/01-03*.sql` are untouched.
Only two of YOUR existing files change, by hand, and both are one-line, additive and easy to undo:
- `frontend/src/App.jsx`: one import line (step 2 below)
- `frontend/package.json`: `npm install recharts` adds one dependency line

Safety first (recommended): `git checkout -b miku` before you copy anything. To undo everything later: `git checkout main`.
If Windows asks "Replace the files in the destination?" while copying, choose **Skip**. It should never ask.

## Where files go
- `backend/...` -> your `backend/` folder (next to `main.py`)
- `db/04_star_schema.sql` -> your `db/` folder (next to `01_schema.sql`)
- `frontend/src/...` -> your `frontend/src/` folder (merge folders; no existing file shares a name)

## 1. Backend (fresh clone: `.venv` is not in GitHub, so you create it)
PowerShell, inside `backend`:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```
That creates `.venv`, installs everything, and runs `train_persona.py` if `burnout_model.pkl` is there.
(Python 3.11, 3.12 or 3.13. Check with `python --version`.)

Manual version of the same thing:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements_ai.txt
```
If PowerShell refuses to run the Activate script: `Set-ExecutionPolicy -Scope Process Bypass`, then try again.

`backend/.env` needs these (you already have the first four; Open-Meteo needs NO key):
```
DATABASE_URL=...
JWT_SECRET=...            # 32+ characters
GEMINI_API_KEY=...
FISH_API_KEY=...
FISH_VOICE_ID=c78bfba49c3b47debaa5796b612f3a71
OLLAMA_MODEL=llama3.2:latest
FRONTEND_ORIGINS=http://localhost:5173
```
Copy `burnout_model.pkl` and `model_comparison.txt` into `backend/` (or leave them in `csv/`).

Run, in this order:
```powershell
python train_persona.py        # Miku learns about your models -> miku_knowledge.json
python load_star.py            # creates + loads the star schema in Neon (safe to repeat)
ollama serve                   # skip if Ollama already runs in the tray
uvicorn main_ai:app --reload   # NOT main:app
```
Check http://localhost:8000/docs: you should see `/api/miku/*`.

## 2. Frontend
```powershell
cd frontend
npm install
npm install recharts           # new: the charts
npm run dev
```
Switch the app to the Miku page with ONE line in `frontend/src/App.jsx`. Change

```js
import DashboardPage from './pages/DashboardPage.jsx'
```
to
```js
import DashboardPage from './pages/MikuDashboardPage.jsx'
```
To go back to your teammate's page, change that line back. Nothing else needs to change.

Tabs: **Today** (check-in, risk, Miku, sleep chart) · **Outlook** (7-day risk with weather + What-if) · **Insights** (recap, patterns, recovery plan, heat and sleep from the star schema).

## What was added
| Feature | Files |
|---|---|
| Miku (Ollama + Gemini + Fish Audio) | `aura_ai/llm/*`, `aura_ai/voice/fish.py`, `aura_ai/persona.py`, `aura_ai/companion.py` |
| Burnout outlook (habits + Open-Meteo forecast + Random Forest) | `aura_ai/weather.py`, `aura_ai/outlook.py` |
| Star schema + loader + weather-band analytics | `db/04_star_schema.sql`, `load_star.py`, `aura_ai/warehouse.py` |
| Security: CORS locked to your frontend, JWT strength warning, rate limit | `aura_ai/security.py`, `main_ai.py` |
| Stratified retrain + metadata | `train_model_v2.py` |
| Charts, tabs, What-if, Insights UI | `frontend/src/...` |

### How the outlook works (for your defense)
1. Average your recent check-ins (sleep, quality, study, screen, coffee) and measure whether your sleep is rising or falling.
2. Get the 7-day forecast from Open-Meteo (daily max temperature, rain chance).
3. For each day, run the same Random Forest with your habits and that day's temperature.
4. "Steady" = habits stay the same. "Trend" = sleep keeps dropping at the same speed (only when it has been falling).
5. "Heat raises risk" = the forest gives a higher level at that day's temperature than at a cool 28 C.
It projects your habits; it does not predict what you will do. The model learned rules, not clinical burnout.

## Optional: use the stratified model
```powershell
python train_model_v2.py       # writes burnout_model_v2.pkl + burnout_model_v2.meta.json
```
Then add `BURNOUT_MODEL_PATH=burnout_model_v2.pkl` to `.env` and run `python train_persona.py` again.

## Security checklist
- Append `GITIGNORE_ADD.txt` to your `.gitignore` (keeps `.env` and `.venv` out of GitHub).
- If your `.env` was ever pushed to GitHub, rotate the keys (new JWT secret, Gemini key, Fish key, Neon password).
- Deployed later? Add your site to `FRONTEND_ORIGINS`.
- Make a strong secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`

## Endpoints (all need the login token)
`POST /api/miku/react` · `POST /api/miku/ask` · `POST /api/miku/speak` · `GET /api/miku/outlook` ·
`POST /api/miku/outlook/comment` · `GET /api/miku/analytics/weather` · `GET /api/miku/knowledge` · `GET /api/miku/status`
Calls that use AI quota are limited to 20 per user per minute (`MIKU_RATE_LIMIT`).

## Tests (no internet, Ollama, Gemini or database needed)
`python -m pytest tests -q`   (set `BURNOUT_MODEL_PATH` if the .pkl is not in `backend/`)

## Troubleshooting
- "Miku is not installed on this backend": you started `main:app`; use `main_ai:app`.
- Browser says CORS error: your frontend runs on another port; put it in `FRONTEND_ORIGINS`.
- Analytics says "Star schema is not installed": run `python load_star.py`.
- Outlook says "assumed 30 C": Open-Meteo could not be reached; check your internet.
- No voice: check `FISH_API_KEY`, then press **Tap to hear Miku** (browsers can block autoplay).
- First Ollama reply is slow: it is loading the model into memory.
