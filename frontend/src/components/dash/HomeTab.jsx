import { useState } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { MOODS, tierFor } from '../../utils/affection.js'
import NumberField from './NumberField.jsx'

// Limits requested for the check-in. Edit min/max here.
const FIELDS = [
  { name: 'sleep_duration', label: 'Sleep duration', unit: 'h', min: 0, max: 24, step: 0.5 },
  { name: 'sleep_quality', label: 'Sleep quality', unit: '/ 10', min: 1, max: 10, step: 1 },
  { name: 'study_hours', label: 'Study hours', unit: 'h', min: 0, max: 24, step: 0.5 },
  { name: 'screen_time', label: 'Screen time', unit: 'h', min: 0, max: 24, step: 0.5 },
  { name: 'caffeine_intake', label: 'Caffeine', unit: 'cups', min: 0, max: 10, step: 1 },
]

function StatusCard({ mood, message, points }) {
  const cfg = MOODS[mood] || MOODS.neutral
  const pts = points ?? 0
  const pct = Math.min(100, Math.round((pts / 15) * 100))
  return (
    <div className="d-card">
      <div className="d-card-head">
        <h3>AURA says</h3>
        <span className="d-pill">{cfg.label}</span>
      </div>
      <p className="d-quote">{message || 'Hmph. Log your day so I can see how badly you are doing.'}</p>
      <div className="d-meter-row">
        <span className="d-muted">Affection</span>
        <strong>
          {pts} pts · {tierFor(pts)}
        </strong>
      </div>
      <div className="d-meter" aria-hidden="true">
        <div style={{ width: pct + '%' }} />
      </div>
    </div>
  )
}

function RiskCard({ result }) {
  const rows = ['Low', 'Moderate', 'High']
  if (!result) {
    return (
      <div className="d-card">
        <h3>Burnout risk</h3>
        <p className="d-muted">Waiting for your check-in.</p>
      </div>
    )
  }
  const probs = result.risk_probabilities || {}
  return (
    <div className="d-card">
      <div className="d-card-head">
        <h3>Burnout risk</h3>
        <span className={'d-pill risk-' + result.risk_label.toLowerCase()}>{result.risk_label}</span>
      </div>
      {rows.map((label) => {
        const pct = Math.round((probs[label] || 0) * 100)
        return (
          <div key={label} className="d-bar-row">
            <div className="d-meter-row">
              <span>{label}</span>
              <span className="d-muted">{pct}%</span>
            </div>
            <div className="d-bar">
              <div className={'fill-' + label.toLowerCase()} style={{ width: pct + '%' }} />
            </div>
          </div>
        )
      })}
      <p className="d-muted d-small">
        Davao City: {result.temperature_c} °C {result.weather_live ? '(live)' : '(default, no live weather)'}
      </p>
    </div>
  )
}

function CheckinCard({ onSubmit, busy }) {
  const [values, setValues] = useState({
    sleep_duration: 6.5,
    sleep_quality: 6,
    study_hours: 5,
    screen_time: 4.5,
    caffeine_intake: 2,
  })

  function handleSubmit(e) {
    e.preventDefault()
    onSubmit(values)
  }

  return (
    <form className="d-card" onSubmit={handleSubmit}>
      <div className="d-card-head">
        <h3>Daily check-in</h3>
        <span className="d-muted d-small">Enter today&apos;s numbers</span>
      </div>
      <div className="d-fields">
        {FIELDS.map((f) => (
          <NumberField
            key={f.name}
            {...f}
            value={values[f.name]}
            onChange={(v) => setValues((s) => ({ ...s, [f.name]: v }))}
          />
        ))}
      </div>
      <button type="submit" className="d-btn d-btn-primary d-btn-block" disabled={busy}>
        {busy ? 'Analyzing...' : 'Analyze my day'}
      </button>
    </form>
  )
}

function HistoryCard({ history }) {
  if (!history || history.length === 0) {
    return (
      <div className="d-card">
        <h3>Last 7 days</h3>
        <p className="d-muted">No check-ins yet.</p>
      </div>
    )
  }
  const data = history.map((h) => ({
    day: String(h.log_date).slice(5),
    sleep: Number(h.hours_slept),
    debt: Number(h.calculated_sleep_debt),
  }))
  return (
    <div className="d-card">
      <h3>Last 7 days</h3>
      <div className="d-chart">
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis dataKey="day" stroke="var(--muted)" fontSize={12} />
            <YAxis stroke="var(--muted)" fontSize={12} />
            <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, color: 'var(--text)' }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Line type="monotone" dataKey="sleep" name="Sleep (h)" stroke="var(--primary)" strokeWidth={2} dot={{ r: 3 }} />
            <Line type="monotone" dataKey="debt" name="Sleep debt (h)" stroke="var(--high)" strokeWidth={2} dot={{ r: 3 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

// Miku's analysis after a check-in (thought, recommendations). The chat itself lives on the Chat tab.
function MikuRead({ state }) {
  const data = state.data
  return (
    <div className="d-card">
      <h3>Miku&apos;s read</h3>
      {state.status === 'idle' && <p className="d-muted">Do a check-in and I will tell you what I think.</p>}
      {state.status === 'thinking' && <p className="d-muted">Miku is thinking...</p>}
      {state.status === 'error' && <p className="d-error">{state.error}</p>}
      {data && (
        <>
          {data.thought && <p className="d-thought">{data.thought}</p>}
          {data.recommendations?.length > 0 && (
            <>
              <h4 className="d-h4">Recommendations</h4>
              <ul className="d-list">
                {data.recommendations.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}
          {data.prediction?.range_warnings?.length > 0 && (
            <p className="d-muted d-small">
              Heads up: {data.prediction.range_warnings.join('; ')}. My model has not seen values like that.
            </p>
          )}
          {data.degraded && <p className="d-muted d-small">One of my brains was offline, so a backup answered.</p>}
        </>
      )}
    </div>
  )
}

export default function HomeTab({ dash, result, message, mikuState, onCheckin, busy }) {
  return (
    <div className="d-grid">
      <div className="d-col">
        <StatusCard mood={dash?.current_mood_state} message={message} points={dash?.affection_points} />
        <RiskCard result={result} />
        <MikuRead state={mikuState} />
      </div>
      <div className="d-col">
        <CheckinCard onSubmit={onCheckin} busy={busy} />
        <HistoryCard history={dash?.history} />
      </div>
    </div>
  )
}
