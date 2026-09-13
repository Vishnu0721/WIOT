/**
 * Device action catalog + resolver (Phase 0).
 *
 * Defaults: src/config/device-actions.json — keep in sync with
 * services/api/app/config/device_actions.json (Phase 4 server policy).
 *
 * Pure domain logic — no UI. Existing devices without `capabilities`
 * stay in legacy mode (platform / excludes / role / enabled only) so
 * today's command set is not silently removed.
 */
import defaultCatalogJson from '@/config/device-actions.json'
import {
  CommandType,
  DevicePlatform,
  UserRole,
  type Device,
  type DeviceCapabilities,
  type UserRole as Role,
} from '@/domain/types'

export type { DeviceCapabilities }
export type DeviceCapabilityKey = string

export interface DeviceActionDef {
  id: string
  label: string
  commandType: CommandType
  platforms: DevicePlatform[]
  requiresCapabilities: DeviceCapabilityKey[]
  excludeDeviceIds: string[]
  excludeTags: string[]
  adminOnly: boolean
  enabled: boolean
  sortOrder: number
  icon?: string
}

export interface DeviceActionCatalog {
  version: number
  actions: DeviceActionDef[]
}

/** Partial overrides merged by `id` (Phase 3 admin DB will use this). */
export type DeviceActionOverride = Partial<DeviceActionDef> & { id: string }

export interface ResolveDeviceActionsInput {
  device: Pick<Device, 'id' | 'platform' | 'tags' | 'capabilities'>
  role: Role
  /** When omitted, the bundled JSON defaults are used. */
  catalog?: DeviceActionCatalog
  /** Optional per-id overrides layered on the catalog. */
  overrides?: DeviceActionOverride[]
}

const COMMAND_TYPES = new Set<string>(Object.values(CommandType))
const PLATFORMS = new Set<string>(Object.values(DevicePlatform))

/**
 * Catalog actions retired from the portal UI.
 * Kept out of defaults and stripped from merges/overrides for stability.
 * API may still recognize historical command types.
 */
export const RETIRED_CATALOG_ACTION_IDS = new Set<string>(['shutdown'])

export function isRetiredCatalogActionId(id: string | null | undefined): boolean {
  return Boolean(id && RETIRED_CATALOG_ACTION_IDS.has(id))
}

function withoutRetiredCatalogActions(
  actions: DeviceActionDef[],
): DeviceActionDef[] {
  return actions.filter((action) => !isRetiredCatalogActionId(action.id))
}

function isCommandType(value: string): value is CommandType {
  return COMMAND_TYPES.has(value)
}

function isPlatform(value: string): value is DevicePlatform {
  return PLATFORMS.has(value)
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string')
}

/** Normalize unknown JSON into a safe catalog (drops invalid rows). */
export function normalizeDeviceActionCatalog(
  raw: unknown,
): DeviceActionCatalog {
  const root =
    raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const version = typeof root.version === 'number' ? root.version : 1
  const rows = Array.isArray(root.actions) ? root.actions : []
  const actions: DeviceActionDef[] = []

  for (const row of rows) {
    if (!row || typeof row !== 'object') continue
    const item = row as Record<string, unknown>
    const id = typeof item.id === 'string' ? item.id.trim() : ''
    const label = typeof item.label === 'string' ? item.label.trim() : ''
    const commandTypeRaw =
      typeof item.commandType === 'string' ? item.commandType : ''
    if (!id || !label || !isCommandType(commandTypeRaw)) continue
    if (isRetiredCatalogActionId(id)) continue

    const platforms = asStringArray(item.platforms).filter(isPlatform)
    if (platforms.length === 0) continue

    actions.push({
      id,
      label,
      commandType: commandTypeRaw,
      platforms,
      requiresCapabilities: asStringArray(item.requiresCapabilities),
      excludeDeviceIds: asStringArray(item.excludeDeviceIds),
      excludeTags: asStringArray(item.excludeTags).map((t) => t.toLowerCase()),
      adminOnly: item.adminOnly !== false,
      enabled: item.enabled !== false,
      sortOrder:
        typeof item.sortOrder === 'number' && Number.isFinite(item.sortOrder)
          ? item.sortOrder
          : 100,
      icon: typeof item.icon === 'string' ? item.icon : undefined,
    })
  }

  return { version, actions: withoutRetiredCatalogActions(actions) }
}

export const DEFAULT_DEVICE_ACTION_CATALOG: DeviceActionCatalog =
  normalizeDeviceActionCatalog(defaultCatalogJson)

