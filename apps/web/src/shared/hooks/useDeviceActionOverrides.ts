import { useEffect, useState } from 'react'
import {
  toDeviceActionOverrides,
  type DeviceActionOverride,
} from '@/domain/deviceActions'
import { useServices } from '@/app/providers/useServices'
import {
  invalidateResources,
  subscribeResource,
} from '@/shared/lib/resourceBus'

/**
 * Loads portal action overrides. On failure, returns [] so the JSON
 * defaults keep working (legacy-safe).
 */
export function useDeviceActionOverrides(): {
  overrides: DeviceActionOverride[]
  loading: boolean
  error: string | null
  reload: () => void
} {
  const { auth } = useServices()
  const [overrides, setOverrides] = useState<DeviceActionOverride[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    return subscribeResource('device-actions', () => {
      setTick((value) => value + 1)
    })
  }, [])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    void (async () => {
      const result = await auth.getDeviceActionOverrides()
      if (cancelled) return
      if (!result.ok) {
        setOverrides([])
        setError(result.error.message)
        setLoading(false)
        return
      }
      setOverrides(toDeviceActionOverrides(result.data.overrides))
      setError(null)
      setLoading(false)
    })()
    return () => {
      cancelled = true
    }
  }, [auth, tick])

  return {
    overrides,
    loading,
    error,
    reload: () => invalidateResources('device-actions'),
  }
}
