import { useEffect, useRef, useState } from 'react'
import { useTypewriter } from '../../hooks/useTypewriter.js'
import MikuAvatar from './MikuAvatar.jsx'

// Chat with Miku. The newest reply sits in the dialogue box (scrollable when long)
// and her picture changes expression and moves while she talks.
export default function ChatTab({ chat, asking, voice, onAsk, onTypingDone }) {
  const [text, setText] = useState('')
  const boxRef = useRef(null)
  const last = [...chat].reverse().find((m) => m.role === 'miku')
  const { shown, typing, skip } = useTypewriter(last.text, last.animate)

  useEffect(() => {
    if (!typing && last.animate) onTypingDone(last.id)
  }, [typing, last.animate, last.id, onTypingDone])

  // keep the newest line in view while it types out
  useEffect(() => {
    const el = boxRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [shown, asking])

  const expression = asking ? 'thinking' : last.expression
  const talking = !asking && (typing || voice.speaking)
  const lastQuestion = [...chat].reverse().find((m) => m.role === 'user')

  function submit(e) {
    e.preventDefault()
    const q = text.trim()
    if (!q || asking) return
    onAsk(q)
    setText('')
  }

  return (
    <section className="chat" aria-label="Chat with Miku">
      <div className="chat-stage">
        <MikuAvatar expression={expression} talking={talking} />
      </div>

      <div className="dialogue">
        <div className="dialogue-head">
          <h2>MIKU</h2>
          <div className="dialogue-tools">
            <label className="d-check">
              <input type="checkbox" checked={voice.enabled} onChange={voice.toggle} />
              <span>Voice</span>
            </label>
            {(voice.speaking || voice.blocked) && (
              <button type="button" className="d-btn d-btn-ghost" onClick={voice.speaking ? voice.stop : undefined}>
                {voice.speaking ? 'Stop voice' : 'Voice blocked by browser'}
              </button>
            )}
          </div>
        </div>

        <div
          className={'dialogue-scroll' + (last.error ? ' dialogue-error' : '')}
          ref={boxRef}
          tabIndex={0}
          aria-live="polite"
          onClick={typing ? skip : undefined}
        >
          {lastQuestion && <p className="dialogue-you">You: {lastQuestion.text}</p>}
          {asking ? (
            <p className="dialogue-text">
              Miku is thinking<span className="dots" aria-hidden="true"><i>.</i><i>.</i><i>.</i></span>
            </p>
          ) : (
            <p className="dialogue-text">
              {shown}
              {typing && <span className="caret" aria-hidden="true" />}
            </p>
          )}
        </div>
      </div>

      <form className="chat-input" onSubmit={submit}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Ask Miku anything about your sleep, risk or models"
          maxLength={300}
          disabled={asking}
          aria-label="Message to Miku"
        />
        <span className="chat-count">{text.length}/300</span>
        <button type="submit" className="d-btn d-btn-primary" disabled={asking || !text.trim()}>
          {asking ? 'Sending...' : 'Send'}
        </button>
      </form>
    </section>
  )
}
