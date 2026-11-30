import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'
import { useAuth } from '../context/AuthContext.jsx'
import { useMikuVoice } from '../hooks/useMikuVoice.js'
import AuraCard from '../components/AuraCard.jsx'
import CheckinForm from '../components/CheckinForm.jsx'
import HistoryChart from '../components/HistoryChart.jsx'
import InsightsPanel from '../components/InsightsPanel.jsx'
import MikuCard from '../components/MikuCard.jsx'
import OutlookCard from '../components/OutlookCard.jsx'
import RiskCard from '../components/RiskCard.jsx'
import WhatIfPanel from '../components/WhatIfPanel.jsx'
import '../miku.css'

const TABS = [
  { id: 'today', label: 'Today' },
  { id: 'outlook', label: 'Outlook' },
  { id: 'insights', label: 'Insights' },
]

// Same as DashboardPage, plus Miku. The old page is untouched; App.jsx decides which one is used.
export default function MikuDashboardPage() {
  const { user, logout } = useAuth()
  const voice = useMikuVoice()
  const [dash, setDash] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [mikuState, setMikuState] = useState({ status: 'idle', data: null, audio: null, error: '' })
  const [answer, setAnswer] = useState(null)
  const [asking, setAsking] = useState(false)
  const requestId = useRef(0) // ignore Miku replies that belong to an older check-in
  const [tab, setTab] = useState('today')
  const [lastInputs, setLastInputs] = useState(null) // what the user entered last, for What-if
  const [refreshKey, setRefreshKey] = useState(0) // bumps after each check-in so other tabs reload

  useEffect(() => {
    api
      .dashboard()
      .then(setDash)
      .catch((err) => setError(err.message))
  }, [])

  async function runMiku(data) {
    const id = ++requestId.current
    setAnswer(null)
    setMikuState({ status: 'thinking', data: null, audio: null, error: '' })
    try {
      const res = await miku.react({ ...data, speak: voice.enabled })
      if (id !== requestId.current) return
      const audio = res.audio_base64 ? { b64: res.audio_base64, mime: res.audio_mime } : null
      setMikuState({ status: 'ready', data: res, audio, error: '' })
      if (audio && voice.enabled) voice.play(audio.b64, audio.mime)
    } catch (err) {
      if (id !== requestId.current) return
      // Miku failing must never break the normal dashboard
      setMikuState({ status: 'error', data: null, audio: null, error: err.message })
    }
  }

  async function handleCheckin(data) {
    voice.unlock() // we are inside the click, so this lets Miku's voice play later
    setBusy(true)
    setError('')
    try {
      const res = await api.checkin(data) // saves to the database (triggers update mood and points)
      setResult(res)
      setDash(res.dashboard)
      setLastInputs(data)
      setRefreshKey((k) => k + 1)
      runMiku(data) // not awaited: the dashboard shows now, Miku joins when she is ready
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleAsk(question) {
    voice.unlock()
    setAsking(true)
    try {
      const res = await miku.ask(question, voice.enabled)
      setAnswer({ question, say: res.say })
      if (res.audio_base64 && voice.enabled) {
        const audio = { b64: res.audio_base64, mime: res.audio_mime }
        setMikuState((s) => ({ ...s, audio }))
        voice.play(audio.b64, audio.mime)
      }
    } catch (err) {
      setAnswer({ question, say: err.message })
    } finally {
      setAsking(false)
    }
  }

  function replay() {
    if (mikuState.audio) voice.play(mikuState.audio.b64, mikuState.audio.mime)
  }

  // Miku's spoken line wins when she has one, then the normal AURA lines
  const message = answer?.say ?? mikuState.data?.say ?? (result ? result.aura_message : dash?.companion_message)

  return (
    <div className="page">
      <header className="topbar">
        <h1>AURA</h1>
        <div className="topbar-right">
          <span>Hi, {user.display_name || user.username}</span>
          <button className="secondary" onClick={logout}>
            Log out
          </button>
        </div>
      </header>

      {error && <p className="error">{error}</p>}

      <nav className="tabs">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            className={'tab' + (tab === t.id ? ' tab-active' : '')}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {tab === 'today' && (
        <div className="grid">
          <div>
            <AuraCard mood={dash?.current_mood_state} message={message} points={dash?.affection_points} />
            <RiskCard result={result} />
            <MikuCard
              state={mikuState}
              answer={answer}
              voice={voice}
              onReplay={replay}
              onAsk={handleAsk}
              asking={asking}
            />
          </div>
          <div>
            <CheckinForm onSubmit={handleCheckin} busy={busy} />
            <HistoryChart history={dash?.history} />
          </div>
        </div>
      )}

      {tab === 'outlook' && (
        <div className="grid">
          <OutlookCard voice={voice} refreshKey={refreshKey} />
          <WhatIfPanel lastInputs={lastInputs} />
        </div>
      )}

      {tab === 'insights' && <InsightsPanel refreshKey={refreshKey} />}
    </div>
  )
}
