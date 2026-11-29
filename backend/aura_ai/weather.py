"""Open-Meteo forecast (free, no API key). Davao City by default."""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import httpx

logger = logging.getLogger("aura.ai")
MANILA_TZ = timezone(timedelta(hours=8))  # Philippine time, no daylight saving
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
    FALLBACK_TEMP = 30.0  # same fallback value main.py uses, so the demo never crashes

    def __init__(self, latitude: float = 7.1907, longitude: float = 125.4553,
                 timezone_name: str = "Asia/Manila", cache_seconds: int = 1800, timeout: float = 6.0):
        self.latitude, self.longitude, self.tz = latitude, longitude, timezone_name
        self.cache_seconds = cache_seconds
        self.timeout = timeout
        self._cache: dict = {}
        self._lock = threading.Lock()

    def upcoming(self, days: int = 7) -> Tuple[List[DayForecast], bool]:
        with self._lock:
            hit = self._cache.get(days)
            if hit and time.time() - hit[0] < self.cache_seconds:
                return hit[1], True
        try:
            r = httpx.get(
                FORECAST_URL,
                params={
                    "latitude": self.latitude, "longitude": self.longitude, "timezone": self.tz,
                    "daily": "temperature_2m_max,temperature_2m_mean,precipitation_probability_max",
                    "forecast_days": days + 1,  # +1 because the first entry is today
                },
                timeout=self.timeout,
            )
            r.raise_for_status()
            forecasts = self.parse(r.json()["daily"], today=datetime.now(MANILA_TZ).strftime("%Y-%m-%d"))[:days]
            if not forecasts:
                raise ValueError("empty forecast")
        except Exception as e:
            logger.warning("open-meteo failed: %s", e)
            return self.fallback(days), False
        with self._lock:
            self._cache[days] = (time.time(), forecasts)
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

    def fallback(self, days: int) -> List[DayForecast]:
        start = datetime.now(MANILA_TZ).date()
        return [DayForecast((start + timedelta(days=i + 1)).isoformat(), self.FALLBACK_TEMP,
                            self.FALLBACK_TEMP, None) for i in range(days)]
