import { Link } from 'react-router-dom'
import { useState } from 'react'
import type { Alert } from '@/domain/types'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { SeverityBadge } from '@/shared/ui/Badges'
import {
  getDeviceLabel,
  humanizeAlertMessage,
} from '@/shared/lib/deviceDisplay'
import { formatRelativeTime } from '@/shared/lib/format'

interface AlertListProps {
  alerts: Alert[]
  onChanged: () => void
}

export function AlertList({ alerts, onChanged }: AlertListProps) {
  const { alerts: alertService } = useServices()
  const { hasRole } = useAuth()
  const isAdmin = hasRole(UserRole.Admin)
  const [pendingId, setPendingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function acknowledge(alertId: string) {
    setError(null)
    setPendingId(alertId)
    const result = await alertService.acknowledgeAlert(alertId)
    setPendingId(null)

    if (!result.ok) {
      setError(result.error.message)
      return
    }

    onChanged()
  }

  return (
    <div className="alert-list">
      {error ? (
        <div className="auth-error" role="alert">
          {error}
        </div>
      ) : null}

      {alerts.map((alert) => {
        const label = getDeviceLabel({
          id: alert.deviceId,
          name: alert.deviceName,
        })
        const message = humanizeAlertMessage(alert.message, label)

        return (
          <article
            key={alert.id}
            className={`alert-item${alert.acknowledged ? ' is-acked' : ''}`}
          >
            <div className="alert-item__top">
              <div className="alert-item__title">{alert.title}</div>
              <SeverityBadge severity={alert.severity} />
            </div>
            <p className="alert-item__message">{message}</p>
            <div className="alert-item__meta">
              <span>
                Device:{' '}
                <Link
                  to={`/devices/${encodeURIComponent(alert.deviceId)}`}
                  title={label.technicalId}
                >
                  {label.displayName}
                </Link>
                {label.isFallbackName ? (
                  <span className="device-name-cell__id">
                    {' '}
                    ({label.shortId})
                  </span>
                ) : null}
              </span>
              <span>{formatRelativeTime(alert.createdAt)}</span>
              {isAdmin ? (
                <span>{alert.acknowledged ? 'Acknowledged' : 'Open'}</span>
              ) : null}
            </div>
            {!alert.acknowledged && isAdmin ? (
              <div>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  disabled={pendingId === alert.id}
                  onClick={() => {
                    void acknowledge(alert.id)
                  }}
                >
                  {pendingId === alert.id ? 'Saving…' : 'Acknowledge'}
                </button>
              </div>
            ) : null}
          </article>
        )
      })}
    </div>
  )
}
