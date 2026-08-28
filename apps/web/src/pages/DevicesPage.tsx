import { useMemo, useState } from 'react'
import { DeviceStatus, type DeviceStatus as Status } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { DeviceList } from '@/features/devices/DeviceList'

type Filter = 'all' | Status

const filters: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: DeviceStatus.Online, label: 'Online' },
  { id: DeviceStatus.Degraded, label: 'Degraded' },
  { id: DeviceStatus.Offline, label: 'Offline' },
]

export function DevicesPage() {
  const { devices } = useServices()
  const query = useAsyncResource(() => devices.listDevices(), [devices], {
    invalidateOn: ['devices'],
  })
  const [filter, setFilter] = useState<Filter>('all')

  const filtered = useMemo(() => {
    const list = query.data ?? []
    if (filter === 'all') return list
    return list.filter((device) => device.status === filter)
  }, [query.data, filter])

  const fleetEmpty = (query.data?.length ?? 0) === 0
  const filteredEmpty = filtered.length === 0

  const counts = useMemo(() => {
    const list = query.data ?? []
    return {
      all: list.length,
      [DeviceStatus.Online]: list.filter((d) => d.status === DeviceStatus.Online)
        .length,
      [DeviceStatus.Degraded]: list.filter(
        (d) => d.status === DeviceStatus.Degraded,
      ).length,
      [DeviceStatus.Offline]: list.filter((d) => d.status === DeviceStatus.Offline)
        .length,
    }
  }, [query.data])

  return (
    <div>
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

      <div className="filters" role="tablist" aria-label="Device status filter">
        {filters.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={filter === item.id}
            className={`filter-chip${filter === item.id ? ' is-active' : ''}`}
            onClick={() => setFilter(item.id)}
          >
            {item.label}
            {query.data ? (
              <span className="filter-chip__n">
                {item.id === 'all' ? counts.all : counts[item.id]}
              </span>
            ) : null}
          </button>
        ))}
      </div>

      <section className="panel">
        <AsyncBoundary
          isLoading={query.isLoading}
          error={query.error}
          data={filtered}
          isEmpty={filteredEmpty}
          emptyTitle={
            fleetEmpty && filter === 'all' ? 'No devices yet' : 'No devices match'
          }
          emptyMessage={
            fleetEmpty && filter === 'all'
              ? 'Agent hosts appear here after telemetry syncs to Atlas.'
              : 'Try another status filter or refresh the list.'
          }
          onRetry={query.reload}
          loadingLabel="Loading devices…"
        >
          {(list) => <DeviceList devices={list} />}
        </AsyncBoundary>
      </section>
    </div>
  )
}
