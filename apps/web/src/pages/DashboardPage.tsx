import { Link } from 'react-router-dom'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner, pickStaleMeta } from '@/shared/ui/DataSourceBanner'
import { TelemetryFreshnessBanner } from '@/shared/ui/TelemetryFreshnessBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { DeviceList } from '@/features/devices/DeviceList'
import { AlertList } from '@/features/alerts/AlertList'
import {
  countByStatus,
  fleetVitalAverage,
  formatRelativeTime,
  newestTelemetryAt,
} from '@/shared/lib/format'
import { dedupeAlertsByDeviceRule } from '@/shared/lib/alertDedupe'

export function DashboardPage() {
  const { hasRole } = useAuth()
  const { devices, alerts } = useServices()

  const devicesQuery = useAsyncResource(() => devices.listDevices(), [devices], {
    invalidateOn: ['devices'],
  })
  const alertsQuery = useAsyncResource(() => alerts.listAlerts(), [alerts], {
    invalidateOn: ['alerts'],
  })

  const stats = devicesQuery.data
    ? countByStatus(devicesQuery.data)
    : { total: 0, online: 0, degraded: 0, offline: 0 }

  const cpuAvg = devicesQuery.data
    ? fleetVitalAverage(devicesQuery.data, 'cpuPercent')
    : { value: 0, mode: 'empty' as const, sampleSize: 0 }
  const memAvg = devicesQuery.data
    ? fleetVitalAverage(devicesQuery.data, 'memoryPercent')
    : { value: 0, mode: 'empty' as const, sampleSize: 0 }

  const recentAlerts = dedupeAlertsByDeviceRule(
    (alertsQuery.data ?? [])
      .slice()
      .filter((alert) => {
        if (!hasRole(UserRole.Admin) && alert.acknowledged) return false
        return true
      })
      .sort(
        (a, b) =>
          new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
      ),
  ).slice(0, 3)

  const openAlertCount = dedupeAlertsByDeviceRule(
    (alertsQuery.data ?? []).filter((alert) => !alert.acknowledged),
  ).length

  const staleMeta = pickStaleMeta(devicesQuery.meta, alertsQuery.meta)
  const newestIso = devicesQuery.data
    ? newestTelemetryAt(devicesQuery.data)
    : null
  const asOfHint = newestIso ? ` · as of ${formatRelativeTime(newestIso)}` : ''
  const avgLabel =
    cpuAvg.mode === 'last-known' ? 'last known' : 'online'
  const avgHint = staleMeta
    ? `From cached snapshot${asOfHint}`
    : cpuAvg.mode === 'last-known'
      ? `All offline — last reported vitals${asOfHint}`
      : cpuAvg.mode === 'live'
        ? `Online & degraded devices${asOfHint}`
        : 'No devices yet'
  const retryAll = () => {
    devicesQuery.reload()
    alertsQuery.reload()
  }

  return (
    <div>
      <PageHeader
        title="Dashboard"
        description={
          hasRole(UserRole.Admin)
            ? 'Fleet overview — devices, vitals, and alerts.'
            : undefined
        }
        actions={
          <Link className="btn btn--secondary" to="/devices">
            View all devices
          </Link>
        }
      />

      <DataSourceBanner meta={staleMeta} onRetry={retryAll} />

      <AsyncBoundary
        isLoading={devicesQuery.isLoading}
        error={devicesQuery.error}
        data={devicesQuery.data}
        isEmpty={devicesQuery.data?.length === 0}
        emptyTitle="No devices yet"
        emptyMessage="Enrolled devices will appear here once agents start reporting."
        onRetry={devicesQuery.reload}
        loadingLabel="Loading fleet overview…"
      >
        {(deviceList) => (
          <>
            <TelemetryFreshnessBanner
              devices={deviceList}
              meta={devicesQuery.meta}
            />
            <div className="stat-grid">
              <article className="stat-card">
                <div className="stat-card__label">Devices</div>
                <div className="stat-card__value">{stats.total}</div>
                <div className="stat-card__hint">
                  {stats.online} online · {stats.degraded} degraded ·{' '}
                  {stats.offline} offline
                </div>
              </article>
              <article className="stat-card">
                <div className="stat-card__label">Avg CPU ({avgLabel})</div>
                <div className="stat-card__value">{cpuAvg.value}%</div>
                <div className="stat-card__hint">{avgHint}</div>
              </article>
              <article className="stat-card">
                <div className="stat-card__label">Avg memory ({avgLabel})</div>
                <div className="stat-card__value">{memAvg.value}%</div>
                <div className="stat-card__hint">{avgHint}</div>
              </article>
              <article className="stat-card">
                <div className="stat-card__label">Open alerts</div>
                <div className="stat-card__value">
                  {alertsQuery.isLoading ? '—' : openAlertCount}
                </div>
                <div className="stat-card__hint">
                  {alertsQuery.error ? 'Could not refresh' : 'Needs attention'}
                </div>
              </article>
            </div>

            <div className="split-grid">
              <section className="panel">
                <div className="panel__header">
                  <div>
                    <h2 className="panel__title">Devices</h2>
                    <p className="panel__subtitle">
                      Current vitals snapshot from fleet telemetry.
                    </p>
                  </div>
                </div>
                <DeviceList devices={deviceList} />
              </section>

              <section className="panel">
                <div className="panel__header">
                  <div>
                    <h2 className="panel__title">Recent alerts</h2>
                    <p className="panel__subtitle">Latest threshold events.</p>
                  </div>
                  <Link className="btn btn--ghost btn--sm" to="/alerts">
                    See all
                  </Link>
                </div>

                <AsyncBoundary
                  isLoading={alertsQuery.isLoading}
                  error={alertsQuery.error}
                  data={recentAlerts}
                  isEmpty={recentAlerts.length === 0}
                  emptyTitle="No alerts"
                  emptyMessage="Fleet is quiet right now."
                  onRetry={alertsQuery.reload}
                  loadingLabel="Loading alerts…"
                >
                  {(items) => (
                    <AlertList
                      alerts={items}
                      onChanged={alertsQuery.reload}
                    />
                  )}
                </AsyncBoundary>
              </section>
            </div>
          </>
        )}
      </AsyncBoundary>
    </div>
  )
}
