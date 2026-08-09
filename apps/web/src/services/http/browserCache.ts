import type { DataMeta } from '@/domain/types'

const PREFIX = 'wiot.fleetCache.v1:'

interface BrowserCacheEnvelope<T> {
  savedAt: string
  /** Only live Atlas snapshots are eligible for offline display. */
  origin: 'live'
  data: T
}

function storageKey(key: string): string {
  return `${PREFIX}${key}`
}

/** Persist only when the API response is a live Atlas read. */
export function writeBrowserCacheIfLive<T>(
  key: string,
  data: T,
  meta?: DataMeta,
): void {
  if (meta?.source !== 'live') return
  try {
    const envelope: BrowserCacheEnvelope<T> = {
      savedAt: new Date().toISOString(),
      origin: 'live',
      data,
    }
    window.localStorage.setItem(storageKey(key), JSON.stringify(envelope))
  } catch {
    // Quota / private mode — non-fatal.
  }
}

export function readBrowserLiveCache<T>(
  key: string,
): { data: T; savedAt: string } | null {
  try {
    const raw = window.localStorage.getItem(storageKey(key))
    if (!raw) return null
    const parsed = JSON.parse(raw) as BrowserCacheEnvelope<T>
    if (!parsed || typeof parsed !== 'object' || !('data' in parsed)) return null
    // Reject legacy/mock-poisoned entries (no origin, or not live).
    if (parsed.origin !== 'live') return null
    return {
      data: parsed.data,
      savedAt:
        typeof parsed.savedAt === 'string'
          ? parsed.savedAt
          : new Date().toISOString(),
    }
  } catch {
    return null
  }
}

export function browserCacheMeta(savedAt: string, detail?: string): DataMeta {
  return {
    source: 'browser-cache',
    stale: true,
    cachedAt: savedAt,
    message:
      detail ??
      'API unreachable — showing last live snapshot saved in this browser.',
  }
}

export const BrowserCacheKeys = {
  devices: 'devices',
  alerts: 'alerts',
  device: (id: string) => `device:${id}`,
  metrics: (id: string, hours: number) => `metrics:${id}:${hours}`,
} as const

/** Drop older browser cache keys that may contain demo/seed devices. */
export function clearLegacyBrowserFleetCache(): void {
  try {
    const keys: string[] = []
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i)
      if (key?.startsWith(PREFIX)) keys.push(key)
    }
    for (const key of keys) {
      const raw = window.localStorage.getItem(key)
      if (!raw) continue
      try {
        const parsed = JSON.parse(raw) as { origin?: string }
        if (parsed.origin !== 'live') {
          window.localStorage.removeItem(key)
        }
      } catch {
        window.localStorage.removeItem(key)
      }
    }
  } catch {
    // ignore
  }
}
