import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'

export function ForgotPasswordPage() {
  const { forgotPassword, isAuthenticated, isLoading } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  if (isLoading) {
    return (
      <div className="auth-layout auth-layout--split">
        <div className="skeleton-block skeleton-block--auth" role="status">
          <span className="sr-only">Checking session…</span>
        </div>
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to="/devices" replace />
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setInfo(null)
    const trimmed = email.trim()
    if (!trimmed || !trimmed.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    setSubmitting(true)
    const outcome = await forgotPassword(trimmed)
    setSubmitting(false)
    if (outcome.error) {
      setError(outcome.error)
      return
    }
    setInfo(
      outcome.message ??
        'If an account exists for that email, a temporary password was sent.',
    )
  }

  return (
    <div className="auth-layout auth-layout--split">
      <aside className="auth-brand-panel" aria-label="wIoT">
        <div className="auth-brand-panel__inner">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <div>
            <strong className="auth-brand-panel__name">wIoT</strong>
            <p className="auth-brand-panel__tagline">Unified device portal</p>
          </div>
        </div>
        <p className="auth-brand-panel__blurb">
          We’ll email a temporary password so you can sign in, then change it in
          Settings.
        </p>
      </aside>

      <div className="auth-card">
        <h1 className="auth-card__title">Forgot password</h1>
        <p className="auth-card__subtitle">
          Enter your account email. If it exists, we’ll send a temporary
          password.
        </p>

        {error ? (
          <div className="auth-error" role="alert">
            {error}
          </div>
        ) : null}
        {info && !error ? (
          <div className="auth-info" role="status">
            {info}
          </div>
        ) : null}

        <form className="auth-form" onSubmit={onSubmit} noValidate>
          <div className="auth-field">
            <label htmlFor="forgot-email">Email address</label>
            <input
              id="forgot-email"
              name="email"
              type="email"
              autoComplete="username"
              inputMode="email"
              placeholder="Email address"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              aria-invalid={Boolean(error)}
            />
          </div>

          <button className="auth-submit" type="submit" disabled={submitting}>
            {submitting ? 'Sending…' : 'Send temporary password'}
          </button>
        </form>

        <p className="auth-home-link">
          <button
            type="button"
            className="auth-text-btn"
            onClick={() => void navigate('/login')}
          >
            ← Back to sign in
          </button>
        </p>
        <p className="auth-home-link">
          <Link to="/">← Back to home</Link>
        </p>
      </div>
    </div>
  )
}
