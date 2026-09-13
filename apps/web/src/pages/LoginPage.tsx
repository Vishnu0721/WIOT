import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'

type AuthMode = 'password' | 'code'

function IconMail() {
  return (
    <svg className="auth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M20 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2Zm0 4-8 5L4 8V6l8 5 8-5v2Z"
      />
    </svg>
  )
}

function IconLock() {
  return (
    <svg className="auth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2Zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2Zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2Z"
      />
    </svg>
  )
}

function IconPhone() {
  return (
    <svg className="auth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M17 1.01 7 1c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-1.99-2-1.99ZM17 19H7V5h10v14Z"
      />
    </svg>
  )
}

function IconEye({ off = false }: { off?: boolean }) {
  if (off) {
    return (
      <svg className="auth-icon auth-icon--sm" viewBox="0 0 24 24" aria-hidden="true">
        <path
          fill="currentColor"
          d="M12 7c2.76 0 5 2.24 5 5 0 .65-.13 1.26-.36 1.83l2.92 2.92c1.51-1.26 2.7-2.89 3.43-4.75-1.73-4.39-6-7.5-11-7.5-1.4 0-2.74.25-3.98.7l2.16 2.16C10.74 7.13 11.35 7 12 7ZM2 4.27l2.28 2.28.46.46C3.08 8.3 1.78 10.02 1 12c1.73 4.39 6 7.5 11 7.5 1.55 0 3.03-.3 4.38-.84l.42.42L19.73 22 21 20.73 3.27 3 2 4.27ZM7.53 9.8l1.55 1.55c-.05.21-.08.43-.08.65 0 1.66 1.34 3 3 3 .22 0 .44-.03.65-.08l1.55 1.55c-.67.33-1.41.53-2.2.53-2.76 0-5-2.24-5-5 0-.79.2-1.53.53-2.2Zm4.31-.78 3.15 3.15.02-.16c0-1.66-1.34-3-3-3l-.17.01Z"
        />
      </svg>
    )
  }
  return (
    <svg className="auth-icon auth-icon--sm" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 4.5C7 4.5 2.73 7.61 1 12c1.73 4.39 6 7.5 11 7.5s9.27-3.11 11-7.5c-1.73-4.39-6-7.5-11-7.5ZM12 17c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5Zm0-8c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3Z"
      />
    </svg>
  )
}

function IconUserPlus() {
  return (
    <svg className="auth-icon auth-icon--sm" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M15 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4Zm-9-2V7H4v3H1v2h3v3h2v-3h3v-2H6Zm9 4c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4Z"
      />
    </svg>
  )
}

export function LoginPage() {
  const { login, requestOtp, verifyOtp, isAuthenticated, isLoading, branding } =
    useAuth()
  const portalName = branding?.portalName?.trim() || 'wIoT'
  const logoDataUrl = branding?.logoDataUrl ?? null
  const brandInitial = portalName.slice(0, 1).toUpperCase() || 'W'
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
      <aside className="auth-brand-panel" aria-label={portalName}>
        <div className="auth-brand-panel__inner">
          {logoDataUrl ? (
            <img
              className="shell__logo"
              src={logoDataUrl}
              alt=""
              width={36}
              height={36}
            />
          ) : (
            <span className="shell__mark" aria-hidden="true">
              {brandInitial}
            </span>
          )}
          <div>
            <strong className="auth-brand-panel__name">{portalName}</strong>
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
        <p className="auth-card__subtitle">Sign in to your workspace</p>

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
            <IconLock />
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
            <IconPhone />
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
            <div className="auth-field auth-field--icon">
              <label className="sr-only" htmlFor="email">
                Email address
              </label>
              <div className="auth-field__control">
                <span className="auth-field__icon" aria-hidden="true">
                  <IconMail />
                </span>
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
            </div>

            <div className="auth-field auth-field--icon">
              <label className="sr-only" htmlFor="password">
                Password
              </label>
              <div className="auth-field__control">
                <span className="auth-field__icon" aria-hidden="true">
                  <IconLock />
                </span>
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
                    <IconEye off={showPassword} />
                  </button>
                </div>
              </div>
            </div>

            <button className="auth-submit" type="submit" disabled={submitting}>
              {submitting ? 'Signing in…' : 'Continue'}
            </button>

            <div className="auth-forgot">
              <Link to="/forgot-password">Forgot password?</Link>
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
            <div className="auth-field auth-field--icon">
              <label className="sr-only" htmlFor="email-code">
                Email address
              </label>
              <div className="auth-field__control">
                <span className="auth-field__icon" aria-hidden="true">
                  <IconMail />
                </span>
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
            </div>

            {codeSent ? (
              <div className="auth-field auth-field--icon">
                <label className="sr-only" htmlFor="code">
                  Verification code
                </label>
                <div className="auth-field__control">
                  <span className="auth-field__icon" aria-hidden="true">
                    <IconLock />
                  </span>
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
              <div className="auth-code-helpers">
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
              </div>
            ) : null}
          </form>
        )}

        <div className="auth-divider" role="separator">
          <span>Need another option?</span>
        </div>

        <div className="auth-alt-actions">
          <Link className="auth-alt-btn auth-alt-btn--primary" to="/register">
            <IconUserPlus />
            Create Account
          </Link>
        </div>

        <p className="auth-home-link">
          <Link to="/">← Back to home</Link>
        </p>
      </div>
    </div>
  )
}
