import { useState } from 'react'
import { Link } from 'react-router-dom'
import { DevicePlatform, UserRole, type Device } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'

interface DeviceCommandsProps {
  device: Device
}

const COMMANDS = [
  {
    id: 'restart',
    title: 'Restart device',
    description: 'Reboot via signed webhook (agent allow-list).',
  },
  {
    id: 'ota',
    title: 'OTA update',
    description: 'Allow-listed update via signed webhook.',
  },
  {
    id: 'rdp-reset',
    title: 'Reset RDP service',
    description: 'Windows only — reset the RDP listener.',
    windowsOnly: true,
  },
] as const

export function DeviceCommands({ device }: DeviceCommandsProps) {
  const { hasRole } = useAuth()
  const canCommand = hasRole(UserRole.Admin)
  const [message, setMessage] = useState<string | null>(null)

  // Viewers don't need webhook UI — commands are admin-only.
  if (!canCommand) {
    return null
  }

  function queueCommand(label: string) {
    setMessage(`“${label}” recorded (stub). Live webhook runs in Part 2.`)
  }

  return (
    <section className="panel" id="webhook-commands">
      <div className="panel__header">
        <div>
          <div className="panel__eyebrow-row">
            <h2 className="panel__title">Webhook commands</h2>
            <span className="badge badge--webhook">Webhook</span>
          </div>
        </div>
      </div>

      <div className="command-grid">
        {COMMANDS.map((command) => {
          const windowsBlocked =
            'windowsOnly' in command &&
            command.windowsOnly &&
            device.platform !== DevicePlatform.Windows

          return (
            <article key={command.id} className="command-card">
              <h3>{command.title}</h3>
              <p>{command.description}</p>
              <div className="command-card__actions">
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  disabled={windowsBlocked}
                  onClick={() => queueCommand(command.title)}
                >
                  {windowsBlocked ? 'Windows only' : 'Send webhook'}
                </button>
              </div>
            </article>
          )
        })}
      </div>

      {message ? <div className="toast">{message}</div> : null}

      <p className="panel__footer-note">
        Also listed under Settings → Webhook channel. Device list:{' '}
        <Link to="/devices">Devices</Link>.
      </p>
    </section>
  )
}
