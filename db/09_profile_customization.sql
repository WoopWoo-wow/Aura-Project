alter table users
  add column if not exists nickname text,
  add column if not exists profile_picture text,
  add column if not exists location text;
