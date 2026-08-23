import { useState } from 'react'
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
    description: 'Schedule a full shutdown through the OS agent webhook.',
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
    default:
      return type
  }
}

function statusClass(status: DeviceCommand['status']): string {
  switch (status) {
    case CommandStatus.Sent:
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
  const [busyCommandId, setBusyCommandId] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [otaVersion, setOtaVersion] = useState('1.0.0')
  const [otaUrl, setOtaUrl] = useState('')
  const [otaSha256, setOtaSha256] = useState('')

  const historyQuery = useAsyncResource(
    () => devices.listCommands(device.id),
    [devices, device.id],
    { invalidateOn: ['commands'] },
  )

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

    const status = result.data.status
    const note = result.data.note?.trim()
    setMessage(
      note ? `“${title}” → ${status}. ${note}` : `“${title}” → ${status}.`,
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

  async function removeHistory(command: DeviceCommand) {
    const label = commandTypeLabel(command.type)
    const confirmed = window.confirm(
      `Remove this ${label} log from the portal? This does not undo the command on the device.`,
    )
    if (!confirmed) return

    setBusyCommandId(command.id)
    setError(null)
    setMessage(null)
    const result = await devices.deleteCommand(device.id, command.id)
    setBusyCommandId(null)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    setMessage(`Removed ${label} from portal history.`)
    invalidateResources('commands')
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
            <span className="badge badge--webhook">Webhook</span>
          </div>
          <p className="panel__subtitle">
            Send a command to this device’s agent. Results show below.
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
          Remove clears this portal log only. It does not undo the command on
          the device.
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
                    {command.status}
                  </span>
                  <span className="command-log__when">
                    {formatRelativeTime(command.createdAt)}
                  </span>
                  <button
                    type="button"
                    className="btn btn--ghost btn--sm"
                    disabled={busyCommandId === command.id}
                    onClick={() => void removeHistory(command)}
                  >
                    {busyCommandId === command.id ? 'Removing…' : 'Remove'}
                  </button>
                </div>
                <CommandNote raw={command.note} />
              </li>
            ))}
          </ul>
        )}
      </div>

      <details className="command-help">
        <summary>How delivery works</summary>
        <p>
          The agent must be registered with a reachable <code>webhook_url</code>.
          History is stored in <code>portal_commands</code> when Mongo is
          configured. Process stop / suspend / resume live on the device
          detail Running apps table. OTA needs an allow-listed host; RDP needs
          the agent to allow <code>rdp_reset</code>. Device list:{' '}
          <Link to="/devices">Devices</Link>.
        </p>
      </details>
    </section>
  )
}
