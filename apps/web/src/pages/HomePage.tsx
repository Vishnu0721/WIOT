import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { getApiBaseUrl } from '@/services/http/apiClient'
import { HomeNetworkDiagram } from '@/features/home/HomeNetworkDiagram'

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
      { threshold: 0.12, rootMargin: '0px 0px -6% 0px' },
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
  fullBleed = false,
}: {
  id?: string
  className?: string
  labelledBy: string
  children: ReactNode
  fullBleed?: boolean
}) {
  const ref = useRevealOnScroll<HTMLElement>()
  if (fullBleed) {
    return (
      <section
        ref={ref}
        id={id}
        className={`home-section home-reveal ${className ?? ''}`.trim()}
        aria-labelledby={labelledBy}
      >
        <div className="home-rail">{children}</div>
      </section>
    )
  }
  return (
    <section
      ref={ref}
      id={id}
      className={`home-section home-rail home-reveal ${className ?? ''}`.trim()}
      aria-labelledby={labelledBy}
    >
      {children}
    </section>
  )
}

export function HomePage() {
  const { isAuthenticated, isLoading, branding } = useAuth()
  const health = usePortalHealth()
  const portalName = branding?.portalName?.trim() || 'wIoT'
  const logoDataUrl = branding?.logoDataUrl ?? null
  const brandInitial = portalName.slice(0, 1).toUpperCase() || 'W'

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
      ? 'Portal online'
      : health === 'offline'
        ? 'Portal offline'
        : 'Checking…'

  return (
    <div className="home-page">
      <header className="home-nav">
        <div className="home-rail home-nav__inner">
          <Link to="/" className="home-nav__brand" aria-label={`${portalName} home`}>
            {logoDataUrl ? (
              <img
                className="home-nav__logo"
                src={logoDataUrl}
                alt=""
                width={32}
                height={32}
              />
            ) : (
              <span className="home-nav__mark" aria-hidden="true">
                {brandInitial}
              </span>
            )}
            <strong>{portalName}</strong>
          </Link>

          <nav className="home-nav__menu" aria-label="Primary">
            <a className="home-nav__item is-active" href="#home">
              Home
            </a>
            <a className="home-nav__item" href="#features">
              Features
            </a>
            <a className="home-nav__item" href="#about">
              About
            </a>
            <a className="home-nav__item" href="#docs">
              Docs
            </a>
          </nav>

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
              Log in
            </Link>
            <Link className="home-nav__cta" to="/register">
              Sign up
            </Link>
          </nav>
        </div>
      </header>

      <main id="main-content">
        <section className="home-hero home-hero--split" id="home" aria-labelledby="home-hero-title">
          <div className="home-hero__atmosphere" aria-hidden="true">
            <div className="home-hero__mesh" />
            <div className="home-hero__orb home-hero__orb--a" />
            <div className="home-hero__orb home-hero__orb--b" />
          </div>

          <div className="home-rail home-hero__grid">
            <div className="home-hero__copy">
              <p className="home-hero__eyebrow">Unified IoT Management Platform</p>
              <h1 id="home-hero-title">
                All Your Devices.
                <br />
                One Intelligent Network.
              </h1>
              <p className="home-hero__lead">
                {portalName} connects your edge devices, monitors their health
                in real-time, and lets you manage everything from a single,
                secure console.
              </p>
              <div className="home-hero__actions">
                <Link className="home-btn home-btn--primary" to="/login">
                  Sign in to workspace
                  <span className="home-btn__arrow" aria-hidden="true">
                    →
                  </span>
                </Link>
                <Link className="home-btn home-btn--ghost" to="/register">
                  Create account
                </Link>
              </div>
              <ul className="home-trust">
                <li>Secure</li>
                <li>Real-time</li>
                <li>Scalable</li>
              </ul>
            </div>

            <HomeNetworkDiagram
              coreLabel={portalName.length > 8 ? brandInitial : portalName}
            />
          </div>
        </section>

        <RevealSection
          id="how-it-works"
          className="home-section--how"
          labelledBy="how-title"
        >
          <div className="home-how">
            <div className="home-how__intro">
              <p className="home-kicker">How it works</p>
              <h2 id="how-title">From Devices to Decisions</h2>
              <p className="home-section__lead home-section__lead--left">
                Agents report telemetry to Atlas. The portal authenticates
                operators and delivers controlled commands back to the fleet.
              </p>
              <div className="home-section__cta home-section__cta--left">
                <Link className="home-btn home-btn--primary" to="/register">
                  Get started
                </Link>
              </div>
            </div>
            <ol className="home-steps">
              <li>
                <strong>Connect Devices</strong>
                <span>Onboard your IoT hosts and gateways with the OS agent.</span>
              </li>
              <li>
                <strong>Collect &amp; Monitor</strong>
                <span>Get real-time vitals, apps, and health status.</span>
              </li>
              <li>
                <strong>Analyze</strong>
                <span>Detect issues with CEP rules and open alerts.</span>
              </li>
              <li>
                <strong>Take Action</strong>
                <span>Send restart, OTA, RDP, and shell commands securely.</span>
              </li>
            </ol>
          </div>
        </RevealSection>

        <RevealSection id="features" labelledBy="features-title">
          <p className="home-kicker">Features</p>
          <h2 id="features-title">Built for fleet operators</h2>
          <p className="home-section__lead">
            Live inventory, alerts, and remote control in one console.
          </p>
          <ul className="home-capability-list">
            <li className="home-capability">
              <span className="home-capability__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20">
                  <path
                    fill="currentColor"
                    d="M4 6h16a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-5v2h2v2H8v-2h2v-2H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Zm1 2v7h14V8H5Z"
                  />
                </svg>
              </span>
              <div className="home-capability__body">
                <strong>Live fleet inventory</strong>
                <span>
                  Online, degraded, and offline status with vitals at a glance
                </span>
              </div>
            </li>
            <li className="home-capability">
              <span className="home-capability__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20">
                  <path
                    fill="currentColor"
                    d="M3 5h18v2H3V5Zm0 4h18v10H3V9Zm4 3v4h2v-4H7Zm4 0v4h6v-4h-6Z"
                  />
                </svg>
              </span>
              <div className="home-capability__body">
                <strong>Device detail</strong>
                <span>
                  CPU, memory, network charts, and running applications
                </span>
              </div>
            </li>
            <li className="home-capability">
              <span className="home-capability__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20">
                  <path
                    fill="currentColor"
                    d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22Zm8-5H4v-1l2-2v-4a6 6 0 0 1 5-5.91V3h2v1.09A6 6 0 0 1 18 10v4l2 2v1Z"
                  />
                </svg>
              </span>
              <div className="home-capability__body">
                <strong>Alerts &amp; CEP</strong>
                <span>Threshold rules with acknowledge workflow</span>
              </div>
            </li>
            <li className="home-capability">
              <span className="home-capability__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20">
                  <path
                    fill="currentColor"
                    d="M8 4h8v2H8V4Zm-3 4h14v12H5V8Zm4 3v2h6v-2H9Zm0 4v2h4v-2H9Z"
                  />
                </svg>
              </span>
              <div className="home-capability__body">
                <strong>Remote commands</strong>
                <span>
                  Restart, OTA, RDP reset, shell diagnostics, and process control
                </span>
              </div>
            </li>
          </ul>
        </RevealSection>

        <RevealSection
          id="about"
          className="home-section--about"
          labelledBy="about-title"
        >
          <div className="home-about">
            <p className="home-kicker">About</p>
            <h2 id="about-title">Security model</h2>
            <p className="home-section__lead">
              Secrets stay on the server. Roles keep viewers read-only.
            </p>
            <ul className="home-plain-list">
              <li>JWT sessions for browser ↔ Portal API</li>
              <li>Command backend token only in API environment — never in Vite</li>
              <li>Admin / Viewer role gates for commands, CEP, and users</li>
              <li>Password or email verification code to sign in</li>
            </ul>
          </div>
        </RevealSection>

        <RevealSection id="docs" labelledBy="docs-title">
          <p className="home-kicker">Docs</p>
          <h2 id="docs-title">Operator quick start</h2>
          <p className="home-section__lead">
            Use these steps to go from signup to a live Devices view.
          </p>
          <ol className="home-docs">
            <li>
              <strong>Create an account</strong>
              <span>Register as Viewer, or sign in as Admin for full control.</span>
            </li>
            <li>
              <strong>Confirm API health</strong>
              <span>The nav badge shows whether the Portal API is reachable.</span>
            </li>
            <li>
              <strong>Open Devices</strong>
              <span>Expand a card for vitals and catalog-driven actions.</span>
            </li>
            <li>
              <strong>Tune alerts</strong>
              <span>Admins configure CEP rules under Settings.</span>
            </li>
          </ol>
        </RevealSection>
      </main>

      <footer className="home-footer">
        <div className="home-rail home-footer__inner">
          <div className="home-footer__brand">
            <strong>{portalName}</strong>
            <span>Unified Web Portal</span>
            <a
              className="home-footer__top"
              href="#home"
              onClick={(event) => {
                event.preventDefault()
                const target = document.getElementById('home')
                if (target) {
                  target.scrollIntoView({ behavior: 'smooth', block: 'start' })
                } else {
                  window.scrollTo({ top: 0, behavior: 'smooth' })
                }
                window.history.replaceState(null, '', '#home')
              }}
            >
              Back to Home
            </a>
          </div>
          <p className="home-footer__copy">
            © 2026 {portalName}. All rights reserved.
          </p>
        </div>
      </footer>
    </div>
  )
}
