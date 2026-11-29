-- STAR SCHEMA for analytics (matches aura-star-schema.drawio.png).
-- Safe to run more than once. Does not touch users or sleep_logs.
--   Run:  python load_star.py      (from backend/, creates everything and loads it)
--   Or paste this file in the Neon SQL Editor, then:  select etl_load_star();

-- ---------- DIM_DATE ----------
create table if not exists dim_date (
  date_key    int primary key,            -- yyyymmdd, e.g. 20261129
  full_date   date not null unique,
  weekday     text not null,
  is_weekend  boolean not null,
  week_number int not null
);

insert into dim_date (date_key, full_date, weekday, is_weekend, week_number)
select to_char(d, 'YYYYMMDD')::int, d::date, trim(to_char(d, 'Day')),
       extract(isodow from d) >= 6, extract(week from d)::int
from generate_series(date '2025-01-01', date '2035-12-31', interval '1 day') as g(d)
on conflict do nothing;

-- ---------- DIM_USER (a segment, not a person: target band + worst habit) ----------
create table if not exists dim_user (
  user_key          int generated always as identity primary key,
  target_sleep_band text not null,
  worst_habit       text not null,
  unique (target_sleep_band, worst_habit)
);

create or replace function fn_target_band(target numeric) returns text
language sql immutable as $$
  select case when target < 7 then 'under 7h' when target < 8 then '7 to 7.5h' else '8h or more' end
$$;

-- ---------- DIM_WEATHER_BAND (min inclusive, max exclusive; key 0 = no temperature logged) ----------
create table if not exists dim_weather_band (
  weather_key int primary key,
  band_name   text not null unique,
  min_temp_c  numeric(4,1),
  max_temp_c  numeric(4,1)
);

insert into dim_weather_band (weather_key, band_name, min_temp_c, max_temp_c) values
  (0, 'Unknown',   null, null),
  (1, 'Cool',      -10.0, 28.0),
  (2, 'Warm',       28.0, 32.0),
  (3, 'Hot',        32.0, 35.0),
  (4, 'Very hot',   35.0, 60.0)
on conflict do nothing;

-- ---------- FACT_DAILY_CHECKIN ----------
-- sleep_id is the ONE column added to the picture: it points back to sleep_logs so the
-- load can be repeated safely (upsert) and a user's own rows can be found.
create table if not exists fact_daily_checkin (
  checkin_key   bigint generated always as identity primary key,
  date_key      int not null references dim_date(date_key),
  user_key      int not null references dim_user(user_key),
  weather_key   int not null references dim_weather_band(weather_key),
  sleep_hours   numeric(3,1),
  sleep_quality int,
  study_hours   numeric(3,1),
  screen_time   numeric(3,1),
  caffeine_cups int,
  sleep_debt    numeric(4,1),
  risk_level    int,
  temperature_c numeric(4,1),
  sleep_id      bigint not null unique
);
create index if not exists fact_date_idx    on fact_daily_checkin (date_key);
create index if not exists fact_weather_idx on fact_daily_checkin (weather_key);
create index if not exists fact_user_idx    on fact_daily_checkin (user_key);

-- ---------- ETL: sleep_logs -> star. Returns how many fact rows were inserted or changed ----------
create or replace function etl_load_star() returns int language plpgsql as $$
declare n int;
begin
  insert into dim_user (target_sleep_band, worst_habit)
  select distinct fn_target_band(target_sleep_hours), coalesce(worst_habit, 'all-nighters')
  from users
  on conflict do nothing;

  insert into fact_daily_checkin
    (date_key, user_key, weather_key, sleep_hours, sleep_quality, study_hours, screen_time,
     caffeine_cups, sleep_debt, risk_level, temperature_c, sleep_id)
  select d.date_key, du.user_key, w.weather_key, s.hours_slept, s.sleep_quality, s.study_hours,
         s.screen_time, s.caffeine_cups, s.calculated_sleep_debt, s.risk_level, s.temperature_c, s.sleep_id
  from sleep_logs s
  join users u            on u.user_id = s.user_id
  join dim_date d         on d.full_date = s.log_date
  join dim_user du        on du.target_sleep_band = fn_target_band(u.target_sleep_hours)
                         and du.worst_habit = coalesce(u.worst_habit, 'all-nighters')
  join dim_weather_band w on (s.temperature_c is null and w.weather_key = 0)
                          or (s.temperature_c >= w.min_temp_c and s.temperature_c < w.max_temp_c)
  on conflict (sleep_id) do update set
    date_key = excluded.date_key, user_key = excluded.user_key, weather_key = excluded.weather_key,
    sleep_hours = excluded.sleep_hours, sleep_quality = excluded.sleep_quality,
    study_hours = excluded.study_hours, screen_time = excluded.screen_time,
    caffeine_cups = excluded.caffeine_cups, sleep_debt = excluded.sleep_debt,
    risk_level = excluded.risk_level, temperature_c = excluded.temperature_c
  where (fact_daily_checkin.date_key, fact_daily_checkin.user_key, fact_daily_checkin.weather_key,
         fact_daily_checkin.sleep_hours, fact_daily_checkin.sleep_quality, fact_daily_checkin.study_hours,
         fact_daily_checkin.screen_time, fact_daily_checkin.caffeine_cups, fact_daily_checkin.sleep_debt,
         fact_daily_checkin.risk_level, fact_daily_checkin.temperature_c)
        is distinct from
        (excluded.date_key, excluded.user_key, excluded.weather_key, excluded.sleep_hours,
         excluded.sleep_quality, excluded.study_hours, excluded.screen_time, excluded.caffeine_cups,
         excluded.sleep_debt, excluded.risk_level, excluded.temperature_c);

  get diagnostics n = row_count;
  return n;
end $$;
