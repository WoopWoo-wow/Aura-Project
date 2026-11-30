"""Reads the user's own history from Neon so insights are personal (read-only)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger("aura.ai")


def affection_tier(points: int) -> str:
    """Same thresholds as affection_tier() in main.py."""
    if points <= 4:
        return "cold"
    if points <= 14:
        return "neutral"
    return "warm"


@dataclass
class UserContext:
    name: str = "friend"
    target_sleep_hours: float = 8.0
    worst_habit: str = "all-nighters"
    affection_points: int = 0
    mood_state: str = "neutral"
    sleep_debt: float = 0.0
    recent_logs: List[dict] = field(default_factory=list)

    @property
    def tier(self) -> str:
        return affection_tier(self.affection_points)

    def history_summary(self) -> str:
        if not self.recent_logs:
            return "No earlier check-ins."
        rows = [
            f"{r['log_date']}: {r['hours_slept']}h sleep, quality {r['sleep_quality']}, "
            f"{r['caffeine_cups']} coffees, risk {r['risk_level']}"
            for r in self.recent_logs
        ]
        return "Recent check-ins (newest first):\n" + "\n".join(rows)


class UserContextRepository:
    def __init__(self, database_url: str):
        self.database_url = database_url

    def get(self, user_id: str) -> UserContext:
        """Never raises: if the database is unreachable Miku still answers with defaults."""
        try:
            with psycopg.connect(self.database_url, row_factory=dict_row) as conn:
                u = conn.execute(
                    """select username, display_name, target_sleep_hours, worst_habit,
                              affection_points, current_mood_state
                       from users where user_id = %s""", (user_id,)).fetchone()
                logs = conn.execute(
                    """select log_date, hours_slept, sleep_quality, caffeine_cups,
                              risk_level, calculated_sleep_debt
                       from sleep_logs where user_id = %s
                       order by log_date desc limit 7""", (user_id,)).fetchall()
        except Exception as e:
            logger.warning("context lookup failed: %s", e)
            return UserContext()
        if not u:
            return UserContext()
        debt = float(logs[0]["calculated_sleep_debt"] or 0) if logs else 0.0
        return UserContext(
            name=u["display_name"] or u["username"],
            target_sleep_hours=float(u["target_sleep_hours"]),
            worst_habit=u["worst_habit"] or "all-nighters",
            affection_points=int(u["affection_points"]),
            mood_state=u["current_mood_state"],
            sleep_debt=debt,
            recent_logs=[{**r, "hours_slept": float(r["hours_slept"]), "log_date": r["log_date"].isoformat()}
                         for r in logs],
        )
