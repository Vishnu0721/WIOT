import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <div className="auth-layout">
      <div className="auth-card" style={{ textAlign: 'center' }}>
        <span className="shell__mark" aria-hidden="true">
          w
        </span>
        <h1 className="auth-card__title" style={{ marginTop: '1rem' }}>
          Page not found
        </h1>
        <p className="auth-card__subtitle">
          That route doesn’t exist in the wIoT portal.
        </p>
        <div style={{ marginTop: '1.5rem' }}>
          <Link className="btn btn--primary" to="/devices">
            Back to devices
          </Link>
        </div>
      </div>
    </div>
  )
}
