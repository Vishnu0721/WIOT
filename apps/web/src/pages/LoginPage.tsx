import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'

export function LoginPage() {
  const { login, isAuthenticated, isLoading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('admin@wiot.app')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const redirectTo =
    (location.state as { from?: string } | null)?.from ?? '/devices'

  if (isLoading) {
    return (
      <div className="auth-layout">
        <div className="skeleton-block skeleton-block--auth" role="status" aria-live="polite">
          <span className="sr-only">Checking session…</span>
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    // Read from the DOM so browser password managers still work when React
    // state was empty (autofill may not fire onChange on every browser).
    const form = event.currentTarget
    const formData = new FormData(form)
    const trimmedEmail = String(formData.get('email') ?? email).trim()
    const submittedPassword = String(formData.get('password') ?? password)

    if (!trimmedEmail || !submittedPassword) {
      setError('Email and password are required.')
      return
    }

    if (!trimmedEmail.includes('@')) {
      setError('Enter a valid email address.')
      return
    }

    setEmail(trimmedEmail)
    setPassword(submittedPassword)
    setSubmitting(true)
    const message = await login({
      email: trimmedEmail,
      password: submittedPassword,
    })
    setSubmitting(false)

    if (message) {
      setError(message)
      return
    }

    void navigate(redirectTo, { replace: true })
  }

  return (
    <div className="auth-layout">
      <div className="auth-card">
        <div className="auth-card__brand">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <div>
            <strong>wIoT</strong>
            <p className="shell__phase-note">Unified device portal</p>
          </div>
        </div>

        <h1 className="auth-card__title">Sign in</h1>
        <p className="auth-card__subtitle">
          Single-organization access with role-based permissions.
        </p>

        <form className="auth-form" onSubmit={onSubmit} noValidate>
          {error ? (
            <div className="auth-error" role="alert">
              {error}
            </div>
          ) : null}

          <div className="auth-field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              inputMode="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              aria-invalid={Boolean(error)}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              aria-invalid={Boolean(error)}
            />
          </div>

          <button className="auth-submit" type="submit" disabled={submitting}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <p className="auth-hint">
          Demo accounts: <code>admin@wiot.app</code> / <code>Admin@1233</code>
          {' · '}
          <code>viewer@wiot.app</code> / <code>Viewer@123</code>
        </p>
      </div>
    </div>
  )
}
