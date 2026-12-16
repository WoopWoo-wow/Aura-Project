import { MOODS, tierFor } from '../utils/affection.js'
import MoodAvatar from './MoodAvatar.jsx'

export default function AuraCard({
  mood,
  message,
  points,
  thinking = false,
  chatOpen = false,
  onOpenChat,
  children,
}) {
  const cfg = MOODS[mood] || MOODS.neutral
  const safePoints = points ?? 0

  return (
    <div className="card aura-card">
      <div className="aura-mood-frame">
        <div className="aura-face">
          <MoodAvatar mood={mood} />
        </div>
        <div className="aura-mood-details">
          <div className="aura-mood-title">
            <h2>AURA</h2>
            <button
              type="button"
              className="aura-chat-trigger"
              onClick={onOpenChat}
              aria-haspopup="dialog"
              aria-expanded={chatOpen}
              aria-controls="miku-chat-panel"
            >
              <span aria-hidden="true">✦</span> Chat
            </button>
          </div>
          <span className="pill">{cfg.label}</span>
          <p className="muted small">
            Affection: <strong>{safePoints} pts</strong> ({tierFor(safePoints)})
          </p>
        </div>
      </div>
      <div className="bubble">
        {thinking ? (
          <p className="miku-thinking-status" role="status" aria-live="polite">
            <span className="miku-spinner" aria-hidden="true" />
            Miku is thinking...
          </p>
        ) : (
          <p>{message || "Miku's AI analysis will appear after your daily check-in."}</p>
        )}
      </div>
      {children}
    </div>
  )
}