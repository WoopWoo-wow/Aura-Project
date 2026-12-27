"""Reads the user's own history from Neon so insights are personal (read-only)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List

import psycopg
from psycopg.rows import dict_row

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
    history_stats: Dict[str, object] = field(default_factory=dict)
    recent_logs: List[dict] = field(default_factory=list)

    @property
    def tier(self) -> str:
        return affection_tier(self.affection_points)

    def history_summary(self) -> str:
        lines = []
        if not self.history_stats.get("count") and not self.recent_logs:
            lines.append("No earlier check-ins.")
        if self.history_stats.get("count"):
            stats = self.history_stats
            lines.append(
                f"All-time history ({stats['count']} check-ins): average sleep "
                f"{stats['avg_sleep']}h, quality {stats['avg_quality']}/10, "
                f"study {stats['avg_study']}h, screen time {stats['avg_screen']}h, "
                f"caffeine {stats['avg_caffeine']} cups, risk score {stats['avg_risk']}."
            )
        if self.recent_logs:
            rows = [
                f"{r['log_date']}: sleep {r['hours_slept']}h, quality {r['sleep_quality']}, "
                f"study {r['study_hours']}h, screen {r['screen_time']}h, "
                f"coffee {r['caffeine_cups']}, risk {r['risk_level']}"
                for r in self.recent_logs
            ]
            lines.append("Recent check-ins (newest first, up to 30):\n" + "\n".join(rows))
        logs_by_date = {str(r["log_date"]): r for r in self.recent_logs}
        today = date.today()

        def range_summary(days: int) -> str:
            dates = [today - timedelta(days=offset) for offset in range(days)]
            logged = [d for d in dates if d.isoformat() in logs_by_date]
            sleeps = [float(logs_by_date[d.isoformat()]["hours_slept"]) for d in logged]
            average = f"{sum(sleeps) / len(sleeps):.1f}" if sleeps else "none"
            day_details = []
            for d in dates:
                row = logs_by_date.get(d.isoformat())
                if row:
                    day_details.append(f"{d.isoformat()} logged: sleep {row['hours_slept']}h")
                else:
                    day_details.append(f"{d.isoformat()} not logged")
            return (
                f"Last {days} calendar days: {len(logged)} logged, {days - len(logged)} not logged; "
                f"average sleep on logged days {average}h. "
                + "; ".join(day_details)
            )

        lines.append(range_summary(3))
        lines.append(range_summary(7))
        lines.append(
            "Calendar gap rule: 'not logged' means no sleep_log record for that date; "
            "do not infer why it was missed or call it a failure."
        )
        return "\n".join(lines)


class UserContextRepository:
    def __init__(self, database_url: str):
        self.database_url = database_url

    def get(self, user_id: str) -> UserContext:
        """Load the account and bounded personal history used to ground Miku's analysis."""
        with psycopg.connect(self.database_url, row_factory=dict_row) as conn:
            u = conn.execute(
                """select username, display_name, target_sleep_hours, worst_habit,
                          affection_points, current_mood_state
                   from users where user_id = %s""", (user_id,)).fetchone()
            stats = conn.execute(
                """select count(*) as count, avg(hours_slept) as avg_sleep,
                          avg(sleep_quality) as avg_quality, avg(study_hours) as avg_study,
                          avg(screen_time) as avg_screen, avg(caffeine_cups) as avg_caffeine,
                          avg(risk_level) as avg_risk
                   from sleep_logs where user_id = %s""", (user_id,)).fetchone()
            logs = conn.execute(
                """select log_date, hours_slept, sleep_quality, study_hours, screen_time,
                          caffeine_cups, risk_level, calculated_sleep_debt
                   from sleep_logs where user_id = %s
                   order by log_date desc limit 30""", (user_id,)).fetchall()
        if not u:
            raise LookupError("Miku could not find the logged-in user's account.")
        debt = float(logs[0]["calculated_sleep_debt"] or 0) if logs else 0.0
        history_stats = {
            "count": int(stats["count"] or 0),
            "avg_sleep": round(float(stats["avg_sleep"]), 1) if stats["avg_sleep"] is not None else 0,
            "avg_quality": round(float(stats["avg_quality"]), 1) if stats["avg_quality"] is not None else 0,
            "avg_study": round(float(stats["avg_study"]), 1) if stats["avg_study"] is not None else 0,
            "avg_screen": round(float(stats["avg_screen"]), 1) if stats["avg_screen"] is not None else 0,
            "avg_caffeine": round(float(stats["avg_caffeine"]), 1) if stats["avg_caffeine"] is not None else 0,
            "avg_risk": round(float(stats["avg_risk"]), 1) if stats["avg_risk"] is not None else 0,
        }
        return UserContext(
            name=u["display_name"] or u["username"],
            target_sleep_hours=float(u["target_sleep_hours"]),
            worst_habit=u["worst_habit"] or "all-nighters",
            affection_points=int(u["affection_points"]),
            mood_state=u["current_mood_state"],
            sleep_debt=debt,
            history_stats=history_stats,
            recent_logs=[{
                **r,
                "hours_slept": float(r["hours_slept"]),
                "study_hours": float(r["study_hours"]) if r["study_hours"] is not None else None,
                "screen_time": float(r["screen_time"]) if r["screen_time"] is not None else None,
                "log_date": r["log_date"].isoformat(),
            }
                         for r in logs],
        )
