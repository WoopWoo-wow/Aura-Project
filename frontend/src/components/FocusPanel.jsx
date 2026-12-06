import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'

const FOCUS_SECONDS = 25 * 60
const SHORT_BREAK_SECONDS = 5 * 60
const LONG_BREAK_SECONDS = 15 * 60

function localDateString(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function formatTime(seconds) {
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

export default function FocusPanel({ userKey }) {
  const [phase, setPhase] = useState('ready')
  const [remaining, setRemaining] = useState(FOCUS_SECONDS)
  const [active, setActive] = useState(false)
  const [sessions, setSessions] = useState([])
  const [sessionRefresh, setSessionRefresh] = useState(0)
  const cycleStorageKey = `aura-focus-cycle-${userKey}`
  const [completedCount, setCompletedCount] = useState(() => {
    const savedCount = Number(localStorage.getItem(cycleStorageKey))
    return Number.isInteger(savedCount) && savedCount >= 0 ? savedCount % 4 : 0
  })
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const endAt = useRef(null)
  const startedAt = useRef(null)

  useEffect(() => {
    let active = true
    api.focusSessions()
      .then((data) => active && setSessions(data.sessions))
      .catch((err) => active && setError(err.message))
    return () => { active = false }
  }, [sessionRefresh])

  useEffect(() => {
    if (!active) return undefined
    let interval
    interval = window.setInterval(() => {
      const secondsLeft = Math.max(0, Math.ceil((endAt.current - Date.now()) / 1000))
      setRemaining(secondsLeft)
      if (secondsLeft !== 0) return

      window.clearInterval(interval)
      setActive(false)
      if (phase === 'focus') {
        const cycleCount = (completedCount + 1) % 4
        const nextPhase = cycleCount === 0 ? 'longBreak' : 'shortBreak'
        setCompletedCount(cycleCount)
        try {
          localStorage.setItem(cycleStorageKey, String(cycleCount))
        } catch (err) {
          setError(`Session completed, but the long-break cycle could not be saved: ${err.message}`)
        }
        setPhase(nextPhase)
        setRemaining(nextPhase === 'longBreak' ? LONG_BREAK_SECONDS : SHORT_BREAK_SECONDS)
        setNotice(`Focus session complete. Take a ${nextPhase === 'longBreak' ? '15' : '5'}-minute break.`)
        api.createFocusSession({
          log_date: localDateString(new Date()),
          started_at: new Date(startedAt.current).toISOString(),
          duration_seconds: FOCUS_SECONDS,
          label: 'Focus session',
        }).then(() => setSessionRefresh((value) => value + 1))
          .catch((err) => setError(`Session finished but could not be saved: ${err.message}`))
      } else {
        setPhase('ready')
        setRemaining(FOCUS_SECONDS)
        setNotice('Break finished. Ready for another focus session when you are.')
      }
    }, 250)
    return () => window.clearInterval(interval)
  }, [active, phase, completedCount, cycleStorageKey])

  function start(nextPhase) {
    const seconds = nextPhase === 'focus'
      ? FOCUS_SECONDS
      : nextPhase === 'longBreak' ? LONG_BREAK_SECONDS : SHORT_BREAK_SECONDS
    const now = Date.now()
    if (nextPhase === 'focus') startedAt.current = now
    setPhase(nextPhase)
    setRemaining(seconds)
    endAt.current = now + seconds * 1000
    setNotice('')
    setError('')
    setActive(true)
  }

  function stop() {
    setActive(false)
    endAt.current = null
    setPhase('ready')
    setRemaining(FOCUS_SECONDS)
    setNotice('Timer stopped. Only completed focus sessions are saved.')
  }

  const phaseLabel = phase === 'focus'
    ? 'Focus'
    : phase === 'shortBreak' ? 'Short break' : phase === 'longBreak' ? 'Long break' : 'Ready'

  return (
    <div className="insights-grid">
      <section className="card focus-card">
        <h3>Pomodoro focus</h3>
        <p className="muted small">A 25-minute focus session, followed by a 5-minute break. Every fourth completed session earns a 15-minute break.</p>
        <p className="focus-phase">{phaseLabel}</p>
        <p className="focus-clock" role="timer" aria-live="off">{formatTime(remaining)}</p>
        {active ? (
          <button type="button" className="secondary" onClick={stop}>Stop timer</button>
        ) : phase === 'shortBreak' || phase === 'longBreak' ? (
          <button type="button" onClick={() => start(phase)}>Start {phase === 'longBreak' ? '15' : '5'}-minute break</button>
        ) : (
          <button type="button" onClick={() => start('focus')}>Start 25-minute focus</button>
        )}
        {notice && <p className="muted small" role="status">{notice}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      <section className="card">
        <h3>Saved focus sessions</h3>
        <p className="muted small">Completed sessions are stored with their date on your account.</p>
        {sessions.length ? (
          <ul className="focus-session-list">
            {sessions.map((session) => (
              <li key={session.session_id}>
                <strong>{session.label}</strong>
                <span>{session.log_date} · {Math.round(session.duration_seconds / 60)} min</span>
              </li>
            ))}
          </ul>
        ) : <p className="muted">No completed sessions yet.</p>}
      </section>
    </div>
  )
}
