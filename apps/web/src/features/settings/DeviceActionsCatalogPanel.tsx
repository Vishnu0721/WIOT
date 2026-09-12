import { useEffect, useMemo, useState } from 'react'
import {
  DEFAULT_DEVICE_ACTION_CATALOG,
  mergeDeviceActionCatalog,
  toDeviceActionOverrides,
  type DeviceActionDef,
} from '@/domain/deviceActions'
import {
  DevicePlatform,
  type DeviceActionOverrideDto,
} from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'

function joinList(values: string[]): string {
  return values.join(', ')
}

function splitList(value: string): string[] {
  return value
    .split(/[,;\n]/)
    .map((part) => part.trim())
    .filter(Boolean)
}

function toEditable(action: DeviceActionDef): DeviceActionOverrideDto {
  return {
    id: action.id,
    label: action.label,
    enabled: action.enabled,
    platforms: [...action.platforms],
    requiresCapabilities: [...action.requiresCapabilities],
    excludeDeviceIds: [...action.excludeDeviceIds],
    excludeTags: [...action.excludeTags],
    adminOnly: action.adminOnly,
    sortOrder: action.sortOrder,
    icon: action.icon ?? null,
  }
}

function platformSummary(platforms: DevicePlatform[] | null | undefined): string {
  const set = new Set(platforms ?? [])
  const parts: string[] = []
  if (set.has(DevicePlatform.Windows)) parts.push('Windows')
  if (set.has(DevicePlatform.Linux)) parts.push('Linux')
  return parts.length > 0 ? parts.join(' · ') : 'No platforms'
}

