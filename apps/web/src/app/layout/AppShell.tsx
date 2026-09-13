import { type ReactNode } from 'react'
import { Link, Outlet } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { DevDataModeBanner } from '@/shared/ui/DevDataModeBanner'

interface AppShellProps {
  children?: ReactNode
}

function initials(displayName: string): string {
  const parts = displayName.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 1).toUpperCase()
  return `${parts[0].slice(0, 1)}${parts[1].slice(0, 1)}`.toUpperCase()
}

export function AppShell({ children }: AppShellProps) {
  const { session, logout, branding } = useAuth()
  const portalName = branding?.portalName?.trim() || 'wIoT'
  const logoDataUrl = branding?.logoDataUrl ?? null
  const avatarDataUrl = session?.user.avatarDataUrl ?? null

  return (
    <div className="shell shell--simple">
      <header className="shell__header">
        <div className="shell__header-inner">
          <Link
            className="shell__brand"
            to="/devices"
            aria-label={`${portalName} devices`}
          >
            <span className="shell__brand-lockup">
              {logoDataUrl ? (
                <img
                  className="shell__logo"
                  src={logoDataUrl}
                  alt=""
                  width={32}
                  height={32}
                />
              ) : (
                <span className="shell__mark" aria-hidden="true">
                  w
                </span>
              )}
              <span className="shell__title">{portalName}</span>
            </span>
          </Link>

          <div className="shell__header-spacer" />

          {session ? (
            <div className="shell__account">
              <Link
                className="shell__user-chip"
                to="/settings"
                title={`${session.user.email} — Open settings`}
                aria-label={`Open settings for ${session.user.displayName}`}
              >
                {avatarDataUrl ? (
                  <img
                    className="shell__user-avatar shell__user-avatar--photo"
                    src={avatarDataUrl}
                    alt=""
                    width={28}
                    height={28}
                  />
                ) : (
                  <span className="shell__user-avatar" aria-hidden="true">
                    {initials(session.user.displayName)}
                  </span>
                )}
                <span className="shell__user-text">
                  <span className="shell__user-name">
                    {session.user.displayName}
                  </span>
                  <span className="shell__user-role">{session.user.role}</span>
                </span>
              </Link>
              <div className="shell__account-actions">
                <button
                  type="button"
                  className="shell__logout"
                  onClick={() => {
                    void logout()
                  }}
                >
                  Sign out
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </header>

      <main id="main-content" className="shell__main" tabIndex={-1}>
        <div className="shell__content">
          <DevDataModeBanner />
          {children ?? <Outlet />}
        </div>
        <footer className="shell-footer">
          <div className="shell-footer__inner">
            <p className="shell-footer__copy">
              © 2026 {portalName}. All rights reserved.
            </p>
          </div>
        </footer>
      </main>
    </div>
  )
}
