"""Open-Meteo forecast (free, no API key). Uses configured or per-request coordinates."""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

logger = logging.getLogger("aura.ai")
UTC = timezone.utc
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class DayForecast:
    date: str                      # YYYY-MM-DD
    temp_max_c: float              # hottest hour of the day
    temp_mean_c: float
    rain_chance: Optional[int]     # percent, may be missing


class WeatherSource(ABC):
    @abstractmethod
    def upcoming(self, days: int = 7) -> Tuple[List[DayForecast], bool]:
        """Next `days` days starting TOMORROW. Returns (forecasts, live). live=False means a fallback."""


class OpenMeteoClient(WeatherSource):
    FALLBACK_TEMP = 30.0

    def __init__(self, latitude: Optional[float] = None, longitude: Optional[float] = None,
                 timezone_name: str = "auto", cache_seconds: int = 1800, timeout: float = 6.0):
        self.latitude, self.longitude, self.tz = latitude, longitude, timezone_name
        self.cache_seconds = cache_seconds
        self.timeout = timeout
        self._cache: dict = {}
        self._lock = threading.Lock()

    def upcoming(self, days: int = 7, *, latitude: Optional[float] = None,
                 longitude: Optional[float] = None, timezone_name: Optional[str] = None) -> Tuple[List[DayForecast], bool]:
        lat = self.latitude if latitude is None else latitude
        lon = self.longitude if longitude is None else longitude
        tz = timezone_name or self.tz
        if lat is None or lon is None:
            return self.fallback(days, tz), False
        cache_key = (days, lat, lon, tz)
        with self._lock:
            hit = self._cache.get(cache_key)
            if hit and time.time() - hit[0] < self.cache_seconds:
                return hit[1], True
        try:
            r = httpx.get(
                FORECAST_URL,
                params={
                    "latitude": lat, "longitude": lon, "timezone": tz,
                    "daily": "temperature_2m_max,temperature_2m_mean,precipitation_probability_max",
                    "forecast_days": days + 1,  # +1 because the first entry is today
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
            daily = r.json()["daily"]
            forecasts = self.parse(daily, today=daily["time"][0])[:days]
            if not forecasts:
                raise ValueError("empty forecast")
        except Exception as e:
            logger.warning("open-meteo failed: %s", e)
            return self.fallback(days, tz), False
        with self._lock:
            self._cache[cache_key] = (time.time(), forecasts)
        return forecasts, True

    @staticmethod
    def parse(daily: dict, today: str) -> List[DayForecast]:
        out = []
        rain = daily.get("precipitation_probability_max") or [None] * len(daily["time"])
        for date, tmax, tmean, p in zip(daily["time"], daily["temperature_2m_max"],
                                        daily["temperature_2m_mean"], rain):
            if date <= today or tmax is None or tmean is None:
                continue  # skip today (already measured by the check-in) and gaps
            out.append(DayForecast(date, float(tmax), float(tmean), None if p is None else int(p)))
        return out

    def fallback(self, days: int, timezone_name: str = "UTC") -> List[DayForecast]:
        try:
            local_tz = ZoneInfo(timezone_name) if timezone_name != "auto" else UTC
        except ZoneInfoNotFoundError:
            logger.warning("unknown weather timezone; using UTC for fallback forecast dates")
            local_tz = UTC
        start = datetime.now(local_tz).date()
        return [DayForecast((start + timedelta(days=i + 1)).isoformat(), self.FALLBACK_TEMP,
                            self.FALLBACK_TEMP, None) for i in range(days)]
