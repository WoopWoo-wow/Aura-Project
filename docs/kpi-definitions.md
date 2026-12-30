# AURA KPI and Insight Definitions

## 1. Sleep target attainment

- **Formula:** `hours_slept >= target_sleep_hours`
- **Source:** `sleep_logs.hours_slept`, `users.target_sleep_hours`
- **Output:** Boolean
- **Interpretation:** Whether the check-in met the user's configured target.

## 2. Average sleep duration

- **Formula:** `SUM(hours_slept) / COUNT(hours_slept)`
- **Source:** `sleep_logs.hours_slept`
- **Default scope:** All available check-ins or the requested date range
- **Null handling:** Exclude null and invalid values
- **Unit:** Hours

## 3. Sleep quality average

- **Formula:** `SUM(sleep_quality) / COUNT(sleep_quality)`
- **Source:** `sleep_logs.sleep_quality`
- **Allowed values:** 1–10
- **Null handling:** Exclude null values

## 4. Task or goal completion rate

The frontend companion activity supports completion outcomes. The current implemented
formula is:

- **Formula:** `completed experiments / total recorded experiments × 100`
- **Source:** Companion action records and completion status
- **Null handling:** Counts only records with a recorded completion status
- **Unit:** Percent

No calendar-task goal should be shown as complete unless a task or experiment record
exists. This distinction prevents a zero record from being misinterpreted as failure.

## 5. Focus time

- **Formula:** `SUM(duration_seconds) / 3600`
- **Source:** `focus_sessions.duration_seconds`
- **Unit:** Hours
- **Valid range:** 60–14,400 seconds per session

## 6. Check-in streak

- **Formula:** Count consecutive calendar dates in ascending or descending order that have
  exactly one valid check-in for the user.
- **Source:** `sleep_logs.log_date`
- **Rules:** Uses the user's local activity date; missing dates break the streak.
- **Limitation:** Future check-ins are rejected.

## 7. Sleep debt

- **Formula:** `previous seven-day debt + MAX(target_sleep_hours - hours_slept, 0)`
- **Source:** `sleep_logs`, `users.target_sleep_hours`
- **Implementation:** `fn_calc_sleep_debt`
- **Unit:** Hours
- **Scope:** Previous six dates plus the current date

## 8. Burnout-risk rate

- **Formula:** The deployed Random Forest predicts 0 = Low, 1 = Moderate, or 2 = High.
- **Source:** `Sleep_Duration`, `Study_Hours`, `Screen_Time`, `Caffeine_Intake`,
  `Sleep_Quality`, and temperature
- **Unit:** Categorical class plus probability
- **Interpretation:** Awareness estimate only; not a clinical diagnosis

## 9. High-risk proportion

- **Formula:** `COUNT(risk_level = 2) / COUNT(risk_level) × 100`
- **Source:** `sleep_logs.risk_level`
- **Scope:** User-selected date range or all available check-ins
- **Unit:** Percent

## 10. Caffeine versus sleep quality comparison

- **High-caffeine group:** `caffeine_cups >= 3`
- **Lower-caffeine group:** `caffeine_cups < 3`
- **Measure:** Mean `sleep_quality`
- **Formula:** `high-caffeine mean - lower-caffeine mean`
- **Caution:** Correlation is descriptive and does not prove causation.

## 11. Sleep trend

- **Formula:** Linear slope of `hours_slept` over consecutive `log_date` values
- **Unit:** Hours per day
- **Minimum evidence:** Multiple valid observations
- **Null handling:** Ignore missing observations rather than filling with zero

## 12. User activity retention

- **Formula:** Delete `user_activity_events` where `occurred_at` is older than 90 days.
- **Implementation:** `purge_expired_activity`
- **Unit:** Calendar days

## Refresh and presentation rules

- Dashboard check-ins refresh after save/update/delete operations.
- Recent history is limited to the user-selectable API or chart range.
- Forecast and weather values may depend on a third-party service.
- Percentage values should use a consistent one-decimal display.
- Charts must label units and use `N/A` or an empty state instead of zero for missing data.
