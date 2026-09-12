import { Link, useParams } from 'react-router-dom'
import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { DataSourceBanner } from '@/shared/ui/DataSourceBanner'
import { PageHeader } from '@/shared/ui/PageHeader'
import { BackToDevices } from '@/shared/ui/BackToDevices'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'
import { DeviceCommands } from '@/features/devices/DeviceCommands'

/**
 * Advanced webhook command surface for one device.
 * Day-to-day commands live on the Devices list expand panel (Phase 1–2).
 */
export function DeviceWebhookPage() {
  const { deviceId = '' } = useParams()
  const { hasRole } = useAuth()
  const { devices } = useServices()
  const canCommand = hasRole(UserRole.Admin)

  const deviceQuery = useAsyncResource(
    () => devices.getDevice(deviceId),
    [devices, deviceId],
    { invalidateOn: ['device', 'devices'] },
  )

  const deviceLabel = deviceQuery.data
    ? getDeviceLabel(deviceQuery.data)
    : null

  if (!deviceId) {
    return (
      <div className="state-panel state-panel--error" role="alert">
        <h2>Missing device</h2>
        <p>No device id was provided in the URL.</p>
        <Link className="btn btn--secondary" to="/devices">
          Back to devices
        </Link>
      </div>
    )
  }

  if (!canCommand) {
    return (
      <div className="state-panel" role="status">
        <h2>Admin only</h2>
        <p>Webhook commands require an admin account.</p>
        <Link className="btn btn--secondary" to="/devices">
          Back to devices
        </Link>
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        title={
          deviceLabel
            ? `Webhook · ${deviceLabel.displayName}`
            : 'Webhook commands'
        }
        description={
          deviceLabel
            ? `Advanced queue tools · ID ${deviceLabel.shortId}. Prefer ▼ on Devices for day-to-day commands.`
            : 'Advanced command queue. Prefer the Devices list expand panel for day-to-day ops.'
        }
        actions={
          <>
            <Link
              className="btn btn--secondary"
              to={`/devices/${encodeURIComponent(deviceId)}`}
            >
              Charts &amp; apps
            </Link>
            <BackToDevices />
          </>
        }
      />

      <DataSourceBanner
        meta={deviceQuery.meta}
        onRetry={deviceQuery.reload}
      />

      <AsyncBoundary
        isLoading={deviceQuery.isLoading}
        error={deviceQuery.error}
        data={deviceQuery.data}
        onRetry={deviceQuery.reload}
        loadingLabel="Loading device…"
      >
        {(device) => <DeviceCommands device={device} />}
      </AsyncBoundary>
    </div>
  )
}
