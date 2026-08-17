import { fail, ok, type DataMeta, type ServiceResponse } from '@/domain/types'

const DEFAULT_BASE = 'http://127.0.0.1:8000'

/**
 * API base URL.
 * - Explicit VITE_API_BASE_URL (including empty "") wins.
 * - In Vite dev, default to same-origin so the dev-server proxy is used
 *   (avoids localhost↔127.0.0.1 Private Network Access "Failed to fetch").
 * - Production build defaults to local API host.
 */
export function getApiBaseUrl(): string {
  const raw = import.meta.env.VITE_API_BASE_URL as string | undefined
  if (raw !== undefined) {
    return raw.trim().replace(/\/$/, '')
  }
  if (import.meta.env.DEV) {
    return ''
  }
  return DEFAULT_BASE
}

export function isApiModeEnabled(): boolean {
  const flag = String(import.meta.env.VITE_USE_API ?? '').toLowerCase()
  return flag === 'true' || flag === '1' || flag === 'yes'
}

interface ApiErrorBody {
  ok?: false
  error?: { code?: string; message?: string }
}

type ApiPayload<T> =
  | { ok: true; data: T; meta?: DataMeta | null }
  | ApiErrorBody

function isErrorPayload(payload: ApiPayload<unknown> | null): payload is ApiErrorBody {
  return Boolean(payload && payload.ok === false && payload.error)
}

function normalizeMeta(meta: DataMeta | null | undefined): DataMeta | undefined {
  if (!meta) return undefined
  return {
    source: meta.source,
    stale: Boolean(meta.stale),
    cachedAt: meta.cachedAt ?? null,
    message: meta.message ?? null,
  }
}

export class ApiClient {
  private readonly baseUrl: string
  private readonly getToken: () => string | null

  constructor(getToken: () => string | null = () => null, baseUrl = getApiBaseUrl()) {
    this.baseUrl = baseUrl
    this.getToken = getToken
  }

  async request<T>(
    path: string,
    init: RequestInit = {},
  ): Promise<ServiceResponse<T>> {
    const headers = new Headers(init.headers)
    if (!headers.has('Content-Type') && init.body) {
      headers.set('Content-Type', 'application/json')
    }
    const token = this.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }

    try {
      const method = (init.method ?? 'GET').toUpperCase()
      const response = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        headers,
        ...(init.cache == null && method === 'GET' ? { cache: 'no-store' as RequestCache } : {}),
      })
      const payload = (await response.json().catch(() => null)) as ApiPayload<T> | null

      if (!response.ok) {
        if (isErrorPayload(payload)) {
          return fail(
            payload.error?.code ?? 'HTTP_ERROR',
            payload.error?.message ?? (response.statusText || 'Request failed'),
          )
        }
        return fail('HTTP_ERROR', response.statusText || 'Request failed')
      }

      if (!payload || payload.ok !== true || !('data' in payload)) {
        return fail('BAD_RESPONSE', 'API returned an unexpected response.')
      }

      return ok(payload.data, normalizeMeta(payload.meta))
    } catch (error) {
      const message =
        error instanceof Error ? error.message : 'Network request failed'
      return fail('NETWORK_ERROR', message)
    }
  }
}
