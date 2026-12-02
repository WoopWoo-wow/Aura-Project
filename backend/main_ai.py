"""Entry point that ADDS Miku to your existing API without editing main.py.

    uvicorn main_ai:app --reload

It imports the app from main.py as it is, then:
  - plugs the /api/miku/* routes into it
  - limits CORS to your frontend address (main.py allows every website)
  - warns if JWT_SECRET is weak
All your old endpoints (/api/checkin, /api/predict, ...) keep working exactly the same.
"""
import logging

import main  # your untouched main.py
from aura_ai import build_companion
from aura_ai.api import build_router
from aura_ai.config import AISettings
from aura_ai.security import RateLimiter, check_jwt_secret, harden_app

logging.basicConfig(level=logging.INFO)
settings = AISettings.from_env()

app = main.app
harden_app(app, settings.frontend_origins)
check_jwt_secret(main.JWT_SECRET)

companion = build_companion(settings, database_url=main.DATABASE_URL)
limiter = RateLimiter(settings.rate_limit_per_minute, 60)
app.include_router(build_router(companion, main.get_current_user, main.get_weather_temp, limiter))
