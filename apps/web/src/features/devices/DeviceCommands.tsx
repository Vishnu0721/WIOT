import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CommandStatus,
  CommandType,
  DevicePlatform,
  UserRole,
  type Device,
  type DeviceCommand,
  type QueueCommandInput,
} from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { formatRelativeTime } from '@/shared/lib/format'
import { friendlyCommandNote } from '@/shared/lib/commandNote'
import {
  commandStatusLabel,
  isCommandInFlight,
} from '@/shared/lib/commandStatus'

interface DeviceCommandsProps {
  device: Device
}

const COMMANDS = [
  {
    type: CommandType.Restart,
    title: 'Restart device',
    description: 'Reboot this device through the registered OS agent.',
    cardClass: 'command-card--restart',
  },
  {
    type: CommandType.Shutdown,
    title: 'Shut down',
    description: 'Schedule a full shutdown through the OS agent.',
    cardClass: 'command-card--shutdown',
  },
  {
    type: CommandType.Ota,
    title: 'OTA update',
    description:
      'Stage a package the agent allow-lists. Enter version, HTTPS URL, and SHA-256.',
    cardClass: 'command-card--ota',
  },
  {
    type: CommandType.RdpReset,
    title: 'Reset RDP',
    description:
      'Restart Remote Desktop on Windows when the agent allow-lists rdp_reset.',
    windowsOnly: true,
    cardClass: 'command-card--rdp',
  },
] as const

function commandTypeLabel(type: DeviceCommand['type']): string {
  switch (type) {
    case CommandType.Restart:
      return 'Restart'
    case CommandType.Shutdown:
      return 'Shutdown'
    case CommandType.Ota:
      return 'OTA'
    case CommandType.RdpReset:
      return 'RDP reset'
    case CommandType.StopProcess:
      return 'Stop process'
    case CommandType.SuspendProcess:
      return 'Suspend process'
    case CommandType.ResumeProcess:
      return 'Resume process'
    case CommandType.ExecuteShell:
      return 'Execute shell'
    case CommandType.StartProcess:
      return 'Start process'
    case CommandType.FreeCpu:
      return 'Free CPU'
    case CommandType.SetProcessPriority:
      return 'Set priority'
    default:
      return type
  }
}

function statusClass(status: DeviceCommand['status']): string {
  switch (status) {
    case CommandStatus.Sent:
      return 'badge badge--cmd-sent'
    case CommandStatus.Acked:
      return 'badge badge--cmd-sent'
    case CommandStatus.Failed:
      return 'badge badge--cmd-failed'
    default:
      return 'badge badge--cmd-queued'
  }
}

function CommandNote({ raw }: { raw: string | null | undefined }) {
  const note = friendlyCommandNote(raw)
  if (!note) {
    return <span className="command-log__muted">No details</span>
  }
  return (
    <div className="command-log__note">
      <p>{note.summary}</p>
      {note.detail ? (
        <details>
          <summary>Technical details</summary>
          <pre>{note.detail}</pre>
        </details>
      ) : null}
    </div>
  )
}

