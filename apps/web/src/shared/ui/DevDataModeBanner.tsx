import { useEffect, useState } from 'react'
import { getApiBaseUrl, isApiModeEnabled } from '@/services/http/apiClient'

type StorageHint = 'unknown' | 'memory' | 'mongo'

/**
 * Visible when a clone runs without Atlas configured (memory mode).
 * Temporary Atlas blips are surfaced per-page via DataSourceBanner (stale meta),
 * not a second global banner — avoids "unreachable" stuck while data is live.
 */
export function DevDataModeBanner() {
  const [storage, setStorage] = useState<StorageHint>('unknown')
  const apiMode = isApiModeEnabled()

  useEffect(() => {
    if (!apiMode) return

    const controller = new AbortController()
    const base = getApiBaseUrl()

    async function check() {
      try {
        const response = await fetch(`${base}/health`, {
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!response.ok) return
        const body = (await response.json()) as {
          data?: { storage?: string; storageDetail?: { mode?: string } }
        }
        const mode = String(
          body.data?.storageDetail?.mode ?? body.data?.storage ?? '',
        )
          .trim()
          .toLowerCase()

        if (mode === 'mongo+memory' || mode.startsWith('mongo+')) {
          setStorage('mongo')
        } else if (mode === 'memory-fallback') {
          // Atlas configured but ping failed — per-page DataSourceBanner handles cache.
          setStorage('mongo')
        } else if (mode.includes('mongo')) {
          setStorage('mongo')
        } else if (mode === 'memory') {
          setStorage('memory')
        } else if (mode) {
          setStorage('memory')
        }
      } catch {
        // API down — leave unknown; mock banner covers missing VITE_USE_API.
      }
    }

    void check()
    const timer = window.setInterval(() => void check(), 30_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [apiMode])

  if (!apiMode) {
    return (
      <div className="data-source-banner" role="status">
        <div className="data-source-banner__text">
          <strong>Demo data (mock mode)</strong>
          <span>
            Browser mock is on (<code>VITE_USE_API=false</code>). Remove that
            flag or set <code>VITE_USE_API=true</code>, restart Vite, and run
            the API with MongoDB for live agent devices.
          </span>
        </div>
      </div>
    )
  }

  if (storage === 'memory') {
    return (
      <div className="data-source-banner" role="status">
        <div className="data-source-banner__text">
          <strong>No live fleet (API memory mode)</strong>
          <span>
            Atlas is not configured, so the portal will not show agent devices.
            Set <code>MONGODB_URI</code> (repo root) or{' '}
            <code>WIOT_MONGODB_URI</code> in <code>services/api/.env</code>, then
            restart the API until <code>/health</code> shows{' '}
            <code>storage=mongo+memory</code>. Optional offline demo fleet:{' '}
            <code>WIOT_DEMO_FLEET=true</code>.
          </span>
        </div>
      </div>
    )
  }

  return null
}
