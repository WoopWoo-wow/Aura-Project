"""Tests for: weather, outlook, rate limit, CORS lock, new endpoints. No internet or database needed."""
import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from aura_ai.api import build_router
from aura_ai.companion import MikuCompanion
from aura_ai.config import AISettings
from aura_ai.llm.router import AllProvidersFailed, HybridLLM
from aura_ai.ml.knowledge import ComparisonReportParser
from aura_ai.ml.predictor import BurnoutPredictor
from aura_ai.outlook import HabitProfile, RiskForecaster
from aura_ai.persona import MikuPersona
from aura_ai.security import RateLimiter, check_jwt_secret, harden_app
from aura_ai.weather import DayForecast, OpenMeteoClient, WeatherUnavailable
from tests.test_aura_ai import ANALYSIS, FIXTURE, MODEL, FakeLLM, FakeRepo, FakeVoice, RECS, SPEECH, needs_model

START = date(2026, 11, 20)


def rows(sleeps, quality=6, study=5.0, screen=3.0, caffeine=2, risk=1):
    return [{"log_date": START + timedelta(days=i), "hours_slept": s, "sleep_quality": quality,
             "study_hours": study, "screen_time": screen, "caffeine_cups": caffeine,
             "calculated_sleep_debt": 2.0, "risk_level": risk} for i, s in reversed(list(enumerate(sleeps)))]


def week(temp, n=7):
    return [DayForecast((date(2026, 12, 1) + timedelta(days=i)).isoformat(), temp, temp - 4, 40) for i in range(n)]


class FakeWeather:
    def __init__(self, temp=33.0, live=True):
        self.temp, self.live = temp, live
        self.requested_location = None

    def upcoming(self, days=7, *, latitude=None, longitude=None, timezone_name=None):
        self.requested_location = (latitude, longitude, timezone_name)
        return week(self.temp, days), self.live


class FakeHabits:
    def __init__(self, profile):
        self.profile = profile

    def get(self, user_id):
        return self.profile


def forecaster(profile, temp=33.0, live=True):
    return RiskForecaster(BurnoutPredictor(MODEL), FakeWeather(temp, live), FakeHabits(profile))


# ---------------------------------------------------------------- weather
def test_open_meteo_parse_skips_today_and_gaps():
    daily = {"time": ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"],
             "temperature_2m_max": [31.0, 32.5, None, 33.0],
             "temperature_2m_mean": [27.0, 28.0, 28.0, 29.0],
             "precipitation_probability_max": [10, 60, 20, None]}
    out = OpenMeteoClient.parse(daily, today="2026-11-29")
    assert [d.date for d in out] == ["2026-11-30", "2026-12-02"]
    assert out[0].temp_max_c == 32.5 and out[0].rain_chance == 60 and out[1].rain_chance is None


def test_open_meteo_falls_back_and_caches(monkeypatch):
    calls = {"n": 0}

    def boom(*a, **k):
        calls["n"] += 1
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", boom)
    days, live = OpenMeteoClient().upcoming(7)
    assert live is False and len(days) == 7 and all(d.temp_max_c == 30.0 for d in days)

    good = {"daily": {"time": [(date.today() + timedelta(days=i)).isoformat() for i in range(0, 4)],
                      "temperature_2m_max": [30, 33, 34, 35], "temperature_2m_mean": [27, 28, 29, 30],
                      "precipitation_probability_max": [0, 10, 20, 30]}}

    class Resp:
        def raise_for_status(self): pass
        def json(self): return good

    monkeypatch.setattr(httpx, "get", lambda *a, **k: Resp())
    client = OpenMeteoClient()
    first, live1 = client.upcoming(3, latitude=7.1, longitude=125.6)
    monkeypatch.setattr(httpx, "get", boom)          # second call must come from cache
    second, live2 = client.upcoming(3, latitude=7.1, longitude=125.6)
    assert live1 and live2 and first == second


