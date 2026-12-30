# AURA Privacy and Security

## Data collected

AURA can store:

- Account identity: username, optional email, display name, nickname, and profile image
- Password authentication material: bcrypt password hash only
- Personal preferences: sleep target, worst habit, study limit, reminder settings, and location
- Check-ins: sleep, quality, study, screen, caffeine, temperature, debt, and risk level
- Focus-session duration and labels
- Audit event names and timestamps
- Optional AI-provider request context derived from the logged-in user's data

Chat text and check-in values are not stored in the `user_activity_events` audit table.

## Consent and purpose

The app should clearly explain that data is used for:

- Personal dashboard and trend calculations
- Burnout-risk estimates and wellness guidance
- AI-generated companion responses
- Account, security, and activity management

Production deployments should obtain informed consent before collecting sensitive wellness
data and should state whether online AI providers receive personalized context.

## Authentication and authorization

- Passwords use bcrypt hashes.
- JWT access tokens expire after 24 hours.
- API endpoints require an authenticated user except registration, login, and health checks.
- Queries use authenticated user identifiers and parameterized SQL.
- Failed login attempts are limited in memory by client IP.
- JWT strength is checked in the AI entry point.

## Provider and secret handling

- `DATABASE_URL`, `JWT_SECRET`, mail credentials, Cloudinary credentials, and AI keys remain
  in backend environment variables.
- Example files and source code must not contain real secrets.
- Gemini/OpenAI/Ollama mode selection controls whether context is sent to an online service.
- The default Gemini mode may try Gemini, then OpenAI, then loopback Ollama.
- Select the Ollama provider if a deployment requires local-only processing.

## User privacy controls

- CSV export is available for personal check-in history.
- A password-confirmed history reset permanently clears check-in and focus data.
- Password- and typed-confirmation account deletion permanently removes the account.
- Account deletion is designed to cascade to user-owned check-ins and activity.
- Activity entries expire after 90 days.
- Check-in edits preserve the saved weather value unless explicitly updated by a supported
  flow.

## Data minimization

- The activity log stores event metadata rather than health values or message content.
- The star-schema `dim_user` stores segment attributes rather than a direct user identifier.
- AI prompts use the minimum recent context needed for the selected analysis.
- Responses should not include or expose another user's records.

## Logging

- Request logs include request ID, method, path, status, and duration.
- Real credentials and password bodies must not be logged.
- Cloud providers and API keys must not be included in application output or screenshots.
- Request logging should continue to exclude secrets and sensitive chat/check-in values.

## Retention and backups

- User activity: 90 days
- Account and check-ins: until reset or account deletion
- ETL run logs: retention is deployment-dependent
- Database backups: must be configured and tested by the database host

The repository does not currently define an automated backup schedule or guaranteed
point-in-time recovery. The deployment operator must document the actual Neon/PostgreSQL
plan before production use.

## Current limitations

- CORS is restricted by `main_ai`, but infrastructure defaults must still be reviewed.
- Login limiting is per backend process rather than distributed across replicas.
- AI-provider retention is governed by provider terms and should be disclosed separately.
- This project is a student prototype, not a medical, clinical, or regulated health system.
