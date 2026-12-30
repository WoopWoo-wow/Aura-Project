-- 05_warehouse_etl.sql
-- ETL for the AURA star schema (run after 04_star_schema.sql). Safe to run more than once.
-- Run all in the Neon SQL Editor, then:  SELECT run_etl();

-- 1. Run log
CREATE TABLE IF NOT EXISTS etl_run_log (
  run_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  started_at    timestamptz NOT NULL DEFAULT now(),
  finished_at   timestamptz,
  status        text NOT NULL DEFAULT 'running',
  rows_read     int,
  rows_loaded   int,
  rows_rejected int,
  message       text
);

-- 2. Data quality checks (every bad_rows should be 0)
CREATE OR REPLACE VIEW v_etl_quality_checks AS
SELECT 'hours_slept outside 0-24' AS check_name,
       count(*) FILTER (WHERE hours_slept < 0 OR hours_slept > 24) AS bad_rows
FROM sleep_logs
UNION ALL
SELECT 'sleep_quality outside 1-10',
       count(*) FILTER (WHERE sleep_quality < 1 OR sleep_quality > 10)
FROM sleep_logs
UNION ALL
SELECT 'study or screen hours outside 0-24',
       count(*) FILTER (WHERE study_hours < 0 OR study_hours > 24
                         OR screen_time < 0 OR screen_time > 24)
FROM sleep_logs
UNION ALL
SELECT 'negative caffeine cups',
       count(*) FILTER (WHERE caffeine_cups < 0)
FROM sleep_logs
UNION ALL
SELECT 'temperature outside 10-45 C',
       count(*) FILTER (WHERE temperature_c < 10 OR temperature_c > 45)
FROM sleep_logs
UNION ALL
SELECT 'missing risk_level',
       count(*) FILTER (WHERE risk_level IS NULL)
FROM sleep_logs
 UNION ALL
 SELECT 'future check-in date',
        count(*) FILTER (WHERE log_date > current_date)
 FROM sleep_logs
 UNION ALL
 SELECT 'orphan sleep_logs user',
        count(*)
 FROM sleep_logs s
 LEFT JOIN users u ON u.user_id = s.user_id
 WHERE u.user_id IS NULL
 UNION ALL
 SELECT 'missing source fields',
        count(*) FILTER (WHERE user_id IS NULL
                          OR log_date IS NULL
                          OR hours_slept IS NULL)
 FROM sleep_logs;

-- 3. Change tracking for incremental load
ALTER TABLE sleep_logs
  ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

CREATE OR REPLACE FUNCTION fn_touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_touch_updated_at ON sleep_logs;
CREATE TRIGGER trg_touch_updated_at
  BEFORE UPDATE ON sleep_logs
  FOR EACH ROW EXECUTE FUNCTION fn_touch_updated_at();

-- 4. Incremental load: only rows changed since the last successful run; rows without risk_level are rejected
CREATE OR REPLACE FUNCTION etl_load_star() RETURNS int LANGUAGE plpgsql AS $$
DECLARE
  n int;
  since timestamptz;
BEGIN
  SELECT max(started_at) INTO since FROM etl_run_log WHERE status = 'success';

  INSERT INTO dim_user (target_sleep_band, worst_habit)
  SELECT DISTINCT fn_target_band(target_sleep_hours), coalesce(worst_habit, 'all-nighters')
  FROM users
  ON CONFLICT DO NOTHING;

  INSERT INTO fact_daily_checkin
    (date_key, user_key, weather_key, sleep_hours, sleep_quality, study_hours, screen_time,
     caffeine_cups, sleep_debt, risk_level, temperature_c, sleep_id)
  SELECT d.date_key, du.user_key, w.weather_key, s.hours_slept, s.sleep_quality, s.study_hours,
         s.screen_time, s.caffeine_cups, s.calculated_sleep_debt, s.risk_level, s.temperature_c, s.sleep_id
  FROM sleep_logs s
  JOIN users u            ON u.user_id = s.user_id
  JOIN dim_date d         ON d.full_date = s.log_date
  JOIN dim_user du        ON du.target_sleep_band = fn_target_band(u.target_sleep_hours)
                         AND du.worst_habit = coalesce(u.worst_habit, 'all-nighters')
  JOIN dim_weather_band w ON (s.temperature_c IS NULL AND w.weather_key = 0)
                          OR (s.temperature_c >= w.min_temp_c AND s.temperature_c < w.max_temp_c)
  WHERE s.risk_level IS NOT NULL
    AND (since IS NULL OR s.updated_at > since)
  ON CONFLICT (sleep_id) DO UPDATE SET
    risk_level = excluded.risk_level, sleep_hours = excluded.sleep_hours,
    sleep_quality = excluded.sleep_quality, study_hours = excluded.study_hours,
    screen_time = excluded.screen_time, caffeine_cups = excluded.caffeine_cups,
    sleep_debt = excluded.sleep_debt, temperature_c = excluded.temperature_c,
    weather_key = excluded.weather_key;

  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

-- 5. Wrapper: runs the load and writes one row to etl_run_log
CREATE OR REPLACE FUNCTION run_etl() RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  rid bigint;
  v_read int;
  v_rejected int;
  v_loaded int;
BEGIN
  INSERT INTO etl_run_log (status) VALUES ('running') RETURNING run_id INTO rid;

  SELECT count(*) INTO v_read FROM sleep_logs;
  SELECT count(*) INTO v_rejected FROM sleep_logs WHERE risk_level IS NULL;
  v_loaded := etl_load_star();

  UPDATE etl_run_log
  SET finished_at = now(), status = 'success',
      rows_read = v_read, rows_loaded = v_loaded, rows_rejected = v_rejected,
      message = 'Rejected rows had no risk_level'
  WHERE run_id = rid;

  RETURN rid;
EXCEPTION WHEN OTHERS THEN
  UPDATE etl_run_log
  SET finished_at = now(), status = 'failed', message = SQLERRM
  WHERE run_id = rid;
  RETURN rid;
END $$;