export function DeviceActionsCatalogPanel() {
  const { auth } = useServices()
  const [rows, setRows] = useState<DeviceActionOverrideDto[]>([])
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [expandedId, setExpandedId] = useState<string | null>(null)

  async function load() {
    setError(null)
    const result = await auth.getDeviceActionOverrides()
    if (!result.ok) {
      setLoaded(false)
      setError(result.error.message)
      return
    }
    const merged = mergeDeviceActionCatalog(
      DEFAULT_DEVICE_ACTION_CATALOG,
      toDeviceActionOverrides(result.data.overrides),
    )
    setRows(merged.actions.map(toEditable))
    setLoaded(true)
  }

  useEffect(() => {
    void load()
  }, [auth])

  const sorted = useMemo(
    () =>
      [...rows].sort(
        (a, b) => (a.sortOrder ?? 100) - (b.sortOrder ?? 100),
      ),
    [rows],
  )

  function patchRow(id: string, patch: Partial<DeviceActionOverrideDto>) {
    setRows((current) =>
      current.map((row) => (row.id === id ? { ...row, ...patch } : row)),
    )
  }

  function togglePlatform(id: string, platform: DevicePlatform) {
    setRows((current) =>
      current.map((row) => {
        if (row.id !== id) return row
        const platforms = new Set(row.platforms ?? [])
        if (platforms.has(platform)) platforms.delete(platform)
        else platforms.add(platform)
        const next = [...platforms]
        return {
          ...row,
          platforms: next.length > 0 ? next : [platform],
        }
      }),
    )
  }

  async function onSave() {
    setBusy(true)
    setMessage(null)
    setError(null)
    const result = await auth.updateDeviceActionOverrides(rows)
    setBusy(false)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    const merged = mergeDeviceActionCatalog(
      DEFAULT_DEVICE_ACTION_CATALOG,
      toDeviceActionOverrides(result.data.overrides),
    )
    setRows(merged.actions.map(toEditable))
    invalidateResources('device-actions')
    setMessage('Catalog saved. Devices will use the updated actions.')
  }

  async function onResetDefaults() {
    const ok = window.confirm(
      'Clear all admin overrides and restore the bundled JSON defaults?',
    )
    if (!ok) return
    setBusy(true)
    setMessage(null)
    setError(null)
    const result = await auth.updateDeviceActionOverrides([])
    setBusy(false)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    setRows(DEFAULT_DEVICE_ACTION_CATALOG.actions.map(toEditable))
    setExpandedId(null)
    invalidateResources('device-actions')
    setMessage('Overrides cleared. Bundled defaults are active again.')
  }

  return (
    <section className="panel panel--settings">
      <div className="panel__header">
        <div>
          <p className="panel__eyebrow">Fleet</p>
          <h2 className="panel__title">Device actions catalog</h2>
          <p className="panel__subtitle">
            Turn actions on or off, or expand a row to edit details. Command
            types stay fixed.
          </p>
        </div>
      </div>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {message ? (
        <p className="device-actions-message" role="status">
          {message}
        </p>
      ) : null}

      {!loaded ? (
        <p className="refresh-note">Loading catalog…</p>
      ) : (
        <ul className="dac-list">
          {sorted.map((row) => {
            const open = expandedId === row.id
            const enabled = row.enabled !== false
            return (
              <li
                key={row.id}
                className={`dac-row${open ? ' dac-row--open' : ''}${
                  enabled ? '' : ' dac-row--off'
                }`}
              >
                <div className="dac-row__summary">
                  <button
                    type="button"
                    className="dac-row__expand"
                    aria-expanded={open}
                    aria-controls={`dac-editor-${row.id}`}
                    onClick={() =>
                      setExpandedId((current) =>
                        current === row.id ? null : row.id,
                      )
                    }
                  >
                    <span className="dac-row__chevron" aria-hidden="true" />
                    <span className="dac-row__titles">
                      <strong className="dac-row__label">
                        {row.label || row.id}
                      </strong>
                      <span className="dac-row__meta">
                        {row.id} · {platformSummary(row.platforms)}
                        {row.adminOnly === false ? ' · all roles' : ''}
                      </span>
                    </span>
                  </button>
                  <label
                    className="dac-toggle"
                    onClick={(event) => event.stopPropagation()}
                  >
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={(event) =>
                        patchRow(row.id, { enabled: event.target.checked })
                      }
                    />
                    <span>{enabled ? 'On' : 'Off'}</span>
                  </label>
                </div>

                {open ? (
                  <div
                    id={`dac-editor-${row.id}`}
                    className="dac-row__editor"
                  >
                    <label className="field">
                      <span>Label</span>
                      <input
                        className="field__control"
                        value={row.label ?? ''}
                        onChange={(event) =>
                          patchRow(row.id, { label: event.target.value })
                        }
                      />
                    </label>

                    <div className="dac-platforms">
                      <span>Platforms</span>
                      <label>
                        <input
                          type="checkbox"
                          checked={(row.platforms ?? []).includes(
                            DevicePlatform.Windows,
                          )}
                          onChange={() =>
                            togglePlatform(row.id, DevicePlatform.Windows)
                          }
                        />
                        Windows
                      </label>
                      <label>
                        <input
                          type="checkbox"
                          checked={(row.platforms ?? []).includes(
                            DevicePlatform.Linux,
                          )}
                          onChange={() =>
                            togglePlatform(row.id, DevicePlatform.Linux)
                          }
                        />
                        Linux
                      </label>
                    </div>

                    <label className="field">
                      <span>Requires capabilities</span>
                      <input
                        className="field__control"
                        value={joinList(row.requiresCapabilities ?? [])}
                        onChange={(event) =>
                          patchRow(row.id, {
                            requiresCapabilities: splitList(event.target.value),
                          })
                        }
                        placeholder="restart, ota, …"
                      />
                    </label>

                    <div className="dac-row__grid">
                      <label className="field">
                        <span>Exclude device ids</span>
                        <input
                          className="field__control"
                          value={joinList(row.excludeDeviceIds ?? [])}
                          onChange={(event) =>
                            patchRow(row.id, {
                              excludeDeviceIds: splitList(event.target.value),
                            })
                          }
                        />
                      </label>
                      <label className="field">
                        <span>Exclude tags</span>
                        <input
                          className="field__control"
                          value={joinList(row.excludeTags ?? [])}
                          onChange={(event) =>
                            patchRow(row.id, {
                              excludeTags: splitList(event.target.value),
                            })
                          }
                        />
                      </label>
                    </div>

                    <label className="dac-toggle">
                      <input
                        type="checkbox"
                        checked={row.adminOnly !== false}
                        onChange={(event) =>
                          patchRow(row.id, {
                            adminOnly: event.target.checked,
                          })
                        }
                      />
                      Admin only
                    </label>
                  </div>
                ) : null}
              </li>
            )
          })}
        </ul>
      )}

      <div className="dac-actions">
        <button
          type="button"
          className="btn btn--primary"
          disabled={!loaded || busy}
          onClick={() => void onSave()}
        >
          {busy ? 'Saving…' : 'Save catalog'}
        </button>
        <button
          type="button"
          className="btn btn--secondary"
          disabled={!loaded || busy}
          onClick={() => void onResetDefaults()}
        >
          Reset to defaults
        </button>
      </div>
    </section>
  )
}
