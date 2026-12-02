import { useCallback, useEffect, useState } from 'react'

// Reveals `text` a few characters at a time. When `enabled` is false the full text shows at once.
export function useTypewriter(text, enabled = true, charsPerTick = 2, tickMs = 22) {
  // progress is tied to the text it belongs to, so a new text starts from 0 without an effect reset
  const [progress, setProgress] = useState({ text, count: 0 })
  const count = !enabled ? text.length : progress.text === text ? progress.count : 0

  useEffect(() => {
    if (!enabled) return undefined
    let n = 0
    const id = setInterval(() => {
      n = Math.min(n + charsPerTick, text.length)
      setProgress({ text, count: n })
      if (n >= text.length) clearInterval(id)
    }, tickMs)
    return () => clearInterval(id)
  }, [text, enabled, charsPerTick, tickMs])

  const skip = useCallback(() => setProgress({ text, count: text.length }), [text])
  return { shown: text.slice(0, count), typing: count < text.length, skip }
}
