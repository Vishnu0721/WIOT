import { useCallback, useEffect, useRef, useState } from 'react'
import type { DataMeta, ServiceResponse } from '@/domain/types'
import {
  subscribeResource,
  type ResourceKey,
} from '@/shared/lib/resourceBus'

type LoadState<T> =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: T; meta?: DataMeta }
  | { status: 'error'; message: string }

interface UseAsyncResourceOptions {
  /** Resource bus keys that should trigger a silent reload (realtime). */
  invalidateOn?: readonly ResourceKey[]
}

interface UseAsyncResourceResult<T> {
  state: LoadState<T>
  data: T | null
  meta: DataMeta | null
  isLoading: boolean
  isRefreshing: boolean
  error: string | null
  reload: () => void
}

/**
 * Reliable async loader for service responses.
 * Handles loading / success / error and supports manual reload.
 */
export function useAsyncResource<T>(
  loader: () => Promise<ServiceResponse<T>>,
  deps: readonly unknown[] = [],
  options: UseAsyncResourceOptions = {},
): UseAsyncResourceResult<T> {
  const [state, setState] = useState<LoadState<T>>({ status: 'loading' })
  const [tick, setTick] = useState(0)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const loaderRef = useRef(loader)
  loaderRef.current = loader
  const hasLoadedOnceRef = useRef(false)
  const requestIdRef = useRef(0)

  const depsKey = deps.map(String).join('|')
  const invalidateKey = (options.invalidateOn ?? []).join('|')

  const reload = useCallback(() => {
    setTick((value) => value + 1)
  }, [])

  useEffect(() => {
    const requestId = ++requestIdRef.current
    const showLoading = !hasLoadedOnceRef.current

    async function run() {
      if (showLoading) {
        setState({ status: 'loading' })
        setIsRefreshing(false)
      } else {
        setIsRefreshing(true)
      }
      try {
        const result = await loaderRef.current()
        if (requestId !== requestIdRef.current) return
        if (!result.ok) {
          setState({ status: 'error', message: result.error.message })
          return
        }
        hasLoadedOnceRef.current = true
        setState({ status: 'success', data: result.data, meta: result.meta })
      } catch (error) {
        if (requestId !== requestIdRef.current) return
        const message =
          error instanceof Error ? error.message : 'Unexpected error occurred.'
        setState({ status: 'error', message })
      } finally {
        if (requestId === requestIdRef.current) {
          setIsRefreshing(false)
        }
      }
    }

    void run()
  }, [tick, depsKey])

  useEffect(() => {
    const keys = invalidateKey
      ? (invalidateKey.split('|') as ResourceKey[])
      : []
    if (keys.length === 0) return

    const unsubscribers = keys.map((key) =>
      subscribeResource(key, () => {
        setTick((value) => value + 1)
      }),
    )
    return () => {
      for (const unsubscribe of unsubscribers) {
        unsubscribe()
      }
    }
  }, [invalidateKey])

  return {
    state,
    data: state.status === 'success' ? state.data : null,
    meta: state.status === 'success' ? (state.meta ?? null) : null,
    isLoading: state.status === 'loading' || state.status === 'idle',
    isRefreshing,
    error: state.status === 'error' ? state.message : null,
    reload,
  }
}
