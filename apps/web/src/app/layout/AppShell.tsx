import { Link, Outlet } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { DevDataModeBanner } from '@/shared/ui/DevDataModeBanner'
import type { ReactNode } from 'react'

interface AppShellProps {
  children?: ReactNode
}

export function AppShell({ children }: AppShellProps) {
  const { session, logout } = useAuth()

  return (
    <div className="shell shell--simple">
      <header className="shell__header">
        <Link className="shell__brand" to="/devices" aria-label="wIoT devices">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <span className="shell__title">wIoT</span>
        </Link>

        <div className="shell__header-spacer" />

        {session ? (
          <>
            <div
              className="shell__user shell__user--compact"
              title={session.user.email}
            >
              <span className="shell__user-name">{session.user.displayName}</span>
              <span className="shell__user-role">{session.user.role}</span>
            </div>
            <button
              type="button"
              className="shell__logout"
              onClick={() => {
                void logout()
              }}
            >
              Sign out
            </button>
          </>
        ) : null}
      </header>

      <main id="main-content" className="shell__main" tabIndex={-1}>
        <div className="shell__content">
          <DevDataModeBanner />
          {children ?? <Outlet />}
        </div>
      </main>
    </div>
  )
}