def test_open_meteo_searches_and_normalizes_places(monkeypatch):
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"results": [{
                "name": "Manila",
                "admin1": "Metro Manila",
                "country": "Philippines",
                "latitude": 14.6,
                "longitude": 120.98,
                "timezone": "Asia/Manila",
            }]}

    seen = []
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: (seen.append((url, kwargs)) or Response()))
    places = OpenMeteoClient().search_locations("  Manila  ")
    assert places == [{
        "name": "Manila",
        "admin1": "Metro Manila",
        "country": "Philippines",
        "latitude": 14.6,
        "longitude": 120.98,
        "timezone": "Asia/Manila",
    }]
    assert seen[0][1]["params"]["name"] == "Manila"


def test_open_meteo_current_weather_returns_live_values_and_caches(monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {
                "timezone": "Asia/Manila",
                "current": {
                    "temperature_2m": 29.6,
                    "apparent_temperature": 34.1,
                    "weather_code": 2,
                    "time": "2026-12-16T22:00",
                },
            }

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)
    client = OpenMeteoClient()
    result = client.current(14.6, 120.98, "Asia/Manila")
    cached = client.current(14.6, 120.98, "Asia/Manila")
    assert result == {
        "temperature_c": 29.6,
        "apparent_temperature_c": 34.1,
        "weather_code": 2,
        "observed_at": "2026-12-16T22:00",
        "timezone": "Asia/Manila",
        "weather_live": True,
    }
    assert cached == result and len(calls) == 1


def test_open_meteo_current_weather_surfaces_provider_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", fail)
    with pytest.raises(WeatherUnavailable, match="Live weather"):
        OpenMeteoClient().current(14.6, 120.98)


def test_open_meteo_cache_is_scoped_to_each_location(monkeypatch):
    seen = []
    today = date.today().isoformat()
    payload = {"daily": {
        "time": [today, (date.today() + timedelta(days=1)).isoformat()],
        "temperature_2m_max": [30, 31],
        "temperature_2m_mean": [27, 28],
        "precipitation_probability_max": [0, 10],
    }}

    class Response:
        def raise_for_status(self): pass
        def json(self): return payload

    def fake_get(url, *, params, timeout):
        seen.append((params["latitude"], params["longitude"]))
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)
    client = OpenMeteoClient()
    client.upcoming(1, latitude=7.1, longitude=125.6)
    client.upcoming(1, latitude=10.3, longitude=123.9)
    client.upcoming(1, latitude=7.1, longitude=125.6)
    assert seen == [(7.1, 125.6), (10.3, 123.9)]


# ---------------------------------------------------------------- habit profile
def test_profile_needs_three_full_logs_and_measures_trend():
    assert HabitProfile.from_rows(rows([7, 7])) is None
    assert HabitProfile.from_rows([{**r, "sleep_quality": None} for r in rows([7, 7, 7])]) is None
    falling = HabitProfile.from_rows(rows([8, 7.5, 7, 6.5, 6]))
    assert falling.n_logs == 5 and falling.sleep_slope_per_day == pytest.approx(-0.5, abs=0.01)
    flat = HabitProfile.from_rows(rows([7, 7, 7, 7]))
    assert flat.sleep_slope_per_day == 0


# ---------------------------------------------------------------- outlook
@needs_model
def test_outlook_locked_without_enough_data():
    o = forecaster(None).outlook("u1")
    assert o.status == "locked" and "3" in o.message and o.days == []


@needs_model
def test_bad_habits_raise_an_alert():
    p = HabitProfile.from_rows(rows([5.0] * 5, quality=3, study=8, caffeine=4, risk=0))
    o = forecaster(p, temp=33.5).outlook("u1")
    assert o.status == "ready" and len(o.days) == 7
    assert o.peak_label == "High" and o.alert is True and "High burnout risk" in o.headline


@needs_model
def test_good_habits_stay_calm():
    p = HabitProfile.from_rows(rows([8.5] * 5, quality=9, study=3, caffeine=1, risk=0))
    o = forecaster(p, temp=29.0).outlook("u1")
    assert o.peak_level == 0 and o.alert is False and "calm" in o.headline.lower()


