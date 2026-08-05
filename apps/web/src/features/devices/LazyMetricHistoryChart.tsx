import { Suspense, lazy } from 'react'
import type { MetricSample } from '@/domain/types'

const MetricHistoryChart = lazy(async () => {
  const module = await import('@/features/devices/MetricHistoryChart')
  return { default: module.MetricHistoryChart }
})

interface LazyMetricHistoryChartProps {
  samples: MetricSample[]
}

export function LazyMetricHistoryChart({ samples }: LazyMetricHistoryChartProps) {
  return (
    <Suspense
      fallback={
        <div className="skeleton-block" role="status" aria-live="polite">
          <span className="sr-only">Loading chart…</span>
          <div className="skeleton-row skeleton-row--tall" />
        </div>
      }
    >
      <MetricHistoryChart samples={samples} />
    </Suspense>
  )
}
