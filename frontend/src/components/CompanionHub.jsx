import { useEffect, useState } from 'react'
import { api } from '../api/client.js'

const CATEGORIES = [
  ['sleep', 'Sleep'],
  ['screen', 'Screens'],
  ['caffeine', 'Caffeine'],
  ['study', 'Study'],
  ['movement', 'Movement'],
  ['wellbeing', 'Well-being'],
  ['other', 'Other'],
]

const ROUGH_DAY_PROMPTS = [
  ['Overwhelmed', "I'm overwhelmed today. Help me choose one small next step without assuming why I feel this way."],
  ['Exhausted', "I'm exhausted today. Offer one gentle next step or permission to pause, without diagnosing me."],
  ['Need encouragement', 'I just need encouragement. Please respond warmly without turning this into a list of tasks.'],
]

function categoryForSuggestion(text) {
  const suggestion = text.toLowerCase()
  if (/\b(screen|phone|scroll|device)\b/.test(suggestion)) return 'screen'
  if (/\b(caffeine|coffee|tea|energy drink)\b/.test(suggestion)) return 'caffeine'
  if (/\b(study|studying|assignment|class|workload)\b/.test(suggestion)) return 'study'
  if (/\b(walk|stretch|movement)\b/.test(suggestion)) return 'movement'
  if (/\b(sleep|bed|wind.down|rest)\b/.test(suggestion)) return 'sleep'
  return 'wellbeing'
}

function displayDate(value) {
  if (!value) return ''
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
  })
}

