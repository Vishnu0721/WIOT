import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('Could not read image.'))
    reader.readAsDataURL(file)
  })
}

function profileInitial(displayName: string): string {
  const trimmed = displayName.trim()
  if (!trimmed) return 'U'
  return trimmed.slice(0, 1).toUpperCase()
}

export type AccountSection = 'profile' | 'password' | 'branding'

interface AccountSettingsPanelProps {
  section: AccountSection
}

export function AccountSettingsPanel({ section }: AccountSettingsPanelProps) {
  const navigate = useNavigate()
  const {
    session,
    mustChangePassword,
    hasRole,
    updateProfile,
    changePassword,
    requestEmailChange,
    verifyEmailChange,
    getBranding,
    updateBranding,
  } = useAuth()
  const isAdmin = hasRole(UserRole.Admin)

  const [displayName, setDisplayName] = useState(
    session?.user.displayName ?? '',
  )
  const [avatarDataUrl, setAvatarDataUrl] = useState<string | null>(
    session?.user.avatarDataUrl ?? null,
  )
  const [profileMsg, setProfileMsg] = useState<string | null>(null)
  const [profileErr, setProfileErr] = useState<string | null>(null)
  const [profileBusy, setProfileBusy] = useState(false)

  const [newEmail, setNewEmail] = useState('')
  const [emailCode, setEmailCode] = useState('')
  const [emailCodeSent, setEmailCodeSent] = useState(false)
  const [emailMsg, setEmailMsg] = useState<string | null>(null)
  const [emailErr, setEmailErr] = useState<string | null>(null)
  const [emailBusy, setEmailBusy] = useState(false)

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [pwdMsg, setPwdMsg] = useState<string | null>(null)
  const [pwdErr, setPwdErr] = useState<string | null>(null)
  const [pwdBusy, setPwdBusy] = useState(false)

  const [portalName, setPortalName] = useState('wIoT')
  const [logoDataUrl, setLogoDataUrl] = useState<string | null>(null)
  const [brandLoaded, setBrandLoaded] = useState(false)
  const [brandMsg, setBrandMsg] = useState<string | null>(null)
  const [brandErr, setBrandErr] = useState<string | null>(null)
  const [brandBusy, setBrandBusy] = useState(false)

  useEffect(() => {
    setDisplayName(session?.user.displayName ?? '')
    setAvatarDataUrl(session?.user.avatarDataUrl ?? null)
  }, [session?.user.displayName, session?.user.avatarDataUrl])

  useEffect(() => {
    if (!isAdmin) return
    let cancelled = false
    void (async () => {
      const outcome = await getBranding()
      if (cancelled) return
      if (outcome.error || !outcome.branding) {
        setBrandLoaded(false)
        setBrandErr(
          outcome.error ??
            'Could not load portal branding. Refresh before saving.',
        )
        return
      }
      setPortalName(outcome.branding.portalName)
      setLogoDataUrl(outcome.branding.logoDataUrl)
      setBrandLoaded(true)
      setBrandErr(null)
    })()
    return () => {
      cancelled = true
    }
  }, [getBranding, isAdmin])

  async function onSaveProfile(event: FormEvent) {
    event.preventDefault()
    setProfileErr(null)
    setProfileMsg(null)
    setProfileBusy(true)
    const err = await updateProfile({
      displayName,
      avatarDataUrl,
    })
    setProfileBusy(false)
    if (err) {
      setProfileErr(err)
      return
    }
    setProfileMsg('Profile updated.')
  }

  async function onRequestEmailChange(event: FormEvent) {
    event.preventDefault()
    setEmailErr(null)
    setEmailMsg(null)
    const trimmed = newEmail.trim().toLowerCase()
    if (!trimmed.includes('@')) {
      setEmailErr('Enter a valid email address.')
      return
    }
    setEmailBusy(true)
    const outcome = await requestEmailChange(trimmed)
    setEmailBusy(false)
    if (outcome.error) {
      setEmailErr(outcome.error)
      setEmailCodeSent(false)
      return
    }
    setNewEmail(outcome.result?.newEmail ?? trimmed)
    setEmailCodeSent(true)
    setEmailMsg(
      outcome.result?.message ??
        'Check the new inbox for a verification code.',
    )
  }

  async function onVerifyEmailChange(event: FormEvent) {
    event.preventDefault()
    setEmailErr(null)
    setEmailMsg(null)
    if (!emailCode.trim()) {
      setEmailErr('Enter the verification code from the new inbox.')
      return
    }
    setEmailBusy(true)
    const outcome = await verifyEmailChange(newEmail, emailCode)
    setEmailBusy(false)
    if (outcome.error) {
      setEmailErr(outcome.error)
      return
    }
    navigate('/login', {
      replace: true,
      state: {
        notice:
          outcome.message ??
          'Admin email updated. Sign in again with your new address.',
        email: newEmail.trim().toLowerCase(),
      },
    })
  }

  async function onChangePassword(event: FormEvent) {
    event.preventDefault()
    setPwdErr(null)
    setPwdMsg(null)
    if (!mustChangePassword && !currentPassword) {
      setPwdErr('Current password is required.')
      return
    }
    if (newPassword.length < 8) {
      setPwdErr('New password must be at least 8 characters.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPwdErr('New password and confirmation do not match.')
      return
    }
    setPwdBusy(true)
    const err = await changePassword(currentPassword, newPassword)
    setPwdBusy(false)
    if (err) {
      setPwdErr(err)
      return
    }
    setCurrentPassword('')
    setNewPassword('')
    setConfirmPassword('')
    setPwdMsg('Password updated.')
  }

  async function onSaveBranding(event: FormEvent) {
    event.preventDefault()
    setBrandErr(null)
    setBrandMsg(null)
    if (!brandLoaded) {
      setBrandErr('Branding has not loaded yet. Refresh and try again.')
      return
    }
    setBrandBusy(true)
    const outcome = await updateBranding({
      portalName,
      logoDataUrl,
    })
    setBrandBusy(false)
    if (outcome.error) {
      setBrandErr(outcome.error)
      return
    }
    if (outcome.branding) {
      setPortalName(outcome.branding.portalName)
      setLogoDataUrl(outcome.branding.logoDataUrl)
      setBrandLoaded(true)
    }
    setBrandMsg('Portal branding saved.')
  }

  return (
    <>
      {mustChangePassword && section === 'password' ? (
        <div className="settings-banner" role="status">
          You are using a temporary password. Change it below before continuing
          elsewhere in the portal.
        </div>
      ) : null}

      {section === 'profile' ? (
      <section className="panel panel--settings panel--profile">
        <div className="panel__header">
          <div>
            <p className="panel__eyebrow">Account</p>
            <h2 className="panel__title">Profile</h2>
            <p className="panel__subtitle">
              Name and photo appear in the header chip.
            </p>
          </div>
        </div>
        <form className="settings-form settings-form--profile" onSubmit={onSaveProfile}>
          <div className="settings-profile-block">
            <h3 className="settings-profile-block__title">Photo &amp; name</h3>
            <div className="auth-field settings-avatar-field">
              <span className="settings-field-label">Profile photo</span>
              <div className="settings-avatar-row">
                {avatarDataUrl ? (
                  <img
                    className="settings-avatar-preview"
                    src={avatarDataUrl}
                    alt=""
                    width={64}
                    height={64}
                  />
                ) : (
                  <span
                    className="settings-avatar-preview settings-avatar-preview--initials"
                    aria-hidden="true"
                  >
                    {profileInitial(displayName)}
                  </span>
                )}
                <div className="settings-avatar-controls">
                  <input
                    id="settings-avatar"
                    className="sr-only"
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    onChange={(event) => {
                      const file = event.target.files?.[0]
                      if (!file) return
                      void fileToDataUrl(file)
                        .then((dataUrl) => {
                          if (dataUrl.length > 350_000) {
                            setProfileErr(
                              'Photo is too large (max ~250KB encoded). Try a smaller image.',
                            )
                            return
                          }
                          setAvatarDataUrl(dataUrl)
                          setProfileErr(null)
                        })
                        .catch(() => setProfileErr('Could not read image.'))
                    }}
                  />
                  <label htmlFor="settings-avatar" className="btn btn--secondary btn--sm">
                    {avatarDataUrl ? 'Change photo' : 'Upload photo'}
                  </label>
                  {avatarDataUrl ? (
                    <button
                      type="button"
                      className="auth-text-btn"
                      onClick={() => setAvatarDataUrl(null)}
                    >
                      Remove photo
                    </button>
                  ) : (
                    <p className="settings-hint">PNG, JPG, or WebP - max ~250KB</p>
                  )}
                </div>
              </div>
            </div>
            <div className="auth-field">
              <label htmlFor="settings-name">Display name</label>
              <input
                id="settings-name"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                maxLength={80}
                required
              />
            </div>
          </div>

          <div className="settings-profile-block">
            <h3 className="settings-profile-block__title">Account details</h3>
            <div className="settings-readonly-grid">
              <div className="auth-field">
                <label htmlFor="settings-email">Email</label>
                <input
                  id="settings-email"
                  value={session?.user.email ?? ''}
                  disabled
                  readOnly
                />
              </div>
              <div className="auth-field">
                <label htmlFor="settings-role">Role</label>
                <input
                  id="settings-role"
                  value={session?.user.role ?? ''}
                  disabled
                  readOnly
                />
              </div>
            </div>
          </div>

          {profileErr ? (
            <div className="auth-error" role="alert">
              {profileErr}
            </div>
          ) : null}
          {profileMsg && !profileErr ? (
            <div className="auth-info" role="status">
              {profileMsg}
            </div>
          ) : null}
          <button className="btn btn--primary" type="submit" disabled={profileBusy}>
            {profileBusy ? 'Saving...' : 'Save profile'}
          </button>
        </form>

        {isAdmin ? (
          <div className="settings-subpanel">
            <div className="settings-subpanel__header">
              <h3 className="settings-subpanel__title">Admin email</h3>
              <p className="settings-subpanel__subtitle">
                Change the single admin sign-in address. A code is emailed to
                the new inbox; after verify you must sign in again.
              </p>
            </div>
            {!emailCodeSent ? (
              <form className="settings-form" onSubmit={onRequestEmailChange}>
                <div className="auth-field">
                  <label htmlFor="settings-new-email">New admin email</label>
                  <input
                    id="settings-new-email"
                    type="email"
                    autoComplete="email"
                    value={newEmail}
                    onChange={(event) => setNewEmail(event.target.value)}
                    required
                  />
                </div>
                {emailErr ? (
                  <div className="auth-error" role="alert">
                    {emailErr}
                  </div>
                ) : null}
                {emailMsg && !emailErr ? (
                  <div className="auth-info" role="status">
                    {emailMsg}
                  </div>
                ) : null}
                <button
                  className="btn btn--primary"
                  type="submit"
                  disabled={emailBusy}
                >
                  {emailBusy ? 'Sending...' : 'Send verification code'}
                </button>
              </form>
            ) : (
              <form className="settings-form" onSubmit={onVerifyEmailChange}>
                <div className="auth-field">
                  <label htmlFor="settings-email-code">
                    Code sent to {newEmail}
                  </label>
                  <input
                    id="settings-email-code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    value={emailCode}
                    onChange={(event) => setEmailCode(event.target.value)}
                    required
                  />
                </div>
                {emailErr ? (
                  <div className="auth-error" role="alert">
                    {emailErr}
                  </div>
                ) : null}
                {emailMsg && !emailErr ? (
                  <div className="auth-info" role="status">
                    {emailMsg}
                  </div>
                ) : null}
                <div className="settings-form__actions">
                  <button
                    className="btn btn--primary"
                    type="submit"
                    disabled={emailBusy}
                  >
                    {emailBusy ? 'Verifying...' : 'Verify and sign out'}
                  </button>
                  <button
                    type="button"
                    className="auth-text-btn"
                    disabled={emailBusy}
                    onClick={() => {
                      setEmailCodeSent(false)
                      setEmailCode('')
                      setEmailErr(null)
                      setEmailMsg(null)
                    }}
                  >
                    Use a different email
                  </button>
                </div>
              </form>
            )}
          </div>
        ) : null}
      </section>
      ) : null}

      {section === 'password' ? (
      <section className="panel panel--settings">
        <div className="panel__header">
          <div>
            <p className="panel__eyebrow">Security</p>
            <h2 className="panel__title">Change password</h2>
            <p className="panel__subtitle">
              Required after a temporary password from forgot-password email.
            </p>
          </div>
        </div>
        <form className="settings-form" onSubmit={onChangePassword}>
          <div className="auth-field">
            <label htmlFor="settings-current-password">
              {mustChangePassword
                ? 'Temporary / current password (optional)'
                : 'Current password'}
            </label>
            <input
              id="settings-current-password"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required={!mustChangePassword}
            />
            {mustChangePassword ? (
              <p className="panel__subtitle">
                Required only if you know the temporary password from email. If
                you signed in with a code, leave this blank and set a new
                password.
              </p>
            ) : null}
          </div>
          <div className="auth-field">
            <label htmlFor="settings-new-password">New password</label>
            <input
              id="settings-new-password"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              minLength={8}
            />
          </div>
          <div className="auth-field">
            <label htmlFor="settings-confirm-password">Confirm new password</label>
            <input
              id="settings-confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
              minLength={8}
            />
          </div>
          {pwdErr ? (
            <div className="auth-error" role="alert">
              {pwdErr}
            </div>
          ) : null}
          {pwdMsg && !pwdErr ? (
            <div className="auth-info" role="status">
              {pwdMsg}
            </div>
          ) : null}
          <button className="btn btn--primary" type="submit" disabled={pwdBusy}>
            {pwdBusy ? 'Updating...' : 'Update password'}
          </button>
        </form>
      </section>
      ) : null}

      {section === 'branding' && isAdmin ? (
        <section className="panel panel--settings">
          <div className="panel__header">
            <div>
              <p className="panel__eyebrow">Portal</p>
              <h2 className="panel__title">Portal branding</h2>
              <p className="panel__subtitle">
                Portal name and logo shown in the app header (admin only).
              </p>
            </div>
          </div>
          <form className="settings-form" onSubmit={onSaveBranding}>
            <div className="auth-field">
              <label htmlFor="settings-portal-name">Portal name</label>
              <input
                id="settings-portal-name"
                value={portalName}
                onChange={(event) => setPortalName(event.target.value)}
                maxLength={80}
                required
              />
            </div>
            <div className="auth-field">
              <span className="settings-field-label">Logo image</span>
              <div className="settings-avatar-controls">
                <input
                  id="settings-logo"
                  className="sr-only"
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml"
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    if (!file) return
                    void fileToDataUrl(file)
                      .then((dataUrl) => {
                        if (dataUrl.length > 350_000) {
                          setBrandErr(
                            'Logo is too large (max ~250KB encoded). Try a smaller image.',
                          )
                          return
                        }
                        setLogoDataUrl(dataUrl)
                        setBrandErr(null)
                      })
                      .catch(() => setBrandErr('Could not read image.'))
                  }}
                />
                <label htmlFor="settings-logo" className="btn btn--secondary btn--sm">
                  {logoDataUrl ? 'Change logo' : 'Upload logo'}
                </label>
              </div>
              {logoDataUrl ? (
                <div className="settings-logo-preview">
                  <img src={logoDataUrl} alt="Portal logo preview" />
                  <button
                    type="button"
                    className="auth-text-btn"
                    onClick={() => setLogoDataUrl(null)}
                  >
                    Remove logo
                  </button>
                </div>
              ) : null}
            </div>
            {brandErr ? (
              <div className="auth-error" role="alert">
                {brandErr}
              </div>
            ) : null}
            {brandMsg && !brandErr ? (
              <div className="auth-info" role="status">
                {brandMsg}
              </div>
            ) : null}
            <button
              className="btn btn--primary"
              type="submit"
              disabled={brandBusy || !brandLoaded}
            >
              {brandBusy ? 'Saving...' : 'Save branding'}
            </button>
          </form>
        </section>
      ) : null}
    </>
  )
}
