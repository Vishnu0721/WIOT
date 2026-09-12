/**
 * Phase 1 — in-place device actions (catalog-driven buttons).
 * Reuses queueDeviceCommand + deviceCommandModals; no nested kebab flyouts.
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  resolveDeviceActions,
  type DeviceActionDef,
} from '@/domain/deviceActions'
import {
  CommandType,
  UserRole,
  type Device,
  type QueueCommandInput,
} from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useDeviceActionOverrides } from '@/shared/hooks/useDeviceActionOverrides'
import { queueDeviceCommand } from '@/shared/lib/queueDeviceCommand'
import { formatPlatform, formatRelativeTime } from '@/shared/lib/format'
import { StatusBadge } from '@/shared/ui/Badges'
import {
  ConfirmCommandModal,
  FreeCpuModal,
  OtaCommandModal,
  ShellCommandModal,
  StartProcessModal,
} from '@/features/devices/deviceCommandModals'

type ModalId = 'ota' | 'shell' | 'start' | 'free_cpu' | null

interface PendingConfirm {
  title: string
  message: string
  input: QueueCommandInput
  resultTitle: string
}

export interface DeviceActionsPanelProps {
  device: Device
  open: boolean
  busy: boolean
  canManage: boolean
  onToggle: () => void
  onClose: () => void
  onEdit: () => void
  onDelete: () => void
  onFeedback: (message: string, kind: 'ok' | 'error') => void
  /** When false, only the expanded body is rendered (table colspan row). */
  showTrigger?: boolean
}

function confirmSpec(
  action: DeviceActionDef,
): PendingConfirm | null {
  switch (action.commandType) {
    case CommandType.Restart:
      return {
        title: action.label,
        message:
          'The agent will schedule a reboot for this device. Continue?',
        input: { type: CommandType.Restart },
        resultTitle: action.label,
      }
    case CommandType.Shutdown:
      return {
        title: action.label,
        message: 'The agent will shut down this device. Continue?',
        input: { type: CommandType.Shutdown },
        resultTitle: action.label,
      }
    case CommandType.RdpReset:
      return {
        title: action.label,
        message:
          'Restart Remote Desktop on this Windows device? Requires agent allow-list for rdp_reset.',
        input: { type: CommandType.RdpReset },
        resultTitle: 'Reset RDP service',
      }
    default:
      return null
  }
}

export function DeviceActionsTrigger({
  device,
  open,
  busy,
  onToggle,
}: Pick<DeviceActionsPanelProps, 'device' | 'open' | 'busy' | 'onToggle'>) {
  return (
    <button
      type="button"
      className={`dap__trigger${open ? ' dap__trigger--open' : ''}`}
      aria-label={`Actions for ${device.name}`}
      aria-expanded={open}
      aria-controls={`dap-panel-${device.id}`}
      disabled={busy}
      onClick={(event) => {
        event.stopPropagation()
        onToggle()
      }}
    >
      <span className="dap__chevron" aria-hidden="true" />
    </button>
  )
}

