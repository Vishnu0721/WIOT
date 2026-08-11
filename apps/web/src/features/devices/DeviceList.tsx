import { useState } from 'react'
import { UserRole, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { StatusBadge } from '@/shared/ui/Badges'
import { DeviceNameCell } from '@/shared/ui/DeviceNameCell'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'

interface DeviceListProps {
  devices: Device[]
}

export function DeviceList({ devices }: DeviceListProps) {
  const { hasRole } = useAuth()
  const { devices: deviceService } = useServices()
  const canManage = hasRole(UserRole.Admin)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  async function handleEdit(device: Device) {
    const next = window.prompt('Rename device', device.name)
    if (next === null) return
    const name = next.trim()
    if (!name || name === device.name) return

    setActionError(null)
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
      `Delete “${device.name}”? This removes its telemetry history and related alerts from the portal.`,
    )
    if (!ok) return

    setActionError(null)
    setBusyId(device.id)
    const result = await deviceService.deleteDevice(device.id)
    setBusyId(null)
    if (!result.ok) {
      setActionError(result.error.message)
      return
    }
    invalidateResources('devices', 'device', 'alerts')
  }

  return (
    <>
      {actionError ? (
        <p className="device-actions-error" role="alert">
          {actionError}
        </p>
      ) : null}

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
              {canManage ? <th>Actions</th> : null}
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
                {canManage ? (
                  <td>
                    <div className="table__actions">
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        disabled={busyId === device.id}
                        onClick={() => void handleEdit(device)}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn--danger btn--sm"
                        disabled={busyId === device.id}
                        onClick={() => void handleDelete(device)}
                      >
                        Delete
                      </button>
                    </div>
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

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
              <StatusBadge status={device.status} />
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
            {canManage ? (
              <div className="table__actions device-card__actions">
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  disabled={busyId === device.id}
                  onClick={() => void handleEdit(device)}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className="btn btn--danger btn--sm"
                  disabled={busyId === device.id}
                  onClick={() => void handleDelete(device)}
                >
                  Delete
                </button>
              </div>
            ) : null}
          </article>
        ))}
      </div>
    </>
  )
}
