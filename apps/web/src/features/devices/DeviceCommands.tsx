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

interface DeviceCommandsProps {
  device: Device
}

const COMMANDS = [
  {
    type: CommandType.Restart,
    title: 'Restart device',
    description: 'Reboot via the OS agent webhook allow-list.',
  },
  {
    type: CommandType.Ota,
    title: 'OTA update',
    description:
      'Stages an allow-listed package on the agent (version + HTTPS URL + sha256). Agent ALLOWED_OTA_HOSTS must include the package host.',
  },
  {
    type: CommandType.RdpReset,
    title: 'Reset RDP service',
    description:
      'Windows only — sends rdp_reset to the agent. Requires the OS agent to allow-list that command.',
    windowsOnly: true,
  },
] as const

function commandTypeLabel(type: DeviceCommand['type']): string {
  switch (type) {
    case CommandType.Restart:
      return 'Restart'
    case CommandType.Ota:
      return 'OTA'
    case CommandType.RdpReset:
      return 'RDP reset'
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

  const historyQuery = useAsyncResource(
    () => devices.listCommands(device.id),
    [devices, device.id],
    { invalidateOn: ['device'] },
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
      invalidateResources('device')
      return
    }

    const status = result.data.status
    const note = result.data.note?.trim()
    setMessage(
      note ? `“${title}” → ${status}. ${note}` : `“${title}” → ${status}.`,
    )
    invalidateResources('device')
  }

  async function sendRestart() {
    await send({ type: CommandType.Restart }, 'Restart device')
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

  const recent = (historyQuery.data ?? []).slice(0, 8)

  return (
    <section className="panel" id="webhook-commands">
      <div className="panel__header">
        <div>
          <div className="panel__eyebrow-row">
            <h2 className="panel__title">Webhook commands</h2>
            <span className="badge badge--webhook">Webhook</span>
          </div>
          <p className="panel__subtitle">
            Restart and OTA deliver to the registered OS agent webhook. RDP
            reset is sent as <code>rdp_reset</code> and succeeds only after the
            agent allow-lists that command.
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
            <article key={command.type} className="command-card">
              <h3>{command.title}</h3>
              <p>{command.description}</p>

              {command.type === CommandType.Ota ? (
                <div className="cep-create__grid" style={{ marginBottom: '0.75rem' }}>
                  <label className="field">
                    <span>Version</span>
                    <input
                      className="field__control"
                      value={otaVersion}
                      onChange={(event) => setOtaVersion(event.target.value)}
                      placeholder="1.2.3"
                    />
                  </label>
                  <label className="field" style={{ gridColumn: '1 / -1' }}>
                    <span>Package URL (HTTPS)</span>
                    <input
                      className="field__control"
                      value={otaUrl}
                      onChange={(event) => setOtaUrl(event.target.value)}
                      placeholder="https://updates.example.com/pkg.zip"
                    />
                  </label>
                  <label className="field" style={{ gridColumn: '1 / -1' }}>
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

      {error ? (
        <div className="toast toast--danger" role="alert">
          {error}
        </div>
      ) : null}
      {message ? <div className="toast">{message}</div> : null}

      <div className="command-history">
        <h3 className="command-history__title">Recent commands</h3>
        {historyQuery.isLoading ? (
          <p className="panel__footer-note">Loading command history…</p>
        ) : historyQuery.error ? (
          <p className="panel__footer-note" role="status">
            Could not load command history: {historyQuery.error}
          </p>
        ) : recent.length === 0 ? (
          <p className="panel__footer-note">No commands yet for this device.</p>
        ) : (
          <div className="list-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Status</th>
                  <th>When</th>
                  <th>Note</th>
                </tr>
              </thead>
              <tbody>
                {recent.map((command) => (
                  <tr key={command.id}>
                    <td>{commandTypeLabel(command.type)}</td>
                    <td>
                      <span className={statusClass(command.status)}>
                        {command.status}
                      </span>
                    </td>
                    <td>{formatRelativeTime(command.createdAt)}</td>
                    <td className="table__meta">{command.note ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <p className="panel__footer-note">
        Requires a Mongo <code>devices</code> row with <code>webhook_url</code>{' '}
        and a reachable agent listener. History is stored in{' '}
        <code>portal_commands</code> when Mongo is configured. OTA hosts may also
        be constrained by <code>WIOT_OTA_ALLOWED_HOSTS</code>. Device list:{' '}
        <Link to="/devices">Devices</Link>.
      </p>
    </section>
  )
}
