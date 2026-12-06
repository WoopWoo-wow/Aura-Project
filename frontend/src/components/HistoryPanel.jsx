import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client.js'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const METRICS = {
  hours_slept: { label: 'Sleep (hours)', color: '#c4f277' },
  study_hours: { label: 'Study (hours)', color: '#83d7ff' },
  caffeine_cups: { label: 'Caffeine (cups)', color: '#ffb86b' },
  risk_level: { label: 'Risk level (0 low – 2 high)', color: '#ff83b7' },
}

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const dateString = (date) => {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function entryValues(entry) {
  return {
    sleep_duration: entry.hours_slept,
    sleep_quality: entry.sleep_quality,
    study_hours: entry.study_hours ?? 0,
    screen_time: entry.screen_time ?? 0,
    caffeine_intake: entry.caffeine_cups,
  }
}

export default function HistoryPanel({ refreshKey }) {
  const [month, setMonth] = useState(() => {
    const now = new Date()
    return new Date(now.getFullYear(), now.getMonth(), 1)
  })
  const [calendar, setCalendar] = useState(null)
  const [selected, setSelected] = useState(null)
  const [range, setRange] = useState(() => {
    const end = new Date()
    const start = new Date()
    start.setDate(start.getDate() - 29)
    return { from: dateString(start), to: dateString(end) }
  })
  const [metric, setMetric] = useState('hours_slept')
  const [trends, setTrends] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const entries = useMemo(
    () => Object.fromEntries((calendar?.days || []).map((day) => [day.log_date, day])),
    [calendar],
  )

  useEffect(() => {
    let active = true
    api.calendar(month.getFullYear(), month.getMonth() + 1)
      .then((data) => active && setCalendar(data))
      .catch((err) => active && setError(err.message))
    return () => { active = false }
  }, [month, refreshKey])

  useEffect(() => {
    let active = true
    api.historyTrends(range.from, range.to)
      .then((data) => active && setTrends(data.days))
      .catch((err) => active && setError(err.message))
    return () => { active = false }
  }, [range, refreshKey])

  const gridDays = useMemo(() => {
    const offset = (month.getDay() + 6) % 7
    const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()
    const total = Math.ceil((offset + count) / 7) * 7
    return Array.from({ length: total }, (_, index) => {
      const dayNumber = index - offset + 1
      return dayNumber > 0 && dayNumber <= count ? dayNumber : null
    })
  }, [month])

  const trendData = trends.map((day) => ({
    ...day,
    day: day.log_date.slice(5),
    value: day[metric],
  }))

  function moveMonth(amount) {
    setMonth((current) => new Date(current.getFullYear(), current.getMonth() + amount, 1))
  }

  function chooseDay(day) {
    setSelected({ log_date: day.log_date, ...entryValues(day) })
    setError('')
  }

  async function saveEdit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.editCheckin(selected.log_date, {
        ...Object.fromEntries(
          Object.entries(selected)
            .filter(([key]) => key !== 'log_date')
            .map(([key, value]) => [key, Number(value)]),
        ),
      })
      setSelected(null)
      setCalendar(await api.calendar(month.getFullYear(), month.getMonth() + 1))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function deleteSelected() {
    if (!window.confirm(`Permanently delete the check-in for ${selected.log_date}?`)) return
    setBusy(true)
    setError('')
    try {
      await api.deleteCheckin(selected.log_date)
      setSelected(null)
      setCalendar(await api.calendar(month.getFullYear(), month.getMonth() + 1))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function exportCsv() {
    setError('')
    try {
      const blob = await api.exportHistory()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = 'aura-checkins.csv'
      anchor.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="insights-grid">
      {error && <p className="error">{error}</p>}
      <section className="card">
        <div className="row-between">
          <div>
            <h3>Calendar history</h3>
            <p className="muted small">Choose a saved day to review or edit its check-in.</p>
          </div>
          <button type="button" className="secondary" onClick={exportCsv}>Export CSV</button>
        </div>
        <div className="row-between history-month">
          <button type="button" className="secondary" aria-label="Previous month" onClick={() => moveMonth(-1)}>‹</button>
          <strong>{month.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</strong>
          <button type="button" className="secondary" aria-label="Next month" onClick={() => moveMonth(1)}>›</button>
        </div>
        <div className="history-calendar" role="grid" aria-label="Check-in calendar">
          {WEEKDAYS.map((day) => <span className="history-weekday" key={day}>{day}</span>)}
          {gridDays.map((day, index) => {
            if (!day) return <span className="history-day empty" key={`empty-${index}`} />
            const isoDate = dateString(new Date(month.getFullYear(), month.getMonth(), day))
            const entry = entries[isoDate]
            return (
              <button
                type="button"
                role="gridcell"
                key={isoDate}
                className={`history-day${entry ? ' has-entry' : ''}${selected?.log_date === isoDate ? ' selected' : ''}`}
                title={entry ? `${entry.hours_slept} hours sleep, ${entry.risk_label} risk` : 'No check-in'}
                onClick={() => entry && chooseDay(entry)}
                disabled={!entry}
              >
                {day}
                {entry && <span aria-hidden="true" className="history-day-dot" />}
              </button>
            )
          })}
        </div>
        {selected && (
          <form className="history-edit" onSubmit={saveEdit}>
            <h4>Edit check-in · {selected.log_date}</h4>
            {[
              ['sleep_duration', 'Sleep (hours)', 0, 24, 0.5],
              ['sleep_quality', 'Sleep quality (1–10)', 1, 10, 1],
              ['study_hours', 'Study (hours)', 0, 16, 0.5],
              ['screen_time', 'Screen time (hours)', 0, 16, 0.5],
              ['caffeine_intake', 'Caffeine (cups)', 0, 10, 1],
            ].map(([field, label, min, max, step]) => (
              <label key={field}>
                {label}
                <input
                  type="number"
                  min={min}
                  max={max}
                  step={step}
                  required
                  value={selected[field]}
                  onChange={(event) => setSelected((value) => ({ ...value, [field]: event.target.value }))}
                />
              </label>
            ))}
            <div className="row-between">
              <button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</button>
              <button type="button" className="secondary" onClick={deleteSelected} disabled={busy}>Delete day</button>
              <button type="button" className="secondary" onClick={() => setSelected(null)} disabled={busy}>Cancel</button>
            </div>
          </form>
        )}
      </section>

      <section className="card">
        <div className="row-between">
          <div>
            <h3>Long-term trends</h3>
            <p className="muted small">Filter your own check-ins by date and metric.</p>
          </div>
          <select aria-label="Trend metric" value={metric} onChange={(event) => setMetric(event.target.value)}>
            {Object.entries(METRICS).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
          </select>
        </div>
        <div className="history-range">
          <label>From <input type="date" required value={range.from} max={range.to} onChange={(event) => setRange((value) => ({ ...value, from: event.target.value }))} /></label>
          <label>To <input type="date" required value={range.to} min={range.from} max={dateString(new Date())} onChange={(event) => setRange((value) => ({ ...value, to: event.target.value }))} /></label>
        </div>
        {trendData.length ? (
          <div className="chart-box">
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={trendData} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
                <CartesianGrid stroke="rgba(233, 225, 255, 0.1)" strokeDasharray="3 5" />
                <XAxis dataKey="day" stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip />
                <Line type="monotone" dataKey="value" name={METRICS[metric].label} stroke={METRICS[metric].color} strokeWidth={2.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : <p className="muted">No check-ins in this date range.</p>}
      </section>
    </div>
  )
}
