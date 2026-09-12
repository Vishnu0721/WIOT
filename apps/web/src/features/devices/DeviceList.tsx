import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
} from 'react'
import { DeviceStatus, UserRole, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { DeviceNameCell } from '@/shared/ui/DeviceNameCell'
import { StatusBadge } from '@/shared/ui/Badges'
import {
  countByStatus,
  formatPlatform,
  formatRelativeTime,
} from '@/shared/lib/format'
import {
  DeviceActionsBody,
  DeviceActionsTrigger,
} from '@/features/devices/DeviceActionsPanel'

/** Keep expanded card vitals fresh without leaving Devices. */
const EXPANDED_REFRESH_MS = 15_000
const VIEW_STORAGE_KEY = 'wiot.devicesView.v1'
const LIST_DEFAULT_THRESHOLD = 24

type ViewMode = 'grid' | 'list'
type StatusFilter = 'all' | Device['status']

const STATUS_RANK: Record<Device['status'], number> = {
  [DeviceStatus.Online]: 0,
  [DeviceStatus.Degraded]: 1,
  [DeviceStatus.Offline]: 2,
}

const STATUS_LABEL: Record<Device['status'], string> = {
  [DeviceStatus.Online]: 'Online',
  [DeviceStatus.Degraded]: 'Degraded',
  [DeviceStatus.Offline]: 'Offline',
}

interface DeviceListProps {
  devices: Device[]
}

function clampPct(value: number): number {
  if (!Number.isFinite(value)) return 0
  return Math.max(0, Math.min(100, value))
}

/** CPU / memory: green ≤70, amber 71–89, red ≥90. */
type VitalLevel = 'ok' | 'warn' | 'crit'

function pctLevel(value: number): VitalLevel {
  if (value >= 90) return 'crit'
  if (value >= 71) return 'warn'
  return 'ok'
}

/** Network latency: amber >100ms, red >250ms (not a % threshold). */
function latencyLevel(ms: number): VitalLevel {
  if (ms > 250) return 'crit'
  if (ms > 100) return 'warn'
  return 'ok'
}

function formatPctDisplay(value: number): string {
  const rounded = Math.round(value * 10) / 10
  return `${rounded}%`
}

/** Compact ms string so dial centers don’t clip (e.g. “63.1 ms”). */
function formatMsDisplay(value: number): string {
  if (value >= 100) return `${Math.round(value)}ms`
  const rounded = Math.round(value * 10) / 10
  return `${rounded}ms`
}

/** Map latency onto the dial arc; 250ms ≈ full ring (crit band). */
function latencyDialPercent(ms: number): number {
  return clampPct((ms / 250) * 100)
}

function readStoredView(): ViewMode | null {
  try {
    const raw = window.localStorage.getItem(VIEW_STORAGE_KEY)
    if (raw === 'grid' || raw === 'list') return raw
  } catch {
    /* ignore */
  }
  return null
}

function persistView(mode: ViewMode) {
  try {
    window.localStorage.setItem(VIEW_STORAGE_KEY, mode)
  } catch {
    /* ignore */
  }
}

function matchesSearch(device: Device, query: string): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const hay = [device.name, device.hostname, device.id]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
  return hay.includes(q)
}

/** Arc dial — IoT/KPI style; threshold color via level. */
function VitalDial({
  label,
  display,
  percent,
  level,
}: {
  label: string
  display: string
  percent: number
  level: VitalLevel
}) {
  const pct = clampPct(percent)
  const style = { '--vital-pct': String(pct) } as CSSProperties
  return (
    <div className={`vital-dial vital-dial--${level}`}>
      <div
        className="vital-dial__ring"
        style={style}
        role="img"
        aria-label={`${label} ${display}`}
      >
        <span className="vital-dial__hole">
          <span className="vital-dial__value" title={display}>
            {display}
          </span>
        </span>
      </div>
      <span className="vital-dial__label">{label}</span>
    </div>
  )
}

/** Phase E5 — dial-shaped loading placeholders (presentation only). */
export function FleetCardSkeletonGrid({ count = 6 }: { count?: number }) {
  return (
    <div className="fleet-grid fleet-grid--skeleton" aria-hidden="true">
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="fleet-skel-card">
          <div className="fleet-skel-card__line fleet-skel-card__line--title" />
          <div className="fleet-skel-card__line fleet-skel-card__line--meta" />
          <div className="fleet-skel-card__dials">
            <span className="fleet-skel-dial" />
            <span className="fleet-skel-dial" />
            <span className="fleet-skel-dial" />
          </div>
          <div className="fleet-skel-card__line fleet-skel-card__line--foot" />
        </div>
      ))}
    </div>
  )
}

