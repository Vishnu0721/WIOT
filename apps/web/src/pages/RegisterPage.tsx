import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'

type Step = 'details' | 'verify'

export function RegisterPage() {
  const {
    register,
    verifyRegister,
    resendRegisterOtp,
    isAuthenticated,
    isLoading,
  } = useAuth()
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>('details')
  const [role, setRole] = useState<typeof UserRole.Admin | typeof UserRole.Viewer>(
    UserRole.Viewer,
  )
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [info, setInfo] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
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

  async function onDetailsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setInfo(null)
    const name = displayName.trim()
    const trimmedEmail = email.trim()
    if (!name) {
      setError('Display name is required.')
      return
    }
    if (!trimmedEmail.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }

    setSubmitting(true)
    const outcome = await register({
      email: trimmedEmail,
      password,
      displayName: name,
      role,
    })
    setSubmitting(false)
    if (outcome.error) {
      setError(outcome.error)
      return
    }
    const sentTo = outcome.result?.email ?? trimmedEmail
    setEmail(sentTo)
    setInfo(
      outcome.result?.message ??
        `We sent a verification code to ${sentTo}.`,
    )
    setStep('verify')
    setCode('')
  }

  async function onVerifySubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    if (!code.trim()) {
      setError('Enter the verification code from your email.')
      return
    }
    setSubmitting(true)
    const message = await verifyRegister(email.trim(), code.trim())
    setSubmitting(false)
    if (message) {
      setError(message)
      return
    }
    void navigate('/devices', { replace: true })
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
          {step === 'details'
            ? 'Create an account as Admin (one only) or Viewer. We email a code before the account is created.'
            : 'Enter the 6-digit code from your inbox to finish creating your account.'}
        </p>
      </aside>

      <div className="auth-card">
        {step === 'details' ? (
          <>
            <p className="auth-card__eyebrow">Get started</p>
            <h1 className="auth-card__title">Create your account</h1>
            <p className="auth-card__subtitle">
              Choose Admin or Viewer, then verify your email.
            </p>

            <div
              className="auth-mode-tabs"
              role="tablist"
              aria-label="Account role"
            >
              <button
                type="button"
                role="tab"
                aria-selected={role === UserRole.Viewer}
                className={
                  role === UserRole.Viewer
                    ? 'auth-mode-tabs__btn auth-mode-tabs__btn--active'
                    : 'auth-mode-tabs__btn'
                }
                onClick={() => {
                  setRole(UserRole.Viewer)
                  setError(null)
                }}
              >
                Viewer
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={role === UserRole.Admin}
                className={
                  role === UserRole.Admin
                    ? 'auth-mode-tabs__btn auth-mode-tabs__btn--active'
                    : 'auth-mode-tabs__btn'
                }
                onClick={() => {
                  setRole(UserRole.Admin)
                  setError(null)
                }}
              >
                Admin
              </button>
            </div>

            {role === UserRole.Admin ? (
              <p className="auth-role-note">
                Only one admin is allowed on this portal. If an admin already
                exists, registration will be refused.
              </p>
            ) : null}

            {error ? (
              <div className="auth-error" role="alert">
                {error}
              </div>
            ) : null}

            <form className="auth-form" onSubmit={onDetailsSubmit} noValidate>
              <div className="auth-field">
                <label htmlFor="register-name">Display name</label>
                <input
                  id="register-name"
                  name="displayName"
                  type="text"
                  autoComplete="name"
                  placeholder="Your name"
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  required
                  maxLength={80}
                />
              </div>

              <div className="auth-field">
                <label htmlFor="register-email">Email address</label>
                <input
                  id="register-email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  inputMode="email"
                  placeholder="Email address"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  required
                />
              </div>

              <div className="auth-field">
                <label htmlFor="register-password">Password</label>
                <div className="auth-field__password">
                  <input
                    id="register-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="At least 8 characters"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    required
                    minLength={8}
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
                {submitting ? 'Sending verification code…' : 'Continue'}
              </button>
            </form>
          </>
        ) : (
          <>
            <p className="auth-card__eyebrow">Check your inbox</p>
            <h1 className="auth-card__title">Verify your email</h1>
            <p className="auth-card__subtitle">
              Enter the 6-digit code sent to <strong>{email}</strong>.
              Check Inbox and Spam.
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

            <form className="auth-form" onSubmit={onVerifySubmit} noValidate>
              <div className="auth-field">
                <label htmlFor="register-code">Verification code</label>
                <input
                  id="register-code"
                  name="code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  placeholder="6-digit code"
                  value={code}
                  onChange={(event) => setCode(event.target.value)}
                  required
                  maxLength={12}
                />
              </div>

              <button className="auth-submit" type="submit" disabled={submitting}>
                {submitting ? 'Verifying…' : 'Verify email'}
              </button>

              <div className="auth-form__links">
                <button
                  type="button"
                  className="auth-text-btn"
                  disabled={submitting}
                  onClick={() => {
                    void (async () => {
                      setError(null)
                      setSubmitting(true)
                      const outcome = await resendRegisterOtp(email.trim())
                      setSubmitting(false)
                      if (outcome.error) {
                        setError(outcome.error)
                        return
                      }
                      setInfo(
                        outcome.message ??
                          `We sent a new verification code to ${email.trim()}.`,
                      )
                    })()
                  }}
                >
                  Didn’t receive it? Resend code
                </button>
                <button
                  type="button"
                  className="auth-text-btn"
                  disabled={submitting}
                  onClick={() => {
                    setStep('details')
                    setCode('')
                    setInfo(null)
                    setError(null)
                  }}
                >
                  Back to account details
                </button>
              </div>
            </form>
          </>
        )}

        <div className="auth-card__footer">
          <Link to="/login">Already have an account? Sign in</Link>
          <Link to="/">← Back to home</Link>
        </div>
      </div>
    </div>
  )
}
