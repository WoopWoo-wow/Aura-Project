import { useState } from 'react'
import CheckinPreferences from './CheckinPreferences.jsx'

const FIELDS = [
  { name: 'sleep_duration', label: 'Sleep duration', unit: 'hrs', min: 0, max: 14, step: 0.5 },
  { name: 'sleep_quality', label: 'Sleep quality (1 to 10)', unit: '/10', min: 1, max: 10, step: 1 },
  { name: 'study_hours', label: 'Study hours', unit: 'hrs', min: 0, max: 16, step: 0.5 },
  { name: 'screen_time', label: 'Screen time', unit: 'hrs', min: 0, max: 16, step: 0.5 },
  { name: 'caffeine_intake', label: 'Caffeine (cups)', unit: 'cups', min: 0, max: 10, step: 1 },
]

export default function CheckinForm({ onSubmit, busy, user }) {
  const [shareLocation, setShareLocation] = useState(false)
  const [locationNotice, setLocationNotice] = useState('')
  const [locating, setLocating] = useState(false)
  const [inputMode, setInputMode] = useState('slider')
  const [settings, setSettings] = useState({
    target_sleep_hours: Number(user.target_sleep_hours ?? 8),
    worst_habit: user.worst_habit || 'all-nighters',
  })
  const [values, setValues] = useState({
    sleep_duration: 6.5,
    sleep_quality: 6,
    study_hours: 5,
    screen_time: 4.5,
    caffeine_intake: 2,
  })

  async function handleSubmit(e) {
    e.preventDefault()
    // sliders give strings, the backend wants numbers
    const data = {}
    for (const f of FIELDS) data[f.name] = Number(values[f.name])
    setLocationNotice('')
    const preferences = {
      ...settings,
      target_sleep_hours: Number(settings.target_sleep_hours),
    }
    if (shareLocation) {
      if (!navigator.geolocation) {
        setLocationNotice('Location is unavailable in this browser; this check-in will not include local weather.')
      } else {
        setLocating(true)
        try {
          const position = await new Promise((resolve, reject) => {
            navigator.geolocation.getCurrentPosition(resolve, reject, {
              enableHighAccuracy: false,
              timeout: 8000,
              maximumAge: 300000,
            })
          })
          data.latitude = position.coords.latitude
          data.longitude = position.coords.longitude
          data.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
        } catch {
          setLocationNotice('Location permission was not available; this check-in will not include local weather.')
        } finally {
          setLocating(false)
        }
      }
    }
    onSubmit(data, preferences)
  }

  return (
    <form className="card checkin-card" onSubmit={handleSubmit}>
      <div className="card-heading">
        <div>
          <p className="section-kicker">TODAY'S CHECK-IN</p>
          <h3>How are you feeling?</h3>
        </div>
        <div className="input-mode-toggle" aria-label="Check-in input method">
          <button
            type="button"
            className={inputMode === 'slider' ? 'mode-active' : ''}
            onClick={() => setInputMode('slider')}
            disabled={busy || locating}
          >
            Slider
          </button>
          <button
            type="button"
            className={inputMode === 'manual' ? 'mode-active' : ''}
            onClick={() => setInputMode('manual')}
            disabled={busy || locating}
          >
            Manual
          </button>
        </div>
      </div>

      <label className="location-toggle small">
        <input
          type="checkbox"
          checked={shareLocation}
          onChange={(e) => setShareLocation(e.target.checked)}
          disabled={busy || locating}
        />
        <span>
          <strong>Use local weather</strong>
          <small>Coordinates are session-only and are not saved.</small>
        </span>
      </label>
      {locationNotice && <p className="muted small">{locationNotice}</p>}
      <div className={inputMode === 'slider' ? 'checkin-fields' : 'checkin-fields manual-fields'}>
        {FIELDS.map((f) => (
          <label key={f.name} className={inputMode === 'slider' ? 'slider' : 'manual-field'}>
            <span>
              {f.label}: {inputMode === 'slider' && <strong>{values[f.name]} {f.unit}</strong>}
            </span>
            <input
              type={inputMode === 'slider' ? 'range' : 'number'}
              min={f.min}
              max={f.max}
              step={f.step}
              value={values[f.name]}
              onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              disabled={busy || locating}
            />
            {inputMode === 'manual' && <small>{f.unit}</small>}
          </label>
        ))}
      </div>
      <CheckinPreferences
        settings={settings}
        onChange={(field, value) => setSettings((current) => ({ ...current, [field]: value }))}
        disabled={busy || locating}
      />
      <button type="submit" disabled={busy || locating}>
        {locating ? 'Getting location...' : busy ? 'Analyzing...' : 'Analyze'}
      </button>
    </form>
  )
}
