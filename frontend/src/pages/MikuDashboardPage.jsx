import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'
import { useAuth } from '../context/AuthContext.jsx'
import { useMikuVoice } from '../hooks/useMikuVoice.js'
import { useTheme } from '../hooks/useTheme.js'
import { expressionForMood, pickExpression } from '../utils/miku.js'
import ChatTab from '../components/dash/ChatTab.jsx'
import HomeTab from '../components/dash/HomeTab.jsx'
import InsightsTab from '../components/dash/InsightsTab.jsx'
import OutlookTab from '../components/dash/Outlook.jsx'
import ThemeToggle from '../components/dash/ThemeToggle.jsx'
import '../dash.css'

const TABS = [
  { id: 'home', label: 'Home' },
  { id: 'outlook', label: 'Outlook' },
  { id: 'insights', label: 'Insights' },
  { id: 'chat', label: 'Chat' },
]

export default function MikuDashboardPage() {
  const { user, logout } = useAuth()
  const { theme, toggle } = useTheme()
  const voice = useMikuVoice()
  const [tab, setTab] = useState('home')
  const [dash, setDash] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [mikuState, setMikuState] = useState({ status: 'idle', data: null, error: '' })
  const requestId = useRef(0) // ignore Miku replies that belong to an older check-in
  const [lastInputs, setLastInputs] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0)

  // chat lives here so it survives switching tabs
  const [chat, setChat] = useState([])
  const [asking, setAsking] = useState(false)
  const nextId = useRef(1)

  useEffect(() => {
    api.dashboard().then(setDash).catch((err) => setError(err.message))
  }, [])

  // opening line, shown without the typing effect
  const greeting = dash?.companion_message || 'Hmph. Finally decided to talk to me? Ask what you want.'
  const messages = chat.length
    ? chat
    : [{ id: 0, role: 'miku', text: greeting, expression: expressionForMood(dash?.current_mood_state), animate: false }]

  async function runMiku(data) {
    const id = ++requestId.current
    setMikuState({ status: 'thinking', data: null, error: '' })
    try {
      const res = await miku.react({ ...data, speak: voice.enabled })
      if (id !== requestId.current) return
      setMikuState({ status: 'ready', data: res, error: '' })
      if (res.audio_base64 && voice.enabled) voice.play(res.audio_base64, res.audio_mime)
    } catch (err) {
      if (id !== requestId.current) return
      setMikuState({ status: 'error', data: null, error: err.message })
    }
  }

  async function handleCheckin(data) {
    voice.unlock()
    setBusy(true)
    setError('')
    try {
      const res = await api.checkin(data)
      setResult(res)
      setDash(res.dashboard)
      setLastInputs(data)
      setRefreshKey((k) => k + 1)
      runMiku(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleAsk(question) {
    voice.unlock()
    const base = chat.length ? chat : messages
    const userMsg = { id: nextId.current++, role: 'user', text: question }
    setChat([...base, userMsg])
    setAsking(true)
    try {
      const res = await miku.ask(question, voice.enabled)
      const mood = expressionForMood(dash?.current_mood_state)
      setChat((c) => [
        ...c,
        { id: nextId.current++, role: 'miku', text: res.say, expression: pickExpression(res.say, mood), animate: true },
      ])
      if (res.audio_base64 && voice.enabled) voice.play(res.audio_base64, res.audio_mime)
    } catch (err) {
      setChat((c) => [
        ...c,
        { id: nextId.current++, role: 'miku', text: err.message, expression: 'sad', animate: false, error: true },
      ])
    } finally {
      setAsking(false)
    }
  }

  const markTyped = useCallback((id) => {
    setChat((c) => c.map((m) => (m.id === id ? { ...m, animate: false } : m)))
  }, [])

  const message = mikuState.data?.say ?? (result ? result.aura_message : dash?.companion_message)

  return (
    <div className="dash" data-theme={theme}>
      <div className="dash-inner">
        <header className="dash-top">
          <div className="dash-brand">
            <h1>AURA</h1>
            <ThemeToggle theme={theme} onToggle={toggle} />
          </div>
          <div className="dash-user">
            <span>Hi, {user.display_name || user.username}</span>
            <button type="button" className="d-btn d-btn-dark" onClick={logout}>
              Log out
            </button>
          </div>
        </header>

        <nav className="dash-tabs" aria-label="Dashboard sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={'dash-tab' + (tab === t.id ? ' dash-tab-active' : '')}
              aria-current={tab === t.id ? 'page' : undefined}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        {error && <p className="d-error">{error}</p>}

        <main>
          {tab === 'home' && (
            <HomeTab dash={dash} result={result} message={message} mikuState={mikuState} onCheckin={handleCheckin} busy={busy} />
          )}
          {tab === 'outlook' && <OutlookTab voice={voice} refreshKey={refreshKey} lastInputs={lastInputs} />}
          {tab === 'insights' && <InsightsTab refreshKey={refreshKey} />}
          {tab === 'chat' && (
            <ChatTab chat={messages.filter((m) => m.role)} asking={asking} voice={voice} onAsk={handleAsk} onTypingDone={markTyped} />
          )}
        </main>
      </div>
    </div>
  )
}
