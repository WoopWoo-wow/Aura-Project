alter table users
  add column if not exists profile_picture_public_id text;
