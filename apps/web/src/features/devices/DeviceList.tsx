import { useCallback, useEffect, useMemo, useState } from 'react'
import { DeviceStatus, UserRole, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { DeviceNameCell } from '@/shared/ui/DeviceNameCell'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'
import {
  DeviceActionsBody,
  DeviceActionsTrigger,
} from '@/features/devices/DeviceActionsPanel'

/** Keep expanded card vitals fresh without leaving Devices. */
const EXPANDED_REFRESH_MS = 15_000

const STATUS_RANK: Record<Device['status'], number> = {
  [DeviceStatus.Online]: 0,
  [DeviceStatus.Degraded]: 1,
  [DeviceStatus.Offline]: 2,
}

const STATUS_LABEL: Record<Device['status'], string> = {
  [DeviceStatus.Online]: 'Online',
  [DeviceStatus.Degraded]: 'Degraded',
  [DeviceStatus.Offline]: 'Offline',
}

interface DeviceListProps {
  devices: Device[]
  /** When set (e.g. from Alerts related action), expand that card. */
  initialOpenId?: string | null
}

export function DeviceList({ devices, initialOpenId = null }: DeviceListProps) {
  const { hasRole } = useAuth()
  const { devices: deviceService } = useServices()
  const canManage = hasRole(UserRole.Admin)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const closeMenu = useCallback(() => setOpenMenuId(null), [])

  useEffect(() => {
    if (!initialOpenId) return
    if (devices.some((device) => device.id === initialOpenId)) {
      setOpenMenuId(initialOpenId)
    }
  }, [initialOpenId, devices])

  useEffect(() => {
    if (!openMenuId) return
    const card = document.getElementById(`fleet-card-${openMenuId}`)
    if (!card) return
    const reduceMotion = window.matchMedia(
      '(prefers-reduced-motion: reduce)',
    ).matches
    card.scrollIntoView({
      block: 'nearest',
      behavior: reduceMotion ? 'auto' : 'smooth',
    })
  }, [openMenuId])

  const ordered = useMemo(
    () =>
      [...devices].sort((a, b) => {
        const byStatus = STATUS_RANK[a.status] - STATUS_RANK[b.status]
        if (byStatus !== 0) return byStatus
        return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
      }),
    [devices],
  )

  useEffect(() => {
    if (!openMenuId) return

    function tick() {
      if (document.visibilityState === 'hidden') return
      invalidateResources('devices')
    }

    const timer = window.setInterval(tick, EXPANDED_REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [openMenuId])

  async function handleEdit(device: Device) {
    const next = window.prompt('Rename device', device.name)
    if (next === null) return
    const name = next.trim()
    if (!name || name === device.name) return

    setActionError(null)
    setActionMessage(null)
    setBusyId(device.id)
    const result = await deviceService.updateDevice(device.id, name)
    setBusyId(null)
    if (!result.ok) {
      setActionError(result.error.message)
      return
    }
    invalidateResources('devices', 'device', 'alerts')
  }

  async function handleDelete(device: Device) {
    const ok = window.confirm(
      `Remove “${device.name}”? This removes its telemetry history and related alerts from the portal.`,
    )
    if (!ok) return

    setActionError(null)
    setActionMessage(null)
    setBusyId(device.id)
    const result = await deviceService.deleteDevice(device.id)
    setBusyId(null)
    if (!result.ok) {
      setActionError(result.error.message)
      return
    }
    invalidateResources('devices', 'device', 'alerts')
  }

  function actionProps(device: Device) {
    return {
      device,
      busy: busyId === device.id,
      canManage,
      onClose: closeMenu,
      onEdit: () => void handleEdit(device),
      onDelete: () => void handleDelete(device),
      onFeedback: (message: string, kind: 'ok' | 'error') => {
        if (kind === 'error') {
          setActionMessage(null)
          setActionError(message)
        } else {
          setActionError(null)
          setActionMessage(message)
        }
      },
    }
  }

  function toggleFor(deviceId: string) {
    setOpenMenuId((current) => (current === deviceId ? null : deviceId))
  }

  return (
    <>
      {actionError ? (
        <p className="device-actions-error" role="alert">
          {actionError}
        </p>
      ) : null}
      {actionMessage ? (
        <p className="device-actions-message" role="status">
          {actionMessage}
        </p>
      ) : null}

      <div className="fleet-grid" role="list">
        {ordered.map((device) => {
          const open = openMenuId === device.id
          const props = actionProps(device)
          const stale = device.status === DeviceStatus.Offline
          return (
            <article
              key={device.id}
              id={`fleet-card-${device.id}`}
              role="listitem"
              className={`fleet-card fleet-card--${device.status}${
                open ? ' fleet-card--expanded' : ''
              }${stale ? ' fleet-card--stale' : ''}`}
            >
              <div className="fleet-card__top">
                <div className="fleet-card__identity">
                  <DeviceNameCell
                    id={device.id}
                    name={device.name}
                    hostname={device.hostname}
                    emphasized
                  />
                </div>
                <DeviceActionsTrigger
                  device={device}
                  open={open}
                  busy={props.busy}
                  onToggle={() => toggleFor(device.id)}
                />
              </div>

              {!open ? (
                <div className="fleet-card__meta">
                  <span className="fleet-chip">
                    {formatPlatform(device.platform)}
                  </span>
                  <span className="fleet-card__seen">
                    {stale ? 'Last seen' : 'Seen'}{' '}
                    {formatRelativeTime(device.lastSeenAt)}
                  </span>
                </div>
              ) : null}

              {open ? (
                <div className="fleet-card__actions">
                  <div className="fleet-card__expand-meta">
                    <span
                      className={`fleet-card__pulse fleet-card__pulse--${device.status}`}
                      aria-hidden="true"
                    />
                    <span className="fleet-card__status-label">
                      {STATUS_LABEL[device.status]}
                    </span>
                    <span className="fleet-chip">
                      {formatPlatform(device.platform)}
                    </span>
                    <span className="fleet-card__seen">
                      {stale ? 'Last seen' : 'Seen'}{' '}
                      {formatRelativeTime(device.lastSeenAt)}
                    </span>
                  </div>
                  <DeviceActionsBody {...props} />
                </div>
              ) : (
                <footer
                  className={`fleet-card__status fleet-card__status--${device.status}`}
                >
                  <span
                    className={`fleet-card__pulse fleet-card__pulse--${device.status}`}
                    aria-hidden="true"
                  />
                  <span className="fleet-card__status-label">
                    {STATUS_LABEL[device.status]}
                  </span>
                  <span className="fleet-card__status-hint">
                    {stale
                      ? 'Not reporting'
                      : device.status === DeviceStatus.Degraded
                        ? 'Needs attention'
                        : 'Reporting'}
                  </span>
                </footer>
              )}
            </article>
          )
        })}
      </div>
    </>
  )
}
