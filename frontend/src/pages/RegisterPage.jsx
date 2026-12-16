import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth.js'
import { api } from '../api/client.js'
import ThemeToggle from '../components/ThemeToggle.jsx'
import MoodAvatar from '../components/MoodAvatar.jsx'

export default function RegisterPage({ theme, onToggleTheme }) {
  const { user, login, register, verifyEmail } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
    display_name: '',
    verify_email: true,
  })
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [resending, setResending] = useState(false)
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
    setNotice('')
    try {
      const result = await register(form)
      if (result.status === 'verification_skipped') {
        await login(form.username, form.password)
        navigate('/')
        return
      }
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
    setNotice('')
    try {
      await verifyEmail(form.email, code)
      navigate('/')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleResend() {
    setResending(true)
    setError('')
    setNotice('')
    try {
      const result = await api.resendVerification(form.email)
      setNotice(result.message)
      setStep('code')
    } catch (err) {
      setError(err.message)
    } finally {
      setResending(false)
    }
  }

  if (step === 'code') {
    return (
      <div className="auth-wrap">
        <ThemeToggle theme={theme} onToggle={onToggleTheme} iconOnly />
        <form className="card auth-card" onSubmit={handleVerify}>
          <div className="auth-miku"><MoodAvatar mood="neutral" /></div>
          <h1>Check your email</h1>
          <p className="muted">
            Enter the latest 6-digit code sent to {form.email}. Codes expire after 10 minutes.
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
          {notice && <p className="muted small" role="status">{notice}</p>}
          <button type="submit" disabled={busy}>
            {busy ? 'Checking...' : 'Verify and continue'}
          </button>
          <button type="button" className="secondary" onClick={handleResend} disabled={resending}>
            {resending ? 'Sending...' : 'Resend verification code'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => { setStep('form'); setError(''); setNotice('') }}
          >
            Back to sign up
          </button>
          <p className="muted small">
            Already verified? <Link to="/login">Log in</Link>
          </p>
        </form>
      </div>
    )
  }

  return (
    <div className="auth-wrap">
      <ThemeToggle theme={theme} onToggle={onToggleTheme} iconOnly />
      <form className="card auth-card" onSubmit={handleSubmit}>
        <div className="auth-miku"><MoodAvatar mood="neutral" /></div>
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
        <label className="auth-verification-option">
          <input
            type="checkbox"
            checked={form.verify_email}
            onChange={(e) => update('verify_email', e.target.checked)}
          />
          <span>Verify my email (recommended)</span>
        </label>
        <p className="muted small auth-verification-note">
          If unchecked, you can use AURA immediately, but this email will stay unverified. Use an
          address you own; AURA cannot confirm you control it.
        </p>
        {error && <p className="error">{error}</p>}
        {notice && <p className="muted small" role="status">{notice}</p>}
        <button type="submit" disabled={busy}>
          {busy ? 'Creating...' : 'Create Account'}
        </button>
        <p className="muted small">Already signed up but still need to verify your email?</p>
        <button
          type="button"
          className="secondary"
          onClick={handleResend}
          disabled={resending || !form.email.trim()}
        >
          {resending ? 'Sending...' : 'Resend verification code'}
        </button>
        <p className="muted small">
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </form>
    </div>
  )
}