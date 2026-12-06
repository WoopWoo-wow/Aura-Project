import { useState } from 'react'
import MikuKnowledge from './MikuKnowledge.jsx'

const BRAIN = {
  ollama: 'Local AI (Ollama)',
  gemini: 'Online AI (Gemini)',
}

function Badge({ label, value }) {
  if (!value) return null
  const text = value === 'fish_audio' ? 'Fish Audio' : value === 'unavailable' ? 'off' : BRAIN[value] || value
  return (
    <span className="pill miku-badge">
      {label}: {text}
    </span>
  )
}

// Miku's panel: thought bubble, recommendations, voice controls, ask box.
export default function MikuCard({ state, providerStatus, answer, voice, onReplay, onAsk, asking }) {
  const [question, setQuestion] = useState('')
  const data = state.data
  const llm = providerStatus?.data?.llm
  const providerName = llm?.personal_analysis_provider
  const provider = providerName ? llm[providerName] : null
  const displayProvider = providerName === 'gemini' ? 'Gemini' : providerName === 'ollama' ? 'Ollama' : providerName

  function submit(e) {
    e.preventDefault()
    const q = question.trim()
    if (!q) return
    onAsk(q)
    setQuestion('')
  }

  return (
    <div className="card miku-card">
      <div className="row-between">
        <h3>Miku</h3>
        <label className="miku-toggle small">
          <input type="checkbox" checked={voice.enabled} onChange={voice.toggle} />
          Voice
        </label>
      </div>

      {state.status === 'idle' && <p className="muted small">Do a check-in and I will tell you what I think.</p>}
      {state.status === 'thinking' && <p className="muted small">Miku is thinking...</p>}
      {state.status === 'error' && <p className="error">{state.error}</p>}

      {providerStatus?.error && <p className="error small">Could not check Miku's AI provider: {providerStatus.error}</p>}
      {provider && (
        <div className={provider.available ? 'miku-provider-status' : 'miku-provider-status unavailable'}>
          <p className="small">
            Miku's selected provider, {displayProvider}, is {provider.available ? 'reachable' : 'offline'}.
          </p>
          {provider.available && providerName === 'gemini' && (
            <p className="small">This check does not verify Gemini generation quota.</p>
          )}
          {!provider.available && (
            <p className="small">
              {providerName === 'gemini'
                ? 'Set GEMINI_API_KEY in backend/.env, or configure and start Ollama with MIKU_PROVIDER=ollama. Restart the backend after changing settings.'
                : 'Start Ollama and pull the configured model, or configure Gemini with MIKU_PROVIDER=gemini and GEMINI_API_KEY. Restart the backend after changing settings.'}
            </p>
          )}
        </div>
      )}

      {data && (
        <>
          {data.thought && <p className="miku-thought small">💭 {data.thought}</p>}

          {data.recommendations?.length > 0 && (
            <>
              <h3 className="miku-h">Recommendations</h3>
              <ul className="miku-recs">
                {data.recommendations.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}

          {data.prediction?.range_warnings?.length > 0 && (
            <p className="small muted">
              Heads up: {data.prediction.range_warnings.join('; ')}. My model has not seen values like that.
            </p>
          )}

          <div className="miku-badges">
            <Badge label="Insights" value={data.providers?.insight} />
            <Badge label="Speech" value={data.providers?.speech} />
            <Badge label="Voice" value={data.providers?.voice} />
          </div>
          {data.degraded && <p className="small muted">One of my brains was offline, so a backup answered.</p>}
        </>
      )}

      {(state.audio || voice.blocked) && (
        <button type="button" className="secondary miku-play" onClick={voice.speaking ? voice.stop : onReplay}>
          {voice.speaking ? 'Stop' : voice.blocked ? 'Tap to hear Miku' : 'Replay voice'}
        </button>
      )}

      {answer && (
        <div className="bubble miku-answer">
          <p className="muted small">You: {answer.question}</p>
          <p>{answer.say}</p>
        </div>
      )}

      <form className="miku-ask" onSubmit={submit}>
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask Miku a question..."
          maxLength={300}
          disabled={asking}
        />
        <button type="submit" className="secondary" disabled={asking || !question.trim()}>
          {asking ? '...' : 'Ask'}
        </button>
      </form>

      <MikuKnowledge />
    </div>
  )
}