export default function CompanionHub({ refreshKey, recommendations = [], onAsk, asking }) {
  const [weekly, setWeekly] = useState(null)
  const [activity, setActivity] = useState(null)
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('sleep')
  const [experimentDays, setExperimentDays] = useState('3')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function loadActivity() {
    const data = await api.companionActions()
    setActivity(data)
  }

  useEffect(() => {
    let active = true
    api.insights()
      .then((data) => active && setWeekly(data.weekly_recap))
      .catch((err) => active && setError(err.message))
    api.companionActions()
      .then((data) => active && setActivity(data))
      .catch((err) => active && setError(err.message))
    return () => {
      active = false
    }
  }, [refreshKey])

  async function saveAction(actionType) {
    if (!title.trim()) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await api.createCompanionAction({
        title: title.trim(),
        category,
        action_type: actionType,
        ...(actionType === 'experiment' ? { experiment_days: Number(experimentDays) } : {}),
      })
      setTitle('')
      setNotice(actionType === 'plan' ? 'Saved for tomorrow.' : 'Experiment started. You can decide later whether it helped.')
      await loadActivity()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  async function updateAction(action, update) {
    setError('')
    setNotice('')
    try {
      await api.updateCompanionAction(action.id, update)
      setNotice(update.outcome ? 'Thanks for checking in. Your experiment is now a small win.' : 'Updated your next step.')
      await loadActivity()
    } catch (err) {
      setError(err.message)
    }
  }

  const actions = activity?.actions || []
  const activeActions = actions.filter((action) => action.status === 'active')
  const wins = activity?.wins || []
  const hasActivePlan = activeActions.some((action) => action.action_type === 'plan')
  const hasActiveExperiment = activeActions.some((action) => action.action_type === 'experiment')

  return (
    <section className="companion-hub" aria-label="Your weekly rhythm and next steps">
      <div className="companion-hub-heading">
        <p className="eyebrow">A LITTLE CONTINUITY</p>
        <h2>Your rhythm, your pace.</h2>
        <p className="muted small">Keep what feels useful. Skip anything that does not.</p>
      </div>

      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="companion-notice" role="status">{notice}</p>}

      <div className="companion-hub-grid">
        <article className="card companion-feature-card">
          <h3>This week</h3>
          {!weekly && <p className="muted small">Building your recap...</p>}
          {weekly && (
            <>
              <p>{weekly.message}</p>
              {weekly.best_night && (
                <p className="muted small">
                  Your longest logged night was {weekly.best_night.hours_slept}h on {displayDate(weekly.best_night.date)}.
                </p>
              )}
              {weekly.small_win && <p className="companion-win-note">{weekly.small_win}</p>}
              {weekly.status === 'building' && (
                <p className="muted small">A few more check-ins will make week-to-week comparisons more useful.</p>
              )}
              {weekly.sleep_change_hours != null && (
                <p className="muted small">This is a comparison in your logs, not proof that one habit caused a change.</p>
              )}
            </>
          )}
        </article>

        <article className="card companion-feature-card">
          <h3>One idea to carry forward</h3>
          {recommendations.length > 0 ? (
            <div className="companion-suggestion-list">
              {recommendations.map((recommendation) => (
                <div className="companion-suggestion" key={recommendation}>
                  <p>{recommendation}</p>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => {
                      setTitle(recommendation)
                      setCategory(categoryForSuggestion(recommendation))
                    }}
                    disabled={saving}
                  >
                    Use this idea
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted small">After a check-in, you can save one of Miku’s suggestions here—or write your own.</p>
          )}
          <label className="companion-field">
            Your next step
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={200}
              placeholder="A small action that feels doable"
              disabled={saving}
            />
          </label>
          <div className="companion-form-row">
            <label>
              Topic
              <select value={category} onChange={(event) => setCategory(event.target.value)} disabled={saving}>
                {CATEGORIES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label>
              Experiment length
              <select
                value={experimentDays}
                onChange={(event) => setExperimentDays(event.target.value)}
                disabled={saving}
              >
                <option value="3">3 days</option>
                <option value="7">7 days</option>
              </select>
            </label>
          </div>
          <div className="companion-button-row">
            <button type="button" className="secondary" onClick={() => saveAction('plan')}
              disabled={saving || !title.trim() || hasActivePlan}>
              {hasActivePlan ? 'Finish your current plan first' : 'Save for tomorrow'}
            </button>
            <button type="button" onClick={() => saveAction('experiment')}
              disabled={saving || !title.trim() || hasActiveExperiment}>
              {hasActiveExperiment ? 'One experiment at a time' : `Try for ${experimentDays} days`}
            </button>
          </div>
          <p className="muted small">Experiments are optional. You can skip one at any time and rate it after the trial.</p>
        </article>

        <article className="card companion-feature-card">
          <h3>Your next steps</h3>
          {activeActions.length === 0 && (
            <p className="muted small">Nothing to keep up with right now. Save an idea only when one feels useful.</p>
          )}
          {activeActions.map((action) => (
            <div className="companion-action-item" key={action.id}>
              <div className="row-between">
                <span className="pill">{action.action_type === 'plan' ? `Tomorrow · ${displayDate(action.planned_for)}` : `${action.experiment_days}-day experiment`}</span>
                <span className="small muted">{action.category}</span>
              </div>
              <p>{action.title}</p>
              {action.action_type === 'experiment' && !action.can_rate && (
                <p className="muted small">
                  {action.days_remaining === 1 ? 'One more day until you can rate it.' : `${action.days_remaining} days until you can rate it.`}
                </p>
              )}
              <div className="companion-button-row">
                {action.action_type === 'experiment'
                  ? action.can_rate && (
                    <>
                      <button type="button" className="secondary" onClick={() => updateAction(action, { outcome: 'helped' })}>Helped</button>
                      <button type="button" className="secondary" onClick={() => updateAction(action, { outcome: 'no_change' })}>No change</button>
                      <button type="button" className="secondary" onClick={() => updateAction(action, { outcome: 'harder' })}>Not for me</button>
                    </>
                  )
                  : <button type="button" className="secondary" onClick={() => updateAction(action, { status: 'done' })}>Done</button>}
                <button type="button" className="secondary" onClick={() => updateAction(action, { status: 'skipped' })}>Skip</button>
              </div>
            </div>
          ))}
        </article>

        <article className="card companion-feature-card">
          <h3>Small wins</h3>
          <p className="companion-win-count">{activity?.wins_count ?? '—'} <span>completed step(s)</span></p>
          {wins.length > 0 ? (
            <ul className="companion-win-list">
              {wins.map((win) => (
                <li key={win.id}>
                  <span>{win.title}</span>
                  <span className="muted small">{displayDate(win.completed_on)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted small">No streaks to maintain—this is just a place to notice what you chose to follow through on.</p>
          )}
        </article>

        <article className="card companion-feature-card companion-rough-day">
          <h3>Need a softer moment?</h3>
          <p className="muted small">Pick the kind of support you want. Miku will answer in her panel.</p>
          <div className="companion-rough-options">
            {ROUGH_DAY_PROMPTS.map(([label, prompt]) => (
              <button
                type="button"
                className="secondary"
                key={label}
                onClick={() => onAsk(prompt)}
                disabled={asking}
              >
                {label}
              </button>
            ))}
          </div>
        </article>
      </div>
    </section>
  )
}
