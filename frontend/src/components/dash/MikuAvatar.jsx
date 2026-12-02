import { useEffect, useState } from 'react'

const base = (name) => `${import.meta.env.BASE_URL}miku/${name}.png`

// Remember which PNGs exist so we only probe each file once.
const exists = new Map()
function probe(name) {
  if (exists.has(name)) return Promise.resolve(exists.get(name))
  return new Promise((resolve) => {
    const img = new Image()
    img.onload = () => resolve(exists.set(name, true) && true)
    img.onerror = () => resolve(exists.set(name, false) && false)
    img.src = base(name)
  })
}

function Placeholder({ label }) {
  return (
    <svg className="miku-placeholder" viewBox="0 0 200 300" role="img" aria-label={`Miku placeholder, ${label}`}>
      <circle cx="100" cy="90" r="70" fill="currentColor" />
      <polygon points="100,170 20,300 180,300" fill="currentColor" />
    </svg>
  )
}

// Miku's picture. Swaps PNG by expression and animates while she talks.
// Files: public/miku/<expression>.png and optional <expression>_talk.png (open mouth).
export default function MikuAvatar({ expression = 'neutral', talking = false }) {
  const [src, setSrc] = useState(null) // resolved image for the expression, or null for placeholder
  const [talkSrc, setTalkSrc] = useState(null)
  const [mouthOpen, setMouthOpen] = useState(false)

  useEffect(() => {
    let alive = true
    ;(async () => {
      const chosen = (await probe(expression)) ? expression : (await probe('neutral')) ? 'neutral' : null
      const talk = chosen && (await probe(chosen + '_talk')) ? chosen + '_talk' : null
      if (!alive) return
      setSrc(chosen)
      setTalkSrc(talk)
    })()
    return () => {
      alive = false
    }
  }, [expression])

  useEffect(() => {
    if (!talking || !talkSrc) return undefined
    const id = setInterval(() => setMouthOpen((o) => !o), 150)
    return () => clearInterval(id)
  }, [talking, talkSrc])

  const file = talking && mouthOpen && talkSrc ? talkSrc : src

  return (
    <div className={'miku-figure' + (talking ? ' miku-talking' : '')} data-expression={expression}>
      {/* key restarts the swap animation each time the expression changes */}
      <div className="miku-swap" key={expression}>
        {file ? <img src={base(file)} alt={`Miku, ${expression}`} draggable={false} /> : <Placeholder label={expression} />}
      </div>
    </div>
  )
}
