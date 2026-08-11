/** Lightweight pub/sub so realtime events can refresh async resources. */

export type ResourceKey = 'devices' | 'device' | 'alerts' | 'users' | 'cep'

type Listener = () => void

const listeners = new Map<ResourceKey, Set<Listener>>()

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
    const set = listeners.get(key)
    if (!set) continue
    for (const listener of [...set]) {
      listener()
    }
  }
}
