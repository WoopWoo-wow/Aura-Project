# Miku AI setup (Windows)

This guide describes the current implementation. Do not copy old UI files or change the
frontend route just to enable Miku; the backend serves Miku through `main_ai:app`.
For general project setup, see `backend/README.md`.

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

Add these settings to `backend/.env` as needed. Gemini is the default for personalized
Miku analysis. In Gemini mode, user history is sent to Google's Gemini API first; if that
request fails and a loopback Ollama model is available, Miku uses it as a fallback.
Set `MIKU_PROVIDER=ollama` for local-only analysis (no Gemini fallback). Fish Audio is optional.
```
DATABASE_URL=...
JWT_SECRET=...            # 32+ characters
MIKU_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-flash-lite-latest
FISH_API_KEY=...
FISH_VOICE_ID=c78bfba49c3b47debaa5796b612f3a71
FRONTEND_ORIGINS=http://localhost:5173
```

For local-only Miku analysis, use:
```
MIKU_PROVIDER=ollama
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.2:latest
OLLAMA_TIMEOUT=120
```

Only when using Ollama, install it, pull the model, and start the service:
```powershell
ollama pull llama3.2:latest
ollama serve                   # skip if Ollama already runs
```
Then start the API with `uvicorn main_ai:app --reload` (not `main:app`).
Check http://localhost:8000/docs: you should see `/api/miku/*`.

Use `/api/miku/status` or the Miku panel in the frontend to check the selected provider
and optional voice. If the selected provider is offline, the panel shows its setup steps.
Voice requires both `FISH_API_KEY` and a valid `FISH_VOICE_ID`.

Start the frontend using the instructions in `backend/README.md`.

## What was added
| Feature | Files |
|---|---|
| Miku (Gemini or local Ollama; optional Fish Audio voice) | `aura_ai/llm/*`, `aura_ai/voice/fish.py`, `aura_ai/persona.py`, `aura_ai/companion.py` |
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
- Outlook says no live local forecast: opt in to share browser location and check connectivity
  to Open-Meteo. If unavailable, 30 C is used only as a model fallback, not a saved observation.
- Browser location requires permission and HTTPS outside localhost; coordinates remain in page
  memory and are not saved to the account.
- No voice: check `FISH_API_KEY` and `FISH_VOICE_ID`; browsers can also block autoplay.
- First Ollama reply can be slow while loading the model; the default response timeout is 120 seconds.
