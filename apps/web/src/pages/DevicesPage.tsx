import { useMemo, useState } from 'react'
import { DeviceStatus, type Alert, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { DeviceList } from '@/features/devices/DeviceList'
import { EventLogsPanel } from '@/features/devices/EventLogsPanel'
import { countByStatus, formatRelativeTime } from '@/shared/lib/format'
import { dedupeAlertsByDeviceRule } from '@/shared/lib/alertDedupe'
import { suggestAlertRelatedAction } from '@/shared/lib/suggestAlertAction'
import { SeverityBadge } from '@/shared/ui/Badges'

type DevicesView = 'idle' | 'devices' | 'active' | 'alerts' | 'events'
type StatusFilter = Device['status']

export function DevicesPage() {
  const { session } = useAuth()
  const { devices, alerts } = useServices()
  const query = useAsyncResource(() => devices.listDevices(), [devices], {
    invalidateOn: ['devices'],
  })
  const alertsQuery = useAsyncResource(() => alerts.listAlerts(), [alerts], {
    invalidateOn: ['alerts'],
  })

  const [view, setView] = useState<DevicesView>('idle')
  const [statusFilter, setStatusFilter] = useState<StatusFilter | null>(null)
  const [focusDeviceId, setFocusDeviceId] = useState<string | null>(null)

  const welcomeName = session?.user.displayName?.trim() || 'there'

  const list = query.data
  const stats = list
    ? countByStatus(list)
    : { total: 0, online: 0, degraded: 0, offline: 0 }

  const openAlerts = useMemo(
    () =>
      dedupeAlertsByDeviceRule(
        (alertsQuery.data ?? []).filter((alert) => !alert.acknowledged),
      ),
    [alertsQuery.data],
  )

  const devicesForGrid = useMemo(() => {
    const devices = list ?? []
    if (view === 'devices') {
      if (focusDeviceId) {
        const focused = devices.filter((device) => device.id === focusDeviceId)
        return focused.length > 0 ? focused : devices
      }
      return devices
    }
    if (view === 'active' && statusFilter) {
      return devices.filter((device) => device.status === statusFilter)
    }
    return []
  }, [view, statusFilter, list, focusDeviceId])

  const showDeviceGrid =
    view === 'devices' || (view === 'active' && statusFilter !== null)

  function closePanel() {
    setView('idle')
    setStatusFilter(null)
    setFocusDeviceId(null)
  }

  function selectDevices() {
    if (view === 'devices' && !focusDeviceId) {
      closePanel()
      return
    }
    setView('devices')
    setStatusFilter(null)
    setFocusDeviceId(null)
  }

  function selectActive() {
    if (view === 'active') {
      closePanel()
      return
    }
    setView('active')
    setStatusFilter(null)
    setFocusDeviceId(null)
  }

  function selectStatus(status: StatusFilter) {
    if (view === 'active' && statusFilter === status) {
      closePanel()
      return
    }
    setView('active')
    setStatusFilter(status)
    setFocusDeviceId(null)
  }

  function selectAlerts() {
    if (view === 'alerts') {
      closePanel()
      return
    }
    setView('alerts')
    setStatusFilter(null)
    setFocusDeviceId(null)
  }

  function selectEvents() {
    if (view === 'events') {
      closePanel()
      return
    }
    setView('events')
    setStatusFilter(null)
    setFocusDeviceId(null)
  }

  function openDeviceActions(alert: Alert) {
    setView('devices')
    setStatusFilter(null)
    setFocusDeviceId(alert.deviceId)
  }

  function openDeviceFromEvent(deviceId: string) {
    setView('devices')
    setStatusFilter(null)
    setFocusDeviceId(deviceId)
  }

  return (
    <div className="devices-page">
      <PageHeader
        title={`Welcome back, ${welcomeName}`}
        actions={
          <button
            type="button"
            className="btn btn--secondary"
            disabled={query.isLoading || query.isRefreshing}
            aria-busy={query.isRefreshing}
            onClick={() => {
              query.reload()
              alertsQuery.reload()
            }}
          >
            {query.isRefreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        }
      />

      <DataSourceBanner meta={query.meta} onRetry={query.reload} />

      {query.softError ? (
        <p className="refresh-note" role="status">
          Refresh delayed — showing last known list.
        </p>
      ) : null}

      <div
        className="stat-grid devices-metric-grid"
        role="tablist"
        aria-label="Fleet views"
      >
        <button
          type="button"
          role="tab"
          aria-selected={view === 'devices'}
          className={`stat-card stat-card--glass stat-card--interactive stat-card--metric${
            view === 'devices' ? ' is-selected' : ''
          }`}
          onClick={selectDevices}
        >
          <div className="stat-card__top">
            <div className="stat-card__label">Devices</div>
            <span className="stat-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="20" height="20">
                <path
                  fill="currentColor"
                  d="M4 6h16a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-5v2h2v2H8v-2h2v-2H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Zm1 2v7h14V8H5Z"
                />
              </svg>
            </span>
          </div>
          <div className="stat-card__value">
            {query.isLoading ? '—' : stats.total}
          </div>
          <div className="stat-card__hint">Enrolled in fleet</div>
        </button>

        <div
          className={`stat-card stat-card--glass stat-card--active-panel stat-card--metric${
            view === 'active' ? ' is-selected' : ''
          }`}
        >
          <button
            type="button"
            className="stat-card__active-head"
            aria-pressed={view === 'active'}
            onClick={selectActive}
          >
            <div className="stat-card__top">
              <div className="stat-card__label">Active</div>
              <span className="stat-card__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20">
                  <path
                    fill="currentColor"
                    d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm1 14.93V19h-2v-2.07A8 8 0 0 1 4.07 11H2v-2h2.07A8 8 0 0 1 11 4.07V2h2v2.07A8 8 0 0 1 19.93 9H22v2h-2.07A8 8 0 0 1 13 16.93ZM12 8a4 4 0 1 0 4 4 4 4 0 0 0-4-4Z"
                  />
                </svg>
              </span>
            </div>
          </button>
          <div
            className="active-status-list"
            role="group"
            aria-label="Device status"
          >
            <button
              type="button"
              className={`active-status-list__item${
                view === 'active' && statusFilter === DeviceStatus.Online
                  ? ' is-selected'
                  : ''
              }`}
              onClick={() => selectStatus(DeviceStatus.Online)}
            >
              <span>Online</span>
              <strong>{query.isLoading ? '—' : stats.online}</strong>
            </button>
            <button
              type="button"
              className={`active-status-list__item${
                view === 'active' && statusFilter === DeviceStatus.Degraded
                  ? ' is-selected'
                  : ''
              }`}
              onClick={() => selectStatus(DeviceStatus.Degraded)}
            >
              <span>Degraded</span>
              <strong>{query.isLoading ? '—' : stats.degraded}</strong>
            </button>
            <button
              type="button"
              className={`active-status-list__item${
                view === 'active' && statusFilter === DeviceStatus.Offline
                  ? ' is-selected'
                  : ''
              }`}
              onClick={() => selectStatus(DeviceStatus.Offline)}
            >
              <span>Offline</span>
              <strong>{query.isLoading ? '—' : stats.offline}</strong>
            </button>
          </div>
        </div>

        <button
          type="button"
          role="tab"
          aria-selected={view === 'alerts'}
          className={`stat-card stat-card--glass stat-card--interactive stat-card--metric${
            view === 'alerts' ? ' is-selected' : ''
          }`}
          onClick={selectAlerts}
        >
          <div className="stat-card__top">
            <div className="stat-card__label">Alerts</div>
            <span className="stat-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="20" height="20">
                <path
                  fill="currentColor"
                  d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22Zm8-5H4v-1l2-2v-4a6 6 0 0 1 5-5.91V3h2v1.09A6 6 0 0 1 18 10v4l2 2v1Z"
                />
              </svg>
            </span>
          </div>
          <div className="stat-card__value">
            {alertsQuery.isLoading ? '—' : openAlerts.length}
          </div>
          <div className="stat-card__hint">
            {alertsQuery.error ? 'Could not refresh' : 'Open / unacknowledged'}
          </div>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={view === 'events'}
          className={`stat-card stat-card--glass stat-card--interactive stat-card--metric${
            view === 'events' ? ' is-selected' : ''
          }`}
          onClick={selectEvents}
        >
          <div className="stat-card__top">
            <div className="stat-card__label">Event logs</div>
            <span className="stat-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="20" height="20">
                <path
                  fill="currentColor"
                  d="M7 4h10a2 2 0 0 1 2 2v14l-7-3-7 3V6a2 2 0 0 1 2-2Zm2 4v2h6V8H9Zm0 4v2h6v-2H9Z"
                />
              </svg>
            </span>
          </div>
          <div className="stat-card__value">
            {query.isLoading ? '—' : 'Live'}
          </div>
          <div className="stat-card__hint">Command history across fleet</div>
        </button>
      </div>

      {view === 'idle' ? (
        <p className="devices-idle-hint" role="status">
          Choose Devices, Active status, Alerts, or Event logs to open a list.
        </p>
      ) : null}

      {view === 'active' && statusFilter === null ? (
        <p className="devices-idle-hint" role="status">
          Select Online, Degraded, or Offline in the Active card.
        </p>
      ) : null}

      {view === 'alerts' ? (
        <section
          className="fleet-panel devices-alert-panel"
          aria-label="Open alerts"
        >
          <AsyncBoundary
            isLoading={alertsQuery.isLoading}
            error={alertsQuery.error}
            data={openAlerts}
            isEmpty={openAlerts.length === 0}
            emptyTitle="No open alerts"
            emptyMessage="CEP rules will surface issues here when thresholds fire."
            onRetry={alertsQuery.reload}
            loadingLabel="Loading alerts…"
          >
            {(alertList) => (
              <>
                <p className="devices-alert-hint" role="note">
                  Severity comes from each CEP rule. The same rule (for example
                  device offline) shows the same badge on every matching device.
                </p>
                <ol className="devices-alert-grid" role="list">
                {alertList.map((alert) => {
                  const related = suggestAlertRelatedAction(alert)
                  return (
                    <li
                      key={alert.id}
                      className={`devices-alert-card devices-alert-card--${alert.severity}`}
                    >
                      <div className="devices-alert-card__body">
                        <div className="devices-alert-card__top">
                          <SeverityBadge severity={alert.severity} />
                          <time
                            className="devices-alert-card__time"
                            dateTime={alert.createdAt}
                          >
                            {formatRelativeTime(alert.createdAt)}
                          </time>
                        </div>
                        <span className="devices-alert-card__device">
                          {alert.deviceName}
                        </span>
                        <span className="devices-alert-card__title">
                          {alert.title}
                        </span>
                        {alert.message ? (
                          <span className="devices-alert-card__msg">
                            {alert.message}
                          </span>
                        ) : null}
                      </div>
                      <div className="devices-alert-card__footer">
                        <button
                          type="button"
                          className="devices-alert-card__action"
                          onClick={() => openDeviceActions(alert)}
                        >
                          {related.label}
                        </button>
                      </div>
                    </li>
                  )
                })}
                </ol>
              </>
            )}
          </AsyncBoundary>
        </section>
      ) : null}

      {view === 'events' ? (
        <EventLogsPanel
          devices={list ?? []}
          onOpenDevice={openDeviceFromEvent}
        />
      ) : null}

      {showDeviceGrid ? (
        <section className="fleet-panel">
          <AsyncBoundary
            isLoading={query.isLoading}
            error={query.error}
            data={devicesForGrid}
            isEmpty={devicesForGrid.length === 0}
            emptyTitle={
              view === 'active' ? 'No devices in this status' : 'No devices yet'
            }
            emptyMessage={
              view === 'active'
                ? 'Nothing matches this status filter right now.'
                : 'Agent hosts appear here after telemetry syncs to Atlas.'
            }
            onRetry={query.reload}
            loadingLabel="Loading devices…"
          >
            {(devicesList) => (
              <DeviceList
                devices={devicesList}
                initialOpenId={focusDeviceId}
              />
            )}
          </AsyncBoundary>
        </section>
      ) : null}
    </div>
  )
}
