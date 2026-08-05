import {
  DeviceStatus,
  type DeviceStatus as DeviceStatusType,
  type AlertSeverity,
} from '@/domain/types'

const statusLabel: Record<DeviceStatusType, string> = {
  [DeviceStatus.Online]: 'Online',
  [DeviceStatus.Offline]: 'Offline',
  [DeviceStatus.Degraded]: 'Degraded',
}

interface StatusBadgeProps {
  status: DeviceStatusType
}

export function StatusBadge({ status }: StatusBadgeProps) {
  return (
    <span className={`badge badge--${status}`}>{statusLabel[status]}</span>
  )
}

interface SeverityBadgeProps {
  severity: AlertSeverity
}

export function SeverityBadge({ severity }: SeverityBadgeProps) {
  return (
    <span className={`badge badge--sev-${severity}`}>{severity}</span>
  )
}