export function DeviceList({ devices }: DeviceListProps) {
  const { hasRole } = useAuth()
  const { devices: deviceService } = useServices()
  const canManage = hasRole(UserRole.Admin)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [openMenuId, setOpenMenuId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [viewMode, setViewMode] = useState<ViewMode>(() => {
    const stored = readStoredView()
    if (stored) return stored
    return devices.length > LIST_DEFAULT_THRESHOLD ? 'list' : 'grid'
  })
  const closeMenu = useCallback(() => setOpenMenuId(null), [])

  const statusCounts = useMemo(() => countByStatus(devices), [devices])

  const filtered = useMemo(() => {
    const next = devices.filter((device) => {
      if (!matchesSearch(device, search)) return false
      if (statusFilter !== 'all' && device.status !== statusFilter) return false
      return true
    })
    next.sort((a, b) => {
      const byStatus = STATUS_RANK[a.status] - STATUS_RANK[b.status]
      if (byStatus !== 0) return byStatus
      return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
    })
    return next
  }, [devices, search, statusFilter])

  useEffect(() => {
    if (!openMenuId) return
    if (filtered.some((d) => d.id === openMenuId)) return
    setOpenMenuId(null)
  }, [filtered, openMenuId])

  useEffect(() => {
    if (!openMenuId) return

    function tick() {
      if (document.visibilityState === 'hidden') return
      invalidateResources('devices')
    }

    const timer = window.setInterval(tick, EXPANDED_REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [openMenuId])

  function setView(mode: ViewMode) {
    setViewMode(mode)
    persistView(mode)
  }

  function clearFilters() {
    setSearch('')
    setStatusFilter('all')
  }

  async function handleEdit(device: Device) {
    const next = window.prompt('Rename device', device.name)
    if (next === null) return
    const name = next.trim()
    if (!name || name === device.name) return

    setActionError(null)
    setActionMessage(null)
    setBusyId(device.id)
    const result = await deviceService.updateDevice(device.id, name)
    setBusyId(null)
    if (!result.ok) {
      setActionError(result.error.message)
      return
    }
    invalidateResources('devices', 'device', 'alerts')
  }

  async function handleDelete(device: Device) {
    const ok = window.confirm(
      `Remove “${device.name}”? This removes its telemetry history and related alerts from the portal.`,
    )
    if (!ok) return

    setActionError(null)
    setActionMessage(null)
    setBusyId(device.id)
    const result = await deviceService.deleteDevice(device.id)
    setBusyId(null)
    if (!result.ok) {
      setActionError(result.error.message)
      return
    }
    invalidateResources('devices', 'device', 'alerts')
  }

  function actionProps(device: Device) {
    return {
      device,
      busy: busyId === device.id,
      canManage,
      onClose: closeMenu,
      onEdit: () => void handleEdit(device),
      onDelete: () => void handleDelete(device),
      onFeedback: (message: string, kind: 'ok' | 'error') => {
        if (kind === 'error') {
          setActionMessage(null)
          setActionError(message)
        } else {
          setActionError(null)
          setActionMessage(message)
        }
      },
    }
  }

  function toggleFor(deviceId: string) {
    setOpenMenuId((current) => (current === deviceId ? null : deviceId))
  }

  function renderDials(device: Device, stale: boolean) {
    const cpu = device.vitals.cpuPercent
    const mem = device.vitals.memoryPercent
    const net = device.vitals.networkLatencyMs
    return (
      <div
        className={`fleet-card__dials${stale ? ' fleet-card__dials--stale' : ''}`}
      >
        <VitalDial
          label="CPU"
          display={formatPctDisplay(cpu)}
          percent={cpu}
          level={pctLevel(cpu)}
        />
        <VitalDial
          label="Memory"
          display={formatPctDisplay(mem)}
          percent={mem}
          level={pctLevel(mem)}
        />
        <VitalDial
          label="Network"
          display={formatMsDisplay(net)}
          percent={latencyDialPercent(net)}
          level={latencyLevel(net)}
        />
      </div>
    )
  }

  function renderCard(device: Device) {
    const open = openMenuId === device.id
    const props = actionProps(device)
    const stale = device.status === DeviceStatus.Offline
    return (
      <article
        key={device.id}
        role="listitem"
        className={`fleet-card fleet-card--${device.status}${
          open ? ' fleet-card--expanded' : ''
        }${stale ? ' fleet-card--stale' : ''}`}
      >
        <div className="fleet-card__top">
          <div className="fleet-card__identity">
            <DeviceNameCell
              id={device.id}
              name={device.name}
              hostname={device.hostname}
              emphasized
            />
          </div>
          <DeviceActionsTrigger
            device={device}
            open={open}
            busy={props.busy}
            onToggle={() => toggleFor(device.id)}
          />
        </div>

        <div className="fleet-card__meta">
          <span className="fleet-chip">{formatPlatform(device.platform)}</span>
          <span className="fleet-card__seen">
            {stale ? 'Last seen' : 'Seen'}{' '}
            {formatRelativeTime(device.lastSeenAt)}
          </span>
        </div>

        <div className="fleet-card__vitals-head">
          <span>{stale ? 'Last known vitals' : 'Live vitals'}</span>
        </div>

        {renderDials(device, stale)}

        {open ? (
          <div className="fleet-card__actions">
            <DeviceActionsBody {...props} />
          </div>
        ) : null}

        <footer
          className={`fleet-card__status fleet-card__status--${device.status}`}
        >
          <span
            className={`fleet-card__pulse fleet-card__pulse--${device.status}`}
            aria-hidden="true"
          />
          <span className="fleet-card__status-label">
            {STATUS_LABEL[device.status]}
          </span>
          <span className="fleet-card__status-hint">
            {stale
              ? 'Not reporting'
              : device.status === DeviceStatus.Degraded
                ? 'Needs attention'
                : 'Reporting'}
          </span>
        </footer>
      </article>
    )
  }

  function renderRow(device: Device) {
    const open = openMenuId === device.id
    const props = actionProps(device)
    const stale = device.status === DeviceStatus.Offline
    const cpu = device.vitals.cpuPercent
    const mem = device.vitals.memoryPercent
    const net = device.vitals.networkLatencyMs
    return (
      <article
        key={device.id}
        role="listitem"
        className={`fleet-row fleet-row--${device.status}${
          open ? ' fleet-row--expanded' : ''
        }${stale ? ' fleet-row--stale' : ''}`}
      >
        <div className="fleet-row__main">
          <div className="fleet-row__identity">
            <DeviceNameCell
              id={device.id}
              name={device.name}
              hostname={device.hostname}
            />
          </div>
          <div className="fleet-row__status">
            <StatusBadge status={device.status} />
          </div>
          <div className="fleet-row__meta">
            <span className="fleet-chip">{formatPlatform(device.platform)}</span>
            <span className="fleet-card__seen">
              {formatRelativeTime(device.lastSeenAt)}
            </span>
          </div>
          <div
            className="fleet-row__vitals"
            title={stale ? 'Last known vitals' : 'Live vitals'}
          >
            <span>CPU {formatPctDisplay(cpu)}</span>
            <span>Mem {formatPctDisplay(mem)}</span>
            <span>Net {formatMsDisplay(net)}</span>
          </div>
          <div className="fleet-row__actions">
            <DeviceActionsTrigger
              device={device}
              open={open}
              busy={props.busy}
              onToggle={() => toggleFor(device.id)}
            />
          </div>
        </div>
        {open ? (
          <div className="fleet-row__panel">
            <DeviceActionsBody {...props} />
          </div>
        ) : null}
      </article>
    )
  }

  const chipItems: { id: StatusFilter; label: string; count: number }[] = [
    { id: 'all', label: 'All', count: statusCounts.total },
    { id: 'online', label: 'Online', count: statusCounts.online },
    { id: 'degraded', label: 'Degraded', count: statusCounts.degraded },
    { id: 'offline', label: 'Offline', count: statusCounts.offline },
  ]

  return (
    <>
      {actionError ? (
        <p className="device-actions-error" role="alert">
          {actionError}
        </p>
      ) : null}
      {actionMessage ? (
        <p className="device-actions-message" role="status">
          {actionMessage}
        </p>
      ) : null}

      <div className="fleet-toolbar">
        <label className="fleet-toolbar__search">
          <span className="sr-only">Search devices</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search name, hostname, or ID"
            autoComplete="off"
          />
        </label>

        <div
          className="fleet-toolbar__chips"
          role="group"
          aria-label="Filter by status"
        >
          {chipItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`fleet-chip-btn${
                statusFilter === item.id ? ' is-active' : ''
              }`}
              aria-pressed={statusFilter === item.id}
              onClick={() => setStatusFilter(item.id)}
            >
              {item.label}
              <span className="fleet-chip-btn__n">{item.count}</span>
            </button>
          ))}
        </div>

        <div
          className="fleet-toolbar__view"
          role="group"
          aria-label="Devices layout"
        >
          <button
            type="button"
            className={`fleet-view-btn${viewMode === 'grid' ? ' is-active' : ''}`}
            aria-pressed={viewMode === 'grid'}
            onClick={() => setView('grid')}
          >
            Grid
          </button>
          <button
            type="button"
            className={`fleet-view-btn${viewMode === 'list' ? ' is-active' : ''}`}
            aria-pressed={viewMode === 'list'}
            onClick={() => setView('list')}
          >
            List
          </button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="fleet-filter-empty" role="status">
          <p>No devices match this search or filter.</p>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={clearFilters}
          >
            Clear filters
          </button>
        </div>
      ) : viewMode === 'grid' ? (
        <div className="fleet-grid" role="list">
          {filtered.map((device) => renderCard(device))}
        </div>
      ) : (
        <div className="fleet-list" role="list">
          {filtered.map((device) => renderRow(device))}
        </div>
      )}
    </>
  )
}
