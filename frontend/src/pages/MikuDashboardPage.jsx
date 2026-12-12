import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'
import { useAuth } from '../context/AuthContext.jsx'
import { useMikuVoice } from '../hooks/useMikuVoice.js'
import AuraCard from '../components/AuraCard.jsx'
import CheckinForm from '../components/CheckinForm.jsx'
import CompanionHub from '../components/CompanionHub.jsx'
import HistoryChart from '../components/HistoryChart.jsx'
import HistoryPanel from '../components/HistoryPanel.jsx'
import FocusPanel from '../components/FocusPanel.jsx'
import InsightsPanel from '../components/InsightsPanel.jsx'
import OutlookCard from '../components/OutlookCard.jsx'
import RiskCard from '../components/RiskCard.jsx'
import SettingsPanel from '../components/SettingsPanel.jsx'
import ThemeToggle from '../components/ThemeToggle.jsx'
import WhatIfPanel from '../components/WhatIfPanel.jsx'
import '../miku.css'

const TABS = [
  { id: 'main', label: 'Today', icon: '◉' },
  { id: 'outlook', label: 'Outlook', icon: '⌁' },
  { id: 'insights', label: 'Insights', icon: '✦' },
  { id: 'history', label: 'History', icon: '◷' },
  { id: 'focus', label: 'Focus', icon: '◎' },
  { id: 'settings', label: 'Settings', icon: '⚙' },
]

