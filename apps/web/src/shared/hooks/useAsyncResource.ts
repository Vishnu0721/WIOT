import { useCallback, useEffect, useRef, useState } from 'react'
import type { ServiceResponse } from '@/domain/types'

type LoadState<T> =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: T }
  | { status: 'error'; message: string }

interface UseAsyncResourceResult<T> {
  state: LoadState<T>
  data: T | null
  isLoading: boolean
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
): UseAsyncResourceResult<T> {
  const [state, setState] = useState<LoadState<T>>({ status: 'loading' })
  const [tick, setTick] = useState(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  const depsKey = deps.map(String).join('|')

  const reload = useCallback(() => {
    setTick((value) => value + 1)
  }, [])

  useEffect(() => {
    let cancelled = false

    async function run() {
      setState({ status: 'loading' })
      try {
        const result = await loaderRef.current()
        if (cancelled) return
        if (!result.ok) {
          setState({ status: 'error', message: result.error.message })
          return
        }
        setState({ status: 'success', data: result.data })
      } catch (error) {
        if (cancelled) return
        const message =
          error instanceof Error ? error.message : 'Unexpected error occurred.'
        setState({ status: 'error', message })
      }
    }

    void run()

    return () => {
      cancelled = true
    }
  }, [tick, depsKey])

  return {
    state,
    data: state.status === 'success' ? state.data : null,
    isLoading: state.status === 'loading' || state.status === 'idle',
    error: state.status === 'error' ? state.message : null,
    reload,
  }
}
