import { DevicePlatform, DeviceStatus, type Device } from '@/domain/types'

export function formatRelativeTime(iso: string): string {
  const deltaMs = Date.now() - new Date(iso).getTime()
  const minutes = Math.round(deltaMs / 60_000)

  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`

  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`

  const days = Math.round(hours / 24)
  return `${days}d ago`
}

export function formatPlatform(platform: Device['platform']): string {
  return platform === DevicePlatform.Windows ? 'Windows' : 'Linux'
}

export function countByStatus(devices: Device[]) {
  return {
    total: devices.length,
    online: devices.filter((d) => d.status === DeviceStatus.Online).length,
    degraded: devices.filter((d) => d.status === DeviceStatus.Degraded).length,
    offline: devices.filter((d) => d.status === DeviceStatus.Offline).length,
  }
}

export function averageVital(
  devices: Device[],
  key: 'cpuPercent' | 'memoryPercent' | 'networkLatencyMs',
): number {
  const live = devices.filter((d) => d.status !== DeviceStatus.Offline)
  if (live.length === 0) return 0
  const sum = live.reduce((acc, device) => acc + device.vitals[key], 0)
  return Math.round((sum / live.length) * 10) / 10
}

export type VitalAverageMode = 'live' | 'last-known' | 'empty'

/** Dashboard P1: live avg when any online/degraded; else last-known across all. */
export function fleetVitalAverage(
  devices: Device[],
  key: 'cpuPercent' | 'memoryPercent' | 'networkLatencyMs',
): { value: number; mode: VitalAverageMode; sampleSize: number } {
  if (devices.length === 0) {
    return { value: 0, mode: 'empty', sampleSize: 0 }
  }

  const live = devices.filter((d) => d.status !== DeviceStatus.Offline)
  const sample = live.length > 0 ? live : devices
  const mode: VitalAverageMode = live.length > 0 ? 'live' : 'last-known'
  const sum = sample.reduce((acc, device) => acc + device.vitals[key], 0)

  return {
    value: Math.round((sum / sample.length) * 10) / 10,
    mode,
    sampleSize: sample.length,
  }
}

/** Newest lastSeenAt across the fleet, or null if empty/invalid. */
export function newestTelemetryAt(devices: Device[]): string | null {
  let newestMs = 0
  let newestIso: string | null = null
  for (const device of devices) {
    const t = new Date(device.lastSeenAt).getTime()
    if (Number.isFinite(t) && t > newestMs) {
      newestMs = t
      newestIso = device.lastSeenAt
    }
  }
  return newestIso
}
