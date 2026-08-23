import { useMemo, useState } from 'react'
import {
  CommandType,
  UserRole,
  type Device,
  type QueueCommandInput,
  type RunningApp,
} from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { friendlyCommandNote } from '@/shared/lib/commandNote'

interface DeviceRunningAppsProps {
  device: Device
  apps: RunningApp[]
}

function sortApps(apps: RunningApp[]): RunningApp[] {
  return [...apps].sort((left, right) =>
    left.name.localeCompare(right.name, undefined, { sensitivity: 'base' }),
  )
}

/**
 * Process actions backed by agent webhook stop/suspend/resume.
 * Power / OTA commands stay on the Webhook page.
 */
export function DeviceRunningApps({ device, apps }: DeviceRunningAppsProps) {
  const { hasRole } = useAuth()
  const { devices } = useServices()
  const canCommand = hasRole(UserRole.Admin)
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  const sortedApps = useMemo(() => sortApps(apps), [apps])

  const filteredApps = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return sortedApps
    return sortedApps.filter((app) => app.name.toLowerCase().includes(query))
  }, [search, sortedApps])

  async function send(
    input: QueueCommandInput,
    title: string,
    busyId: string,
  ) {
    setBusyKey(busyId)
    setError(null)
    setMessage(null)
    const result = await devices.queueCommand(device.id, input)
    setBusyKey(null)
    if (!result.ok) {
      setError(result.error.message)
      invalidateResources('commands')
      return
    }
    const note = result.data.note?.trim()
    setMessage(
      note ? `“${title}” → ${result.data.status}. ${note}` : `“${title}” → ${result.data.status}.`,
    )
    invalidateResources('commands', 'device')
  }

  async function stopApp(app: RunningApp, force: boolean) {
    const label = force ? 'Force stop' : 'Stop'
    const ok = window.confirm(
      force
        ? `Force-stop “${app.name}” (PID ${app.pid}) on ${device.name}?`
        : `Stop “${app.name}” (PID ${app.pid}) on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.StopProcess,
        processPid: app.pid,
        processName: app.name,
        processForce: force,
      },
      `${label} ${app.name}`,
      `${app.pid}-stop-${force ? 'force' : 'soft'}`,
    )
  }

  async function suspendApp(app: RunningApp) {
    const ok = window.confirm(
      `Suspend “${app.name}” (PID ${app.pid}) on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.SuspendProcess,
        processPid: app.pid,
        processName: app.name,
      },
      `Suspend ${app.name}`,
      `${app.pid}-suspend`,
    )
  }

  async function resumeApp(app: RunningApp) {
    const ok = window.confirm(
      `Resume “${app.name}” (PID ${app.pid}) on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.ResumeProcess,
        processPid: app.pid,
        processName: app.name,
      },
      `Resume ${app.name}`,
      `${app.pid}-resume`,
    )
  }

  const liveError = friendlyCommandNote(error)
  const liveMessage = friendlyCommandNote(message)

  return (
    <>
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
        </div>
      ) : null}

      <div className="apps-toolbar">
        <label className="field apps-toolbar__search">
          <span className="sr-only">Search applications</span>
          <input
            type="search"
            className="field__control"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search applications…"
            aria-label="Search applications"
          />
        </label>
        <p className="apps-toolbar__meta">
          {filteredApps.length} of {sortedApps.length} apps
          {search.trim() ? ' (filtered)' : ''}
        </p>
      </div>

      <div className="list-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>PID</th>
              <th>CPU</th>
              <th>Memory</th>
              {canCommand ? <th>Actions</th> : null}
            </tr>
          </thead>
          <tbody>
            {filteredApps.length === 0 ? (
              <tr>
                <td colSpan={canCommand ? 5 : 4}>
                  {search.trim()
                    ? 'No applications match your search.'
                    : 'No running apps reported.'}
                </td>
              </tr>
            ) : (
              filteredApps.map((app) => {
                const rowBusy = busyKey?.startsWith(`${app.pid}-`) ?? false
                return (
                  <tr key={`${app.pid}-${app.name}`}>
                    <td>{app.name}</td>
                    <td>{app.pid}</td>
                    <td>{app.cpuPercent}%</td>
                    <td>{app.memoryMb} MB</td>
                    {canCommand ? (
                      <td>
                        <div className="table__actions">
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            disabled={rowBusy}
                            onClick={() => void stopApp(app, false)}
                          >
                            Stop
                          </button>
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            disabled={rowBusy}
                            onClick={() => void stopApp(app, true)}
                          >
                            Force
                          </button>
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            disabled={rowBusy}
                            onClick={() => void suspendApp(app)}
                          >
                            Suspend
                          </button>
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            disabled={rowBusy}
                            onClick={() => void resumeApp(app)}
                          >
                            Resume
                          </button>
                        </div>
                      </td>
                    ) : null}
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </>
  )
}
