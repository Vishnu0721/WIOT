import type { Alert } from '@/domain/types'

export interface SuggestedAlertAction {
  /** Button label shown in the alerts list. */
  label: string
  /** Heuristic category for future auto-run; today we open device actions. */
  kind: 'free_cpu' | 'restart' | 'rdp' | 'ota' | 'shell' | 'open'
}

/**
 * Best-effort related action from CEP alert title/message.
 * Falls back to Open actions when nothing clear matches.
 */
export function suggestAlertRelatedAction(alert: Alert): SuggestedAlertAction {
  const text = `${alert.title} ${alert.message}`.toLowerCase()

  if (/\b(cpu|process|load average|high load)\b/.test(text)) {
    return { label: 'Free CPU', kind: 'free_cpu' }
  }
  if (/\b(rdp|remote desktop)\b/.test(text)) {
    return { label: 'Reset RDP', kind: 'rdp' }
  }
  if (/\b(ota|firmware|software update|version)\b/.test(text)) {
    return { label: 'OTA update', kind: 'ota' }
  }
  if (/\b(offline|unreachable|heartbeat|not reporting|last seen)\b/.test(text)) {
    // Offline alerts: open the device panel — do not imply an immediate restart.
    return { label: 'Open device', kind: 'open' }
  }
  if (/\b(shell|command failed|script)\b/.test(text)) {
    return { label: 'Execute shell', kind: 'shell' }
  }
  if (/\b(memory|ram|oom)\b/.test(text)) {
    return { label: 'Free CPU', kind: 'free_cpu' }
  }

  return { label: 'Open actions', kind: 'open' }
}
