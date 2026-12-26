create table if not exists user_activity_events (
  activity_id bigserial primary key,
  user_id uuid not null references users(user_id) on delete cascade,
  event_type text not null check (event_type in (
    'account.registered',
    'account.login_succeeded',
    'account.login_failed',
    'account.login_blocked',
    'account.email_verified',
    'account.verification_resent',
    'account.preferences_updated',
    'account.profile_updated',
    'account.profile_picture_changed',
    'account.history_reset',
    'account.history_exported',
    'checkin.saved',
    'checkin.updated',
    'checkin.deleted'
  )),
  occurred_at timestamptz not null default now()
);

create index if not exists user_activity_events_user_time_idx
  on user_activity_events (user_id, occurred_at desc);

create index if not exists user_activity_events_time_idx
  on user_activity_events (occurred_at);
