import { useEffect, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const dateString = (date) => {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function formatStatus(status) {
  if (status === 'ready') return 'Available'
  if (status === 'locked') return 'Building'
  return status || 'Building'
}

// Personal insights (existing /api/insights), recovery plan (/api/recovery) and
// weather-band analytics from the star schema (/api/miku/analytics/weather).
export default function InsightsPanel({ refreshKey }) {
  const [insights, setInsights] = useState(null)
  const [recovery, setRecovery] = useState(null)
  const [weather, setWeather] = useState(null)
  const [trends, setTrends] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    const end = new Date()
    const start = new Date()
    start.setDate(start.getDate() - 29)
    api.insights().then((d) => alive && setInsights(d)).catch((e) => alive && setError(e.message))
    api.recovery().then((d) => alive && setRecovery(d)).catch(() => {})
    api.historyTrends(dateString(start), dateString(end))
      .then((d) => alive && setTrends(d.days))
      .catch((e) => alive && setError(e.message))
    miku.weatherAnalysis().then((d) => alive && setWeather(d)).catch(() => alive && setWeather({ ready: false, message: 'Analytics unavailable.' }))
    return () => {
      alive = false
    }
  }, [refreshKey])

  const sleepTrend = trends.map((day) => ({
    date: day.log_date.slice(5),
    sleep: day.hours_slept,
  }))
  const qualityTrend = trends.map((day) => ({
    date: day.log_date.slice(5),
    quality: day.sleep_quality,
  })).filter((day) => day.quality != null)

  return (
    <>
      {error && <p className="error">{error}</p>}

      <div className="insights-grid">
        <div className="card insights-overview">
          <div className="card-heading">
            <div>
              <p className="section-kicker">30-DAY OVERVIEW</p>
              <h3>Sleep and recovery summary</h3>
            </div>
            {insights?.weekly_recap && (
              <span className="pill">{insights.weekly_recap.status === 'ready' ? 'Updated' : 'Building'}</span>
            )}
          </div>
          {insights?.weekly_recap ? (
            <>
              <p className="insights-summary">{insights.weekly_recap.message}</p>
              {insights.weekly_recap.status === 'ready' && (
                <div className="insights-metrics">
                  <div><strong>{insights.weekly_recap.average_sleep_hours ?? '-'}h</strong><span>Weekly average</span></div>
                  <div><strong>{insights.weekly_recap.nights_at_target ?? 0}</strong><span>Nights at target</span></div>
                  <div><strong>{insights.weekly_recap.checkins ?? 0}</strong><span>Check-ins logged</span></div>
                </div>
              )}
            </>
          ) : <p className="muted">Loading weekly summary...</p>}
        </div>

        <div className="card insights-chart-card">
          <div className="card-heading">
            <div>
              <p className="section-kicker">TREND</p>
              <h3>Sleep duration</h3>
            </div>
            <span className="pill">Last 30 days</span>
          </div>
          {sleepTrend.length ? (
            <div className="chart-box">
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={sleepTrend} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
                  <CartesianGrid stroke="rgba(233, 225, 255, 0.1)" strokeDasharray="3 5" />
                  <XAxis dataKey="date" stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis domain={[0, 'dataMax + 2']} stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                  <Tooltip formatter={(value) => [`${value}h`, 'Sleep']} />
                  <Line type="monotone" dataKey="sleep" name="Sleep" stroke="#c4f277" strokeWidth={3} dot={{ r: 3, fill: '#c4f277' }} activeDot={{ r: 5 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="muted">No sleep history in this period.</p>}
        </div>

        <div className="card insights-chart-card">
          <div className="card-heading">
            <div>
              <p className="section-kicker">TREND</p>
              <h3>Sleep quality</h3>
            </div>
            <span className="pill">Last 30 days</span>
          </div>
          {qualityTrend.length ? (
            <div className="chart-box">
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={qualityTrend} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
                  <CartesianGrid stroke="rgba(233, 225, 255, 0.1)" strokeDasharray="3 5" />
                  <XAxis dataKey="date" stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis domain={[0, 10]} stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                  <Tooltip formatter={(value) => [`${value}/10`, 'Quality']} />
                  <Line type="monotone" dataKey="quality" name="Quality" stroke="#87e2dc" strokeWidth={3} dot={{ r: 3, fill: '#87e2dc' }} activeDot={{ r: 5 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="muted">No quality ratings in this period.</p>}
        </div>

        <div className="card">
          <p className="section-kicker">RECENT REVIEW</p>
          <h3>Three-day recap</h3>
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
          <p className="section-kicker">DATA SOURCE</p>
          <h3>What these insights use</h3>
          <p className="muted small">
            These summaries use your saved check-ins for the last 30 days. Chart values are
            self-reported; missing entries are not treated as zero. Weather comparisons are
            descriptive and do not establish causation.
          </p>
        </div>

        <div className="card">
          <h3>Your patterns</h3>
          {insights?.patterns.map((p) => (
            <div key={p.key} className="insight-row">
              <div className="row-between">
                <strong className="small">{p.title}</strong>
                <span className="pill">{formatStatus(p.status)}</span>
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
