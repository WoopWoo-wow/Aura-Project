import { useState } from 'react'
import ActivityHistory from './ActivityHistory.jsx'

function initials(name) {
  return (name || 'A')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()
}

export default function SettingsPanel({
  user,
  onSave,
  onSaveProfile,
  onUploadProfilePicture,
  onRemoveProfilePicture,
  onResetHistory,
  onDelete,
  section = 'all',
}) {
  const [studyLimit, setStudyLimit] = useState(user.daily_study_limit_hours ?? 6)
  const [remindersEnabled, setRemindersEnabled] = useState(Boolean(user.reminders_enabled))
  const [reminderTime, setReminderTime] = useState((user.reminder_time || '20:00').slice(0, 5))
  const [displayName, setDisplayName] = useState(user.display_name || '')
  const [nickname, setNickname] = useState(user.nickname || '')
  const [location, setLocation] = useState(user.location || '')
  const [profilePicture, setProfilePicture] = useState(user.profile_picture || null)
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [resetPassword, setResetPassword] = useState('')
  const [resetConfirmation, setResetConfirmation] = useState('')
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

  async function saveProfile(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      if (profilePicture?.startsWith('data:image/')) {
        const uploadedPicture = await onUploadProfilePicture(profilePicture)
        setProfilePicture(uploadedPicture)
      }
      const updated = await onSaveProfile({
        display_name: displayName,
        nickname: nickname || null,
        location: location || null,
      })
      setDisplayName(updated.display_name || '')
      setNickname(updated.nickname || '')
      setLocation(updated.location || '')
      setProfilePicture(updated.profile_picture || null)
      setMessage('Your profile has been updated.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function changePicture(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      setError('Choose a PNG, JPEG, or WebP image.')
      return
    }
    if (file.size > 400 * 1024) {
      setError('Profile pictures must be 400 KB or smaller.')
      return
    }
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const picture = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result)
        reader.onerror = () => reject(new Error('Could not read that image.'))
        reader.readAsDataURL(file)
      })
      setProfilePicture(await onUploadProfilePicture(picture))
      setMessage('Your profile picture has been uploaded.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function removePicture() {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await onRemoveProfilePicture()
      setProfilePicture(null)
      setMessage('Your profile picture has been removed.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function resetHistory(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await onResetHistory({ password: resetPassword, confirmation: resetConfirmation })
      setResetPassword('')
      setResetConfirmation('')
      setMessage('Your check-in and focus history has been reset.')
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
    <div className="insights-grid settings-grid">
      {section !== 'preferences' && (
      <form className="card profile-card" onSubmit={saveProfile}>
        <h3>Your profile</h3>
        <p className="muted small">Make your AURA space feel like yours.</p>
        <div className="profile-editor">
          <div className="profile-avatar" aria-label="Profile picture preview">
            {profilePicture
              ? <img src={profilePicture} alt="Your profile" />
              : <span>{initials(nickname || displayName || user.username)}</span>}
          </div>
          <div className="profile-fields">
            <label>
              Name
              <input
                type="text"
                required
                minLength="1"
                maxLength="40"
                autoComplete="name"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
              />
            </label>
            <label>
              Nickname <span className="muted">(optional)</span>
              <input
                type="text"
                maxLength="30"
                autoComplete="nickname"
                placeholder="What should AURA call you?"
                value={nickname}
                onChange={(event) => setNickname(event.target.value)}
              />
            </label>
            <label>
              City or region <span className="muted">(optional)</span>
              <input
                type="text"
                maxLength="80"
                autoComplete="address-level2"
                placeholder="e.g. Cebu City"
                value={location}
                onChange={(event) => setLocation(event.target.value)}
              />
            </label>
            <p className="muted small">This is just for your profile; precise location is never saved here.</p>
            <div className="row-between profile-picture-actions">
              <label className="secondary file-button">
                Choose picture
                <input type="file" accept="image/png,image/jpeg,image/webp" onChange={changePicture} disabled={busy} />
              </label>
              {profilePicture && (
                <button type="button" className="secondary" onClick={removePicture} disabled={busy}>
                  Remove picture
                </button>
              )}
            </div>
            <p className="muted small">PNG, JPEG, or WebP · up to 400 KB</p>
          </div>
        </div>
        <button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save profile'}</button>
      </form>
      )}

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
        <p className="muted small">Reminders use browser notifications and work only while AURA is open. Your browser may need notification permission.</p>
        <div className="row-between">
          <button type="button" className="secondary" onClick={enableNotifications}>Enable browser notifications</button>
          <button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save preferences'}</button>
        </div>
      </form>

      {section === 'all' && (
      <>
      <ActivityHistory />
      <form className="card danger-card" onSubmit={resetHistory}>
        <h3>Reset history</h3>
        <p className="muted small">Permanently remove all check-ins, activity entries, and completed focus sessions, and reset your history-based dashboard totals. Your profile and preferences will stay.</p>
        <label>
          Current password
          <input
            type="password"
            autoComplete="current-password"
            minLength="8"
            maxLength="72"
            required
            value={resetPassword}
            onChange={(event) => setResetPassword(event.target.value)}
          />
        </label>
        <label>
          Type <strong>RESET HISTORY</strong> to confirm
          <input
            type="text"
            autoComplete="off"
            required
            value={resetConfirmation}
            onChange={(event) => setResetConfirmation(event.target.value)}
          />
        </label>
        <button type="submit" className="danger-button" disabled={busy || resetConfirmation !== 'RESET HISTORY'}>
          {busy ? 'Resetting…' : 'Reset check-in and focus history'}
        </button>
      </form>

      <form className="card danger-card" onSubmit={removeAccount}>
        <h3>Delete account and data</h3>
        <p className="muted small">This permanently removes your account, check-in and activity history, saved focus sessions, and verification records. This cannot be undone.</p>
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
      </>
      )}
      {message && <p className="muted small settings-status" role="status">{message}</p>}
      {error && <p className="error settings-status" role="alert">{error}</p>}
    </div>
  )
}
