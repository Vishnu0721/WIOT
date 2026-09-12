import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { DeviceList } from '@/features/devices/DeviceList'

export function DevicesPage() {
  const { devices } = useServices()
  const query = useAsyncResource(() => devices.listDevices(), [devices], {
    invalidateOn: ['devices'],
  })

  const list = query.data ?? []
  const empty = list.length === 0

  return (
    <div className="devices-page">
      <PageHeader
        title="Devices"
        actions={
          <button
            type="button"
            className="btn btn--secondary"
            disabled={query.isLoading || query.isRefreshing}
            aria-busy={query.isRefreshing}
            onClick={() => query.reload()}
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
        >
          {(devicesList) => <DeviceList devices={devicesList} />}
        </AsyncBoundary>
      </section>
    </div>
  )
}
