import { useState } from 'react'
import { api } from '../api/client.js'

const CONTROLS = [
  { name: 'sleep_delta', label: 'Sleep', unit: 'h', min: -4, max: 4, step: 0.5 },
  { name: 'quality_delta', label: 'Sleep quality', unit: '', min: -5, max: 5, step: 1 },
  { name: 'caffeine_delta', label: 'Coffee', unit: ' cups', min: -5, max: 5, step: 1 },
  { name: 'study_delta', label: 'Study', unit: 'h', min: -6, max: 6, step: 0.5 },
  { name: 'screen_delta', label: 'Screen', unit: 'h', min: -6, max: 6, step: 0.5 },
]
const ZERO = { sleep_delta: 0, quality_delta: 0, caffeine_delta: 0, study_delta: 0, screen_delta: 0 }

// "What if I slept 2 hours more?" Uses your last check-in and the existing /api/whatif.
export default function WhatIfPanel({ lastInputs, weatherLocation }) {
  const [deltas, setDeltas] = useState(ZERO)
  const [out, setOut] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (!lastInputs) {
    return (
      <div className="card">
        <h3>What if...?</h3>
        <p className="muted">Do a check-in on the Today tab first, then come back and change something.</p>
      </div>
    )
  }

  async function run(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const current = { ...lastInputs }
      delete current.latitude
      delete current.longitude
      delete current.timezone
      const body = {
        current,
        ...(weatherLocation
          ? {
              latitude: weatherLocation.latitude,
              longitude: weatherLocation.longitude,
              timezone: weatherLocation.timezone,
            }
          : {}),
      }
      for (const c of CONTROLS) body[c.name] = Number(deltas[c.name])
      setOut(await api.whatif(body))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card" onSubmit={run}>
      <h3>What if...?</h3>
      <p className="muted small">Starting from your last check-in. Move the sliders, then simulate.</p>
      {CONTROLS.map((c) => (
        <label key={c.name} className="slider">
          <span>
            {c.label}: <strong>{deltas[c.name] > 0 ? '+' : ''}{deltas[c.name]}{c.unit}</strong>
          </span>
          <input
            type="range"
            min={c.min}
            max={c.max}
            step={c.step}
            value={deltas[c.name]}
            onChange={(e) => setDeltas((d) => ({ ...d, [c.name]: e.target.value }))}
          />
        </label>
      ))}
      {error && <p className="error">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? 'Simulating...' : 'Simulate'}</button>

      {out && (
        <div className="bubble miku-answer">
          <p>
            <span className={'risk-' + out.before.risk_label.toLowerCase()}>{out.before.risk_label}</span>
            {' → '}
            <strong className={'risk-' + out.after.risk_label.toLowerCase()}>{out.after.risk_label}</strong>
          </p>
          {out.aura_message && <p className="muted small">{out.aura_message}</p>}
        </div>
      )}
    </form>
  )
}
