import {
  fail,
  ok,
  type AuthSession,
  type LoginCredentials,
  type ServiceResponse,
} from '@/domain/types'
import type { IAuthService } from '@/services/interfaces'
import { delay, MOCK_PASSWORDS, mockUsers } from '@/services/mock/data'

const SESSION_KEY = 'wiot.auth.session'

/** In-memory fallback when localStorage is unavailable (SSR / Node smoke). */
const memoryStore = new Map<string, string>()

function storageGet(key: string): string | null {
  try {
    if (typeof localStorage !== 'undefined') {
      return localStorage.getItem(key)
    }
  } catch {
    /* ignore quota / access errors */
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
    /* fall through to memory */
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

export class MockAuthService implements IAuthService {
  async login(
    credentials: LoginCredentials,
  ): Promise<ServiceResponse<AuthSession>> {
    await delay()

    const email = credentials.email.trim().toLowerCase()
    const user = mockUsers.find((entry) => entry.email === email)

    if (!user || credentials.password !== MOCK_PASSWORDS[email]) {
      return fail('AUTH_INVALID', 'Invalid email or password.')
    }

    const session: AuthSession = {
      user,
      token: `mock-token-${user.id}`,
      expiresAt: new Date(Date.now() + 8 * 60 * 60_000).toISOString(),
    }

    writeSession(session)
    return ok(session)
  }

  async logout(): Promise<ServiceResponse<void>> {
    await delay(120)
    writeSession(null)
    return ok(undefined)
  }

  async getSession(): Promise<ServiceResponse<AuthSession | null>> {
    await delay(80)
    const stored = readStoredSession()
    if (!stored) return ok(null)
    const fresh = mockUsers.find((entry) => entry.id === stored.user.id)
    if (!fresh) {
      writeSession(null)
      return ok(null)
    }
    const session: AuthSession = { ...stored, user: fresh }
    writeSession(session)
    return ok(session)
  }
}
