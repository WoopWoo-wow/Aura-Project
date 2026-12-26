import { useEffect, useState } from 'react'
import { api } from '../api/client.js'

const EVENT_LABELS = {
  'account.registered': 'Account created',
  'account.login_succeeded': 'Signed in',
  'account.login_failed': 'Unsuccessful sign-in attempt',
  'account.login_blocked': 'Sign-in blocked until email verification',
  'account.email_verified': 'Email verified',
  'account.verification_resent': 'Verification email requested',
  'account.preferences_updated': 'Preferences updated',
  'account.profile_updated': 'Profile updated',
  'account.profile_picture_changed': 'Profile picture changed',
  'account.history_reset': 'Check-in and activity history reset',
  'account.history_exported': 'Check-in history exported',
  'checkin.saved': 'Daily check-in saved',
  'checkin.updated': 'Check-in edited',
  'checkin.deleted': 'Check-in deleted',
}

export default function ActivityHistory() {
  const [events, setEvents] = useState([])
  const [retentionDays, setRetentionDays] = useState(90)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  function applyActivity(data) {
    setEvents(data.events)
    setRetentionDays(data.retention_days)
  }

  async function loadActivity() {
    setLoading(true)
    setError('')
    try {
      applyActivity(await api.activity())
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    api.activity()
      .then((data) => {
        if (!active) return
        setEvents(data.events)
        setRetentionDays(data.retention_days)
      })
      .catch((err) => active && setError(err.message))
      .finally(() => active && setLoading(false))
    return () => { active = false }
  }, [])

  return (
    <section className="card activity-history" aria-labelledby="activity-heading">
      <div className="row-between">
        <div>
          <h3 id="activity-heading">Account activity</h3>
          <p className="muted small">
            Only you can view these event types and timestamps. Entries expire after {retentionDays} days.
            Sensitive check-in values and chat content are not included.
          </p>
        </div>
        <button type="button" className="secondary" onClick={loadActivity} disabled={loading}>
          {loading ? 'Loading…' : 'Refresh'}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {loading && <p className="muted" role="status">Loading account activity…</p>}
      {!loading && !error && events.length === 0 && (
        <p className="muted">No activity recorded in the last {retentionDays} days.</p>
      )}
      {!loading && !error && events.length > 0 && (
        <ol className="activity-list">
          {events.map((event, index) => (
            <li key={`${event.event_type}-${event.occurred_at}-${index}`}>
              <span>{EVENT_LABELS[event.event_type] || 'Account activity'}</span>
              <time dateTime={event.occurred_at}>
                {new Date(event.occurred_at).toLocaleString()}
              </time>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
