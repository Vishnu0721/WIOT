import type { DataMeta, Device } from '@/domain/types'
import { DeviceStatus } from '@/domain/types'
import {
  formatRelativeTime,
  newestTelemetryAt,
} from '@/shared/lib/format'

interface TelemetryFreshnessBannerProps {
  devices: Device[]
  meta?: DataMeta | null
}

const OFFLINE_AGE_SECONDS = 900

/**
 * Always show last-telemetry age. Stronger banner when fleet is stale.
 */
export function TelemetryFreshnessBanner({
  devices,
  meta,
}: TelemetryFreshnessBannerProps) {
  if (devices.length === 0) return null

  const newestIso = newestTelemetryAt(devices)
  if (!newestIso) return null

  const ageSeconds = Math.max(
    0,
    Math.round((Date.now() - new Date(newestIso).getTime()) / 1000),
  )
  const when = formatRelativeTime(newestIso)
  const source = meta?.source ?? 'live'
  const allOffline = devices.every((d) => d.status === DeviceStatus.Offline)
  const stale = ageSeconds > OFFLINE_AGE_SECONDS

  if (!stale) {
    return (
      <p className="fleet-freshness" role="status">
        Last telemetry: <strong>{when}</strong>
        <span className="fleet-freshness__sep">·</span>
        source: {source}
      </p>
    )
  }

  return (
    <div className="data-source-banner data-source-banner--info" role="status">
      <div className="data-source-banner__text">
        <strong>No fresh data</strong>
        <span>
          Last sample {when}. Showing last known vitals
          {allOffline ? ' — all devices offline by age' : ''}.
          <span className="fleet-freshness__sep">·</span>
          source: {source}
        </span>
      </div>
    </div>
  )
}