// Same as DashboardPage, plus Miku. The old page is untouched; App.jsx decides which one is used.
export default function MikuDashboardPage({ theme, onToggleTheme }) {
  const { user, logout } = useAuth()
  const [profile, setProfile] = useState(user)
  const voice = useMikuVoice()
  const [dash, setDash] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [mikuState, setMikuState] = useState({ status: 'idle', data: null, audio: null, error: '' })
  const [providerStatus, setProviderStatus] = useState(null)
  const [answer, setAnswer] = useState(null)
  const [asking, setAsking] = useState(false)
  const requestId = useRef(0) // ignore Miku replies that belong to an older check-in
  const [tab, setTab] = useState('main')
  const [focusVisited, setFocusVisited] = useState(false)
  const [lastInputs, setLastInputs] = useState(null) // what the user entered last, for What-if
  const [weatherLocation, setWeatherLocation] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0) // bumps after each check-in so other tabs reload
  const [reminderNotice, setReminderNotice] = useState('')
  const [featurePopup, setFeaturePopup] = useState(null)
  const [showAnalysis, setShowAnalysis] = useState(true)
  const [mikuChatOpen, setMikuChatOpen] = useState(true)
  const [mikuQuestion, setMikuQuestion] = useState('')

  useEffect(() => {
    if (!featurePopup) return undefined
    function closeOnEscape(event) {
      if (event.key === 'Escape') setFeaturePopup(null)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [featurePopup])

  useEffect(() => {
    if (!profile?.reminders_enabled || !profile.reminder_time) return undefined

    function checkReminder() {
      const now = new Date()
      const scheduledTime = profile.reminder_time.slice(0, 5)
      const currentTime = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
      if (currentTime !== scheduledTime) return

      const key = `aura-reminder-${user.username}-${now.toLocaleDateString()}`
      if (localStorage.getItem(key)) return
      localStorage.setItem(key, 'sent')
      setReminderNotice(`AURA reminder: check in on your ${profile.daily_study_limit_hours}-hour study goal and make time to rest.`)
      if ('Notification' in window && window.Notification.permission === 'granted') {
        new window.Notification('AURA reminder', {
          body: `Check in on your ${profile.daily_study_limit_hours}-hour study goal and make time to rest.`,
        })
      }
    }

    const timer = window.setInterval(checkReminder, 15000)
    checkReminder()
    return () => window.clearInterval(timer)
  }, [profile, user.username])

  const refreshProviderStatus = useCallback(async () => {
    try {
      const status = await miku.status()
      setProviderStatus({ data: status, error: '' })
    } catch (err) {
      setProviderStatus({ data: null, error: err.message })
    }
  }, [])

  useEffect(() => {
    api
      .dashboard()
      .then(setDash)
      .catch((err) => setError(err.message))
  }, [refreshKey])

  useEffect(() => {
    let active = true
    miku
      .status()
      .then((status) => active && setProviderStatus({ data: status, error: '' }))
      .catch((err) => active && setProviderStatus({ data: null, error: err.message }))
    return () => {
      active = false
    }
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
      if (err.status === 503) await refreshProviderStatus()
      // Miku failing must never break the normal dashboard
      setMikuState({ status: 'error', data: null, audio: null, error: err.message })
    }
  }

  async function handleCheckin(data, preferences) {
    voice.unlock() // we are inside the click, so this lets Miku's voice play later
    setBusy(true)
    setError('')
    try {
      const updatedProfile = await api.updateSettings(preferences)
      setProfile(updatedProfile)
      const res = await api.checkin(data) // saves to the database (triggers update mood and points)
      setResult(res)
      setDash(res.dashboard)
      setLastInputs(data)
      setWeatherLocation(
        data.latitude != null && data.longitude != null
          ? { latitude: data.latitude, longitude: data.longitude, timezone: data.timezone }
          : null,
      )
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
      if (err.status === 503) await refreshProviderStatus()
      setAnswer({ question, say: err.message })
    } finally {
      setAsking(false)
    }
  }

  async function savePreferences(preferences) {
    const updatedProfile = await api.updateSettings({
      target_sleep_hours: Number(profile.target_sleep_hours),
      worst_habit: profile.worst_habit,
      ...preferences,
    })
    setProfile(updatedProfile)
    if (!updatedProfile.reminders_enabled) setReminderNotice('')
  }

  async function saveProfile(profileChanges) {
    const updatedProfile = await api.updateProfile(profileChanges)
    setProfile(updatedProfile)
    return updatedProfile
  }

  async function resetHistory(credentials) {
    await api.resetHistory(credentials)
    setResult(null)
    setLastInputs(null)
    setWeatherLocation(null)
    setAnswer(null)
    setMikuState({ status: 'idle', data: null, audio: null, error: '' })
    setFocusVisited(false)
    setRefreshKey((key) => key + 1)
  }

  async function deleteAccount(credentials) {
    await api.deleteAccount(credentials)
    logout()
  }

  function submitMikuQuestion(event) {
    event.preventDefault()
    const question = mikuQuestion.trim()
    if (!question) return
    handleAsk(question)
    setMikuQuestion('')
  }

  // Miku's spoken line wins when she has one, then the normal AURA lines
  const message = answer?.say ?? mikuState.data?.say ?? (result ? result.aura_message : dash?.companion_message)

  return (
    <div className="page app-page">
      <header className="topbar">
        <div className="brand">
          <span className="brand-symbol" aria-hidden="true">✦</span>
          <div>
            <h1>AURA</h1>
            <p>sleep, in better balance</p>
          </div>
        </div>
        <div className="topbar-right">
          <span className="user-greeting">
            <span className="status-dot" aria-hidden="true" />
            {profile?.profile_picture && (
              <img className="topbar-avatar" src={profile.profile_picture} alt="" />
            )}
            Hey, {profile?.nickname || profile?.display_name || user.username}
          </span>
          <button className="secondary" onClick={logout}>
            Log out
          </button>
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
      </header>
      <div className="app-layout">
        <aside className="sidebar">
          <nav className="side-nav" aria-label="Dashboard sections">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={'side-nav-item' + (tab === t.id ? ' side-nav-active' : '')}
                aria-current={tab === t.id ? 'page' : undefined}
                onClick={() => {
                  setTab(t.id)
                  if (t.id === 'focus') setFocusVisited(true)
                }}
              >
                <span className="nav-icon" aria-hidden="true">{t.icon}</span>
                <span>{t.label}</span>
              </button>
            ))}
          </nav>
          <div className="sidebar-rest">
            <span className="moon-mark" aria-hidden="true">☾</span>
            <p><strong>Rest is productive.</strong><br />Small steps count.</p>
          </div>
        </aside>

        <main className="workspace">
          {error && <p className="error">{error}</p>}
          {reminderNotice && (
            <div className="reminder-notice row-between" role="status">
              <span>{reminderNotice}</span>
              <button type="button" className="secondary" onClick={() => setReminderNotice('')}>Dismiss</button>
            </div>
          )}

          {tab === 'main' && (
            <>
              <section className="page-intro compact-intro">
                <div>
                  <p className="eyebrow"><span aria-hidden="true">✳</span> YOUR REST, IN REAL TIME</p>
                  <h2>Good evening, <em>{profile?.nickname || profile?.display_name || user.username}</em></h2>
                </div>
                <button
                  type="button"
                  className="analysis-toggle"
                  onClick={() => setShowAnalysis((shown) => !shown)}
                  aria-expanded={showAnalysis}
                >
                  {showAnalysis ? 'Hide today’s analysis' : 'Show today’s analysis'}
                </button>
              </section>

              <div className="dashboard-grid">
                <CheckinForm onSubmit={handleCheckin} busy={busy} user={profile || user} />
                {showAnalysis && (
                  <aside className="today-analysis" aria-label="Today's analysis">
                    <AuraCard mood={dash?.current_mood_state} message={message} points={dash?.affection_points} />
                    <RiskCard result={result} />
                    <HistoryChart history={dash?.history} />
                  </aside>
                )}
              </div>
            </>
          )}

      {tab === 'outlook' && (
        <div className="grid">
          <OutlookCard voice={voice} refreshKey={refreshKey} weatherLocation={weatherLocation} />
          <WhatIfPanel lastInputs={lastInputs} weatherLocation={weatherLocation} />
        </div>
      )}

      {tab === 'insights' && <InsightsPanel refreshKey={refreshKey} />}
      {tab === 'history' && <HistoryPanel refreshKey={refreshKey} />}
      {focusVisited && (
        <div hidden={tab !== 'focus'}>
          <FocusPanel userKey={user.username} />
        </div>
      )}
      {tab === 'settings' && (
        <SettingsPanel
          key={`${profile?.daily_study_limit_hours}-${profile?.reminders_enabled}-${profile?.reminder_time}`}
          user={profile || user}
          onSave={savePreferences}
          onSaveProfile={saveProfile}
          onResetHistory={resetHistory}
          onDelete={deleteAccount}
        />
      )}
        </main>
      </div>

      {mikuChatOpen ? (
        <aside className="miku-chat" aria-label="Ask Miku">
          <div className="miku-chat-head">
            <div className="miku-chat-person">
              <span className="miku-chat-avatar" aria-hidden="true">✦</span>
              <div>
                <strong>Miku</strong>
                <span><i aria-hidden="true" /> Online</span>
              </div>
            </div>
            <button
              type="button"
              className="miku-chat-minimize"
              onClick={() => setMikuChatOpen(false)}
              aria-label="Minimize Miku chat"
            >
              −
            </button>
          </div>

          <div className="miku-chat-body">
            <p className="miku-chat-label">Ask Miku about your day</p>
            {answer ? (
              <div className="miku-chat-message">
                <span>You asked</span>
                <p className="miku-chat-question">{answer.question}</p>
                <p>{answer.say}</p>
              </div>
            ) : mikuState.status === 'thinking' ? (
              <div className="miku-chat-message miku-chat-thinking">Miku is thinking...</div>
            ) : mikuState.status === 'error' ? (
              <div className="miku-chat-message miku-chat-error">{mikuState.error}</div>
            ) : (
              <div className="miku-chat-message">
                Hi {profile?.nickname || profile?.display_name || user.username}. How did today feel?
              </div>
            )}
          </div>

          <form className="miku-chat-form" onSubmit={submitMikuQuestion}>
            <input
              value={mikuQuestion}
              onChange={(event) => setMikuQuestion(event.target.value)}
              placeholder="Ask Miku a question..."
              maxLength={300}
              disabled={asking}
            />
            <button type="submit" disabled={asking || !mikuQuestion.trim()} aria-label="Send question">
              ↑
            </button>
          </form>
        </aside>
      ) : (
        <button
          type="button"
          className="miku-chat-reopen"
          onClick={() => setMikuChatOpen(true)}
          aria-label="Open Miku chat"
        >
          <span aria-hidden="true">✦</span>
          <span>Miku</span>
        </button>
      )}

      <div className="feature-dock" aria-label="AURA feature launcher">
        {featurePopup && (
          <div className="feature-popover" role="dialog" aria-modal="false" aria-label={`${featurePopup} panel`}>
            <div className="feature-popover-head">
              <div>
                <span className="feature-logo" aria-hidden="true">{featurePopup === 'Companion' ? '☾' : '⌁'}</span>
                <strong>{featurePopup}</strong>
              </div>
              <button type="button" className="popover-close" onClick={() => setFeaturePopup(null)} aria-label="Close panel">×</button>
            </div>
            <div className="feature-popover-body">
              {featurePopup === 'Companion' && (
                <CompanionHub
                  refreshKey={refreshKey}
                  recommendations={mikuState.data?.recommendations || []}
                  onAsk={handleAsk}
                  asking={asking}
                />
              )}
              {featurePopup === 'What if' && (
                <WhatIfPanel lastInputs={lastInputs} weatherLocation={weatherLocation} />
              )}
            </div>
          </div>
        )}
        <button
          type="button"
          className="feature-launcher"
          onClick={() => setFeaturePopup((current) => current ? null : 'Companion')}
          aria-label="Open AURA features"
          aria-expanded={Boolean(featurePopup)}
        >
          <span aria-hidden="true">✦</span>
          <span className="launcher-label">AURA</span>
        </button>
        {featurePopup && (
          <div className="feature-shortcuts">
            {[
              ['Companion', '☾'],
              ['What if', '⌁'],
            ].map(([label, icon]) => (
              <button
                key={label}
                type="button"
                className={featurePopup === label ? 'shortcut-active' : ''}
                onClick={() => setFeaturePopup(label)}
              >
                <span aria-hidden="true">{icon}</span>
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
