import { useState } from 'react'

export default function SettingsPanel({ user, onSave, onDelete }) {
  const [studyLimit, setStudyLimit] = useState(user.daily_study_limit_hours ?? 6)
  const [remindersEnabled, setRemindersEnabled] = useState(Boolean(user.reminders_enabled))
  const [reminderTime, setReminderTime] = useState((user.reminder_time || '20:00').slice(0, 5))
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await onSave({
        daily_study_limit_hours: Number(studyLimit),
        reminders_enabled: remindersEnabled,
        reminder_time: reminderTime,
      })
      setMessage('Your study goal and reminder preferences are saved.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function enableNotifications() {
    setError('')
    setMessage('')
    if (!('Notification' in window)) {
      setError('This browser does not support desktop notifications.')
      return
    }
    try {
      const permission = await window.Notification.requestPermission()
      if (permission === 'granted') {
        setMessage('Notifications are enabled. A reminder can appear while AURA is open.')
      } else {
        setError('Browser permission was not granted. You can still use the app without notifications.')
      }
    } catch (err) {
      setError(`Could not request browser permission: ${err.message}`)
    }
  }

  async function removeAccount(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await onDelete({ password, confirmation })
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <div className="insights-grid">
      <form className="card" onSubmit={save}>
        <h3>Study goal and reminders</h3>
        <label>
          Daily study goal (hours)
          <input
            type="number"
            min="0.5"
            max="24"
            step="0.5"
            required
            value={studyLimit}
            onChange={(event) => setStudyLimit(event.target.value)}
          />
        </label>
        <label className="miku-toggle">
          <input
            type="checkbox"
            checked={remindersEnabled}
            onChange={(event) => setRemindersEnabled(event.target.checked)}
          />
          Remind me daily
        </label>
        <label>
          Reminder time (your local time)
          <input
            type="time"
            required
            value={reminderTime}
            onChange={(event) => setReminderTime(event.target.value)}
          />
        </label>
        <p className="muted small">Reminders use browser notifications and work only while this app is open. Your browser may need notification permission.</p>
        <div className="row-between">
          <button type="button" className="secondary" onClick={enableNotifications}>Enable browser notifications</button>
          <button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save preferences'}</button>
        </div>
        {message && <p className="muted small" role="status">{message}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </form>

      <form className="card danger-card" onSubmit={removeAccount}>
        <h3>Delete account and data</h3>
        <p className="muted small">This permanently removes your account, check-in history, saved focus sessions, and verification records. This cannot be undone.</p>
        <label>
          Current password
          <input
            type="password"
            autoComplete="current-password"
            minLength="8"
            maxLength="72"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <label>
          Type <strong>DELETE</strong> to confirm
          <input
            type="text"
            autoComplete="off"
            required
            value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)}
          />
        </label>
        <button type="submit" className="danger-button" disabled={busy || confirmation !== 'DELETE'}>
          {busy ? 'Deleting…' : 'Permanently delete account'}
        </button>
      </form>
    </div>
  )
}
