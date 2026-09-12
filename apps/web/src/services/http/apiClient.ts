import { fail, ok, type DataMeta, type ServiceResponse } from '@/domain/types'

const DEFAULT_BASE = 'http://127.0.0.1:8000'
const GET_TIMEOUT_MS = 20_000
const MUTATION_TIMEOUT_MS = 60_000
const GET_RETRY_LIMIT = 2
const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504])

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

/**
 * Live API is the default for clones/clients.
 * Opt into browser mock UI only with VITE_USE_API=false (local smoke without API).
 */
export function isApiModeEnabled(): boolean {
  const flag = String(import.meta.env.VITE_USE_API ?? '')
    .trim()
    .toLowerCase()
  if (
    flag === 'false' ||
    flag === '0' ||
    flag === 'no' ||
    flag === 'off'
  ) {
    return false
  }
  return true
}


type UnauthorizedListener = () => void
const unauthorizedListeners = new Set<UnauthorizedListener>()

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener)
  return () => {
    unauthorizedListeners.delete(listener)
  }
}

function emitUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    listener()
  }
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

function timeoutFor(path: string, method: string): number {
  if (method === 'GET' || method === 'HEAD') return GET_TIMEOUT_MS
  if (path.includes('/commands')) return MUTATION_TIMEOUT_MS
  return MUTATION_TIMEOUT_MS
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError'
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    globalThis.setTimeout(resolve, ms)
  })
}

function friendlyHttpMessage(status: number, statusText: string): string {
  if (status === 404) {
    return (
      'API route not found (404). Restart the portal API on :8000 after pulling ' +
      'auth changes, then retry.'
    )
  }
  if (status === 502 || status === 503 || status === 504) {
    return (
      'Service temporarily unavailable (Bad Gateway / restarting). ' +
      'Usually the API is reloading or Render is waking — retry in a few seconds.'
    )
  }
  return statusText || 'Request failed'
}

export class ApiClient {
  private readonly baseUrl: string
  private readonly getToken: () => string | null
  private readonly inflight = new Map<string, Promise<ServiceResponse<unknown>>>()

  constructor(getToken: () => string | null = () => null, baseUrl = getApiBaseUrl()) {
    this.baseUrl = baseUrl
    this.getToken = getToken
  }

  async request<T>(
    path: string,
    init: RequestInit = {},
  ): Promise<ServiceResponse<T>> {
    const method = (init.method ?? 'GET').toUpperCase()
    const key = `${method} ${path}`
    if (method === 'GET' && !init.signal) {
      const existing = this.inflight.get(key)
      if (existing) {
        return existing as Promise<ServiceResponse<T>>
      }
    }

    const pending = this.sendWithRetries<T>(path, method, init)
    if (method === 'GET' && !init.signal) {
      this.inflight.set(key, pending as Promise<ServiceResponse<unknown>>)
      void pending.finally(() => {
        // Keep the settled promise briefly so React StrictMode remounts
        // (and overlapping list/detail loads) do not hit Atlas twice.
        globalThis.setTimeout(() => {
          if (this.inflight.get(key) === pending) {
            this.inflight.delete(key)
          }
        }, 400)
      })
    }
    return pending
  }

  private async sendWithRetries<T>(
    path: string,
    method: string,
    init: RequestInit,
  ): Promise<ServiceResponse<T>> {
    const retries = method === 'GET' || method === 'HEAD' ? GET_RETRY_LIMIT : 0
    let last: ServiceResponse<T> | null = null

    for (let attempt = 0; attempt <= retries; attempt += 1) {
      last = await this.send<T>(path, method, init)
      if (last.ok) return last

      const retryable =
        attempt < retries &&
        (last.error.code === 'NETWORK_ERROR' ||
          last.error.code === 'API_UNAVAILABLE' ||
          last.error.code === 'HTTP_ERROR' ||
          /bad gateway|unavailable|timed out|failed to fetch/i.test(
            last.error.message,
          ))

      if (!retryable) return last
      await sleep(400 * (attempt + 1))
    }

    return last ?? fail('NETWORK_ERROR', 'Request failed')
  }

  private async send<T>(
    path: string,
    method: string,
    init: RequestInit,
  ): Promise<ServiceResponse<T>> {
    const headers = new Headers(init.headers)
    if (!headers.has('Content-Type') && init.body) {
      headers.set('Content-Type', 'application/json')
    }
    const token = this.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }

    const controller = new AbortController()
    const timer = globalThis.setTimeout(
      () => controller.abort(),
      timeoutFor(path, method),
    )
    if (init.signal) {
      if (init.signal.aborted) {
        controller.abort()
      } else {
        init.signal.addEventListener('abort', () => controller.abort(), {
          once: true,
        })
      }
    }

    try {
      const response = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        method,
        headers,
        signal: controller.signal,
        ...(init.cache == null && method === 'GET'
          ? { cache: 'no-store' as RequestCache }
          : {}),
      })
      const payload = (await response.json().catch(() => null)) as ApiPayload<T> | null

      if (response.status === 401 && !path.includes('/auth/login')) {
        emitUnauthorized()
      }

      if (!response.ok) {
        if (isErrorPayload(payload)) {
          const rawMessage =
            payload.error?.message ??
            friendlyHttpMessage(response.status, response.statusText)
          // FastAPI default 404 detail is the literal "Not Found" — make it actionable.
          const message =
            response.status === 404 &&
            /^not found$/i.test(String(rawMessage).trim())
              ? friendlyHttpMessage(404, response.statusText)
              : rawMessage
          return fail(payload.error?.code ?? 'HTTP_ERROR', message)
        }
        if (RETRYABLE_STATUS.has(response.status)) {
          return fail(
            'API_UNAVAILABLE',
            friendlyHttpMessage(response.status, response.statusText),
          )
        }
        return fail(
          'HTTP_ERROR',
          friendlyHttpMessage(response.status, response.statusText),
        )
      }

      if (!payload || payload.ok !== true || !('data' in payload)) {
        return fail('BAD_RESPONSE', 'API returned an unexpected response.')
      }

      return ok(payload.data, normalizeMeta(payload.meta))
    } catch (error) {
      if (isAbortError(error)) {
        return fail('NETWORK_ERROR', 'Request timed out. Try again.')
      }
      const message =
        error instanceof Error ? error.message : 'Network request failed'
      return fail('NETWORK_ERROR', message)
    } finally {
      globalThis.clearTimeout(timer)
    }
  }
}