function DeviceActionsBody({
  device,
  busy,
  canManage,
  onClose,
  onEdit,
  onDelete,
  onFeedback,
}: Omit<DeviceActionsPanelProps, 'open' | 'onToggle' | 'showTrigger'>) {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { devices } = useServices()
  const { overrides } = useDeviceActionOverrides()
  const role = user?.role ?? UserRole.Viewer

  const actions = useMemo(
    () => resolveDeviceActions({ device, role, overrides }),
    [device, role, overrides],
  )

  const [modal, setModal] = useState<ModalId>(null)
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(
    null,
  )
  const [cmdBusy, setCmdBusy] = useState(false)
  const menuBusy = busy || cmdBusy

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      if (pendingConfirm || modal) return
      onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [onClose, pendingConfirm, modal])

  async function sendCommand(input: QueueCommandInput, title: string) {
    setCmdBusy(true)
    const result = await queueDeviceCommand(devices, device.id, input, title)
    setCmdBusy(false)
    onFeedback(result.userMessage, result.ok ? 'ok' : 'error')
    if (result.ok) {
      setModal(null)
      setPendingConfirm(null)
      onClose()
    }
  }

  function runAction(action: DeviceActionDef) {
    const confirm = confirmSpec(action)
    if (confirm) {
      setPendingConfirm(confirm)
      return
    }
    switch (action.commandType) {
      case CommandType.Ota:
        setModal('ota')
        return
      case CommandType.ExecuteShell:
        setModal('shell')
        return
      case CommandType.StartProcess:
        setModal('start')
        return
      case CommandType.FreeCpu:
        setModal('free_cpu')
        return
      default:
        onFeedback(
          `Action “${action.label}” is not available from the list yet.`,
          'error',
        )
    }
  }

  return (
    <div
      id={`dap-panel-${device.id}`}
      className="dap__panel"
      role="region"
      aria-label={`Commands for ${device.name}`}
    >
      <div className="dap__snapshot">
        <div className="dap__snapshot-head">
          <StatusBadge status={device.status} />
          <span className="dap__snapshot-meta">
            {formatPlatform(device.platform)} · last seen{' '}
            {formatRelativeTime(device.lastSeenAt)}
          </span>
        </div>
        <dl className="dap__vitals">
          <div>
            <dt>CPU</dt>
            <dd>{device.vitals.cpuPercent}%</dd>
          </div>
          <div>
            <dt>Memory</dt>
            <dd>{device.vitals.memoryPercent}%</dd>
          </div>
          <div>
            <dt>Network</dt>
            <dd>{device.vitals.networkLatencyMs} ms</dd>
          </div>
          <div>
            <dt>Apps</dt>
            <dd>{device.vitals.runningAppCount}</dd>
          </div>
        </dl>
      </div>

      {actions.length > 0 ? (
        <div className="dap__commands">
          {actions.map((action) => (
            <button
              key={action.id}
              type="button"
              className={`dap__btn dap__btn--cmd dap__btn--${action.icon ?? 'default'}`}
              disabled={menuBusy}
              onClick={() => runAction(action)}
            >
              {action.label}
            </button>
          ))}
        </div>
      ) : (
        <p className="dap__hint" role="status">
          {role === UserRole.Admin
            ? 'No commands available for this device’s platform or capabilities.'
            : 'Command buttons are available to admins. You can still open charts or alerts below.'}
        </p>
      )}

      <div className="dap__secondary">
        {canManage ? (
          <>
            <button
              type="button"
              className="dap__btn dap__btn--ghost"
              disabled={menuBusy}
              onClick={onEdit}
            >
              Rename
            </button>
            <button
              type="button"
              className="dap__btn dap__btn--danger"
              disabled={menuBusy}
              onClick={onDelete}
            >
              Remove
            </button>
          </>
        ) : null}
        <button
          type="button"
          className="dap__btn dap__btn--ghost"
          disabled={menuBusy}
          onClick={() =>
            navigate(`/devices/${encodeURIComponent(device.id)}`)
          }
        >
          Charts &amp; apps
        </button>
        <button
          type="button"
          className="dap__btn dap__btn--ghost"
          disabled={menuBusy}
          onClick={() => navigate('/alerts')}
        >
          Alerts
        </button>
        {canManage ? (
          <button
            type="button"
            className="dap__btn dap__btn--ghost"
            disabled={menuBusy}
            onClick={() =>
              navigate(
                `/devices/${encodeURIComponent(device.id)}/webhook`,
              )
            }
          >
            Advanced commands
          </button>
        ) : null}
      </div>
      <p className="dap__footnote">
        Day-to-day commands stay on this Devices screen. Charts and advanced
        webhook tools open only when you need them.
      </p>

      {pendingConfirm ? (
        <ConfirmCommandModal
          device={device}
          title={pendingConfirm.title}
          message={pendingConfirm.message}
          busy={cmdBusy}
          onClose={() => setPendingConfirm(null)}
          onConfirm={() => {
            void sendCommand(pendingConfirm.input, pendingConfirm.resultTitle)
          }}
        />
      ) : null}

      {modal === 'ota' ? (
        <OtaCommandModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(values) => {
            void sendCommand(
              {
                type: CommandType.Ota,
                otaVersion: values.version,
                otaUrl: values.url,
                otaSha256: values.sha256,
              },
              'OTA update',
            )
          }}
        />
      ) : null}
      {modal === 'shell' ? (
        <ShellCommandModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(target, args) => {
            setPendingConfirm({
              title: 'Execute shell',
              message: `Run allow-listed diagnostic “${target}” on this device?`,
              input: {
                type: CommandType.ExecuteShell,
                shellTarget: target,
                shellArgs: args || undefined,
              },
              resultTitle: `Shell · ${target}`,
            })
            setModal(null)
          }}
        />
      ) : null}
      {modal === 'start' ? (
        <StartProcessModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(executable, args) => {
            setPendingConfirm({
              title: 'Start process',
              message: `Launch allow-listed “${executable}” on this device?`,
              input: {
                type: CommandType.StartProcess,
                processExecutable: executable,
                processArgs: args || undefined,
              },
              resultTitle: `Start · ${executable}`,
            })
            setModal(null)
          }}
        />
      ) : null}
      {modal === 'free_cpu' ? (
        <FreeCpuModal
          device={device}
          busy={cmdBusy}
          onClose={() => setModal(null)}
          onSubmit={(threshold, limit, action) => {
            void sendCommand(
              {
                type: CommandType.FreeCpu,
                freeCpuThreshold: threshold,
                freeCpuLimit: limit,
                freeCpuAction: action,
              },
              `Free CPU · ${action}`,
            )
          }}
        />
      ) : null}
    </div>
  )
}

/** Trigger + optional in-block panel (cards). */
export function DeviceActionsPanel({
  device,
  open,
  busy,
  canManage,
  onToggle,
  onClose,
  onEdit,
  onDelete,
  onFeedback,
  showTrigger = true,
}: DeviceActionsPanelProps) {
  return (
    <div className={`dap${open ? ' dap--open' : ''}`}>
      {showTrigger ? (
        <DeviceActionsTrigger
          device={device}
          open={open}
          busy={busy}
          onToggle={onToggle}
        />
      ) : null}
      {open ? (
        <DeviceActionsBody
          device={device}
          busy={busy}
          canManage={canManage}
          onClose={onClose}
          onEdit={onEdit}
          onDelete={onDelete}
          onFeedback={onFeedback}
        />
      ) : null}
    </div>
  )
}

export { DeviceActionsBody }
