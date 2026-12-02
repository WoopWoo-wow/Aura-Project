"""Burnout risk OUTLOOK: will risk come in the next 7 days, given the user's habits + the weather forecast?

How it works (no new model, same Random Forest):
  1. HabitProfile: the user's average sleep, quality, study, screen, coffee over their last check-ins,
     plus how fast their sleep is rising or falling per day.
  2. For each upcoming day, run the forest with those habits and that day's forecast temperature.
  3. "Steady" scenario = habits stay as they are. "Trend" scenario = sleep keeps falling at the same speed.
  4. "Weather effect" = does the forecast heat raise the result compared with a cool 28 C day?

It is a projection of current habits, NOT a prediction of what the user will do.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import date as date_cls
from typing import Dict, List, Optional

import numpy as np
import psycopg
from psycopg.rows import dict_row

from .ml.predictor import RISK_LABELS, TRAIN_RANGES, BurnoutPredictor, CheckinData
from .weather import DayForecast, WeatherSource

logger = logging.getLogger("aura.ai")

MIN_LOGS = 3                 # check-ins needed before an outlook is shown
MIN_LOGS_FOR_TREND = 4       # check-ins needed to measure a sleep trend
DECLINE_PER_DAY = -0.15      # hours/day: below this the sleep trend counts as "falling"
BASELINE_TEMP_C = 28.0       # a cool reference day, to see what the heat adds
HONEST_NOTE = ("This projects your recent habits onto the forecast. It is not a prediction of what you will "
               "do, and the model learned rules, not clinical burnout.")


def _clamp(col: str, value: float) -> float:
    low, high = TRAIN_RANGES[col]
    return float(min(max(value, low), high))


# ------------------------------------------------------------------ data
@dataclass
class HabitProfile:
    n_logs: int
    sleep: float
    quality: float
    study: float
    screen: float
    caffeine: float
    sleep_slope_per_day: float
    sleep_debt: float
    latest_risk: Optional[int]

    @classmethod
    def from_rows(cls, rows: List[dict]) -> Optional["HabitProfile"]:
        """rows: sleep_logs rows, newest first. Rows missing any check-in field are ignored."""
        need = ("hours_slept", "sleep_quality", "study_hours", "screen_time", "caffeine_cups")
        full = [r for r in rows if all(r.get(k) is not None for k in need)]
        if len(full) < MIN_LOGS:
            return None
        asc = sorted(full, key=lambda r: r["log_date"])
        mean = lambda k: float(np.mean([float(r[k]) for r in asc]))
        slope = 0.0
        if len(asc) >= MIN_LOGS_FOR_TREND:
            first = asc[0]["log_date"]
            xs = [(r["log_date"] - first).days for r in asc]
            if len(set(xs)) > 1:
                slope = float(np.polyfit(xs, [float(r["hours_slept"]) for r in asc], 1)[0])
        latest = asc[-1]
        return cls(
            n_logs=len(asc), sleep=mean("hours_slept"), quality=mean("sleep_quality"), study=mean("study_hours"),
            screen=mean("screen_time"), caffeine=mean("caffeine_cups"), sleep_slope_per_day=round(slope, 2),
            sleep_debt=float(latest.get("calculated_sleep_debt") or 0), latest_risk=latest.get("risk_level"),
        )


@dataclass
class Scenario:
    level: int
    label: str
    probabilities: Dict[str, float]
    sleep_hours: float


@dataclass
class OutlookDay:
    date: str
    weekday: str
    temp_max_c: float
    rain_chance: Optional[int]
    steady: Scenario
    trend: Optional[Scenario]
    weather_raises_risk: bool


@dataclass
class Outlook:
    status: str                       # ready | locked
    message: str
    weather_live: bool = True
    profile: Optional[dict] = None
    days: List[OutlookDay] = field(default_factory=list)
    peak_level: int = 0
    peak_label: str = "Low"
    risk_days: List[str] = field(default_factory=list)
    heat_days: List[str] = field(default_factory=list)
    trend_applies: bool = False
    alert: bool = False
    headline: str = ""
    honest_note: str = HONEST_NOTE

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ database
class HabitRepository:
    def __init__(self, database_url: str):
        self.database_url = database_url

    def get(self, user_id: str) -> Optional[HabitProfile]:
        try:
            with psycopg.connect(self.database_url, row_factory=dict_row) as conn:
                rows = conn.execute(
                    """select log_date, hours_slept, sleep_quality, study_hours, screen_time,
                              caffeine_cups, calculated_sleep_debt, risk_level
                       from sleep_logs where user_id = %s order by log_date desc limit 7""",
                    (user_id,),
                ).fetchall()
        except Exception as e:
            logger.warning("habit lookup failed: %s", e)
            return None
        return HabitProfile.from_rows(rows)


# ------------------------------------------------------------------ forecaster
class RiskForecaster:
    def __init__(self, predictor: BurnoutPredictor, weather: WeatherSource, habits: HabitRepository, days: int = 7):
        self.predictor, self.weather, self.habits, self.days = predictor, weather, habits, days

    def outlook(self, user_id: str, latitude: Optional[float] = None,
                longitude: Optional[float] = None, timezone_name: Optional[str] = None) -> Outlook:
        profile = self.habits.get(user_id)
        if profile is None:
            return Outlook("locked", f"Log at least {MIN_LOGS} full check-ins and I will look ahead for you.")
        if latitude is None or longitude is None:
            forecasts, live = self.weather.upcoming(self.days)
        else:
            forecasts, live = self.weather.upcoming(
                self.days,
                latitude=latitude,
                longitude=longitude,
                timezone_name=timezone_name,
            )
        return self.project(profile, forecasts, live)

    # pure function: easy to test without a database or the internet
    def project(self, p: HabitProfile, forecasts: List[DayForecast], live: bool) -> Outlook:
        trending_down = p.sleep_slope_per_day <= DECLINE_PER_DAY
        days: List[OutlookDay] = []
        for i, f in enumerate(forecasts):
            steady_sleep = _clamp("Sleep_Duration", p.sleep)
            steady = self._scenario(p, steady_sleep, f.temp_max_c)
            base = self._scenario(p, steady_sleep, BASELINE_TEMP_C)
            trend = None
            if trending_down:
                trend_sleep = _clamp("Sleep_Duration", p.sleep + p.sleep_slope_per_day * (i + 1))
                trend = self._scenario(p, trend_sleep, f.temp_max_c)
            days.append(OutlookDay(
                date=f.date, weekday=date_cls.fromisoformat(f.date).strftime("%A"), temp_max_c=round(f.temp_max_c, 1),
                rain_chance=f.rain_chance, steady=steady, trend=trend,
                weather_raises_risk=steady.level > base.level,
            ))

        peak = max((d.steady.level for d in days), default=0)
        trend_peak = max((d.trend.level for d in days if d.trend), default=0)
        o = Outlook(
            status="ready", message="", weather_live=live, profile=asdict(p), days=days,
            peak_level=peak, peak_label=RISK_LABELS[peak],
            risk_days=[d.weekday for d in days if d.steady.level == peak and peak > 0],
            heat_days=[d.weekday for d in days if d.weather_raises_risk],
            trend_applies=trending_down,
        )
        latest = p.latest_risk if p.latest_risk is not None else 0
        o.alert = peak == 2 or peak > latest or (trending_down and trend_peak > max(peak, latest))
        o.headline = self._headline(o, p, trend_peak)
        o.message = o.headline
        return o

    def _scenario(self, p: HabitProfile, sleep: float, temp: float) -> Scenario:
        data = CheckinData(
            sleep_duration=sleep,
            study_hours=_clamp("Study_Hours", p.study),
            screen_time=_clamp("Screen_Time", p.screen),
            caffeine_intake=_clamp("Caffeine_Intake", p.caffeine),
            sleep_quality=_clamp("Sleep_Quality", p.quality),
            temperature_c=_clamp("Temperature_C", temp),
        )
        pred = self.predictor.predict(data)
        return Scenario(pred.level, pred.label, pred.probabilities, round(sleep, 1))

    @staticmethod
    def _headline(o: Outlook, p: HabitProfile, trend_peak: int) -> str:
        if not o.days:
            return "No forecast days available."
        if o.peak_level == 0:
            text = "Looks calm: if your habits stay as they are, your burnout risk stays Low this week."
        else:
            text = f"{o.peak_label} burnout risk is possible on {_join(o.risk_days)} if your habits stay as they are."
        if o.heat_days:
            text += f" The hot forecast pushes the risk up on {_join(o.heat_days)}."
        if o.trend_applies:
            text += (f" Your sleep has been dropping about {abs(p.sleep_slope_per_day)}h per day; "
                     f"if that continues the risk could reach {RISK_LABELS[trend_peak]}.")
        if not o.weather_live:
            text += " (No live forecast, so I assumed 30 C.)"
        return text


def _join(items: List[str]) -> str:
    items = list(dict.fromkeys(items))  # keep order, drop repeats
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
