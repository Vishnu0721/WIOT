import type { Device } from '@/domain/types'
import { StatusBadge } from '@/shared/ui/Badges'
import { DeviceNameCell } from '@/shared/ui/DeviceNameCell'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'

interface DeviceListProps {
  devices: Device[]
}

export function DeviceList({ devices }: DeviceListProps) {
  return (
    <>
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
          </article>
        ))}
      </div>
    </>
  )
}
