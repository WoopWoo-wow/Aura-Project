import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'
import { miku } from '../api/miku.js'
import { useAuth } from '../context/useAuth.js'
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
import MoodAvatar from '../components/MoodAvatar.jsx'
import WeatherClock from '../components/WeatherClock.jsx'
import '../miku.css'

const TABS = [
  { id: 'main', label: 'Today', icon: '◉' },
  { id: 'outlook', label: 'Outlook', icon: '⌁' },
  { id: 'insights', label: 'Insights', icon: '✦' },
  { id: 'history', label: 'History', icon: '◷' },
  { id: 'focus', label: 'Focus', icon: '◎' },
  { id: 'tools', label: 'Sub features', icon: '◆' },
  { id: 'settings', label: 'Settings', icon: '⚙' },
]

const PROVIDER_LABELS = {
  gemini: 'Gemini Flash Lite',
  openai: 'OpenAI GPT-4o mini',
  ollama: 'Local Ollama',
}

function browserTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
}

function greetingFor(date) {
  const hour = date.getHours()
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 17) return 'Good afternoon'
  return 'Good evening'
}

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
  const [answer, setAnswer] = useState(null)
  const [asking, setAsking] = useState(false)
  const requestId = useRef(0) // ignore Miku replies that belong to an older check-in
  const [tab, setTab] = useState('main')
  const [mobileMoreOpen, setMobileMoreOpen] = useState(false)
  const [focusVisited, setFocusVisited] = useState(false)
  const [lastInputs, setLastInputs] = useState(null) // what the user entered last, for What-if
  const [weatherLocation, setWeatherLocation] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0) // bumps after each check-in so other tabs reload
  const [reminderNotice, setReminderNotice] = useState('')
  const [showAnalysis, setShowAnalysis] = useState(true)
  const [mikuChatOpen, setMikuChatOpen] = useState(false)
  const [mikuQuestion, setMikuQuestion] = useState('')
  const [mikuStatus, setMikuStatus] = useState({
    loading: true,
    provider: '',
    available: false,
    openaiAvailable: false,
    ollamaAvailable: false,
    voiceConfigured: null,
  })
  const [clockNow, setClockNow] = useState(() => new Date())

  useEffect(() => {
    const timer = window.setInterval(() => setClockNow(new Date()), 30000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    let active = true
    miku.status()
      .then((status) => {
        if (!active) return
        const llm = status?.llm || {}
        const provider = llm.personal_analysis_provider || ''
        const providerStatus = provider ? llm[provider] : null
        const openaiAvailable = Boolean(llm.openai?.available)
        const ollamaAvailable = Boolean(llm.ollama?.available)
        setMikuStatus({
          loading: false,
          provider,
          available: Boolean(
            providerStatus?.available
            || (provider === 'gemini' && (openaiAvailable || ollamaAvailable)),
          ),
          openaiAvailable,
          ollamaAvailable,
          voiceConfigured: Boolean(status?.voice?.configured),
        })
      })
      .catch(() => {
        if (active) {
          setMikuStatus({
            loading: false,
            provider: '',
            available: false,
            openaiAvailable: false,
            ollamaAvailable: false,
            voiceConfigured: null,
          })
        }
      })
    return () => {
      active = false
    }
  }, [])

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

  useEffect(() => {
    api
      .dashboard()
      .then(setDash)
      .catch((err) => setError(err.message))
  }, [refreshKey])

  async function runMiku(data) {
    const id = ++requestId.current
    setAnswer(null)
    setMikuState({ status: 'thinking', data: null, audio: null, error: '' })
    try {
      let res
      for (let attempt = 0; attempt < 3; attempt += 1) {
        try {
          res = await miku.react({ ...data, speak: voice.enabled })
          break
        } catch (err) {
          const transient = /503|502|temporar|unavailable|server/i.test(err.message)
          if (!transient || attempt === 2) throw err
          await new Promise((resolve) => window.setTimeout(resolve, 700 * (attempt + 1)))
        }
      }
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
      if (data.latitude != null && data.longitude != null) {
        setWeatherLocation({
          latitude: data.latitude,
          longitude: data.longitude,
          timezone: data.timezone,
          label: 'My location',
        })
      }
      setRefreshKey((k) => k + 1)
      runMiku({ ...data, timezone: data.timezone || browserTimezone() }) // Miku joins when she is ready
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
      let res
      for (let attempt = 0; attempt < 3; attempt += 1) {
        try {
          res = await miku.ask(question, voice.enabled, browserTimezone())
          break
        } catch (err) {
          const transient = /503|502|temporar|unavailable|server/i.test(err.message)
          if (!transient || attempt === 2) throw err
          await new Promise((resolve) => window.setTimeout(resolve, 700 * (attempt + 1)))
        }
      }
      setAnswer({
        question,
        say: res.say,
        provider: res.providers?.speech,
        voiceUnavailable: res.providers?.voice === 'unavailable',
      })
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

  async function uploadProfilePicture(image) {
    const updated = await api.updateProfilePicture({ image })
    setProfile((current) => ({ ...current, profile_picture: updated.profile_picture }))
    return updated.profile_picture
  }

  async function removeProfilePicture() {
    const updated = await api.deleteProfilePicture()
    setProfile((current) => ({ ...current, profile_picture: updated.profile_picture }))
    return updated.profile_picture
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
  const activeMikuProvider = mikuState.data?.providers?.insight || answer?.provider
  const providerStatusLabel = activeMikuProvider
    ? `Using ${PROVIDER_LABELS[activeMikuProvider] || activeMikuProvider}`
    : mikuStatus.provider === 'gemini'
      ? `Gemini primary${mikuStatus.openaiAvailable ? ' · OpenAI backup' : ''}${mikuStatus.ollamaAvailable ? ' · Ollama backup' : ''}`
      : mikuStatus.provider
        ? PROVIDER_LABELS[mikuStatus.provider] || mikuStatus.provider
        : 'AI unavailable'

  return (
    <div className="page app-page">
      <header className="topbar">
        <div className="brand">
          <span className="brand-symbol">
            <MoodAvatar mood="neutral" className="brand-avatar" />
          </span>
          <div className="brand-copy">
            <h1>AURA</h1>
            <p>sleep, in better balance</p>
            <WeatherClock weatherLocation={weatherLocation} onLocationChange={setWeatherLocation} />
          </div>
        </div>
        <div className="topbar-right">
          <span className="user-greeting">
            <span className="status-dot" aria-hidden="true" />
            {profile?.profile_picture && (
              <img className="topbar-avatar" src={profile.profile_picture} alt="" />
            )}
            <span className="greeting-name">
              Hey, {profile?.nickname || profile?.display_name || user.username}
            </span>
          </span>
          <button className="secondary logout-button" onClick={logout} aria-label="Log out">
            <span className="logout-label">Log out</span>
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
                  setMikuChatOpen(false)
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
        <nav className="mobile-nav" aria-label="Mobile dashboard sections">
          {TABS.filter((item) => ['main', 'outlook', 'insights', 'history'].includes(item.id)).map((item) => (
            <button
              key={item.id}
              type="button"
              className={'mobile-nav-item' + (tab === item.id ? ' mobile-nav-active' : '')}
              aria-current={tab === item.id ? 'page' : undefined}
              onClick={() => {
                setMobileMoreOpen(false)
                setMikuChatOpen(false)
                setTab(item.id)
              }}
            >
              <span className="mobile-nav-icon" aria-hidden="true">{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
          <button
            type="button"
            className={'mobile-nav-item' + (['focus', 'tools', 'settings'].includes(tab) ? ' mobile-nav-active' : '')}
            aria-expanded={mobileMoreOpen}
            onClick={() => setMobileMoreOpen((open) => !open)}
          >
            <span className="mobile-nav-icon" aria-hidden="true">•••</span>
            <span>More</span>
          </button>
          {mobileMoreOpen && (
            <div className="mobile-more-menu">
              {TABS.filter((item) => ['focus', 'tools', 'settings'].includes(item.id)).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setMobileMoreOpen(false)
                    setMikuChatOpen(false)
                    setTab(item.id)
                    if (item.id === 'focus') setFocusVisited(true)
                  }}
                >
                  <span aria-hidden="true">{item.icon}</span>
                  {item.label}
                </button>
              ))}
            </div>
          )}
        </nav>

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
                  <h2>{greetingFor(clockNow)}, <em>{profile?.nickname || profile?.display_name || user.username}</em></h2>
                </div>
                <button
                  type="button"
                  className="analysis-toggle"
                  onClick={() => {
                    if (showAnalysis) setMikuChatOpen(false)
                    setShowAnalysis((shown) => !shown)
                  }}
                  aria-expanded={showAnalysis}
                >
                  {showAnalysis ? 'Hide today’s analysis' : 'Show today’s analysis'}
                </button>
              </section>

              <div className="dashboard-grid">
                <CheckinForm onSubmit={handleCheckin} busy={busy} user={profile || user} />
                {showAnalysis && (
                  <aside className="today-analysis" aria-label="Today's analysis">
                    <AuraCard
                      mood={dash?.current_mood_state}
                      message={message}
                      points={dash?.affection_points}
                      thinking={mikuState.status === 'thinking'}
                      chatOpen={mikuChatOpen}
                      onOpenChat={() => setMikuChatOpen(true)}
                    >
                      {mikuChatOpen && (
                        <aside
                          id="miku-chat-panel"
                          className="miku-chat"
                          role="dialog"
                          aria-label="Ask Miku"
                        >
                          <div className="miku-chat-head">
                            <div className="miku-chat-person">
                              <span className="miku-chat-avatar">
                                <MoodAvatar mood={dash?.current_mood_state} />
                              </span>
                              <div>
                                <strong>Miku</strong>
                                <span>
                                  <i
                                    aria-hidden="true"
                                    className={mikuStatus.available ? 'miku-status-online' : 'miku-status-offline'}
                                  />
                                  {mikuStatus.loading
                                    ? 'Checking'
                                    : mikuStatus.available
                                      ? providerStatusLabel
                                      : 'AI unavailable'}
                                </span>
                              </div>
                            </div>
                            <div className="miku-chat-head-actions">
                              <label className="miku-voice-toggle">
                                <input
                                  type="checkbox"
                                  checked={voice.enabled}
                                  onChange={voice.toggle}
                                  aria-label="Enable Miku voice"
                                />
                                <span>{voice.enabled ? 'Voice on' : 'Voice off'}</span>
                              </label>
                              {mikuState.status === 'thinking' && (
                                <span className="miku-header-spinner" aria-label="Miku is thinking">
                                  <span className="miku-spinner" aria-hidden="true" />
                                </span>
                              )}
                              <button
                                type="button"
                                className="miku-chat-minimize"
                                onClick={() => setMikuChatOpen(false)}
                                aria-label="Close Miku chat"
                              >
                                ×
                              </button>
                            </div>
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
                              <div className="miku-chat-message miku-chat-thinking" role="status" aria-live="polite">
                                <span className="miku-spinner" aria-hidden="true" />
                                Miku is thinking...
                              </div>
                            ) : mikuState.status === 'error' ? (
                              <div className="miku-chat-message miku-chat-error">{mikuState.error}</div>
                            ) : (
                              <div className="miku-chat-message">
                                Hi {profile?.nickname || profile?.display_name || user.username}. How did today feel?
                              </div>
                            )}
                            {(answer
                              ? answer.voiceUnavailable
                              : mikuState.data?.providers?.voice === 'unavailable') && (
                              <p className="miku-voice-notice" role="status">
                                Miku's voice service is unavailable right now. Her text reply is still available.
                              </p>
                            )}
                            {mikuStatus.voiceConfigured === false && (
                              <p className="miku-voice-notice" role="status">
                                Miku's voice is not configured on this server.
                              </p>
                            )}
                            {mikuState.audio && voice.enabled && (
                              <button
                                type="button"
                                className="secondary miku-chat-replay"
                                onClick={() => {
                                  if (voice.speaking) voice.stop()
                                  else voice.play(mikuState.audio.b64, mikuState.audio.mime)
                                }}
                              >
                                {voice.speaking ? 'Stop voice' : voice.blocked ? 'Tap to hear Miku' : 'Replay voice'}
                              </button>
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
                      )}
                    </AuraCard>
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
      {tab === 'tools' && (
        <div className="subfeatures-page">
          <section className="subfeatures-heading">
            <p className="eyebrow"><span aria-hidden="true">◆</span> YOUR EXTRA SUPPORT</p>
            <h2>Sub features</h2>
            <p className="muted">Plans, reminders, and small experiments in one place.</p>
          </section>
          <div className="subfeatures-layout">
            <aside className="subfeatures-preferences">
              <SettingsPanel
                section="preferences"
                user={profile || user}
                onSave={savePreferences}
                onSaveProfile={saveProfile}
                onUploadProfilePicture={uploadProfilePicture}
                onRemoveProfilePicture={removeProfilePicture}
                onResetHistory={resetHistory}
                onDelete={deleteAccount}
              />
            </aside>
            <CompanionHub
              refreshKey={refreshKey}
              recommendations={mikuState.data?.recommendations || []}
              onAsk={handleAsk}
              asking={asking}
            />
          </div>
        </div>
      )}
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
          onUploadProfilePicture={uploadProfilePicture}
          onRemoveProfilePicture={removeProfilePicture}
          onResetHistory={resetHistory}
          onDelete={deleteAccount}
        />
      )}
        </main>
      </div>
    </div>
  )
}
