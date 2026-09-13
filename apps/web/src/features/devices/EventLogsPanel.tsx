import { useMemo } from 'react'
import {
  CommandStatus,
  type Device,
  type DeviceCommand,
} from '@/domain/types'
import { fail, ok } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { formatRelativeTime } from '@/shared/lib/format'

export interface FleetEventLog extends DeviceCommand {
  deviceName: string
}

interface EventLogsPanelProps {
  devices: Device[]
  onOpenDevice: (deviceId: string) => void
}

function commandLabel(type: DeviceCommand['type']): string {
  return String(type)
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function statusLabel(status: DeviceCommand['status']): string {
  switch (status) {
    case CommandStatus.Queued:
      return 'Queued'
    case CommandStatus.Sent:
      return 'Sent to agent'
    case CommandStatus.Acked:
      return 'Completed'
    case CommandStatus.Failed:
      return 'Failed'
    default:
      return String(status)
  }
}

export function EventLogsPanel({ devices, onOpenDevice }: EventLogsPanelProps) {
  const { devices: deviceService } = useServices()
  const deviceKey = useMemo(
    () => devices.map((device) => device.id).join('|'),
    [devices],
  )

  const query = useAsyncResource(
    async () => {
      try {
        const rows: FleetEventLog[] = []
        await Promise.all(
          devices.map(async (device) => {
            const result = await deviceService.listCommands(device.id)
            if (!result.ok) return
            for (const command of result.data) {
              rows.push({
                ...command,
                deviceName: device.name,
              })
            }
          }),
        )
        rows.sort(
          (a, b) =>
            new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
        )
        return ok(rows.slice(0, 80))
      } catch (error) {
        return fail(
          'EVENT_LOGS_ERROR',
          error instanceof Error ? error.message : 'Could not load event logs.',
        )
      }
    },
    [deviceService, deviceKey],
    { invalidateOn: ['devices'] },
  )

  return (
    <section
      className="fleet-panel devices-event-panel"
      aria-label="Event logs"
    >
      <p className="devices-event-hint" role="note">
        When the portal and an agent are live, commands you run and their
        results are stored here as a shared history across the fleet.
      </p>
      <AsyncBoundary
        isLoading={query.isLoading}
        error={query.error}
        data={query.data}
        isEmpty={(query.data?.length ?? 0) === 0}
        emptyTitle="No event logs yet"
        emptyMessage="Queued and completed device commands appear here when the portal and agents exchange actions."
        onRetry={query.reload}
        loadingLabel="Loading event logs…"
      >
        {(logs) => (
          <ul className="devices-event-list">
            {logs.map((log) => (
              <li key={log.id} className="devices-event-list__item">
                <div className="devices-event-list__main">
                  <div className="devices-event-list__topline">
                    <span className="devices-event-list__device">
                      {log.deviceName}
                    </span>
                    <time
                      className="devices-event-list__time"
                      dateTime={log.createdAt}
                    >
                      {formatRelativeTime(log.createdAt)}
                    </time>
                  </div>
                  <div className="devices-event-list__meta">
                    <span className="devices-event-list__type">
                      {commandLabel(log.type)}
                    </span>
                    <span
                      className={`devices-event-list__status devices-event-list__status--${log.status}`}
                    >
                      {statusLabel(log.status)}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  className="devices-event-list__action"
                  onClick={() => onOpenDevice(log.deviceId)}
                >
                  Open device
                </button>
              </li>
            ))}
          </ul>
        )}
      </AsyncBoundary>
    </section>
  )
}