export function DeviceCommands({ device }: DeviceCommandsProps) {
  const { hasRole } = useAuth()
  const { devices } = useServices()
  const canCommand = hasRole(UserRole.Admin)
  const [busyType, setBusyType] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [otaVersion, setOtaVersion] = useState('1.0.0')
  const [otaUrl, setOtaUrl] = useState('')
  const [otaSha256, setOtaSha256] = useState('')
  const [shellTarget, setShellTarget] = useState('')
  const [shellArgs, setShellArgs] = useState('')
  const [processExecutable, setProcessExecutable] = useState('')
  const [processArgs, setProcessArgs] = useState('')
  const [freeCpuThreshold, setFreeCpuThreshold] = useState('90')
  const [freeCpuLimit, setFreeCpuLimit] = useState('3')
  const [freeCpuAction, setFreeCpuAction] = useState<'suspend' | 'stop' | 'kill'>(
    'suspend',
  )

  const historyQuery = useAsyncResource(
    () => devices.listCommands(device.id),
    [devices, device.id],
    { invalidateOn: ['commands'] },
  )

  // Poll while any command is still pending/dispatched (agent pull model).
  // Pause when the tab is hidden; back off after long in-flight waits.
  const hasInFlight = (historyQuery.data ?? []).some((cmd) =>
    isCommandInFlight(cmd.status),
  )
  useEffect(() => {
    if (!hasInFlight) return

    let cancelled = false
    let timer: number | null = null
    const startedAt = Date.now()
    const maxMs = 12 * 60 * 1000

    function schedule(delayMs: number) {
      timer = window.setTimeout(() => {
        if (cancelled) return
        if (document.visibilityState === 'hidden') {
          schedule(4000)
          return
        }
        if (Date.now() - startedAt > maxMs) return
        invalidateResources('commands')
        const elapsed = Date.now() - startedAt
        const next =
          elapsed < 30_000 ? 3000 : elapsed < 120_000 ? 5000 : 8000
        schedule(next)
      }, delayMs)
    }

    function onVisibility() {
      if (document.visibilityState === 'visible' && !cancelled) {
        invalidateResources('commands')
      }
    }

    document.addEventListener('visibilitychange', onVisibility)
    schedule(3000)
    return () => {
      cancelled = true
      if (timer != null) window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [hasInFlight, device.id])

  if (!canCommand) {
    return null
  }

  async function send(input: QueueCommandInput, title: string) {
    setBusyType(input.type)
    setError(null)
    setMessage(null)
    const result = await devices.queueCommand(device.id, input)
    setBusyType(null)

    if (!result.ok) {
      setError(result.error.message)
      invalidateResources('commands')
      return
    }

    const status = commandStatusLabel(result.data.status)
    const note = result.data.note?.trim()
    setMessage(
      note
        ? `“${title}” → ${status}. ${note}`
        : `“${title}” → ${status}. Waiting for agent…`,
    )
    invalidateResources('commands')
  }

  async function sendRestart() {
    const ok = window.confirm(
      `Restart “${device.name}”? The agent will schedule a reboot.`,
    )
    if (!ok) return
    await send({ type: CommandType.Restart }, 'Restart device')
  }

  async function sendShutdown() {
    const ok = window.confirm(
      `Shut down “${device.name}”? The agent will schedule a system shutdown.`,
    )
    if (!ok) return
    await send({ type: CommandType.Shutdown }, 'Shut down')
  }

  async function sendOta() {
    const version = otaVersion.trim()
    const url = otaUrl.trim()
    const sha256 = otaSha256.trim()
    if (!version || !url || !sha256) {
      setError('OTA requires version (1.2.3), HTTPS URL, and sha256.')
      return
    }
    await send(
      {
        type: CommandType.Ota,
        otaVersion: version,
        otaUrl: url,
        otaSha256: sha256,
      },
      'OTA update',
    )
  }

  async function sendRdp() {
    await send({ type: CommandType.RdpReset }, 'Reset RDP service')
  }

  async function sendShell() {
    const target = shellTarget.trim()
    if (!target) {
      setError('Shell command requires an allow-listed target.')
      return
    }
    const ok = window.confirm(
      `Run allow-listed diagnostic “${target}” on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.ExecuteShell,
        shellTarget: target,
        shellArgs: shellArgs.trim() || undefined,
      },
      `Shell · ${target}`,
    )
  }

  async function sendStartProcess() {
    const executable = processExecutable.trim()
    if (!executable) {
      setError('Start process requires an allow-listed executable path.')
      return
    }
    const ok = window.confirm(
      `Launch allow-listed “${executable}” on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.StartProcess,
        processExecutable: executable,
        processArgs: processArgs.trim() || undefined,
      },
      `Start · ${executable}`,
    )
  }

  async function sendFreeCpu() {
    const threshold = Number(freeCpuThreshold)
    const limit = Number(freeCpuLimit)
    if (!Number.isFinite(threshold) || threshold < 1 || threshold > 100) {
      setError('Free CPU threshold must be between 1 and 100.')
      return
    }
    if (!Number.isInteger(limit) || limit < 1) {
      setError('Free CPU limit must be a positive integer.')
      return
    }
    const ok = window.confirm(
      `${freeCpuAction} up to ${limit} busy process(es) above ${threshold}% CPU on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.FreeCpu,
        freeCpuThreshold: threshold,
        freeCpuLimit: limit,
        freeCpuAction,
      },
      `Free CPU · ${freeCpuAction}`,
    )
  }

  const recent = (historyQuery.data ?? []).slice(0, 8)
  const liveError = friendlyCommandNote(error)
  const liveMessage = friendlyCommandNote(message)

  return (
    <section className="panel" id="webhook-commands">
      <div className="panel__header">
        <div>
          <div className="panel__eyebrow-row">
            <h2 className="panel__title">Device commands</h2>
            <span className="badge badge--webhook">Queue</span>
          </div>
          <p className="panel__subtitle">
            Commands go through the portal API to{' '}
            <code>wiot-backend.onrender.com</code>. After send: Pending →
            Dispatched → Completed. The browser never holds the admin token.
          </p>
        </div>
      </div>

      <div className="command-grid">
        {COMMANDS.map((command) => {
          const windowsBlocked =
            'windowsOnly' in command &&
            command.windowsOnly &&
            device.platform !== DevicePlatform.Windows
          const busy = busyType === command.type

          return (
            <article
              key={command.type}
              className={`command-card ${command.cardClass}`}
            >
              <h3>{command.title}</h3>
              <p>{command.description}</p>

              {command.type === CommandType.Ota ? (
                <div className="command-ota-fields">
                  <label className="field">
                    <span>Version</span>
                    <input
                      className="field__control"
                      value={otaVersion}
                      onChange={(event) => setOtaVersion(event.target.value)}
                      placeholder="1.2.3"
                    />
                  </label>
                  <label className="field">
                    <span>Package URL (HTTPS)</span>
                    <input
                      className="field__control"
                      value={otaUrl}
                      onChange={(event) => setOtaUrl(event.target.value)}
                      placeholder="https://updates.example.com/pkg.zip"
                    />
                  </label>
                  <label className="field">
                    <span>SHA-256</span>
                    <input
                      className="field__control"
                      value={otaSha256}
                      onChange={(event) => setOtaSha256(event.target.value)}
                      placeholder="64-character hex digest"
                    />
                  </label>
                </div>
              ) : null}

              <div className="command-card__actions">
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  disabled={windowsBlocked || busy}
                  onClick={() => {
                    if (command.type === CommandType.Restart) void sendRestart()
                    else if (command.type === CommandType.Shutdown)
                      void sendShutdown()
                    else if (command.type === CommandType.Ota) void sendOta()
                    else void sendRdp()
                  }}
                >
                  {windowsBlocked
                    ? 'Windows only'
                    : busy
                      ? 'Sending…'
                      : 'Send command'}
                </button>
              </div>
            </article>
          )
        })}
      </div>

      <details className="command-advanced">
        <summary>Advanced agent commands</summary>
        <p className="panel__subtitle">
          Shell, launch, and CPU-free commands require matching agent
          allow-list entries. Process actions live on device detail → Running
          apps.
        </p>
        <div className="command-advanced-grid">
          <article className="command-card">
            <h3>Execute shell</h3>
            <p>
              Run one allow-listed diagnostic. Target must match the agent
              registry.
            </p>
            <div className="command-fields">
              <label className="field">
                <span>Target</span>
                <input
                  className="field__control"
                  value={shellTarget}
                  onChange={(event) => setShellTarget(event.target.value)}
                  placeholder="diagnostic target"
                />
              </label>
              <label className="field">
                <span>Args (optional)</span>
                <input
                  className="field__control"
                  value={shellArgs}
                  onChange={(event) => setShellArgs(event.target.value)}
                  placeholder="extra arguments"
                />
              </label>
            </div>
            <div className="command-card__actions">
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={busyType === CommandType.ExecuteShell}
                onClick={() => void sendShell()}
              >
                {busyType === CommandType.ExecuteShell
                  ? 'Sending…'
                  : 'Send command'}
              </button>
            </div>
          </article>

          <article className="command-card">
            <h3>Start process</h3>
            <p>Launch an allow-listed executable on the device.</p>
            <div className="command-fields">
              <label className="field">
                <span>Executable</span>
                <input
                  className="field__control"
                  value={processExecutable}
                  onChange={(event) => setProcessExecutable(event.target.value)}
                  placeholder="C:\\Path\\app.exe"
                />
              </label>
              <label className="field">
                <span>Args (optional)</span>
                <input
                  className="field__control"
                  value={processArgs}
                  onChange={(event) => setProcessArgs(event.target.value)}
                  placeholder="arguments"
                />
              </label>
            </div>
            <div className="command-card__actions">
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={busyType === CommandType.StartProcess}
                onClick={() => void sendStartProcess()}
              >
                {busyType === CommandType.StartProcess
                  ? 'Sending…'
                  : 'Send command'}
              </button>
            </div>
          </article>

          <article className="command-card">
            <h3>Free CPU</h3>
            <p>
              Act on the busiest processes above a CPU threshold to free
              resources.
            </p>
            <div className="command-fields">
              <label className="field">
                <span>Threshold (%)</span>
                <input
                  className="field__control"
                  type="number"
                  min={1}
                  max={100}
                  value={freeCpuThreshold}
                  onChange={(event) => setFreeCpuThreshold(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Limit (processes)</span>
                <input
                  className="field__control"
                  type="number"
                  min={1}
                  max={50}
                  value={freeCpuLimit}
                  onChange={(event) => setFreeCpuLimit(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Action</span>
                <select
                  className="field__control"
                  value={freeCpuAction}
                  onChange={(event) =>
                    setFreeCpuAction(
                      event.target.value as 'suspend' | 'stop' | 'kill',
                    )
                  }
                >
                  <option value="suspend">Suspend</option>
                  <option value="stop">Stop</option>
                  <option value="kill">Kill</option>
                </select>
              </label>
            </div>
            <div className="command-card__actions">
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={busyType === CommandType.FreeCpu}
                onClick={() => void sendFreeCpu()}
              >
                {busyType === CommandType.FreeCpu ? 'Sending…' : 'Send command'}
              </button>
            </div>
          </article>
        </div>
      </details>

      {liveError ? (
        <div className="toast toast--danger" role="alert">
          <p>{liveError.summary}</p>
          {liveError.detail ? (
            <details>
              <summary>Technical details</summary>
              <pre>{liveError.detail}</pre>
            </details>
          ) : null}
        </div>
      ) : null}
      {liveMessage ? (
        <div className="toast">
          <p>{liveMessage.summary}</p>
          {liveMessage.detail ? (
            <details>
              <summary>Technical details</summary>
              <pre>{liveMessage.detail}</pre>
            </details>
          ) : null}
        </div>
      ) : null}

      <div className="command-history">
        <h3 className="command-history__title">Recent commands</h3>
        <p className="panel__subtitle">
          Newest first from the command backend. Polls while status is Pending
          or Dispatched.
        </p>
        {historyQuery.isLoading ? (
          <p className="panel__footer-note">Loading command history…</p>
        ) : historyQuery.error ? (
          <p className="panel__footer-note" role="status">
            Could not load command history: {historyQuery.error}
          </p>
        ) : recent.length === 0 ? (
          <p className="panel__footer-note">No commands yet for this device.</p>
        ) : (
          <ul className="command-log">
            {recent.map((command) => (
              <li key={command.id} className="command-log__item">
                <div className="command-log__head">
                  <strong>{commandTypeLabel(command.type)}</strong>
                  <span className={statusClass(command.status)}>
                    {commandStatusLabel(command.status)}
                  </span>
                  <span className="command-log__when">
                    {formatRelativeTime(command.createdAt)}
                  </span>
                </div>
                <p className="command-log__meta">Device: {command.deviceId}</p>
                <CommandNote raw={command.note} />
                {command.ackMessage ? (
                  <p className="command-log__ack">
                    Result: {command.ackMessage}
                    {command.ackSuccess === true
                      ? ' ✓'
                      : command.ackSuccess === false
                        ? ' ✗'
                        : ''}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {historyQuery.softError ? (
          <p className="panel__footer-note" role="status">
            Status refresh delayed: {historyQuery.softError}. Showing last
            known commands.
            {historyQuery.isRefreshing ? ' Refreshing…' : ''}
          </p>
        ) : historyQuery.isRefreshing ? (
          <p className="panel__footer-note">Refreshing status…</p>
        ) : null}
      </div>

      <details className="command-help">
        <summary>How delivery works</summary>
        <p>
          Commands go through the portal API (
          <code>POST /api/v1/devices/…/commands</code>), which forwards to
          Render with a server-side admin token. A successful send means{' '}
          Pending — the agent polls independently. Flow: Pending → Dispatched →
          Completed ✓. Device list: <Link to="/devices">Devices</Link>.
        </p>
      </details>
    </section>
  )
}
