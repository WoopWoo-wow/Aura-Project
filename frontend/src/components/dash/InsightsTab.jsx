import { useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import { miku } from '../../api/miku.js'

function Knowledge() {
  const [open, setOpen] = useState(false)
  const [k, setK] = useState(null)
  const [error, setError] = useState('')

  async function toggle() {
    const next = !open
    setOpen(next)
    if (next && !k) {
      try {
        setK(await miku.knowledge())
      } catch (err) {
        setError(err.message)
      }
    }
  }

  const importance = k ? Object.entries(k.feature_importance || {}) : []
  const maxImp = importance.length ? Math.max(...importance.map(([, v]) => v)) : 1

  return (
    <div className="d-card">
      <div className="d-card-head">
        <h3>What Miku knows about her models</h3>
        <button type="button" className="d-btn d-btn-ghost" onClick={toggle} aria-expanded={open}>
          {open ? 'Hide' : 'Show'}
        </button>
      </div>
      {open && error && <p className="d-error">{error}</p>}
      {open && !k && !error && <p className="d-muted">Loading...</p>}
      {open && k && (
        <>
          <p className="d-small">
            Deployed: <strong>{k.deployed_model}</strong>
            {k.rows ? ` · trained on ${k.rows} rows` : ''}
            {k.test_accuracy != null ? ` · test accuracy ${Math.round(k.test_accuracy * 100)}%` : ''}
          </p>
          {k.cv_results?.length > 0 && (
            <table className="d-table">
              <thead>
                <tr><th>Model ({k.cv_folds}-fold CV)</th><th>Accuracy</th><th>F1</th></tr>
              </thead>
              <tbody>
                {k.cv_results.map((r) => (
                  <tr key={r.model}><td>{r.model}</td><td>{r.accuracy.toFixed(2)}</td><td>{r.f1.toFixed(2)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          {importance.length > 0 && <h4 className="d-h4">What drives the prediction</h4>}
          {importance.map(([name, v]) => (
            <div key={name} className="d-bar-row">
              <div className="d-meter-row">
                <span>{name.replace('_', ' ')}</span>
                <span className="d-muted">{Math.round(v * 100)}%</span>
              </div>
              <div className="d-bar"><div className="fill-primary" style={{ width: (v / maxImp) * 100 + '%' }} /></div>
            </div>
          ))}
          <h4 className="d-h4">Honest limits</h4>
          <ul className="d-list d-muted d-small">
            {(k.honest_notes || []).map((n) => <li key={n}>{n}</li>)}
          </ul>
        </>
      )}
    </div>
  )
}

// Personal insights (/api/insights), recovery plan (/api/recovery) and weather bands (/api/miku/analytics/weather).
export default function InsightsTab({ refreshKey }) {
  const [insights, setInsights] = useState(null)
  const [recovery, setRecovery] = useState(null)
  const [weather, setWeather] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    api.insights().then((d) => alive && setInsights(d)).catch((e) => alive && setError(e.message))
    api.recovery().then((d) => alive && setRecovery(d)).catch(() => {})
    miku.weatherAnalysis().then((d) => alive && setWeather(d)).catch(() => alive && setWeather({ ready: false, message: 'Analytics unavailable.' }))
    return () => {
      alive = false
    }
  }, [refreshKey])

  return (
    <div className="d-stack">
      {error && <p className="d-error">{error}</p>}

      <div className="d-grid d-grid-even">
        <div className="d-card">
          <h3>3-day recap</h3>
          {!insights && <p className="d-muted">Loading...</p>}
          {insights && <p className="d-lead">{insights.recap.message}</p>}
          {insights?.recap.status === 'ready' && (
            <div className="d-stats">
              <div><span className="d-muted d-small">Best night</span><strong>{insights.recap.best_day.hours_slept}h</strong><span className="d-muted d-small">{insights.recap.best_day.date}</span></div>
              <div><span className="d-muted d-small">Worst night</span><strong>{insights.recap.worst_day.hours_slept}h</strong><span className="d-muted d-small">{insights.recap.worst_day.date}</span></div>
            </div>
          )}
        </div>

        <div className="d-card">
          <h3>Recovery plan</h3>
          {!recovery && <p className="d-muted">Loading...</p>}
          {recovery && <p className="d-lead">{recovery.message}</p>}
          {recovery?.options?.length > 0 && (
            <table className="d-table">
              <thead><tr><th>Sleep per night</th><th>Nights to clear debt</th></tr></thead>
              <tbody>
                {recovery.options.map((o) => (
                  <tr key={o.sleep_hours_per_night}>
                    <td>{o.sleep_hours_per_night}h (+{o.extra_hours_per_night}h)</td>
                    <td>{o.nights_needed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <div className="d-card">
        <h3>Your patterns</h3>
        <div className="d-patterns">
          {insights?.patterns.map((p) => (
            <div key={p.key} className="d-pattern">
              <div className="d-card-head">
                <strong>{p.title}</strong>
                <span className="d-pill">{p.status}</span>
              </div>
              <p className="d-muted d-small">{p.text}</p>
            </div>
          ))}
          {!insights && <p className="d-muted">Loading...</p>}
        </div>
      </div>

      <div className="d-card">
        <h3>Heat and sleep</h3>
        {!weather && <p className="d-muted">Loading...</p>}
        {weather && !weather.ready && <p className="d-muted">{weather.message}</p>}
        {weather?.ready && (
          <>
            <table className="d-table">
              <thead>
                <tr><th>Temp band</th><th>You (n, sleep)</th><th>Everyone (n, sleep, high risk)</th></tr>
              </thead>
              <tbody>
                {weather.bands.map((b) => (
                  <tr key={b.band}>
                    <td>{b.band}{b.min_temp_c != null && b.band !== 'Cool' ? ` ${b.min_temp_c}+` : ''}</td>
                    <td>{b.mine.n ? `${b.mine.n}, ${b.mine.avg_sleep}h` : '-'}</td>
                    <td>{b.everyone.n ? `${b.everyone.n}, ${b.everyone.avg_sleep}h, ${Math.round((b.everyone.high_risk_share || 0) * 100)}%` : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="d-muted d-small">{weather.note}</p>
          </>
        )}
      </div>

      <Knowledge />
    </div>
  )
}