@needs_model
def test_heat_can_raise_risk_and_is_reported():
    # found by scanning the real model: these habits are Moderate on a cool day and High on a 34 C day
    p = HabitProfile.from_rows(rows([5.6] * 5, quality=5, study=5, caffeine=1, risk=1))
    hot = forecaster(p, temp=34.0).outlook("u1")
    cool = forecaster(p, temp=27.0).outlook("u1")
    assert hot.peak_level > cool.peak_level
    assert hot.heat_days and "hot forecast" in hot.headline
    assert not cool.heat_days


@needs_model
def test_falling_sleep_adds_trend_scenario():
    p = HabitProfile.from_rows(rows([8.5, 8.0, 7.5, 7.0, 6.5], quality=7, study=4, caffeine=1, risk=0))
    o = forecaster(p, temp=30.0).outlook("u1")
    assert o.trend_applies and o.days[0].trend is not None
    assert o.days[-1].trend.sleep_hours < o.days[0].trend.sleep_hours  # sleep keeps dropping
    assert "dropping" in o.headline


@needs_model
def test_no_live_forecast_is_stated():
    p = HabitProfile.from_rows(rows([7] * 4))
    o = forecaster(p, live=False).outlook("u1")
    assert o.weather_live is False and "No live forecast" in o.headline


# ---------------------------------------------------------------- companion + API
def companion_with_outlook(profile, local, online, voice=None):
    knowledge = ComparisonReportParser().parse(FIXTURE.read_text())
    predictor = BurnoutPredictor(MODEL)
    return MikuCompanion(predictor, MikuPersona(knowledge), HybridLLM(local, online), voice, FakeRepo(),
                         forecaster=RiskForecaster(predictor, FakeWeather(33.5), FakeHabits(profile)))


BAD = HabitProfile.from_rows(rows([5.0] * 5, quality=3, study=8, caffeine=4, risk=0))


@needs_model
def test_outlook_comment_uses_local_ai_and_voice():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    gemini = FakeLLM("gemini", "online", SPEECH)
    voice = FakeVoice()
    c = companion_with_outlook(BAD, ollama, gemini, voice)
    r = c.comment_on_outlook("u1", speak=True)
    assert r.providers["insight"] == "ollama" and r.providers["speech"] == "ollama"
    assert ollama.calls == 1 and gemini.calls == 0
    assert r.audio_base64 and r.prediction["alert"] is True and len(r.recommendations) == 2
    assert voice.deliveries == [c._voice_delivery(r.prediction["peak_label"])]


@needs_model
def test_outlook_comment_fails_if_local_ai_is_down():
    gemini = FakeLLM("g", "online", ANALYSIS)
    c = companion_with_outlook(BAD, FakeLLM("o", "local", fail=True), gemini)
    with pytest.raises(AllProvidersFailed):
        c.comment_on_outlook("u1")
    assert gemini.calls == 0


@needs_model
def test_outlook_comment_rejects_invalid_ai_output_without_scripted_fallback():
    miku = companion_with_outlook(
        BAD,
        FakeLLM("ollama", "local", "not JSON"),
        FakeLLM("gemini", "online", ANALYSIS),
    )

    with pytest.raises(ValueError, match="invalid analysis"):
        miku.comment_on_outlook("u1")


@needs_model
def test_outlook_comment_when_locked_still_uses_local_ai_and_history():
    ollama = FakeLLM("ollama", "local", ANALYSIS)
    c = companion_with_outlook(None, ollama, FakeLLM("g", "online", SPEECH))
    r = c.comment_on_outlook("u1")
    assert ollama.calls == 1 and r.say and r.providers["speech"] == "ollama"


@needs_model
def test_api_outlook_endpoints_and_analytics_fallback():
    comp = companion_with_outlook(BAD, FakeLLM("o", "local", ANALYSIS), FakeLLM("g", "online", SPEECH), FakeVoice())
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1", lambda latitude=None, longitude=None: (33.0, True)))
    c = TestClient(app)
    o = c.get("/api/miku/outlook").json()
    assert o["status"] == "ready" and o["peak_label"] == "High" and len(o["days"]) == 7
    located = c.get("/api/miku/outlook?latitude=7.1&longitude=125.6&timezone=Asia%2FManila")
    assert located.status_code == 200
    assert comp.forecaster.weather.requested_location == (7.1, 125.6, "Asia/Manila")
    assert c.get("/api/miku/outlook?latitude=7.1").status_code == 422
    r = c.post("/api/miku/outlook/comment", json={"speak": True}).json()
    assert r["say"] and r["audio_base64"]
    a = c.get("/api/miku/analytics/weather").json()
    assert a["ready"] is False and "load_star.py" in a["message"]   # no warehouse configured


