import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { miku } from '../api/miku.js'

const LEVEL_COLOR = ['#c4f277', '#ffd477', '#ff83b7']
const LEVEL_NAME = ['Low', 'Moderate', 'High']

// Look-ahead risk: next 7 days from your habits + the Open-Meteo forecast.
export default function OutlookCard({ voice, refreshKey, weatherLocation }) {
  const [outlook, setOutlook] = useState(null)
  const [error, setError] = useState('')
  const [comment, setComment] = useState(null)
  const [busy, setBusy] = useState(false)
  const [audio, setAudio] = useState(null)

  useEffect(() => {
    let alive = true
    miku
      .outlook(weatherLocation)
      .then((o) => {
        if (alive) {
          setError('')
          setOutlook(o)
        }
      })
      .catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [refreshKey, weatherLocation])

  async function explain() {
    voice.unlock()
    setBusy(true)
    try {
      const location = {
        ...(weatherLocation || {}),
        timezone: weatherLocation?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
      }
      const res = await miku.outlookComment(voice.enabled, location)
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

  if (error) return <div className="card"><h3>Risk outlook</h3><p className="error">{error}</p></div>
  if (!outlook) return <div className="card"><h3>Risk outlook</h3><p className="muted">Looking at the forecast...</p></div>
  if (outlook.status !== 'ready') {
    return (
      <div className="card">
        <h3>Risk outlook</h3>
        <p className="muted">{outlook.message}</p>
      </div>
    )
  }

  const data = outlook.days.map((d) => ({
    day: d.weekday.slice(0, 3),
    level: d.steady.level + 1, // +1 so a Low day still shows a short bar
    real: d.steady.level,
    temp: d.temp_max_c,
    heat: d.weather_raises_risk,
    trend: d.trend ? d.trend.label : null,
  }))

  return (
    <div className="card">
      <div className="row-between">
        <h3>Risk outlook (next 7 days)</h3>
        <span className={'pill risk-' + outlook.peak_label.toLowerCase()}>{outlook.alert ? 'Watch out' : 'Calm'}</span>
      </div>

      <p className="outlook-headline">{outlook.headline}</p>

      <div className="chart-box">
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
            <CartesianGrid stroke="rgba(233, 225, 255, 0.1)" strokeDasharray="3 5" vertical={false} />
            <XAxis dataKey="day" stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
            <YAxis hide domain={[0, 3]} />
            <Tooltip
              cursor={{ fill: 'rgba(255, 255, 255, 0.04)' }}
              contentStyle={{ background: '#201b2d', border: '1px solid rgba(233, 225, 255, 0.14)', borderRadius: 12, color: '#f5f2ff' }}
              formatter={(_, __, p) => [LEVEL_NAME[p.payload.real] + ' risk', p.payload.temp + ' C']}
            />
            <Bar dataKey="level" radius={[6, 6, 0, 0]}>
              {data.map((d, i) => (
                <Cell key={i} fill={LEVEL_COLOR[d.real]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <table>
        <thead>
          <tr>
            <th>Day</th>
            <th>Max temp</th>
            <th>Risk</th>
            <th>Heat</th>
          </tr>
        </thead>
        <tbody>
          {outlook.days.map((d) => (
            <tr key={d.date}>
              <td>{d.weekday.slice(0, 3)} {d.date.slice(5)}</td>
              <td>{d.temp_max_c} C{d.rain_chance != null ? ` · ${d.rain_chance}% rain` : ''}</td>
              <td className={'risk-' + d.steady.label.toLowerCase()}>{d.steady.label}</td>
              <td>{d.weather_raises_risk ? 'raises risk' : '-'}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <p className="muted small">
        {outlook.weather_live ? 'Forecast: Open-Meteo (live).' : 'No live local forecast; 30 C is used as a model fallback, not an observation.'} {outlook.honest_note}
      </p>

      <button type="button" onClick={explain} disabled={busy}>
        {busy ? 'Miku is thinking...' : 'Ask Miku to explain'}
      </button>

      {comment && (
        <div className="bubble miku-answer">
          {comment.thought && <p className="miku-thought small">💭 {comment.thought}</p>}
          <p>{comment.say}</p>
          {comment.recommendations?.length > 0 && (
            <ul className="miku-recs">
              {comment.recommendations.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          {audio && (
            <button type="button" className="secondary miku-play" onClick={voice.speaking ? voice.stop : () => voice.play(audio.b64, audio.mime)}>
              {voice.speaking ? 'Stop' : 'Replay voice'}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
