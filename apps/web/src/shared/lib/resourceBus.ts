/** Lightweight pub/sub so realtime events can refresh async resources. */

export type ResourceKey =
  | 'devices'
  | 'device'
  | 'commands'
  | 'alerts'
  | 'users'
  | 'cep'
  | 'device-actions'

type Listener = () => void

const listeners = new Map<ResourceKey, Set<Listener>>()
const pending = new Map<ResourceKey, ReturnType<typeof setTimeout>>()
const DEBOUNCE_MS = 400

export function subscribeResource(
  key: ResourceKey,
  listener: Listener,
): () => void {
  let set = listeners.get(key)
  if (!set) {
    set = new Set()
    listeners.set(key, set)
  }
  set.add(listener)
  return () => {
    set?.delete(listener)
    if (set && set.size === 0) {
      listeners.delete(key)
    }
  }
}

export function invalidateResources(...keys: ResourceKey[]): void {
  const unique = new Set(keys)
  for (const key of unique) {
    const existing = pending.get(key)
    if (existing) clearTimeout(existing)
    pending.set(
      key,
      setTimeout(() => {
        pending.delete(key)
        const set = listeners.get(key)
        if (!set) return
        for (const listener of [...set]) {
          listener()
        }
      }, DEBOUNCE_MS),
    )
  }
}
