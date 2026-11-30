"""Star schema access: install it, load it from sleep_logs, and read weather-band analytics.

SQL lives in db/04_star_schema.sql (it is not duplicated here).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger("aura.ai")
DEFAULT_SQL = Path(__file__).resolve().parent.parent.parent / "db" / "04_star_schema.sql"

WEATHER_ANALYSIS_SQL = """
select w.weather_key, w.band_name, w.min_temp_c, w.max_temp_c,
       count(f.checkin_key)                                              as all_n,
       avg(f.sleep_hours)                                                as all_sleep,
       avg(f.sleep_quality)                                              as all_quality,
       avg((f.risk_level = 2)::int)                                      as all_high,
       count(s.sleep_id)                                                 as my_n,
       avg(f.sleep_hours)   filter (where s.sleep_id is not null)        as my_sleep,
       avg(f.sleep_quality) filter (where s.sleep_id is not null)        as my_quality,
       avg((f.risk_level = 2)::int) filter (where s.sleep_id is not null) as my_high
from dim_weather_band w
left join fact_daily_checkin f on f.weather_key = w.weather_key
left join sleep_logs s on s.sleep_id = f.sleep_id and s.user_id = %s
where w.weather_key > 0
group by w.weather_key, w.band_name, w.min_temp_c, w.max_temp_c
order by w.weather_key
"""


def _num(x, digits=1):
    return None if x is None else round(float(x), digits)


class StarSchemaWarehouse:
    def __init__(self, database_url: str, sql_path: Optional[Path] = None):
        self.database_url = database_url
        self.sql_path = Path(sql_path) if sql_path else DEFAULT_SQL

    def _connect(self):
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def is_ready(self) -> bool:
        try:
            with self._connect() as conn:
                row = conn.execute("select to_regclass('public.fact_daily_checkin') as t").fetchone()
            return row["t"] is not None
        except Exception as e:
            logger.warning("warehouse check failed: %s", e)
            return False

    def install(self) -> int:
        """Creates the star schema (safe to repeat) and loads it. Returns rows loaded."""
        sql = self.sql_path.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.execute(sql)
            n = conn.execute("select etl_load_star() as n").fetchone()["n"]
        return int(n)

    def refresh(self) -> int:
        """Incremental load: only new or changed check-ins are written."""
        with self._connect() as conn:
            return int(conn.execute("select etl_load_star() as n").fetchone()["n"])

    def weather_analysis(self, user_id: str) -> dict:
        with self._connect() as conn:
            rows = conn.execute(WEATHER_ANALYSIS_SQL, (user_id,)).fetchall()
        bands = []
        for r in rows:
            bands.append({
                "band": r["band_name"], "min_temp_c": _num(r["min_temp_c"]), "max_temp_c": _num(r["max_temp_c"]),
                "everyone": {"n": r["all_n"], "avg_sleep": _num(r["all_sleep"]),
                             "avg_quality": _num(r["all_quality"]), "high_risk_share": _num(r["all_high"], 2)},
                "mine": {"n": r["my_n"], "avg_sleep": _num(r["my_sleep"]),
                         "avg_quality": _num(r["my_quality"]), "high_risk_share": _num(r["my_high"], 2)},
            })
        return {"ready": True, "bands": bands,
                "note": "Averages by forecast-temperature band. Small samples are noisy and show patterns, not causes."}
