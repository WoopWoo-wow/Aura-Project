-- Preserve existing accounts as verified, and default new accounts to unverified.
alter table users add column if not exists email_verified boolean not null default true;
update users set email_verified = true where email_verified is null;
alter table users alter column email_verified set not null;
alter table users alter column email_verified set default false;

create table if not exists email_codes (
  code_id bigserial primary key,
  user_id uuid not null references users(user_id) on delete cascade,
  code_hash text not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  attempts int not null default 0 check (attempts >= 0),
  used boolean not null default false
);

create index if not exists email_codes_user_id_created_at_idx
  on email_codes (user_id, created_at desc);