@needs_model
def test_api_weather_location_and_current_endpoints():
    comp = companion_with_outlook(BAD, FakeLLM("o", "local", ANALYSIS), FakeLLM("g", "online", SPEECH))
    weather = comp.forecaster.weather
    weather.search_locations = lambda query: [{
        "name": query,
        "admin1": "Metro Manila",
        "country": "Philippines",
        "latitude": 14.6,
        "longitude": 120.98,
        "timezone": "Asia/Manila",
    }]
    weather.current = lambda latitude, longitude, timezone_name: {
        "temperature_c": 29.6,
        "observed_at": "2026-12-16T22:00",
        "timezone": timezone_name,
        "weather_live": True,
    }
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1", lambda latitude=None, longitude=None: (33.0, True)))
    client = TestClient(app)

    locations = client.get("/api/miku/weather/locations?q=Manila")
    current = client.get(
        "/api/miku/weather/current?latitude=14.6&longitude=120.98&timezone=Asia%2FManila"
    )
    assert locations.status_code == 200 and locations.json()[0]["name"] == "Manila"
    assert current.status_code == 200 and current.json()["temperature_c"] == 29.6
    assert client.get("/api/miku/weather/locations?q=a").status_code == 422
    assert client.get("/api/miku/weather/current?latitude=91&longitude=120").status_code == 422


@needs_model
def test_rate_limit_returns_429_on_llm_endpoints_only():
    comp = companion_with_outlook(BAD, FakeLLM("o", "local", RECS), FakeLLM("g", "online", SPEECH))
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1",
                                    lambda latitude=None, longitude=None: (33.0, True), RateLimiter(2, 60)))
    c = TestClient(app)
    assert [c.post("/api/miku/ask", json={"question": "hi"}).status_code for _ in range(3)] == [200, 200, 429]
    assert c.get("/api/miku/outlook").status_code == 200   # free endpoints are not limited


# ---------------------------------------------------------------- security
def test_rate_limiter_window():
    rl = RateLimiter(2, 60)
    rl.check("a"); rl.check("a"); rl.check("b")
    with pytest.raises(Exception) as e:
        rl.check("a")
    assert getattr(e.value, "status_code", None) == 429


def test_harden_app_replaces_wildcard_cors():
    app = FastAPI()
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.get("/ping")
    def ping():
        return {"ok": True}

    harden_app(app, ["http://localhost:5173"])
    assert sum(m.cls is CORSMiddleware for m in app.user_middleware) == 1
    c = TestClient(app)
    ok = c.get("/ping", headers={"Origin": "http://localhost:5173"})
    evil = c.get("/ping", headers={"Origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in evil.headers
    patch = c.options(
        "/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert patch.status_code == 200
    assert "PATCH" in patch.headers.get("access-control-allow-methods", "")


def test_weak_jwt_secret_is_flagged():
    assert check_jwt_secret("changeme")
    assert check_jwt_secret("short")
    assert check_jwt_secret("x" * 48) == []


def test_settings_read_new_env(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://a.app/, https://b.app")
    monkeypatch.setenv("MIKU_RATE_LIMIT", "5")
    monkeypatch.setenv("OLLAMA_TIMEOUT", "90")
    monkeypatch.setenv("MIKU_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-flash-latest")
    s = AISettings.from_env()
    assert s.frontend_origins == ("https://a.app", "https://b.app") and s.rate_limit_per_minute == 5
    assert s.ollama_timeout == 90
    assert s.miku_provider == "gemini" and s.gemini_model == "gemini-flash-latest"


def test_settings_reject_unknown_miku_provider(monkeypatch):
    monkeypatch.setenv("MIKU_PROVIDER", "unknown")
    with pytest.raises(ValueError, match="MIKU_PROVIDER"):
        AISettings.from_env()
