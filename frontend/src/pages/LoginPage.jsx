import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth.js'
import ThemeToggle from '../components/ThemeToggle.jsx'
import MoodAvatar from '../components/MoodAvatar.jsx'

export default function LoginPage({ theme, onToggleTheme }) {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(username, password)
      navigate('/')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-wrap">
      <ThemeToggle theme={theme} onToggle={onToggleTheme} iconOnly />
      <form className="card auth-card" onSubmit={handleSubmit}>
        <div className="auth-miku"><MoodAvatar mood="neutral" /></div>
        <h1>AURA</h1>
        <p className="muted">Log in already. I am not waiting for you!</p>

        <label>
          Username
          <input
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>

        {error && <p className="error">{error}</p>}
        {error.toLowerCase().includes('verify') && (
          <p className="muted small">
            Need another code? <Link to="/register">Request email verification</Link>
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? 'Logging in...' : 'Log in'}
        </button>
        <p className="muted small">
          New here? <Link to="/register">Create an account</Link>
        </p>
      </form>
    </div>
  )
}
