import type { DataMeta } from '@/domain/types'
import { formatRelativeTime } from '@/shared/lib/format'

interface DataSourceBannerProps {
  meta: DataMeta | null | undefined
  onRetry?: () => void
}

/** Visible when fleet data is stale (API disk cache or browser fallback). */
export function DataSourceBanner({ meta, onRetry }: DataSourceBannerProps) {
  if (!meta?.stale) return null

  const when = meta.cachedAt ? formatRelativeTime(meta.cachedAt) : 'earlier'
  const sourceLabel =
    meta.source === 'browser-cache'
      ? 'this browser'
      : meta.source === 'cache'
        ? 'API disk cache'
        : meta.source

  return (
    <div className="data-source-banner" role="status">
      <div className="data-source-banner__text">
        <strong>Showing cached data</strong>
        <span>
          {meta.message ??
            `Atlas/API unavailable — last snapshot from ${sourceLabel} (${when}).`}
        </span>
        {meta.cachedAt ? (
          <span className="data-source-banner__time">Saved {when}</span>
        ) : null}
      </div>
      {onRetry ? (
        <button type="button" className="btn btn--secondary btn--sm" onClick={onRetry}>
          Retry live
        </button>
      ) : null}
    </div>
  )
}

/** Prefer the “most stale” meta when a page loads multiple resources. */
export function pickStaleMeta(
  ...metas: Array<DataMeta | null | undefined>
): DataMeta | null {
  for (const meta of metas) {
    if (meta?.stale) return meta
  }
  return null
}
