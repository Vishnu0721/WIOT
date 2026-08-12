import { Link, useParams } from 'react-router-dom'
import { DevicePlatform } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner, pickStaleMeta } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { StatusBadge } from '@/shared/ui/Badges'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'
import { LazyMetricHistoryChart } from '@/features/devices/LazyMetricHistoryChart'
import { DeviceCommands } from '@/features/devices/DeviceCommands'
import { ErrorBoundary } from '@/shared/ui/ErrorBoundary'

export function DeviceDetailPage() {
  const { deviceId = '' } = useParams()
  const { devices } = useServices()

  const deviceQuery = useAsyncResource(
    () => devices.getDevice(deviceId),
    [devices, deviceId],
    { invalidateOn: ['device', 'devices'] },
  )
  const historyQuery = useAsyncResource(
    () => devices.getMetricHistory(deviceId, 6),
    [devices, deviceId],
    { invalidateOn: ['device'] },
  )
  const appsQuery = useAsyncResource(
    () => devices.getRunningApps(deviceId),
    [devices, deviceId],
    { invalidateOn: ['device'] },
  )

  const staleMeta = pickStaleMeta(deviceQuery.meta, historyQuery.meta)
  const deviceLabel = deviceQuery.data
    ? getDeviceLabel(deviceQuery.data)
    : null
  const retryAll = () => {
    deviceQuery.reload()
    historyQuery.reload()
    appsQuery.reload()
  }

  if (!deviceId) {
    return (
      <div className="state-panel state-panel--error" role="alert">
        <h2>Missing device</h2>
        <p>No device id was provided in the URL.</p>
        <Link className="btn btn--secondary" to="/devices">
          Back to devices
        </Link>
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        title={deviceLabel?.displayName ?? 'Device detail'}
        description={
          deviceLabel
            ? `ID ${deviceLabel.shortId}`
            : undefined
        }
        actions={
          <Link className="btn btn--secondary" to="/devices">
            Back to devices
          </Link>
        }
      />

      <DataSourceBanner meta={staleMeta} onRetry={retryAll} />

      <AsyncBoundary
        isLoading={deviceQuery.isLoading}
        error={deviceQuery.error}
        data={deviceQuery.data}
        onRetry={deviceQuery.reload}
        loadingLabel="Loading device…"
      >
        {(device) => {
          const label = getDeviceLabel(device)
          return (
          <>
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2 className="panel__title">{label.displayName}</h2>
                  <p className="panel__subtitle">
                    {formatPlatform(device.platform)} · last seen{' '}
                    {formatRelativeTime(device.lastSeenAt)}
                    <span className="fleet-freshness__sep">·</span>
                    <span title={label.technicalId}>ID {label.shortId}</span>
                  </p>
                </div>
                <StatusBadge status={device.status} />
              </div>

              <div className="tag-row" style={{ marginBottom: '1rem' }}>
                {device.tags.map((tag) => (
                  <span key={tag} className="tag">
                    {tag}
                  </span>
                ))}
              </div>

              <div className="vital-grid">
                <div className="vital-tile">
                  <div className="vital-tile__label">CPU</div>
                  <div className="vital-tile__value">
                    {device.vitals.cpuPercent}%
                  </div>
                </div>
                <div className="vital-tile">
                  <div className="vital-tile__label">Memory</div>
                  <div className="vital-tile__value">
                    {device.vitals.memoryPercent}%
                  </div>
                </div>
                <div className="vital-tile">
                  <div className="vital-tile__label">Threads</div>
                  <div className="vital-tile__value">
                    {device.vitals.threadCount}
                  </div>
                </div>
                <div className="vital-tile">
                  <div className="vital-tile__label">Network</div>
                  <div className="vital-tile__value">
                    {device.vitals.networkLatencyMs} ms
                  </div>
                </div>
                <div className="vital-tile">
                  <div className="vital-tile__label">Running apps</div>
                  <div className="vital-tile__value">
                    {device.vitals.runningAppCount}
                  </div>
                </div>
                {device.platform === DevicePlatform.Windows ? (
                  <div className="vital-tile">
                    <div className="vital-tile__label">RDP sessions</div>
                    <div className="vital-tile__value">
                      {device.vitals.rdpSessionCount ?? 0}
                    </div>
                  </div>
                ) : null}
              </div>
            </section>

            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2 className="panel__title">Metric history</h2>
                  <p className="panel__subtitle">Last 6 hours from fleet telemetry.</p>
                </div>
              </div>
              <AsyncBoundary
                isLoading={historyQuery.isLoading}
                error={historyQuery.error}
                data={historyQuery.data}
                isEmpty={historyQuery.data?.length === 0}
                emptyTitle="No history"
                emptyMessage="Metric samples will appear after the agent syncs."
                onRetry={historyQuery.reload}
                loadingLabel="Loading chart…"
              >
                {(samples) => (
                  <ErrorBoundary title="Chart failed to render">
                    <LazyMetricHistoryChart samples={samples} />
                  </ErrorBoundary>
                )}
              </AsyncBoundary>
            </section>

            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2 className="panel__title">Running apps</h2>
                  <p className="panel__subtitle">
                    Process snapshot from the agent. Stop/Kill is not available
                    yet — the OS agent has no process-kill command.
                  </p>
                </div>
              </div>
              <AsyncBoundary
                isLoading={appsQuery.isLoading}
                error={appsQuery.error}
                data={appsQuery.data}
                isEmpty={appsQuery.data?.length === 0}
                emptyTitle="No running apps"
                emptyMessage="This device has no reported user apps right now."
                onRetry={appsQuery.reload}
                loadingLabel="Loading apps…"
              >
                {(apps) => (
                  <div className="list-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Name</th>
                          <th>PID</th>
                          <th>CPU</th>
                          <th>Memory</th>
                        </tr>
                      </thead>
                      <tbody>
                        {apps.map((app) => (
                          <tr key={`${app.pid}-${app.name}`}>
                            <td>{app.name}</td>
                            <td>{app.pid}</td>
                            <td>{app.cpuPercent}%</td>
                            <td>{app.memoryMb} MB</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </AsyncBoundary>
            </section>

            <DeviceCommands device={device} />
          </>
          )
        }}
      </AsyncBoundary>
    </div>
  )
}
