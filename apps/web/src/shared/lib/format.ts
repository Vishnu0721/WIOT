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
