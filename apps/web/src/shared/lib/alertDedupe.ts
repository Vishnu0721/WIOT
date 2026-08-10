import type { Alert } from '@/domain/types'

/** Newest-first dedupe key: one card per device + rule (or title). */
export function alertDedupeKey(alert: Alert): string {
  const rule = (alert.ruleId || alert.title || 'alert').trim()
  return `${alert.deviceId}::${rule}`
}

/**
 * Keep the newest alert per device+rule.
 * Used for open/recent views so offline spam does not flood the UI.
 */
export function dedupeAlertsByDeviceRule(alerts: Alert[]): Alert[] {
  const seen = new Set<string>()
  const result: Alert[] = []
  for (const alert of alerts) {
    const key = alertDedupeKey(alert)
    if (seen.has(key)) continue
    seen.add(key)
    result.push(alert)
  }
  return result
}
