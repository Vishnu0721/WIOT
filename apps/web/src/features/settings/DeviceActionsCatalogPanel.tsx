import { useEffect, useMemo, useState } from 'react'
import {
  DEFAULT_DEVICE_ACTION_CATALOG,
  isRetiredCatalogActionId,
  mergeDeviceActionCatalog,
  toDeviceActionOverrides,
  type DeviceActionDef,
} from '@/domain/deviceActions'
import {
  DevicePlatform,
  type Device,
  type DeviceActionOverrideDto,
} from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { getDeviceLabel } from '@/shared/lib/deviceDisplay'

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

function isActionOnForDevice(
  row: DeviceActionOverrideDto,
  deviceId: string,
): boolean {
  if (row.enabled === false) return false
  return !(row.excludeDeviceIds ?? []).includes(deviceId)
}

function isPlatformCompatible(
  row: DeviceActionOverrideDto,
  platform: DevicePlatform,
): boolean {
  return (row.platforms ?? []).includes(platform)
}

export function DeviceActionsCatalogPanel() {
  const { auth, devices: deviceService } = useServices()
  const [rows, setRows] = useState<DeviceActionOverrideDto[]>([])
  const [fleet, setFleet] = useState<Device[]>([])
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  useEffect(() => {
    let cancelled = false

    async function load() {
      setError(null)
      const [overridesResult, devicesResult] = await Promise.all([
        auth.getDeviceActionOverrides(),
        deviceService.listDevices(),
      ])
      if (cancelled) return

      if (!overridesResult.ok) {
        setLoaded(false)
        setError(overridesResult.error.message)
        return
      }
      if (!devicesResult.ok) {
        setLoaded(false)
        setError(devicesResult.error.message)
        return
      }
      const merged = mergeDeviceActionCatalog(
        DEFAULT_DEVICE_ACTION_CATALOG,
        toDeviceActionOverrides(overridesResult.data.overrides),
      )
      setRows(
        merged.actions
          .filter((action) => !isRetiredCatalogActionId(action.id))
          .map(toEditable),
      )
      setFleet(
        [...devicesResult.data].sort((a, b) =>
          getDeviceLabel(a).displayName.localeCompare(
            getDeviceLabel(b).displayName,
          ),
        ),
      )
      setLoaded(true)
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [auth, deviceService])

  const sorted = useMemo(
    () =>
      [...rows].sort(
        (a, b) => (a.sortOrder ?? 100) - (b.sortOrder ?? 100),
      ),
    [rows],
  )

  const filteredFleet = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return fleet
    return fleet.filter((device) => {
      const label = getDeviceLabel(device).displayName.toLowerCase()
      return (
        label.includes(q) ||
        device.id.toLowerCase().includes(q) ||
        device.platform.toLowerCase().includes(q) ||
        (device.hostname ?? '').toLowerCase().includes(q)
      )
    })
  }, [fleet, search])

  function setDeviceActionEnabled(
    actionId: string,
    deviceId: string,
    enabled: boolean,
  ) {
    setRows((current) =>
      current.map((row) => {
        if (row.id !== actionId) return row

        const fleetIds = new Set(fleet.map((device) => device.id))
        const previous = row.excludeDeviceIds ?? []
        const preserved = previous.filter((id) => !fleetIds.has(id))
        const excludedFleet = new Set(
          previous.filter((id) => fleetIds.has(id)),
        )

        if (enabled) {
          excludedFleet.delete(deviceId)
          return {
            ...row,
            enabled: true,
            excludeDeviceIds: [...preserved, ...excludedFleet],
          }
        }

        excludedFleet.add(deviceId)
        const compatibleFleet = fleet.filter((device) =>
          isPlatformCompatible(row, device.platform),
        )
        const anyStillOn = compatibleFleet.some(
          (device) =>
            device.id === deviceId
              ? false
              : !excludedFleet.has(device.id),
        )

        return {
          ...row,
          enabled: anyStillOn ? row.enabled !== false : false,
          excludeDeviceIds: anyStillOn
            ? [...preserved, ...excludedFleet]
            : [...preserved],
        }
      }),
    )
  }

  async function onSave() {
    setBusy(true)
    setMessage(null)
    setError(null)
    const payload = rows.filter((row) => !isRetiredCatalogActionId(row.id))
    const result = await auth.updateDeviceActionOverrides(payload)
    setBusy(false)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    const merged = mergeDeviceActionCatalog(
      DEFAULT_DEVICE_ACTION_CATALOG,
      toDeviceActionOverrides(result.data.overrides),
    )
    setRows(
      merged.actions
        .filter((action) => !isRetiredCatalogActionId(action.id))
        .map(toEditable),
    )
    invalidateResources('device-actions')
    setMessage('Device Action Catalog saved. Devices will refresh allow lists.')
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
    invalidateResources('device-actions')
    setMessage('Overrides cleared. Bundled defaults are active again.')
  }

  return (
    <section className="panel panel--settings">
      <div className="panel__header">
        <div>
          <p className="panel__eyebrow">Organization</p>
          <h2 className="panel__title">Device Action Catalog</h2>
          <p className="panel__subtitle">
            Per-device allow list for catalog commands. This does not run
            commands — it only controls what appears on Devices. Save to apply.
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
      ) : fleet.length === 0 ? (
        <p className="refresh-note">
          No enrolled devices yet. Connect an agent to configure per-device
          commands.
        </p>
      ) : (
        <div className="dam">
          <div className="dam__toolbar">
            <label className="dam__search">
              <span className="sr-only">Search devices</span>
              <input
                type="search"
                value={search}
                placeholder="Search devices by name, id, or platform…"
                onChange={(event) => setSearch(event.target.value)}
                autoComplete="off"
              />
            </label>
            <span className="dam__count" aria-live="polite">
              {filteredFleet.length} of {fleet.length}
            </span>
          </div>
          {filteredFleet.length === 0 ? (
            <p className="refresh-note" role="status">
              No devices match “{search.trim()}”.
            </p>
          ) : (
            <div className="dam__scroll">
              <table className="dam__table">
                <thead>
                  <tr>
                    <th scope="col">Device</th>
                    {sorted.map((action) => (
                      <th key={action.id} scope="col" title={action.id}>
                        {action.label || action.id}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredFleet.map((device) => (
                    <tr key={device.id}>
                      <th scope="row">
                        <span className="dam__device-name">
                          {getDeviceLabel(device).displayName}
                        </span>
                        <span
                          className="dam__device-meta"
                          title={`${device.platform} · ${device.id}`}
                        >
                          {device.platform} · {device.id}
                        </span>
                      </th>
                      {sorted.map((action) => {
                        const compatible = isPlatformCompatible(
                          action,
                          device.platform,
                        )
                        const checked =
                          compatible && isActionOnForDevice(action, device.id)
                        return (
                          <td key={action.id}>
                            {compatible ? (
                              <label
                                className={`dam-switch${
                                  checked ? ' is-on' : ''
                                }`}
                              >
                                <input
                                  type="checkbox"
                                  className="dam-switch__input"
                                  checked={checked}
                                  aria-label={`${action.label || action.id} for ${getDeviceLabel(device).displayName}`}
                                  onChange={(event) =>
                                    setDeviceActionEnabled(
                                      action.id,
                                      device.id,
                                      event.target.checked,
                                    )
                                  }
                                />
                                <span
                                  className="dam-switch__track"
                                  aria-hidden="true"
                                >
                                  <span className="dam-switch__thumb" />
                                </span>
                              </label>
                            ) : (
                              <span className="dam__cell dam__cell--na">—</span>
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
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
