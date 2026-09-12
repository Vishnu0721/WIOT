import { useEffect, useMemo, useState } from 'react'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { countByStatus, formatRelativeTime } from '@/shared/lib/format'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import {
  DeviceList,
  FleetCardSkeletonGrid,
} from '@/features/devices/DeviceList'

export function DevicesPage() {
  const { devices } = useServices()
  const query = useAsyncResource(() => devices.listDevices(), [devices], {
    invalidateOn: ['devices'],
  })
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)

  const list = query.data ?? []
  const empty = list.length === 0
  const counts = useMemo(() => countByStatus(list), [list])

  useEffect(() => {
    if (query.data == null || query.isLoading || query.isRefreshing) return
    setUpdatedAt(new Date().toISOString())
  }, [query.data, query.isLoading, query.isRefreshing, query.meta])

  const titleDesc =
    list.length > 0
      ? `${counts.total} device${counts.total === 1 ? '' : 's'} · ${counts.online} online`
      : undefined

  return (
    <div className="devices-page">
      <PageHeader
        title="Devices"
        description={titleDesc}
        actions={
          <div className="devices-page__header-actions">
            {updatedAt ? (
              <span className="devices-page__updated" role="status">
                Updated {formatRelativeTime(updatedAt)}
              </span>
            ) : null}
            <button
              type="button"
              className="btn btn--secondary"
              disabled={query.isLoading || query.isRefreshing}
              aria-busy={query.isRefreshing}
              onClick={() => query.reload()}
            >
              {query.isRefreshing ? 'Refreshing…' : 'Refresh'}
            </button>
          </div>
        }
      />

      <DataSourceBanner meta={query.meta} onRetry={query.reload} />

      {query.softError ? (
        <p className="refresh-note" role="status">
          Refresh delayed — showing last known list.
        </p>
      ) : null}

      <section className="fleet-panel">
        <AsyncBoundary
          isLoading={query.isLoading}
          error={query.error}
          data={list}
          isEmpty={empty}
          emptyTitle="No devices yet"
          emptyMessage="Agent hosts appear here after telemetry syncs to Atlas."
          onRetry={query.reload}
          loadingLabel="Loading devices…"
          loadingFallback={<FleetCardSkeletonGrid />}
        >
          {(devicesList) => <DeviceList devices={devicesList} />}
        </AsyncBoundary>
      </section>
    </div>
  )
}
