import { Link } from 'react-router-dom'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'

interface DeviceNameCellProps {
  id: string
  name?: string | null
  hostname?: string | null
  /** Use larger link style (mobile cards) */
  emphasized?: boolean
}

export function DeviceNameCell({
  id,
  name,
  hostname,
  emphasized = false,
}: DeviceNameCellProps) {
  const label = getDeviceLabel({ id, name, hostname })

  return (
    <div className="device-name-cell">
      <Link
        className={emphasized ? 'device-card__name' : 'table__link'}
        to={`/devices/${encodeURIComponent(id)}`}
        title={label.technicalId}
      >
        {label.displayName}
      </Link>
      <div className="device-name-cell__id" title={label.technicalId}>
        ID {label.shortId}
      </div>
    </div>
  )
}
