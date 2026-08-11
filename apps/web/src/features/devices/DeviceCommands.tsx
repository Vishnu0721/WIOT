import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CommandType,
  DevicePlatform,
  UserRole,
  type Device,
} from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'

interface DeviceCommandsProps {
  device: Device
}

const COMMANDS = [
  {
    type: CommandType.Restart,
    title: 'Restart device',
    description: 'Reboot via the OS agent webhook allow-list.',
    deliverable: true,
  },
  {
    type: CommandType.Ota,
    title: 'OTA update',
    description:
      'Needs package URL, version, and sha256 on the agent allow-list — not wired in the portal yet.',
    deliverable: false,
  },
  {
    type: CommandType.RdpReset,
    title: 'Reset RDP service',
    description:
      'Windows-only idea — not in the current OS agent command allow-list.',
    deliverable: false,
    windowsOnly: true,
  },
] as const

export function DeviceCommands({ device }: DeviceCommandsProps) {
  const { hasRole } = useAuth()
  const { devices } = useServices()
  const canCommand = hasRole(UserRole.Admin)
  const [busyType, setBusyType] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (!canCommand) {
    return null
  }

  async function sendCommand(
    type: (typeof COMMANDS)[number]['type'],
    title: string,
    deliverable: boolean,
  ) {
    if (!deliverable) {
      setError(null)
      setMessage(
        `“${title}” is not deliverable yet — see the card description.`,
      )
      return
    }

    setBusyType(type)
    setError(null)
    setMessage(null)
    const result = await devices.queueCommand(device.id, type)
    setBusyType(null)

    if (!result.ok) {
      setError(result.error.message)
      return
    }

    const status = result.data.status
    const note = result.data.note?.trim()
    setMessage(
      note
        ? `“${title}” → ${status}. ${note}`
        : `“${title}” → ${status}.`,
    )
    invalidateResources('device')
  }

  return (
    <section className="panel" id="webhook-commands">
      <div className="panel__header">
        <div>
          <div className="panel__eyebrow-row">
            <h2 className="panel__title">Webhook commands</h2>
            <span className="badge badge--webhook">Webhook</span>
          </div>
          <p className="panel__subtitle">
            Restart is delivered live to the registered OS agent webhook. OTA
            and RDP stay disabled until the agent/portal contract supports them.
          </p>
        </div>
      </div>

      <div className="command-grid">
        {COMMANDS.map((command) => {
          const windowsBlocked =
            'windowsOnly' in command &&
            command.windowsOnly &&
            device.platform !== DevicePlatform.Windows
          const disabled =
            windowsBlocked ||
            !command.deliverable ||
            busyType === command.type

          return (
            <article key={command.type} className="command-card">
              <h3>{command.title}</h3>
              <p>{command.description}</p>
              <div className="command-card__actions">
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  disabled={disabled}
                  onClick={() =>
                    void sendCommand(
                      command.type,
                      command.title,
                      command.deliverable,
                    )
                  }
                >
                  {windowsBlocked
                    ? 'Windows only'
                    : !command.deliverable
                      ? 'Not available'
                      : busyType === command.type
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

      <p className="panel__footer-note">
        Requires a Mongo <code>devices</code> row with <code>webhook_url</code>{' '}
        and a reachable agent listener. Device list:{' '}
        <Link to="/devices">Devices</Link>.
      </p>
    </section>
  )
}
