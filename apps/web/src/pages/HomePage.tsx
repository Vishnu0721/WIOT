import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { getApiBaseUrl } from '@/services/http/apiClient'

type PortalHealth = 'checking' | 'online' | 'offline'

function usePortalHealth(): PortalHealth {
  const [status, setStatus] = useState<PortalHealth>('checking')

  useEffect(() => {
    const controller = new AbortController()
    const base = getApiBaseUrl()

    async function ping() {
      try {
        const response = await fetch(`${base}/health`, {
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!response.ok) {
          setStatus('offline')
          return
        }
        const body = (await response.json()) as { ok?: boolean }
        setStatus(body.ok === true ? 'online' : 'offline')
      } catch {
        if (!controller.signal.aborted) {
          setStatus('offline')
        }
      }
    }

    void ping()
    const timer = window.setInterval(() => void ping(), 30_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [])

  return status
}

/** Soft reveal for below-the-fold sections (skipped when reduced motion). */
function useRevealOnScroll<T extends HTMLElement>() {
  const ref = useRef<T | null>(null)

  useEffect(() => {
    const node = ref.current
    if (!node) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      node.classList.add('home-reveal--visible')
      return
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add('home-reveal--visible')
            observer.unobserve(entry.target)
          }
        }
      },
      { threshold: 0.14, rootMargin: '0px 0px -8% 0px' },
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  return ref
}

function RevealSection({
  id,
  className,
  labelledBy,
  children,
}: {
  id?: string
  className?: string
  labelledBy: string
  children: ReactNode
}) {
  const ref = useRevealOnScroll<HTMLElement>()
  return (
    <section
      ref={ref}
      id={id}
      className={`home-section home-reveal ${className ?? ''}`.trim()}
      aria-labelledby={labelledBy}
    >
      {children}
    </section>
  )
}

function FlowIcon({ kind }: { kind: 'agent' | 'atlas' | 'api' | 'browser' }) {
  const common = {
    className: 'home-flow__svg',
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.75,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true as const,
    focusable: false as const,
  }

  if (kind === 'agent') {
    return (
      <svg {...common}>
        <rect x="3.5" y="4.5" width="17" height="12" rx="2" />
        <path d="M8 20h8" />
        <path d="M12 16.5V20" />
        <path d="M8 9h3.5M8 12h8" />
      </svg>
    )
  }
  if (kind === 'atlas') {
    return (
      <svg {...common}>
        <ellipse cx="12" cy="7" rx="7" ry="3" />
        <path d="M5 7v5c0 1.66 3.13 3 7 3s7-1.34 7-3V7" />
        <path d="M5 12v5c0 1.66 3.13 3 7 3s7-1.34 7-3v-5" />
      </svg>
    )
  }
  if (kind === 'api') {
    return (
      <svg {...common}>
        <rect x="4" y="3.5" width="16" height="17" rx="2" />
        <path d="M8 8h8M8 12h8M8 16h5" />
      </svg>
    )
  }
  return (
    <svg {...common}>
      <rect x="3" y="5" width="18" height="12" rx="2" />
      <path d="M8 20h8" />
      <path d="M12 17v3" />
      <circle cx="12" cy="11" r="2.25" />
    </svg>
  )
}

export function HomePage() {
  const { isAuthenticated, isLoading } = useAuth()
  const health = usePortalHealth()

  if (isLoading) {
    return (
      <div className="home-page home-page--loading" role="status" aria-live="polite">
        <span className="sr-only">Loading…</span>
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to="/devices" replace />
  }

  const healthLabel =
    health === 'online'
      ? 'API online'
      : health === 'offline'
        ? 'API offline'
        : 'Checking…'

  return (
    <div className="home-page">
      <header className="home-nav">
        <Link to="/" className="home-nav__brand" aria-label="wIoT home">
          <span className="shell__mark" aria-hidden="true">
            w
          </span>
          <strong>wIoT</strong>
        </Link>
        <nav className="home-nav__links" aria-label="Account">
          <p
            className={
              health === 'online'
                ? 'home-health home-health--online'
                : health === 'offline'
                  ? 'home-health home-health--offline'
                  : 'home-health'
            }
            role="status"
          >
            <span className="home-health__dot" aria-hidden="true" />
            {healthLabel}
          </p>
          <Link className="home-nav__link" to="/login">
            Sign in
          </Link>
          <Link className="home-nav__cta" to="/register">
            Create account
          </Link>
        </nav>
      </header>

      <main id="main-content">
        <section className="home-hero" aria-labelledby="home-hero-title">
          <div className="home-hero__atmosphere" aria-hidden="true">
            <div className="home-hero__mesh" />
            <div className="home-hero__orb home-hero__orb--a" />
            <div className="home-hero__orb home-hero__orb--b" />
            <div className="home-hero__signal">
              <span className="home-hero__node home-hero__node--1" />
              <span className="home-hero__node home-hero__node--2" />
              <span className="home-hero__node home-hero__node--3" />
              <span className="home-hero__beam" />
            </div>
          </div>

          <div className="home-hero__content">
            <p className="home-hero__brand">wIoT</p>
            <h1 id="home-hero-title">Unified device portal</h1>
            <p className="home-hero__lead">
              One secure console for live fleet health, alerts, and remote
              commands — driven by your OS agents.
            </p>
            <div className="home-hero__actions">
              <Link className="home-btn home-btn--primary" to="/login">
                Sign in to workspace
              </Link>
              <Link className="home-btn home-btn--ghost" to="/register">
                Create account
              </Link>
            </div>
          </div>
        </section>

        <RevealSection id="how-it-works" labelledBy="how-title">
          <h2 id="how-title">How it works</h2>
          <p className="home-section__lead">
            Agents write telemetry to Atlas. The portal reads that data and
            delivers commands through a controlled API path.
          </p>
          <ol className="home-flow">
            <li>
              <span className="home-flow__icon home-flow__icon--agent" aria-hidden="true">
                <FlowIcon kind="agent" />
              </span>
              <strong>OS agent</strong>
              <span>Collects vitals, processes, and network on each device</span>
            </li>
            <li>
              <span className="home-flow__icon home-flow__icon--atlas" aria-hidden="true">
                <FlowIcon kind="atlas" />
              </span>
              <strong>MongoDB Atlas</strong>
              <span>Stores telemetry as the shared system of record</span>
            </li>
            <li>
              <span className="home-flow__icon home-flow__icon--api" aria-hidden="true">
                <FlowIcon kind="api" />
              </span>
              <strong>Portal API</strong>
              <span>Authenticates operators and maps fleet reads + commands</span>
            </li>
            <li>
              <span className="home-flow__icon home-flow__icon--browser" aria-hidden="true">
                <FlowIcon kind="browser" />
              </span>
              <strong>Browser</strong>
              <span>Shows live inventory with auto-refresh on device detail</span>
            </li>
          </ol>
        </RevealSection>

        <RevealSection
          id="capabilities"
          className="home-section--wide"
          labelledBy="cap-title"
        >
          <h2 id="cap-title">Capabilities</h2>
          <p className="home-section__lead">
            Built for fleet operators — not a generic dashboard kit.
          </p>
          <ul className="home-capability-list">
            <li>
              <strong>Live fleet inventory</strong>
              Online, degraded, and offline status with vitals at a glance
            </li>
            <li>
              <strong>Device detail</strong>
              CPU, memory, network charts, and running applications from the agent
            </li>
            <li>
              <strong>Alerts &amp; CEP</strong>
              Threshold and sustained-condition rules with acknowledge workflow
            </li>
            <li>
              <strong>Remote commands</strong>
              Restart, OTA, RDP reset, shell diagnostics, and process control
            </li>
          </ul>
        </RevealSection>

        <RevealSection
          id="security"
          className="home-section--muted"
          labelledBy="sec-title"
        >
          <div className="home-security">
            <p className="home-security__eyebrow">Security &amp; access</p>
            <h2 id="sec-title">Security model</h2>
            <p className="home-section__lead">
              Secrets stay on the server. Roles keep viewers read-only.
            </p>
            <ul className="home-check-list">
              <li>JWT sessions for browser ↔ Portal API</li>
              <li>Command backend token only in API environment — never in Vite</li>
              <li>Admin / Viewer role gates for commands, CEP, and user list</li>
              <li>Password or email verification code to sign in</li>
            </ul>
          </div>
        </RevealSection>

        <section
          className="home-cta home-reveal home-reveal--visible"
          aria-labelledby="cta-title"
        >
          <div className="home-cta__inner">
            <h2 id="cta-title">Ready to operate the fleet?</h2>
            <p>Sign in with your organization account to open Devices.</p>
            <div className="home-hero__actions">
              <Link className="home-btn home-btn--primary" to="/login">
                Sign in
              </Link>
              <Link className="home-btn home-btn--ghost" to="/register">
                Create account
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="home-footer">
        <div className="home-footer__brand">
          <strong>wIoT</strong>
          <span>Unified Web Portal</span>
        </div>
        <span className="home-footer__links">
          <Link to="/login">Sign in</Link>
          <Link to="/register">Create account</Link>
        </span>
        <p className="home-footer__copy">© 2026 wIoT. All rights reserved.</p>
      </footer>
    </div>
  )
}
