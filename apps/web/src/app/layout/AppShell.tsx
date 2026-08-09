import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type FocusEvent,
  type ReactNode,
} from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { useMediaQuery } from '@/shared/hooks/useMediaQuery'
import {
  isOverlayNavMode,
  navCloseDelayMs,
  resolveNavMode,
  type NavMode,
} from '@/shared/lib/navMode'

const navItems = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/devices', label: 'Devices', end: false },
  { to: '/alerts', label: 'Alerts', end: false },
  // Assistant UI hidden until product is ready (API + page files kept for later).
  { to: '/settings', label: 'Settings', end: false },
] as const

interface AppShellProps {
  children?: ReactNode
}

export function AppShell({ children }: AppShellProps) {
  const { session, logout } = useAuth()
  const [navOpen, setNavOpen] = useState(false)
  const navId = useId()
  const closeTimerRef = useRef<number | null>(null)
  const menuButtonRef = useRef<HTMLButtonElement | null>(null)
  const navRef = useRef<HTMLElement | null>(null)

  const isDesktop = useMediaQuery('(min-width: 900px)')
  const canHover = useMediaQuery('(hover: hover) and (pointer: fine)')
  const preferReducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')

  const navMode: NavMode = resolveNavMode(isDesktop, canHover)
  const closeDelayMs = navCloseDelayMs(preferReducedMotion)

  const clearCloseTimer = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current)
      closeTimerRef.current = null
    }
  }, [])

  const openNav = useCallback(() => {
    clearCloseTimer()
    setNavOpen(true)
  }, [clearCloseTimer])

  const closeNav = useCallback(() => {
    clearCloseTimer()
    setNavOpen(false)
  }, [clearCloseTimer])

  const scheduleCloseNav = useCallback(() => {
    if (navMode !== 'hover') return
    clearCloseTimer()
    if (closeDelayMs === 0) {
      setNavOpen(false)
      return
    }
    closeTimerRef.current = window.setTimeout(() => {
      setNavOpen(false)
      closeTimerRef.current = null
    }, closeDelayMs)
  }, [clearCloseTimer, closeDelayMs, navMode])

  useEffect(() => () => clearCloseTimer(), [clearCloseTimer])

  useEffect(() => {
    clearCloseTimer()
    setNavOpen(navMode === 'pinned')
  }, [navMode, clearCloseTimer])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape' || navMode === 'pinned' || !navOpen) return
      event.preventDefault()
      closeNav()
      menuButtonRef.current?.focus()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [closeNav, navMode, navOpen])

  useEffect(() => {
    if (navMode !== 'drawer' || !navOpen) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [navMode, navOpen])

  function onNavRegionFocusOut(event: FocusEvent<HTMLElement>) {
    if (navMode !== 'hover') return
    const next = event.relatedTarget
    if (next instanceof Node && event.currentTarget.contains(next)) return
    scheduleCloseNav()
  }

  const showOverlayNav = isOverlayNavMode(navMode)
  const navIsVisible = navMode === 'pinned' || navOpen

  return (
    <div className={`shell shell--${navMode}${navOpen ? ' is-nav-open' : ''}`}>
      <header className="shell__header">
        {navMode === 'drawer' || navMode === 'hover' ? (
          <button
            ref={menuButtonRef}
            type="button"
            className={
              navMode === 'hover'
                ? 'shell__menu-btn shell__menu-btn--desktop-hover'
                : 'shell__menu-btn'
            }
            aria-label={navOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={navOpen}
            aria-controls={navId}
            onClick={() => {
              if (navOpen) {
                closeNav()
                return
              }
              openNav()
              // Defer so links become tabbable after open state commits.
              window.requestAnimationFrame(() => {
                navRef.current?.querySelector<HTMLElement>('a')?.focus()
              })
            }}
          >
            <span aria-hidden="true">
              {navMode === 'drawer' && navOpen ? '✕' : '☰'}
            </span>
          </button>
        ) : null}

        <div className="shell__brand">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <span className="shell__title">wIoT</span>
        </div>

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

      <div className="shell__body">
        {navMode === 'drawer' ? (
          <button
            type="button"
            className={`shell__backdrop${navOpen ? ' is-visible' : ''}`}
            aria-label="Close navigation"
            tabIndex={navOpen ? 0 : -1}
            onClick={closeNav}
          />
        ) : null}

        <div
          className="shell__nav-region"
          onPointerEnter={() => {
            if (navMode === 'hover') openNav()
          }}
          onPointerLeave={() => {
            if (navMode === 'hover') scheduleCloseNav()
          }}
          onFocusCapture={() => {
            if (navMode === 'hover') openNav()
          }}
          onBlurCapture={onNavRegionFocusOut}
        >
          <nav
            ref={navRef}
            id={navId}
            className={`shell__nav${navIsVisible ? ' is-open' : ''}`}
            aria-label="Primary"
            aria-hidden={showOverlayNav && !navIsVisible ? true : undefined}
          >
            <ul className="shell__nav-list">
              {navItems.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    tabIndex={showOverlayNav && !navIsVisible ? -1 : undefined}
                    className={({ isActive }) =>
                      `shell__nav-link${isActive ? ' is-active' : ''}`
                    }
                    onClick={() => {
                      // Hover: stay open until pointer leaves (avoids close→reopen flicker).
                      // Drawer: close after navigate so content is usable.
                      if (navMode === 'drawer') closeNav()
                    }}
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <main id="main-content" className="shell__main" tabIndex={-1}>
          <div className="shell__content">{children ?? <Outlet />}</div>
        </main>
      </div>
    </div>
  )
}
