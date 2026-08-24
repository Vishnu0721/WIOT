import { useMemo, useState } from 'react'
import {
  CommandType,
  ProcessPriority,
  UserRole,
  type Device,
  type QueueCommandInput,
  type RunningApp,
} from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { friendlyCommandNote } from '@/shared/lib/commandNote'
import { commandStatusLabel } from '@/shared/lib/commandStatus'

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
 * Process actions via command backend (stop/suspend/resume/priority).
 * Power / OTA / shell commands stay on the Commands page.
 */
export function DeviceRunningApps({ device, apps }: DeviceRunningAppsProps) {
  const { hasRole } = useAuth()
  const { devices } = useServices()
  const canCommand = hasRole(UserRole.Admin)
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [priorityByPid, setPriorityByPid] = useState<
    Record<number, ProcessPriority>
  >({})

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
    const status = commandStatusLabel(result.data.status)
    setMessage(
      note
        ? `“${title}” → ${status}. ${note}`
        : `“${title}” → ${status}. Waiting for agent…`,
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

  async function setPriority(app: RunningApp) {
    const priority = priorityByPid[app.pid] ?? ProcessPriority.Normal
    const ok = window.confirm(
      `Set “${app.name}” priority to ${priority} on ${device.name}?`,
    )
    if (!ok) return
    await send(
      {
        type: CommandType.SetProcessPriority,
        processPid: app.pid,
        processName: app.name,
        processPriority: priority,
      },
      `Priority ${priority} · ${app.name}`,
      `${app.pid}-priority`,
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
              {canCommand ? (
                <>
                  <th>Actions</th>
                  <th>Priority</th>
                </>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {filteredApps.length === 0 ? (
              <tr>
                <td colSpan={canCommand ? 6 : 4}>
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
                      <>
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
                        <td>
                          <div className="apps-priority">
                            <label className="apps-priority__label">
                              <span className="sr-only">
                                Priority for {app.name}
                              </span>
                              <select
                                className="field__control field__control--sm"
                                value={
                                  priorityByPid[app.pid] ??
                                  ProcessPriority.Normal
                                }
                                disabled={rowBusy}
                                onChange={(event) =>
                                  setPriorityByPid((current) => ({
                                    ...current,
                                    [app.pid]: event.target
                                      .value as ProcessPriority,
                                  }))
                                }
                              >
                                <option value={ProcessPriority.Idle}>Idle</option>
                                <option value={ProcessPriority.Low}>Low</option>
                                <option value={ProcessPriority.Normal}>
                                  Normal
                                </option>
                                <option value={ProcessPriority.High}>High</option>
                              </select>
                            </label>
                            <button
                              type="button"
                              className="btn btn--secondary btn--sm"
                              disabled={rowBusy}
                              onClick={() => void setPriority(app)}
                            >
                              Set
                            </button>
                          </div>
                        </td>
                      </>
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
