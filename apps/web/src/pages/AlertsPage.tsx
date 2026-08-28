import { useMemo, useState } from 'react'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { BackToDevices } from '@/shared/ui/BackToDevices'
import { AlertList } from '@/features/alerts/AlertList'
import { dedupeAlertsByDeviceRule } from '@/shared/lib/alertDedupe'

type AlertFilter = 'all' | 'open' | 'acked'

export function AlertsPage() {
  const { hasRole } = useAuth()
  const isAdmin = hasRole(UserRole.Admin)
  const { alerts } = useServices()
  const query = useAsyncResource(() => alerts.listAlerts(), [alerts], {
    invalidateOn: ['alerts'],
  })
  const [filter, setFilter] = useState<AlertFilter>('open')

  const filtered = useMemo(() => {
    const list = (query.data ?? [])
      .slice()
      .sort(
        (a, b) =>
          new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
      )

    let next = list
    if (!isAdmin) {
      next = list.filter((alert) => !alert.acknowledged)
    } else if (filter === 'open') {
      next = list.filter((alert) => !alert.acknowledged)
    } else if (filter === 'acked') {
      next = list.filter((alert) => alert.acknowledged)
    }

    // Open (and viewer) views: one card per device+rule. History tabs keep full list.
    if (!isAdmin || filter === 'open') {
      return dedupeAlertsByDeviceRule(next)
    }
    return next
  }, [query.data, filter, isAdmin])

  return (
    <div>
      <PageHeader
        title="Alerts"
        description={isAdmin ? 'Review and acknowledge threshold alerts.' : undefined}
        actions={
          <>
            <BackToDevices />
            <button
              type="button"
              className="btn btn--secondary"
              disabled={query.isLoading || query.isRefreshing}
              aria-busy={query.isRefreshing}
              onClick={query.reload}
            >
              {query.isRefreshing ? 'Refreshing…' : 'Refresh'}
            </button>
          </>
        }
      />

      <DataSourceBanner meta={query.meta} onRetry={query.reload} />

      {query.softError ? (
        <p className="refresh-note" role="status">
          Refresh delayed — showing last known alerts.
        </p>
      ) : null}

      {isAdmin ? (
        <div className="filters" role="tablist" aria-label="Alert filter">
          {(
            [
              { id: 'open', label: 'Open' },
              { id: 'acked', label: 'Acknowledged' },
              { id: 'all', label: 'All' },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={filter === item.id}
              className={`filter-chip${filter === item.id ? ' is-active' : ''}`}
              onClick={() => setFilter(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      ) : null}

      <AsyncBoundary
        isLoading={query.isLoading}
        error={query.error}
        data={filtered}
        isEmpty={filtered.length === 0}
        emptyTitle="No alerts"
        emptyMessage="Nothing to show right now."
        onRetry={query.reload}
        loadingLabel="Loading alerts…"
      >
        {(list) => <AlertList alerts={list} onChanged={query.reload} />}
      </AsyncBoundary>
    </div>
  )
}
