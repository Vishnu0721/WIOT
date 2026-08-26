import { useCallback, useState } from 'react'
import { UserRole, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { useMediaQuery } from '@/shared/hooks/useMediaQuery'
import { StatusBadge } from '@/shared/ui/Badges'
import { DeviceNameCell } from '@/shared/ui/DeviceNameCell'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'
import { DeviceActionsMenu } from '@/features/devices/DeviceActionsMenu'

interface DeviceListProps {
  devices: Device[]
}

export function DeviceList({ devices }: DeviceListProps) {
  const { hasRole } = useAuth()
  const { devices: deviceService } = useServices()
  const canManage = hasRole(UserRole.Admin)
  const compact = useMediaQuery('(max-width: 799px)')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const closeMenu = useCallback(() => setOpenMenuId(null), [])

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

  function menuFor(device: Device) {
    return (
      <DeviceActionsMenu
        device={device}
        open={openMenuId === device.id}
        busy={busyId === device.id}
        canManage={canManage}
        onToggle={() =>
          setOpenMenuId((current) => (current === device.id ? null : device.id))
        }
        onClose={closeMenu}
        onEdit={() => void handleEdit(device)}
        onDelete={() => void handleDelete(device)}
        onFeedback={(message, kind) => {
          if (kind === 'error') {
            setActionMessage(null)
            setActionError(message)
          } else {
            setActionError(null)
            setActionMessage(message)
          }
        }}
      />
    )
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

      {!compact ? (
        <div className="device-table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Device</th>
                <th>Platform</th>
                <th>Status</th>
                <th>CPU</th>
                <th>Memory</th>
                <th>Network</th>
                <th>Last seen</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {devices.map((device) => (
                <tr key={device.id}>
                  <td>
                    <DeviceNameCell
                      id={device.id}
                      name={device.name}
                      hostname={device.hostname}
                    />
                  </td>
                  <td>{formatPlatform(device.platform)}</td>
                  <td>
                    <StatusBadge status={device.status} />
                  </td>
                  <td>{device.vitals.cpuPercent}%</td>
                  <td>{device.vitals.memoryPercent}%</td>
                  <td>{device.vitals.networkLatencyMs} ms</td>
                  <td>{formatRelativeTime(device.lastSeenAt)}</td>
                  <td>{menuFor(device)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="device-cards">
          {devices.map((device) => (
            <article key={device.id} className="device-card">
              <div className="device-card__top">
                <DeviceNameCell
                  id={device.id}
                  name={device.name}
                  hostname={device.hostname}
                  emphasized
                />
                <div className="device-card__top-end">
                  <StatusBadge status={device.status} />
                  {menuFor(device)}
                </div>
              </div>
              <div className="device-card__grid">
                <div>
                  <span>Platform</span>
                  <div>
                    <strong>{formatPlatform(device.platform)}</strong>
                  </div>
                </div>
                <div>
                  <span>CPU</span>
                  <div>
                    <strong>{device.vitals.cpuPercent}%</strong>
                  </div>
                </div>
                <div>
                  <span>Memory</span>
                  <div>
                    <strong>{device.vitals.memoryPercent}%</strong>
                  </div>
                </div>
                <div>
                  <span>Network</span>
                  <div>
                    <strong>{device.vitals.networkLatencyMs} ms</strong>
                  </div>
                </div>
              </div>
              <div className="table__meta">
                Last seen {formatRelativeTime(device.lastSeenAt)}
              </div>
            </article>
          ))}
        </div>
      )}
    </>
  )
}
