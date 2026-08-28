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
import { ConfirmCommandModal } from '@/features/devices/deviceCommandModals'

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
 * Running-apps list with priority controls.
 * Stop / force / suspend / resume stay on Devices → ⋮ → Webhook (Free CPU)
 * and related command surfaces — not duplicated as four buttons per row.
 *
 * Only lists process rows the agent uploaded — never invents missing apps.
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
  const [pendingPriority, setPendingPriority] = useState<{
    app: RunningApp
    priority: ProcessPriority
  } | null>(null)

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
    setPendingPriority(null)
  }

  function requestSetPriority(app: RunningApp) {
    const priority = priorityByPid[app.pid] ?? ProcessPriority.Normal
    setPendingPriority({ app, priority })
  }

  const liveError = friendlyCommandNote(error)
  const liveMessage = friendlyCommandNote(message)
  const priorityBusy = busyKey?.endsWith('-priority') ?? false
  const uploadedCount = sortedApps.length
  const isFiltered = Boolean(search.trim())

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
          {isFiltered
            ? `${filteredApps.length} of ${uploadedCount}`
            : `${uploadedCount} apps`}
        </p>
      </div>

      <div className="list-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">PID</th>
              <th scope="col">CPU</th>
              <th scope="col">Memory</th>
              {canCommand ? <th scope="col">Priority</th> : null}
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
              filteredApps.map((app, index) => {
                const hasPid = app.pid > 0
                const rowBusy = busyKey === `${app.pid}-priority`
                return (
                  <tr key={`${app.pid}-${app.name}-${index}`}>
                    <td>{app.name}</td>
                    <td>{hasPid ? app.pid : '—'}</td>
                    <td>{app.cpuPercent}%</td>
                    <td>{app.memoryMb} MB</td>
                    {canCommand ? (
                      <td>
                        {hasPid ? (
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
                                <option value={ProcessPriority.Idle}>
                                  Idle
                                </option>
                                <option value={ProcessPriority.Low}>Low</option>
                                <option value={ProcessPriority.Normal}>
                                  Normal
                                </option>
                                <option value={ProcessPriority.High}>
                                  High
                                </option>
                              </select>
                            </label>
                            <button
                              type="button"
                              className="btn btn--secondary btn--sm"
                              disabled={rowBusy}
                              onClick={() => requestSetPriority(app)}
                            >
                              Set
                            </button>
                          </div>
                        ) : (
                          <span className="apps-toolbar__meta">Name only</span>
                        )}
                      </td>
                    ) : null}
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>

      {pendingPriority ? (
        <ConfirmCommandModal
          device={device}
          title="Set priority"
          message={`Set “${pendingPriority.app.name}” (PID ${pendingPriority.app.pid}) to ${pendingPriority.priority}?`}
          busy={priorityBusy}
          onClose={() => setPendingPriority(null)}
          onConfirm={() => {
            void send(
              {
                type: CommandType.SetProcessPriority,
                processPid: pendingPriority.app.pid,
                processName: pendingPriority.app.name,
                processPriority: pendingPriority.priority,
              },
              `Priority ${pendingPriority.priority} · ${pendingPriority.app.name}`,
              `${pendingPriority.app.pid}-priority`,
            )
          }}
        />
      ) : null}
    </>
  )
}
