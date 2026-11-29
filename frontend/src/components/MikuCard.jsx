import { useState } from 'react'
import MikuKnowledge from './MikuKnowledge.jsx'

const BRAIN = {
  ollama: 'Local AI (Ollama)',
  gemini: 'Online AI (Gemini)',
  template: 'Offline template',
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
export default function MikuCard({ state, answer, voice, onReplay, onAsk, asking }) {
  const [question, setQuestion] = useState('')
  const data = state.data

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
          placeholder="Ask Miku, e.g. which model are you using?"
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
