import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth.js'
import ThemeToggle from '../components/ThemeToggle.jsx'
import MoodAvatar from '../components/MoodAvatar.jsx'

export default function RegisterPage({ theme, onToggleTheme }) {
  const { user, register, verifyEmail } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
    display_name: '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [step, setStep] = useState('form')
  const [code, setCode] = useState('')

  if (user) return <Navigate to="/" replace />

  function update(field, value) {
    setForm((f) => ({ ...f, [field]: value }))
  }

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await register(form)
      setStep('code')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleVerify(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await verifyEmail(form.email, code)
      navigate('/')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (step === 'code') {
    return (
      <div className="auth-wrap">
        <ThemeToggle theme={theme} onToggle={onToggleTheme} iconOnly />
        <form className="card auth-card" onSubmit={handleVerify}>
          <div className="auth-miku"><MoodAvatar mood="annoyed" /></div>
          <h1>Check your email</h1>
          <p className="muted">
            I sent a 6-digit code to {form.email}. It expires in 10 minutes.
          </p>
          <label>
            Verification code
            <input
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              inputMode="numeric"
              minLength={6}
              maxLength={6}
              required
            />
          </label>
          {error && <p className="error">{error}</p>}
          <button type="submit" disabled={busy}>
            {busy ? 'Checking...' : 'Verify and continue'}
          </button>
        </form>
      </div>
    )
  }

  return (
    <div className="auth-wrap">
      <ThemeToggle theme={theme} onToggle={onToggleTheme} iconOnly />
      <form className="card auth-card" onSubmit={handleSubmit}>
        <div className="auth-miku"><MoodAvatar mood="annoyed" /></div>
        <h1>New here?</h1>
        <p className="muted">Tell me the basics so I can track your terrible sleep.</p>

        <label>
          What should I call you?
          <input
            value={form.display_name}
            onChange={(e) => update('display_name', e.target.value)}
            maxLength={40}
            required
          />
        </label>
        <label>
          Username (3 to 30 characters)
          <input
            value={form.username}
            onChange={(e) => update('username', e.target.value)}
            minLength={3}
            maxLength={30}
            required
          />
        </label>
        <label>
          Email (we will send you a code)
          <input
            type="email"
            value={form.email}
            onChange={(e) => update('email', e.target.value)}
            maxLength={120}
            required
          />
        </label>
        <label>
          Password (at least 8 characters)
          <input
            type="password"
            value={form.password}
            onChange={(e) => update('password', e.target.value)}
            minLength={8}
            maxLength={72}
            required
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? 'Creating...' : 'Create Account'}
        </button>
        <p className="muted small">
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </form>
    </div>
  )
}