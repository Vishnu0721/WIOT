import {
  fail,
  ok,
  type AuthSession,
  type LoginCredentials,
  type ServiceResponse,
  type User,
} from '@/domain/types'
import type { IAuthService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'

const SESSION_KEY = 'wiot.auth.session'
const memoryStore = new Map<string, string>()

function storageGet(key: string): string | null {
  try {
    if (typeof localStorage !== 'undefined') {
      return localStorage.getItem(key)
    }
  } catch {
    /* ignore */
  }
  return memoryStore.get(key) ?? null
}

function storageSet(key: string, value: string): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(key, value)
      return
    }
  } catch {
    /* fall through */
  }
  memoryStore.set(key, value)
}

function storageRemove(key: string): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem(key)
    }
  } catch {
    /* ignore */
  }
  memoryStore.delete(key)
}

function readStoredSession(): AuthSession | null {
  try {
    const raw = storageGet(SESSION_KEY)
    if (!raw) return null
    const session = JSON.parse(raw) as AuthSession
    if (new Date(session.expiresAt).getTime() <= Date.now()) {
      storageRemove(SESSION_KEY)
      return null
    }
    return session
  } catch {
    storageRemove(SESSION_KEY)
    return null
  }
}

function writeSession(session: AuthSession | null): void {
  if (!session) {
    storageRemove(SESSION_KEY)
    return
  }
  storageSet(SESSION_KEY, JSON.stringify(session))
}

function normalizeSession(raw: AuthSession): AuthSession {
  return {
    ...raw,
    expiresAt:
      typeof raw.expiresAt === 'string'
        ? raw.expiresAt
        : new Date(raw.expiresAt).toISOString(),
    user: {
      ...raw.user,
      createdAt:
        typeof raw.user.createdAt === 'string'
          ? raw.user.createdAt
          : new Date(raw.user.createdAt).toISOString(),
    },
  }
}

export class HttpAuthService implements IAuthService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => readStoredSession()?.token ?? null)
  }

  async login(
    credentials: LoginCredentials,
  ): Promise<ServiceResponse<AuthSession>> {
    const result = await this.client.request<AuthSession>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        email: credentials.email.trim().toLowerCase(),
        password: credentials.password,
      }),
    })
    if (!result.ok) return result
    const session = normalizeSession(result.data)
    writeSession(session)
    return ok(session)
  }

  async logout(): Promise<ServiceResponse<void>> {
    const token = readStoredSession()?.token
    if (token) {
      await this.client.request('/api/v1/auth/logout', { method: 'POST' })
    }
    writeSession(null)
    return ok(undefined)
  }

  async getSession(): Promise<ServiceResponse<AuthSession | null>> {
    const stored = readStoredSession()
    if (!stored) return ok(null)

    const me = await this.client.request<User>('/api/v1/auth/me')
    if (!me.ok) {
      writeSession(null)
      return fail(me.error.code, me.error.message)
    }

    const session: AuthSession = {
      user: {
        ...me.data,
        createdAt:
          typeof me.data.createdAt === 'string'
            ? me.data.createdAt
            : new Date(me.data.createdAt).toISOString(),
      },
      token: stored.token,
      expiresAt: stored.expiresAt,
    }
    writeSession(session)
    return ok(session)
  }
}

export function getStoredAccessToken(): string | null {
  return readStoredSession()?.token ?? null
}

export function clearStoredSession(): void {
  writeSession(null)
}
