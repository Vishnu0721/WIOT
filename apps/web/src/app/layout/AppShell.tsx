import { useEffect, useId, useState, type ReactNode } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'

const navItems = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/devices', label: 'Devices', end: false },
  { to: '/alerts', label: 'Alerts', end: false },
  { to: '/settings', label: 'Settings', end: false },
] as const

interface AppShellProps {
  children?: ReactNode
}

export function AppShell({ children }: AppShellProps) {
  const { session, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)
  const navId = useId()

  useEffect(() => {
    function onResize() {
      if (window.innerWidth >= 900) {
        setNavOpen(false)
      }
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setNavOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  useEffect(() => {
    if (!navOpen) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [navOpen])

  return (
    <div className="shell">
      <header className="shell__header">
        <button
          type="button"
          className="shell__menu-btn"
          aria-label={navOpen ? 'Close navigation' : 'Open navigation'}
          aria-expanded={navOpen}
          aria-controls={navId}
          onClick={() => setNavOpen((open) => !open)}
        >
          <span aria-hidden="true">{navOpen ? '✕' : '☰'}</span>
        </button>

        <div className="shell__brand">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <span className="shell__title">wIoT</span>
        </div>

        <div className="shell__header-spacer" />

        {session ? (
          <>
            <div className="shell__user shell__user--compact" title={session.user.email}>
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

      <div className="shell__body">
        <button
          type="button"
          className={`shell__backdrop${navOpen ? ' is-visible' : ''}`}
          aria-label="Close navigation"
          tabIndex={navOpen ? 0 : -1}
          onClick={() => setNavOpen(false)}
        />

        <nav
          id={navId}
          className={`shell__nav${navOpen ? ' is-open' : ''}`}
          aria-label="Primary"
        >
          <ul className="shell__nav-list">
            {navItems.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `shell__nav-link${isActive ? ' is-active' : ''}`
                  }
                  onClick={() => setNavOpen(false)}
                >
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        <main id="main-content" className="shell__main" tabIndex={-1}>
          <div className="shell__content">{children ?? <Outlet />}</div>
        </main>
      </div>
    </div>
  )
}
