import { useEffect, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'

// Personal insights (existing /api/insights), recovery plan (/api/recovery) and
// weather-band analytics from the star schema (/api/miku/analytics/weather).
export default function InsightsPanel({ refreshKey }) {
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
    <>
      {error && <p className="error">{error}</p>}

      <div className="insights-grid">
        <div className="card">
          <h3>3-day recap</h3>
          {!insights && <p className="muted">Loading...</p>}
          {insights && <p>{insights.recap.message}</p>}
          {insights?.recap.status === 'ready' && (
            <p className="muted small">
              Best night: {insights.recap.best_day.hours_slept}h on {insights.recap.best_day.date} · Worst:{' '}
              {insights.recap.worst_day.hours_slept}h on {insights.recap.worst_day.date}
            </p>
          )}
        </div>

        <div className="card">
          <h3>Your patterns</h3>
          {insights?.patterns.map((p) => (
            <div key={p.key} className="insight-row">
              <div className="row-between">
                <strong className="small">{p.title}</strong>
                <span className="pill">{p.status}</span>
              </div>
              <p className="muted small">{p.text}</p>
            </div>
          ))}
        </div>

        <div className="card">
          <h3>Recovery plan</h3>
          {!recovery && <p className="muted">Loading...</p>}
          {recovery && <p>{recovery.message}</p>}
          {recovery?.options?.length > 0 && (
            <table>
              <thead>
                <tr><th>Sleep per night</th><th>Nights to clear debt</th></tr>
              </thead>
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

        <div className="card">
          <h3>Heat and sleep (star schema)</h3>
          {!weather && <p className="muted">Loading...</p>}
          {weather && !weather.ready && <p className="muted">{weather.message}</p>}
          {weather?.ready && (
            <>
              <table>
                <thead>
                  <tr><th>Temp band</th><th>You (n, sleep)</th><th>Everyone (n, sleep, high risk)</th></tr>
                </thead>
                <tbody>
                  {weather.bands.map((b) => (
                    <tr key={b.band}>
                      <td>{b.band}{b.min_temp_c != null && b.band !== 'Cool' ? ` ${b.min_temp_c}+` : ''}</td>
                      <td>{b.mine.n ? `${b.mine.n}, ${b.mine.avg_sleep}h` : '-'}</td>
                      <td>
                        {b.everyone.n
                          ? `${b.everyone.n}, ${b.everyone.avg_sleep}h, ${Math.round((b.everyone.high_risk_share || 0) * 100)}%`
                          : '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="muted small">{weather.note}</p>
            </>
          )}
        </div>
      </div>
    </>
  )
}
