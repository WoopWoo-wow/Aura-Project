alter table users
  add column if not exists daily_study_limit_hours numeric(4,1) not null default 6.0
    check (daily_study_limit_hours between 0.5 and 24),
  add column if not exists reminders_enabled boolean not null default false,
  add column if not exists reminder_time time not null default '20:00';

create table if not exists focus_sessions (
  session_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users(user_id) on delete cascade,
  log_date date not null,
  started_at timestamptz not null,
  duration_seconds int not null check (duration_seconds between 60 and 14400),
  label text not null default 'Focus session' check (length(label) between 1 and 80),
  created_at timestamptz not null default now()
);

create index if not exists focus_sessions_user_date_idx
  on focus_sessions (user_id, log_date desc);
