import { Link, useParams } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { DevicePlatform } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner, pickStaleMeta } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { BackToDevices } from '@/shared/ui/BackToDevices'
import { StatusBadge } from '@/shared/ui/Badges'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'
import { LazyMetricHistoryChart } from '@/features/devices/LazyMetricHistoryChart'
import { DeviceRunningApps } from '@/features/devices/DeviceRunningApps'
import { ErrorBoundary } from '@/shared/ui/ErrorBoundary'

/** Agent writes Atlas directly — no Socket.IO event — so poll while this page is open. */
const DEVICE_DETAIL_POLL_MS = 10_000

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
    { invalidateOn: ['device', 'commands'] },
  )

  useEffect(() => {
    if (!deviceId) return

    let timer: number | null = null

    function refreshIfVisible() {
      if (document.visibilityState !== 'hidden') {
        invalidateResources('device', 'devices')
      }
    }

    function schedule(delayMs: number) {
      timer = window.setTimeout(() => {
        if (document.visibilityState === 'hidden') {
          schedule(DEVICE_DETAIL_POLL_MS)
          return
        }
        invalidateResources('device', 'devices')
        schedule(DEVICE_DETAIL_POLL_MS)
      }, delayMs)
    }

    function onVisibility() {
      if (document.visibilityState === 'visible') {
        invalidateResources('device', 'devices')
      }
    }

    document.addEventListener('visibilitychange', onVisibility)
    refreshIfVisible()
    schedule(DEVICE_DETAIL_POLL_MS)
    return () => {
      if (timer != null) window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [deviceId])

  const staleMeta = pickStaleMeta(
    deviceQuery.meta,
    historyQuery.meta,
    appsQuery.meta,
  )
  const deviceLabel = deviceQuery.data
    ? getDeviceLabel(deviceQuery.data)
    : null
  const [manualRefresh, setManualRefresh] = useState(false)

  useEffect(() => {
    if (!manualRefresh) return
    if (
      !deviceQuery.isRefreshing &&
      !historyQuery.isRefreshing &&
      !appsQuery.isRefreshing
    ) {
      setManualRefresh(false)
    }
  }, [
    manualRefresh,
    deviceQuery.isRefreshing,
    historyQuery.isRefreshing,
    appsQuery.isRefreshing,
  ])

  const retryAll = () => {
    setManualRefresh(true)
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
            ? `ID ${deviceLabel.shortId} · charts, apps, and history. Run day-to-day commands from Devices ▼.`
            : 'Charts, apps, and history. Run day-to-day commands from the Devices list.'
        }
        actions={
          <>
            <button
              type="button"
              className="btn btn--secondary"
              disabled={
                manualRefresh ||
                deviceQuery.isLoading ||
                historyQuery.isLoading ||
                appsQuery.isLoading
              }
              aria-busy={manualRefresh}
              onClick={retryAll}
            >
              {manualRefresh ? 'Refreshing…' : 'Refresh'}
            </button>
            <BackToDevices />
          </>
        }
      />

      <DataSourceBanner meta={staleMeta} onRetry={retryAll} />

      {[deviceQuery, historyQuery, appsQuery].some((q) => q.softError) ? (
        <p className="refresh-note" role="status">
          Refresh delayed — showing last known snapshot.
        </p>
      ) : null}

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
                  <h2 className="panel__title">Overview</h2>
                  <p className="panel__subtitle">
                    {formatPlatform(device.platform)} · last seen{' '}
                    {formatRelativeTime(device.lastSeenAt)}
                    <span className="fleet-freshness__sep">·</span>
                    <span title={label.technicalId}>ID {label.shortId}</span>
                  </p>
                </div>
                <StatusBadge status={device.status} />
              </div>

              {device.tags.length > 0 ? (
                <div className="tag-row tag-row--spaced">
                  {device.tags.map((tag) => (
                    <span key={tag} className="tag">
                      {tag}
                    </span>
                  ))}
                </div>
              ) : null}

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
                    Latest agent snapshot. Same name with different PIDs are
                    separate processes.
                  </p>
                </div>
              </div>
              <AsyncBoundary
                isLoading={appsQuery.isLoading}
                error={appsQuery.error}
                data={appsQuery.data}
                isEmpty={appsQuery.data?.length === 0}
                emptyTitle="No running apps"
                emptyMessage="No process list from the agent yet."
                onRetry={appsQuery.reload}
                loadingLabel="Loading apps…"
              >
                {(apps) => (
                  <DeviceRunningApps device={device} apps={apps} />
                )}
              </AsyncBoundary>
            </section>
          </>
          )
        }}
      </AsyncBoundary>
    </div>
  )
}