export function mergeDeviceActionCatalog(
  base: DeviceActionCatalog,
  overrides: DeviceActionOverride[] | undefined,
): DeviceActionCatalog {
  if (!overrides || overrides.length === 0) {
    return {
      ...base,
      actions: withoutRetiredCatalogActions(base.actions),
    }
  }

  const byId = new Map(base.actions.map((action) => [action.id, { ...action }]))
  for (const patch of overrides) {
    if (!patch.id || isRetiredCatalogActionId(patch.id)) continue
    const current = byId.get(patch.id)
    if (!current) {
      const normalized = normalizeDeviceActionCatalog({
        version: base.version,
        actions: [patch],
      }).actions[0]
      if (normalized) byId.set(normalized.id, normalized)
      continue
    }
    byId.set(patch.id, {
      ...current,
      ...patch,
      platforms: patch.platforms ?? current.platforms,
      requiresCapabilities:
        patch.requiresCapabilities ?? current.requiresCapabilities,
      excludeDeviceIds: patch.excludeDeviceIds ?? current.excludeDeviceIds,
      excludeTags: (patch.excludeTags ?? current.excludeTags).map((t) =>
        t.toLowerCase(),
      ),
      commandType: patch.commandType ?? current.commandType,
      label: patch.label ?? current.label,
      adminOnly: patch.adminOnly ?? current.adminOnly,
      enabled: patch.enabled ?? current.enabled,
      sortOrder: patch.sortOrder ?? current.sortOrder,
      icon: patch.icon ?? current.icon,
    })
  }

  return {
    version: base.version,
    actions: withoutRetiredCatalogActions([...byId.values()]),
  }
}

/**
 * Soft capability check for catalog actions.
 * - Explicit `true` → allowed
 * - Explicit `false` → denied
 * - Missing key → denied for admin-only actions; allowed for viewer-safe
 *   (`adminOnly: false`) so partial capability maps do not flicker safe cmds.
 */
export function isCapabilityRequirementMet(
  capabilities: DeviceCapabilities,
  key: string,
  adminOnly: boolean,
): boolean {
  const value = capabilities[key]
  if (value === true) return true
  if (value === false) return false
  return !adminOnly
}

/**
 * Legacy rule: when the device has never reported `capabilities`
 * (null/undefined), do not hide actions for missing capability keys.
 * When the map is present (even empty), enforce requiresCapabilities.
 */
export function isLegacyCapabilities(
  capabilities: DeviceCapabilities | null | undefined,
): boolean {
  return capabilities == null
}

function isActionAllowedForDevice(
  action: DeviceActionDef,
  device: ResolveDeviceActionsInput['device'],
  role: Role,
): boolean {
  if (!action.enabled) return false
  if (action.adminOnly && role !== UserRole.Admin) return false
  if (!action.platforms.includes(device.platform)) return false

  if (action.excludeDeviceIds.includes(device.id)) return false

  const deviceTags = (device.tags ?? []).map((t) => t.toLowerCase())
  if (
    action.excludeTags.some((tag) => deviceTags.includes(tag.toLowerCase()))
  ) {
    return false
  }

  if (
    !isLegacyCapabilities(device.capabilities) &&
    action.requiresCapabilities.length > 0
  ) {
    const caps = device.capabilities ?? {}
    for (const key of action.requiresCapabilities) {
      if (!isCapabilityRequirementMet(caps, key, action.adminOnly)) {
        return false
      }
    }
  }

  return true
}

/** Resolve visible actions for one device — stable sort by sortOrder then id. */
export function resolveDeviceActions(
  input: ResolveDeviceActionsInput,
): DeviceActionDef[] {
  const catalog = mergeDeviceActionCatalog(
    input.catalog ?? DEFAULT_DEVICE_ACTION_CATALOG,
    input.overrides,
  )

  return catalog.actions
    .filter((action) => isActionAllowedForDevice(action, input.device, input.role))
    .sort((a, b) => a.sortOrder - b.sortOrder || a.id.localeCompare(b.id))
}

/** Convert API override DTOs into merge patches (drops nulls). */
export function toDeviceActionOverrides(
  rows: Array<{
    id: string
    label?: string | null
    enabled?: boolean | null
    platforms?: DevicePlatform[] | null
    requiresCapabilities?: string[] | null
    excludeDeviceIds?: string[] | null
    excludeTags?: string[] | null
    adminOnly?: boolean | null
    sortOrder?: number | null
    icon?: string | null
  }>,
): DeviceActionOverride[] {
  const out: DeviceActionOverride[] = []
  for (const row of rows) {
    if (!row.id) continue
    const patch: DeviceActionOverride = { id: row.id }
    if (typeof row.label === 'string') patch.label = row.label
    if (typeof row.enabled === 'boolean') patch.enabled = row.enabled
    if (Array.isArray(row.platforms)) patch.platforms = row.platforms
    if (Array.isArray(row.requiresCapabilities)) {
      patch.requiresCapabilities = row.requiresCapabilities
    }
    if (Array.isArray(row.excludeDeviceIds)) {
      patch.excludeDeviceIds = row.excludeDeviceIds
    }
    if (Array.isArray(row.excludeTags)) patch.excludeTags = row.excludeTags
    if (typeof row.adminOnly === 'boolean') patch.adminOnly = row.adminOnly
    if (typeof row.sortOrder === 'number') patch.sortOrder = row.sortOrder
    if (typeof row.icon === 'string') patch.icon = row.icon
    out.push(patch)
  }
  return out
}

/** True when the catalog would allow queuing this command type for the device. */
export function isCommandAllowedForDevice(
  commandType: CommandType,
  input: Omit<ResolveDeviceActionsInput, 'catalog'> & {
    catalog?: DeviceActionCatalog
  },
): boolean {
  return resolveDeviceActions(input).some(
    (action) => action.commandType === commandType && action.enabled,
  )
}
