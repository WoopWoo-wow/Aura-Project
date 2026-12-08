create table if not exists companion_actions (
  action_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users(user_id) on delete cascade,
  title text not null check (length(btrim(title)) between 1 and 200),
  category text not null check (
    category in ('sleep', 'screen', 'caffeine', 'study', 'movement', 'wellbeing', 'other')
  ),
  action_type text not null check (action_type in ('plan', 'experiment')),
  status text not null default 'active' check (status in ('active', 'done', 'skipped')),
  created_on date not null default current_date,
  planned_for date,
  experiment_days smallint,
  outcome text check (outcome in ('helped', 'no_change', 'harder')),
  completed_on date,
  created_at timestamptz not null default now(),
  check (
    (action_type = 'plan' and planned_for is not null and experiment_days is null)
    or (action_type = 'experiment' and planned_for is null and experiment_days in (3, 7))
  ),
  check (outcome is null or (action_type = 'experiment' and status = 'done'))
);

create unique index if not exists companion_actions_one_active_plan_idx
  on companion_actions (user_id)
  where action_type = 'plan' and status = 'active';

create unique index if not exists companion_actions_one_active_experiment_idx
  on companion_actions (user_id)
  where action_type = 'experiment' and status = 'active';

create index if not exists companion_actions_user_recent_idx
  on companion_actions (user_id, created_on desc);
