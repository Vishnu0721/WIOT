import type { ReactNode } from 'react'

interface AsyncBoundaryProps<T> {
  isLoading: boolean
  error: string | null
  data: T | null
  isEmpty?: boolean
  emptyTitle?: string
  emptyMessage?: string
  onRetry?: () => void
  loadingLabel?: string
  skeletonRows?: number
  /** When set, replaces the default shimmer rows while loading. */
  loadingFallback?: ReactNode
  children: (data: T) => ReactNode
}

export function AsyncBoundary<T>({
  isLoading,
  error,
  data,
  isEmpty = false,
  emptyTitle = 'Nothing here yet',
  emptyMessage = 'No records match this view.',
  onRetry,
  loadingLabel = 'Loading…',
  skeletonRows = 3,
  loadingFallback,
  children,
}: AsyncBoundaryProps<T>) {
  if (isLoading) {
    if (loadingFallback) {
      return (
        <div role="status" aria-live="polite" aria-busy="true">
          <span className="sr-only">{loadingLabel}</span>
          {loadingFallback}
        </div>
      )
    }
    return (
      <div className="skeleton-block" role="status" aria-live="polite" aria-busy="true">
        <span className="sr-only">{loadingLabel}</span>
        {Array.from({ length: skeletonRows }, (_, index) => (
          <div key={index} className="skeleton-row" />
        ))}
      </div>
    )
  }

  if (error) {
    return (
      <div className="state-panel state-panel--error" role="alert">
        <h2>Couldn’t load data</h2>
        <p>{error}</p>
        {onRetry ? (
          <button type="button" className="btn btn--secondary" onClick={onRetry}>
            Try again
          </button>
        ) : null}
      </div>
    )
  }

  if (!data || isEmpty) {
    return (
      <div className="state-panel" role="status">
        <h2>{emptyTitle}</h2>
        <p>{emptyMessage}</p>
        {onRetry ? (
          <button type="button" className="btn btn--secondary" onClick={onRetry}>
            Refresh
          </button>
        ) : null}
      </div>
    )
  }

  return <>{children(data)}</>
}
