import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'

type AuthMode = 'password' | 'code'

export function LoginPage() {
  const { login, requestOtp, verifyOtp, isAuthenticated, isLoading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [mode, setMode] = useState<AuthMode>('password')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [codeSent, setCodeSent] = useState(false)
  const [info, setInfo] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const redirectTo =
    (location.state as { from?: string } | null)?.from ?? '/devices'
  const loginNotice =
    (location.state as { notice?: string; email?: string } | null)?.notice ??
    null
  const prefillEmail =
    (location.state as { email?: string } | null)?.email ?? ''

  useEffect(() => {
    if (prefillEmail) setEmail(prefillEmail)
    if (loginNotice) setInfo(loginNotice)
  }, [prefillEmail, loginNotice])

  if (isLoading) {
    return (
      <div className="auth-layout auth-layout--split">
        <div
          className="skeleton-block skeleton-block--auth"
          role="status"
          aria-live="polite"
        >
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

  function switchMode(next: AuthMode) {
    setMode(next)
    setError(null)
    setInfo(null)
    setCode('')
    setCodeSent(false)
  }

  async function onPasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setInfo(null)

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

  async function onSendCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setInfo(null)

    const form = event.currentTarget
    const formData = new FormData(form)
    const trimmedEmail = String(formData.get('email') ?? email).trim()

    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Enter a valid email address.')
      return
    }

    setEmail(trimmedEmail)
    setSubmitting(true)
    const outcome = await requestOtp(trimmedEmail)
    setSubmitting(false)

    if (outcome.error) {
      setError(outcome.error)
      return
    }

    setCodeSent(true)
    setInfo(
      outcome.result?.message ??
        'If an account exists for that email, a verification code was sent.',
    )
  }

  async function onVerifyCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    const form = event.currentTarget
    const formData = new FormData(form)
    const trimmedEmail = String(formData.get('email') ?? email).trim()
    const submittedCode = String(formData.get('code') ?? code).trim()

    if (!trimmedEmail || !submittedCode) {
      setError('Email and verification code are required.')
      return
    }

    setEmail(trimmedEmail)
    setCode(submittedCode)
    setSubmitting(true)
    const message = await verifyOtp(trimmedEmail, submittedCode)
    setSubmitting(false)

    if (message) {
      setError(message)
      return
    }
    void navigate(redirectTo, { replace: true })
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
          Monitor fleet health, alerts, and remote commands from one secure
          workspace.
        </p>
      </aside>

      <div className="auth-card">
        <h1 className="auth-card__title">Welcome back</h1>
        <p className="auth-card__subtitle">Sign in to your workspace.</p>

        <div
          className="auth-mode-tabs"
          role="tablist"
          aria-label="Sign-in method"
        >
          <button
            type="button"
            role="tab"
            id="auth-tab-password"
            aria-selected={mode === 'password'}
            aria-controls="auth-panel-password"
            className={
              mode === 'password'
                ? 'auth-mode-tabs__btn auth-mode-tabs__btn--active'
                : 'auth-mode-tabs__btn'
            }
            onClick={() => switchMode('password')}
          >
            Password
          </button>
          <button
            type="button"
            role="tab"
            id="auth-tab-code"
            aria-selected={mode === 'code'}
            aria-controls="auth-panel-code"
            className={
              mode === 'code'
                ? 'auth-mode-tabs__btn auth-mode-tabs__btn--active'
                : 'auth-mode-tabs__btn'
            }
            onClick={() => switchMode('code')}
          >
            Code
          </button>
        </div>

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

        {mode === 'password' ? (
          <form
            id="auth-panel-password"
            role="tabpanel"
            aria-labelledby="auth-tab-password"
            className="auth-form"
            onSubmit={onPasswordSubmit}
            noValidate
          >
            <div className="auth-field">
              <label htmlFor="email">Email address</label>
              <input
                id="email"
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

            <div className="auth-field">
              <label htmlFor="password">Password</label>
              <div className="auth-field__password">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="Password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                  aria-invalid={Boolean(error)}
                />
                <button
                  type="button"
                  className="auth-field__toggle"
                  onClick={() => setShowPassword((value) => !value)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            <button className="auth-submit" type="submit" disabled={submitting}>
              {submitting ? 'Signing in…' : 'Continue'}
            </button>

            <div className="auth-inline-links">
              <Link to="/forgot-password">Forgot password?</Link>
              <Link to="/register">Create account</Link>
            </div>
          </form>
        ) : (
          <form
            id="auth-panel-code"
            role="tabpanel"
            aria-labelledby="auth-tab-code"
            className="auth-form"
            onSubmit={codeSent ? onVerifyCode : onSendCode}
            noValidate
          >
            <div className="auth-field">
              <label htmlFor="email-code">Email address</label>
              <input
                id="email-code"
                name="email"
                type="email"
                autoComplete="username"
                inputMode="email"
                placeholder="Email address"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value)
                  setCodeSent(false)
                  setCode('')
                }}
                required
                aria-invalid={Boolean(error)}
              />
            </div>

            {codeSent ? (
              <div className="auth-field">
                <label htmlFor="code">Verification code</label>
                <input
                  id="code"
                  name="code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  placeholder="6-digit code"
                  value={code}
                  onChange={(event) => setCode(event.target.value)}
                  required
                  maxLength={12}
                  aria-invalid={Boolean(error)}
                />
              </div>
            ) : null}

            <button className="auth-submit" type="submit" disabled={submitting}>
              {submitting
                ? codeSent
                  ? 'Verifying…'
                  : 'Sending…'
                : codeSent
                  ? 'Continue'
                  : 'Send code'}
            </button>

            {codeSent ? (
              <>
                <button
                  type="button"
                  className="auth-text-btn"
                  disabled={submitting}
                  onClick={() => {
                    void (async () => {
                      setError(null)
                      setSubmitting(true)
                      const outcome = await requestOtp(email.trim())
                      setSubmitting(false)
                      if (outcome.error) {
                        setError(outcome.error)
                        return
                      }
                      setInfo(
                        outcome.result?.message ??
                          'If an account exists for that email, a verification code was sent.',
                      )
                    })()
                  }}
                >
                  Resend code
                </button>
                <button
                  type="button"
                  className="auth-text-btn"
                  disabled={submitting}
                  onClick={() => {
                    setCodeSent(false)
                    setCode('')
                    setInfo(null)
                    setError(null)
                  }}
                >
                  Use a different email
                </button>
              </>
            ) : null}
          </form>
        )}

        <p className="auth-home-link">
          <Link to="/">← Back to home</Link>
        </p>
      </div>
    </div>
  )
}
