"""FastAPI routes for Miku. Built with dependency injection so it never imports main.py."""
from __future__ import annotations

import logging
from typing import Callable, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator

from .companion import MikuCompanion
from .llm.router import AllProvidersFailed
from .ml.predictor import CheckinData
from .security import RateLimiter
from .weather import WeatherUnavailable
from .voice.fish import VoiceError

logger = logging.getLogger("aura.ai")


class WeatherLocationIn(BaseModel):
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def require_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class MikuReactIn(WeatherLocationIn):
    sleep_duration: float = Field(ge=0, le=24)
    study_hours: float = Field(ge=0, le=24)
    screen_time: float = Field(ge=0, le=24)
    caffeine_intake: int = Field(ge=0, le=20)
    sleep_quality: int = Field(ge=1, le=10)
    speak: bool = False   # true -> response also carries Miku's voice as base64 audio


class MikuAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    speak: bool = False
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=64)


class MikuSpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=400)


class OutlookCommentIn(WeatherLocationIn):
    speak: bool = False


def build_router(companion: MikuCompanion, get_current_user: Callable,
                 get_temperature: Callable[[Optional[float], Optional[float]], Tuple[float, bool]],
                 limiter: Optional[RateLimiter] = None) -> APIRouter:
    router = APIRouter(prefix="/api/miku", tags=["miku"])
    limiter = limiter or RateLimiter()

    def limited_user(user_id: str = Depends(get_current_user)) -> str:
        """Same login check as everywhere, plus a per-user rate limit for calls that cost AI quota."""
        limiter.check(user_id)
        return user_id

    @router.get("/status")
    def status(user_id: str = Depends(get_current_user)):
        """Which brains and voice are online right now."""
        return companion.status()

    @router.get("/knowledge")
    def knowledge(user_id: str = Depends(get_current_user)):
        """The trained-model facts Miku was given (for a 'what Miku knows' panel in React)."""
        return companion.knowledge().to_dict()

    @router.get("/weather/locations")
    def weather_locations(
        q: str = Query(min_length=2, max_length=100),
        user_id: str = Depends(get_current_user),
    ):
        try:
            return companion.search_weather_locations(q)
        except WeatherUnavailable as e:
            logger.warning("weather place search failed: %s", e)
            raise HTTPException(502, "Place search is temporarily unavailable.") from e

    @router.get("/weather/current")
    def current_weather(
        latitude: float = Query(ge=-90, le=90),
        longitude: float = Query(ge=-180, le=180),
        timezone_name: str = Query("auto", alias="timezone", min_length=1, max_length=64),
        user_id: str = Depends(get_current_user),
    ):
        try:
            return companion.current_weather(latitude, longitude, timezone_name)
        except WeatherUnavailable as e:
            logger.warning("current weather request failed: %s", e)
            raise HTTPException(502, "Live weather is temporarily unavailable.") from e

    @router.post("/react")
    def react(body: MikuReactIn, user_id: str = Depends(limited_user)):
        """Check-in numbers in -> risk + recommendations + Miku's thought and spoken line out."""
        try:
            temp, weather_ok = get_temperature(body.latitude, body.longitude)
            data = CheckinData(body.sleep_duration, body.study_hours, body.screen_time,
                               body.caffeine_intake, body.sleep_quality, temp)
            out = companion.react(
                user_id,
                data,
                speak=body.speak,
                weather_live=weather_ok,
                timezone_name=body.timezone,
            ).to_dict()
            out["temperature_c"], out["weather_live"] = temp if weather_ok else None, weather_ok
            return out
        except HTTPException:
            raise
        except AllProvidersFailed as e:
            raise HTTPException(503, f"Miku's AI providers could not answer: {e}") from e
        except ValueError as e:
            logger.warning("miku returned an invalid analysis response: %s", e)
            raise HTTPException(502, "Miku's AI response did not meet the data-grounding rules. Please try again.") from e
        except Exception as e:
            logger.exception("miku react failed")
            raise HTTPException(500, "Miku could not respond. Please try again.") from e

    @router.get("/outlook")
    def outlook(latitude: Optional[float] = Query(None, ge=-90, le=90),
                longitude: Optional[float] = Query(None, ge=-180, le=180),
                timezone_name: Optional[str] = Query(None, alias="timezone", min_length=1, max_length=64),
                user_id: str = Depends(get_current_user)):
        """Look-ahead burnout risk for the next 7 days from your habits + the Open-Meteo forecast. No AI cost."""
        if (latitude is None) != (longitude is None):
            raise HTTPException(422, "latitude and longitude must be provided together")
        try:
            return companion.outlook(user_id, latitude, longitude, timezone_name).to_dict()
        except Exception as e:
            logger.exception("outlook failed")
            raise HTTPException(500, "Could not build the outlook. Please try again.") from e

    @router.post("/outlook/comment")
    def outlook_comment(body: OutlookCommentIn, user_id: str = Depends(limited_user)):
        """Miku explains the outlook using the configured AI provider, with optional voice."""
        try:
            return companion.comment_on_outlook(
                user_id, speak=body.speak, latitude=body.latitude, longitude=body.longitude,
                timezone_name=body.timezone,
            ).to_dict()
        except AllProvidersFailed as e:
            raise HTTPException(503, f"Miku's AI providers could not answer: {e}") from e
        except ValueError as e:
            logger.warning("miku returned an invalid outlook analysis: %s", e)
            raise HTTPException(502, "Miku's AI response did not meet the data-grounding rules. Please try again.") from e
        except Exception as e:
            logger.exception("outlook comment failed")
            raise HTTPException(500, "Miku could not respond. Please try again.") from e

    @router.get("/analytics/weather")
    def weather_analytics(user_id: str = Depends(get_current_user)):
        """Star schema: sleep and risk by temperature band, for everyone and for you."""
        try:
            return companion.weather_analysis(user_id)
        except Exception as e:
            logger.exception("weather analytics failed")
            raise HTTPException(500, "Could not read the analytics. Please try again.") from e

    @router.post("/ask")
    def ask(body: MikuAskIn, user_id: str = Depends(limited_user)):
        try:
            return companion.ask(
                user_id, body.question, speak=body.speak, timezone_name=body.timezone
            ).to_dict()
        except AllProvidersFailed as e:
            raise HTTPException(503, f"Miku's AI providers could not answer: {e}") from e
        except ValueError as e:
            logger.warning("miku returned an invalid answer: %s", e)
            raise HTTPException(502, "Miku's AI response was invalid. Please try again.") from e
        except Exception as e:
            logger.exception("miku ask failed")
            raise HTTPException(500, "Miku could not respond. Please try again.") from e

    @router.post("/speak")
    def speak(body: MikuSpeakIn, user_id: str = Depends(limited_user)):
        """Text in -> Miku's voice (audio bytes) out. Use as <audio src=blobURL>."""
        try:
            audio, mime = companion.synthesize(body.text)
        except VoiceError as e:
            raise HTTPException(503, f"Voice unavailable: {e}") from e
        return Response(content=audio, media_type=mime)

    return router
