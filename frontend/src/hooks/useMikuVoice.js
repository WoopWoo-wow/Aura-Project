import { useCallback, useEffect, useRef, useState } from 'react'

// Browsers only allow sound after a click. We "unlock" one <audio> element during the
// button click with a silent clip, then reuse that same element when Miku's voice arrives.
const SILENT_WAV =
  'data:audio/wav;base64,UklGRsQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YaAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
const KEY = 'miku_voice'

function readSaved() {
  try {
    return localStorage.getItem(KEY) !== 'off'
  } catch {
    return true
  }
}

export function useMikuVoice() {
  const audioRef = useRef(null)
  const [enabled, setEnabled] = useState(readSaved)
  const [speaking, setSpeaking] = useState(false)
  const [blocked, setBlocked] = useState(false)

  useEffect(() => {
    const audio = new Audio()
    const off = () => setSpeaking(false)
    audio.addEventListener('ended', off)
    audio.addEventListener('pause', off)
    audioRef.current = audio
    return () => {
      audio.pause()
      audio.removeEventListener('ended', off)
      audio.removeEventListener('pause', off)
    }
  }, [])

  const unlock = useCallback(() => {
    const a = audioRef.current
    if (!a) return
    a.src = SILENT_WAV
    a.play().catch(() => {})
  }, [])

  const play = useCallback((base64, mime) => {
    const a = audioRef.current
    if (!a || !base64) return
    a.src = `data:${mime || 'audio/mpeg'};base64,${base64}`
    a.play()
      .then(() => {
        setBlocked(false)
        setSpeaking(true)
      })
      .catch(() => setBlocked(true)) // browser refused autoplay: show a Play button
  }, [])

  const stop = useCallback(() => {
    audioRef.current?.pause()
  }, [])

  const toggle = useCallback(() => {
    setEnabled((on) => {
      const next = !on
      try {
        localStorage.setItem(KEY, next ? 'on' : 'off')
      } catch {
        // storage unavailable, keep it in memory only
      }
      if (!next) audioRef.current?.pause()
      return next
    })
  }, [])

  return { enabled, toggle, speaking, blocked, unlock, play, stop }
}
