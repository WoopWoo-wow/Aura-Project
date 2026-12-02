import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../../api/client.js'
import { miku } from '../../api/miku.js'
import NumberField from './NumberField.jsx'

const LEVEL_COLOR = ['var(--low)', 'var(--moderate)', 'var(--high)']
const LEVEL_NAME = ['Low', 'Moderate', 'High']

const CONTROLS = [
  { name: 'sleep_delta', label: 'Sleep', unit: 'h', min: -4, max: 4, step: 0.5 },
  { name: 'quality_delta', label: 'Sleep quality', unit: 'pts', min: -5, max: 5, step: 1 },
  { name: 'caffeine_delta', label: 'Caffeine', unit: 'cups', min: -5, max: 5, step: 1 },
  { name: 'study_delta', label: 'Study', unit: 'h', min: -6, max: 6, step: 0.5 },
  { name: 'screen_delta', label: 'Screen time', unit: 'h', min: -6, max: 6, step: 0.5 },
]
const ZERO = { sleep_delta: 0, quality_delta: 0, caffeine_delta: 0, study_delta: 0, screen_delta: 0 }

function Forecast({ voice, refreshKey }) {
  const [outlook, setOutlook] = useState(null)
  const [error, setError] = useState('')
  const [comment, setComment] = useState(null)
  const [busy, setBusy] = useState(false)
  const [audio, setAudio] = useState(null)

  useEffect(() => {
    let alive = true
    miku
      .outlook()
      .then((o) => alive && setOutlook(o))
      .catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [refreshKey])

  async function explain() {
    voice.unlock()
    setBusy(true)
    try {
      const res = await miku.outlookComment(voice.enabled)
      setComment(res)
      if (res.audio_base64) {
        const a = { b64: res.audio_base64, mime: res.audio_mime }
        setAudio(a)
        if (voice.enabled) voice.play(a.b64, a.mime)
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (error) return <div className="d-card"><h3>Risk outlook</h3><p className="d-error">{error}</p></div>
  if (!outlook) return <div className="d-card"><h3>Risk outlook</h3><p className="d-muted">Looking at the forecast...</p></div>
  if (outlook.status !== 'ready') {
    return <div className="d-card"><h3>Risk outlook</h3><p className="d-muted">{outlook.message}</p></div>
  }

  const data = outlook.days.map((d) => ({
    day: d.weekday.slice(0, 3),
    level: d.steady.level + 1, // +1 so a Low day still shows a short bar
    real: d.steady.level,
    temp: d.temp_max_c,
  }))

  return (
    <div className="d-card">
      <div className="d-card-head">
        <h3>Risk outlook, next 7 days</h3>
        <span className={'d-pill risk-' + outlook.peak_label.toLowerCase()}>{outlook.alert ? 'Watch out' : 'Calm'}</span>
      </div>
      <p className="d-lead">{outlook.headline}</p>

      <div className="d-chart">
        <ResponsiveContainer width="100%" height={190}>
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="day" stroke="var(--muted)" fontSize={12} />
            <YAxis hide domain={[0, 3]} />
            <Tooltip
              cursor={{ fill: 'var(--surface-2)' }}
              contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, color: 'var(--text)' }}
              formatter={(_, __, p) => [LEVEL_NAME[p.payload.real] + ' risk', p.payload.temp + ' °C']}
            />
            <Bar dataKey="level" radius={[6, 6, 0, 0]}>
              {data.map((d, i) => (
                <Cell key={i} fill={LEVEL_COLOR[d.real]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="d-days">
        {outlook.days.map((d) => (
          <div key={d.date} className="d-day">
            <span className="d-day-name">{d.weekday.slice(0, 3)}</span>
            <span className="d-muted d-small">{d.date.slice(5)}</span>
            <strong className={'risk-' + d.steady.label.toLowerCase()}>{d.steady.label}</strong>
            <span className="d-small">{d.temp_max_c} °C</span>
            {d.rain_chance != null && <span className="d-muted d-small">{d.rain_chance}% rain</span>}
            {d.weather_raises_risk && <span className="d-flag">Heat raises risk</span>}
          </div>
        ))}
      </div>

      <p className="d-muted d-small">
        {outlook.weather_live ? 'Forecast: Open-Meteo (live).' : 'No live forecast, assumed 30 °C.'} {outlook.honest_note}
      </p>

      <button type="button" className="d-btn d-btn-primary" onClick={explain} disabled={busy}>
        {busy ? 'Miku is thinking...' : 'Ask Miku to explain'}
      </button>

      {comment && (
        <div className="d-callout">
          {comment.thought && <p className="d-thought">{comment.thought}</p>}
          <p>{comment.say}</p>
          {comment.recommendations?.length > 0 && (
            <ul className="d-list">
              {comment.recommendations.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          {audio && (
            <button type="button" className="d-btn d-btn-ghost" onClick={voice.speaking ? voice.stop : () => voice.play(audio.b64, audio.mime)}>
              {voice.speaking ? 'Stop voice' : 'Replay voice'}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

function WhatIf({ lastInputs }) {
  const [deltas, setDeltas] = useState(ZERO)
  const [out, setOut] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (!lastInputs) {
    return (
      <div className="d-card">
        <h3>What if...?</h3>
        <p className="d-muted">Do a check-in on the Home tab first, then come back and change something.</p>
      </div>
    )
  }

  async function run(e) {
    e.preventDefault()
    setBusy(true)
    try {
      setOut(await api.whatif({ current: lastInputs, ...deltas }))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="d-card" onSubmit={run}>
      <h3>What if...?</h3>
      <p className="d-muted d-small">Starts from your last check-in. Enter a change for each habit, then simulate.</p>
      <div className="d-fields">
        {CONTROLS.map((c) => (
          <NumberField key={c.name} {...c} signed value={deltas[c.name]} onChange={(v) => setDeltas((d) => ({ ...d, [c.name]: v }))} />
        ))}
      </div>
      {error && <p className="d-error">{error}</p>}
      <button type="submit" className="d-btn d-btn-primary d-btn-block" disabled={busy}>
        {busy ? 'Simulating...' : 'Simulate'}
      </button>
      {out && (
        <div className="d-callout">
          <p className="d-shift">
            <span className={'risk-' + out.before.risk_label.toLowerCase()}>{out.before.risk_label}</span>
            <span aria-hidden="true"> → </span>
            <strong className={'risk-' + out.after.risk_label.toLowerCase()}>{out.after.risk_label}</strong>
          </p>
          <p className="d-muted d-small">{out.aura_message}</p>
        </div>
      )}
    </form>
  )
}

export default function OutlookTab({ voice, refreshKey, lastInputs }) {
  return (
    <div className="d-grid d-grid-even">
      <div className="d-col">
        <Forecast voice={voice} refreshKey={refreshKey} />
      </div>
      <div className="d-col">
        <WhatIf lastInputs={lastInputs} />
      </div>
    </div>
  )
}
