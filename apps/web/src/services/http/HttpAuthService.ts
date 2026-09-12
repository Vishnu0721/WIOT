import {
  fail,
  ok,
  type AuthSession,
  type ChangeEmailPendingResult,
  type ChangeEmailVerifyResult,
  type LoginCredentials,
  type OtpRequestResult,
  type PortalBranding,
  type DeviceActionOverrideDto,
  type DeviceActionOverridesPayload,
  type RegisterInput,
  type RegisterPendingResult,
  type ServiceResponse,
  type UpdateProfileInput,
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

function normalizeUser(raw: User): User {
  return {
    ...raw,
    createdAt:
      typeof raw.createdAt === 'string'
        ? raw.createdAt
        : new Date(raw.createdAt).toISOString(),
    mustChangePassword: Boolean(raw.mustChangePassword),
    avatarDataUrl: raw.avatarDataUrl ?? null,
  }
}

function normalizeSession(raw: AuthSession): AuthSession {
  return {
    ...raw,
    expiresAt:
      typeof raw.expiresAt === 'string'
        ? raw.expiresAt
        : new Date(raw.expiresAt).toISOString(),
    user: normalizeUser(raw.user),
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

  async register(
    input: RegisterInput,
  ): Promise<ServiceResponse<RegisterPendingResult>> {
    const result = await this.client.request<{
      sent: boolean
      message: string
      email: string
      dryRun?: boolean
      expiresInSeconds?: number
    }>('/api/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        email: input.email.trim().toLowerCase(),
        password: input.password,
        displayName: input.displayName.trim(),
        role: input.role,
      }),
    })
    if (!result.ok) return result
    return ok({
      sent: Boolean(result.data.sent),
      message:
        result.data.message ||
        'Check your email for a verification code to finish registration.',
      email: String(result.data.email || input.email).trim().toLowerCase(),
      dryRun: Boolean(result.data.dryRun),
      expiresInSeconds: result.data.expiresInSeconds ?? 600,
    })
  }

  async verifyRegister(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>> {
    const result = await this.client.request<AuthSession>(
      '/api/v1/auth/register/verify',
      {
        method: 'POST',
        body: JSON.stringify({
          email: email.trim().toLowerCase(),
          code: code.trim(),
        }),
      },
    )
    if (!result.ok) return result
    const session = normalizeSession(result.data)
    writeSession(session)
    return ok(session)
  }

  async resendRegisterOtp(
    email: string,
  ): Promise<ServiceResponse<RegisterPendingResult>> {
    const result = await this.client.request<{
      sent: boolean
      message: string
      email: string
      dryRun?: boolean
      expiresInSeconds?: number
    }>('/api/v1/auth/register/resend', {
      method: 'POST',
      body: JSON.stringify({ email: email.trim().toLowerCase() }),
    })
    if (!result.ok) return result
    return ok({
      sent: Boolean(result.data.sent),
      message:
        result.data.message ||
        'If a registration is pending for that email, a new code was sent.',
      email: String(result.data.email || email).trim().toLowerCase(),
      dryRun: Boolean(result.data.dryRun),
      expiresInSeconds: result.data.expiresInSeconds ?? 600,
    })
  }

  async forgotPassword(
    email: string,
  ): Promise<ServiceResponse<{ sent: boolean; message: string }>> {
    const result = await this.client.request<{
      sent: boolean
      message: string
    }>('/api/v1/auth/forgot-password', {
      method: 'POST',
      body: JSON.stringify({ email: email.trim().toLowerCase() }),
    })
    if (!result.ok) return result
    return ok({
      sent: Boolean(result.data.sent),
      message:
        result.data.message ||
        'If an account exists for that email, a temporary password was sent.',
    })
  }

  async updateProfile(
    input: UpdateProfileInput,
  ): Promise<ServiceResponse<User>> {
    const body: Record<string, unknown> = {
      displayName: input.displayName.trim(),
    }
    if (input.avatarDataUrl === null) {
      body.clearAvatar = true
    } else if (typeof input.avatarDataUrl === 'string') {
      body.avatarDataUrl = input.avatarDataUrl
    }
    const result = await this.client.request<User>('/api/v1/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
    if (!result.ok) return result
    const user = normalizeUser(result.data)
    const stored = readStoredSession()
    if (stored) {
      writeSession({ ...stored, user })
    }
    return ok(user)
  }

  async changePassword(
    currentPassword: string,
    newPassword: string,
  ): Promise<ServiceResponse<User>> {
    const result = await this.client.request<User>('/api/v1/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ currentPassword, newPassword }),
    })
    if (!result.ok) return result
    const user = normalizeUser(result.data)
    const stored = readStoredSession()
    if (stored) {
      writeSession({ ...stored, user })
    }
    return ok(user)
  }

  async requestEmailChange(
    newEmail: string,
  ): Promise<ServiceResponse<ChangeEmailPendingResult>> {
    const result = await this.client.request<{
      sent: boolean
      message: string
      newEmail: string
      dryRun?: boolean
      expiresInSeconds?: number
    }>('/api/v1/auth/change-email/request', {
      method: 'POST',
      body: JSON.stringify({ newEmail: newEmail.trim().toLowerCase() }),
    })
    if (!result.ok) return result
    return ok({
      sent: Boolean(result.data.sent),
      message:
        result.data.message ||
        'Check the new inbox for a verification code.',
      newEmail: result.data.newEmail,
      dryRun: Boolean(result.data.dryRun),
      expiresInSeconds: result.data.expiresInSeconds ?? 600,
    })
  }

  async verifyEmailChange(
    newEmail: string,
    code: string,
  ): Promise<ServiceResponse<ChangeEmailVerifyResult>> {
    const result = await this.client.request<{
      email: string
      loggedOut?: boolean
      message?: string
    }>('/api/v1/auth/change-email/verify', {
      method: 'POST',
      body: JSON.stringify({
        newEmail: newEmail.trim().toLowerCase(),
        code: code.trim(),
      }),
    })
    if (!result.ok) return result
    clearStoredSession()
    return ok({
      email: result.data.email,
      loggedOut: result.data.loggedOut !== false,
      message:
        result.data.message ||
        'Admin email updated. Sign in again with your new address.',
    })
  }

  async getBranding(): Promise<ServiceResponse<PortalBranding>> {
    const result = await this.client.request<PortalBranding>(
      '/api/v1/portal/branding',
    )
    if (!result.ok) return result
    return ok({
      portalName: result.data.portalName || 'wIoT',
      logoDataUrl: result.data.logoDataUrl ?? null,
    })
  }

  async updateBranding(input: {
    portalName?: string
    logoDataUrl?: string | null
  }): Promise<ServiceResponse<PortalBranding>> {
    const body: Record<string, string | null> = {}
    if (input.portalName !== undefined) body.portalName = input.portalName
    if (input.logoDataUrl !== undefined) {
      body.logoDataUrl = input.logoDataUrl === null ? '' : input.logoDataUrl
    }
    const result = await this.client.request<PortalBranding>(
      '/api/v1/portal/branding',
      {
        method: 'PATCH',
        body: JSON.stringify(body),
      },
    )
    if (!result.ok) return result
    return ok({
      portalName: result.data.portalName || 'wIoT',
      logoDataUrl: result.data.logoDataUrl ?? null,
    })
  }

  async getDeviceActionOverrides(): Promise<
    ServiceResponse<DeviceActionOverridesPayload>
  > {
    const result = await this.client.request<DeviceActionOverridesPayload>(
      '/api/v1/portal/device-actions',
    )
    if (!result.ok) return result
    return ok({
      overrides: Array.isArray(result.data.overrides)
        ? result.data.overrides
        : [],
      updatedAt: result.data.updatedAt ?? null,
    })
  }

  async updateDeviceActionOverrides(
    overrides: DeviceActionOverrideDto[],
  ): Promise<ServiceResponse<DeviceActionOverridesPayload>> {
    const result = await this.client.request<DeviceActionOverridesPayload>(
      '/api/v1/portal/device-actions',
      {
        method: 'PUT',
        body: JSON.stringify({ overrides }),
      },
    )
    if (!result.ok) return result
    return ok({
      overrides: Array.isArray(result.data.overrides)
        ? result.data.overrides
        : [],
      updatedAt: result.data.updatedAt ?? null,
    })
  }

  async requestOtp(email: string): Promise<ServiceResponse<OtpRequestResult>> {
    const result = await this.client.request<{
      sent: boolean
      message: string
      dryRun?: boolean
      expiresInSeconds?: number
    }>('/api/v1/auth/otp/request', {
      method: 'POST',
      body: JSON.stringify({ email: email.trim().toLowerCase() }),
    })
    if (!result.ok) return result
    return ok({
      sent: Boolean(result.data.sent),
      message:
        result.data.message ||
        'If an account exists for that email, a verification code was sent.',
      dryRun: Boolean(result.data.dryRun),
      expiresInSeconds: result.data.expiresInSeconds ?? 600,
    })
  }

  async verifyOtp(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>> {
    const result = await this.client.request<AuthSession>(
      '/api/v1/auth/otp/verify',
      {
        method: 'POST',
        body: JSON.stringify({
          email: email.trim().toLowerCase(),
          code: code.trim(),
        }),
      },
    )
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
      user: normalizeUser(me.data),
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
