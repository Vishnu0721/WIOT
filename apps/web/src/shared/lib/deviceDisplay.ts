/** Human-friendly device labels for lists/alerts (display only). */

const WIOT_ID_RE = /^WIOT-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isTechnicalDeviceId(value: string): boolean {
  const text = value.trim()
  if (!text) return true
  return WIOT_ID_RE.test(text) || UUID_RE.test(text)
}

export function shortenTechnicalId(id: string): string {
  const text = id.trim()
  if (!text) return 'unknown'
  if (text.toUpperCase().startsWith('WIOT-')) {
    const rest = text.slice(5)
    if (rest.length <= 8) return text
    return `WIOT-${rest.slice(0, 8)}…`
  }
  if (text.length <= 14) return text
  return `${text.slice(0, 12)}…`
}

export interface DeviceLabelInput {
  id: string
  name?: string | null
  hostname?: string | null
}

export interface DeviceLabel {
  /** Primary title shown to people */
  displayName: string
  /** Full technical id (for links / copy) */
  technicalId: string
  /** Short id for muted secondary line */
  shortId: string
  /** True when displayName is a fallback, not a real hostname */
  isFallbackName: boolean
}

export function getDeviceLabel(device: DeviceLabelInput): DeviceLabel {
  const technicalId = (device.id || '').trim() || 'unknown'
  const candidates = [device.name, device.hostname]
    .map((value) => (value ?? '').trim())
    .filter(Boolean)

  const human = candidates.find((value) => !isTechnicalDeviceId(value))
  if (human) {
    return {
      displayName: human,
      technicalId,
      shortId: shortenTechnicalId(technicalId),
      isFallbackName: false,
    }
  }

  return {
    displayName: 'Unnamed device',
    technicalId,
    shortId: shortenTechnicalId(technicalId),
    isFallbackName: true,
  }
}

/** Soften alert copy that leads with a raw WIOT-/UUID id. */
export function humanizeAlertMessage(
  message: string,
  label: DeviceLabel,
): string {
  const trimmed = message.trim()
  if (!trimmed) return trimmed

  const escaped = label.technicalId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const leadingId = new RegExp(`^${escaped}\\b`)
  if (leadingId.test(trimmed)) {
    return trimmed.replace(leadingId, label.displayName)
  }
  return trimmed
}
