-- Prevent repeat edits to a daily check-in from repeatedly awarding affection.
create or replace function fn_update_mood() returns trigger as $$
declare
  target numeric;
  new_mood text;
  point_delta int;
begin
  select target_sleep_hours into target from users where user_id = new.user_id;

  new_mood := case
    when new.hours_slept >= target and new.calculated_sleep_debt <= 1 then 'flustered_praise'
    when new.calculated_sleep_debt <= 3  then 'neutral'
    when new.calculated_sleep_debt <= 6  then 'worried'
    when new.calculated_sleep_debt <= 10 then 'annoyed'
    else 'strict'
  end;

  if tg_op = 'INSERT' then
    point_delta := case when new.hours_slept >= target then 2 else 0 end;
  else
    point_delta := case when new.hours_slept >= target then 2 else 0 end
                   - case when old.hours_slept >= target then 2 else 0 end;
  end if;

  update users
  set current_mood_state = new_mood,
      affection_points = greatest(0, affection_points + point_delta)
  where user_id = new.user_id;

  return new;
end;
$$ language plpgsql;
