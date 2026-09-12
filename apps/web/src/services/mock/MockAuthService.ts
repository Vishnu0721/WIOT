import {
  fail,
  ok,
  UserRole,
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
import { delay, MOCK_PASSWORDS, mockUsers } from '@/services/mock/data'

const SESSION_KEY = 'wiot.auth.session'
/** Mock OTP codes keyed by email (offline UI only). */
const mockOtpCodes = new Map<string, string>()
/** Mock forgot-password temps (offline UI / smoke only). */
const mockTempPasswords = new Map<string, string>()

/** Mock pending registrations awaiting email OTP. */
const mockPending = new Map<
  string,
  { displayName: string; role: User['role']; password: string }
>()
const mockRegisterCodes = new Map<string, string>()

/** Mock pending email-change requests (admin). */
const mockEmailChangePending = new Map<
  string,
  { currentEmail: string; newEmail: string }
>()
const mockEmailChangeCodes = new Map<string, string>()

/** Mutable copy of demo users for register / profile / password flows. */
const users: User[] = mockUsers.map((user) => ({ ...user }))
const passwords: Record<string, string> = { ...MOCK_PASSWORDS }

let branding: PortalBranding = {
  portalName: 'wIoT',
  logoDataUrl: null,
}

let deviceActionOverrides: DeviceActionOverrideDto[] = []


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

function sessionForUser(user: User): AuthSession {
  return {
    user: { ...user },
    token: `mock-token-${user.id}`,
    expiresAt: new Date(Date.now() + 8 * 60 * 60_000).toISOString(),
  }
}

function findUser(email: string): User | undefined {
  return users.find((entry) => entry.email === email.trim().toLowerCase())
}

export class MockAuthService implements IAuthService {
  async login(
    credentials: LoginCredentials,
  ): Promise<ServiceResponse<AuthSession>> {
    await delay()

    const email = credentials.email.trim().toLowerCase()
    const user = findUser(email)

    if (!user || credentials.password !== passwords[email]) {
      return fail('AUTH_INVALID', 'Invalid email or password.')
    }

    const session = sessionForUser(user)
    writeSession(session)
    return ok(session)
  }

  async register(
    input: RegisterInput,
  ): Promise<ServiceResponse<RegisterPendingResult>> {
    await delay()
    const email = input.email.trim().toLowerCase()
    if (findUser(email)) {
      return fail('EMAIL_IN_USE', 'An account with that email already exists.')
    }
    if (
      input.role === UserRole.Admin &&
      users.some((entry) => entry.role === UserRole.Admin)
    ) {
      return fail(
        'ADMIN_EXISTS',
        'This portal already has an admin. Register as Viewer, or ask the admin for access.',
      )
    }
    mockPending.set(email, {
      displayName: input.displayName.trim(),
      role: input.role,
      password: input.password,
    })
    mockRegisterCodes.set(email, '424242')
    return ok({
      sent: true,
      message: 'Check your email for a verification code to finish registration.',
      email,
      dryRun: true,
      expiresInSeconds: 600,
    })
  }

  async verifyRegister(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>> {
    await delay()
    const key = email.trim().toLowerCase()
    const pending = mockPending.get(key)
    const expected = mockRegisterCodes.get(key)
    if (!pending || !expected || code.trim() !== expected) {
      return fail('AUTH_INVALID', 'Invalid or expired verification code.')
    }
    mockPending.delete(key)
    mockRegisterCodes.delete(key)
    const user: User = {
      id: `user-${Date.now().toString(36)}`,
      email: key,
      displayName: pending.displayName,
      role: pending.role,
      createdAt: new Date().toISOString(),
      mustChangePassword: false,
    }
    users.push(user)
    passwords[key] = pending.password
    const session = sessionForUser(user)
    writeSession(session)
    return ok(session)
  }

  async resendRegisterOtp(
    email: string,
  ): Promise<ServiceResponse<RegisterPendingResult>> {
    await delay(100)
    const key = email.trim().toLowerCase()
    if (mockPending.has(key)) {
      mockRegisterCodes.set(key, '424242')
    }
    return ok({
      sent: true,
      message:
        'If a registration is pending for that email, a new code was sent.',
      email: key,
      dryRun: true,
      expiresInSeconds: 600,
    })
  }

  async forgotPassword(
    email: string,
  ): Promise<ServiceResponse<{ sent: boolean; message: string }>> {
    await delay(100)
    const key = email.trim().toLowerCase()
    const user = findUser(key)
    if (user) {
      const temp = `Temp-${Math.random().toString(36).slice(2, 10)}!`
      passwords[key] = temp
      user.mustChangePassword = true
      mockTempPasswords.set(key, temp)
    }
    return ok({
      sent: true,
      message:
        'If an account exists for that email, a temporary password was sent.',
    })
  }

  async requestOtp(email: string): Promise<ServiceResponse<OtpRequestResult>> {
    await delay(100)
    const key = email.trim().toLowerCase()
    const user = findUser(key)
    // Generic ack (same as API) — still issue a code for known users so verify works.
    if (user) {
      mockOtpCodes.set(key, '424242')
    }
    return ok({
      sent: true,
      message:
        'If an account exists for that email, a verification code was sent.',
      dryRun: true,
      expiresInSeconds: 600,
    })
  }

  async verifyOtp(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>> {
    await delay()
    const key = email.trim().toLowerCase()
    const user = findUser(key)
    const expected = mockOtpCodes.get(key)
    if (!user || !expected || code.trim() !== expected) {
      return fail('AUTH_INVALID', 'Invalid or expired verification code.')
    }
    mockOtpCodes.delete(key)
    const session = sessionForUser(user)
    writeSession(session)
    return ok(session)
  }

  async updateProfile(
    input: UpdateProfileInput,
  ): Promise<ServiceResponse<User>> {
    await delay()
    const stored = readStoredSession()
    if (!stored) return fail('AUTH_INVALID', 'Not signed in.')
    const user = users.find((entry) => entry.id === stored.user.id)
    if (!user) return fail('AUTH_INVALID', 'User not found.')
    const name = input.displayName.trim()
    if (!name) return fail('VALIDATION_ERROR', 'Display name is required.')
    if (typeof input.avatarDataUrl === 'string') {
      const avatar = input.avatarDataUrl.trim()
      if (avatar && !avatar.startsWith('data:image/')) {
        return fail(
          'VALIDATION_ERROR',
          'Profile photo must be a data:image/... URL.',
        )
      }
      if (avatar.length > 350_000) {
        return fail(
          'VALIDATION_ERROR',
          'Profile photo is too large (max ~250KB encoded).',
        )
      }
      user.avatarDataUrl = avatar || null
    } else if (input.avatarDataUrl === null) {
      user.avatarDataUrl = null
    }
    user.displayName = name
    writeSession(sessionForUser(user))
    return ok({ ...user })
  }

  async changePassword(
    currentPassword: string,
    newPassword: string,
  ): Promise<ServiceResponse<User>> {
    await delay()
    const stored = readStoredSession()
    if (!stored) return fail('AUTH_INVALID', 'Not signed in.')
    const user = users.find((entry) => entry.id === stored.user.id)
    if (!user) return fail('AUTH_INVALID', 'User not found.')
    const mustChange = Boolean(user.mustChangePassword)
    if (mustChange) {
      if (currentPassword && passwords[user.email] !== currentPassword) {
        return fail('AUTH_INVALID', 'Current password is incorrect.')
      }
    } else {
      if (!currentPassword) {
        return fail('VALIDATION_ERROR', 'Current password is required.')
      }
      if (passwords[user.email] !== currentPassword) {
        return fail('AUTH_INVALID', 'Current password is incorrect.')
      }
    }
    if (passwords[user.email] === newPassword) {
      return fail(
        'VALIDATION_ERROR',
        'New password must be different from the current password.',
      )
    }
    if (newPassword.length < 8) {
      return fail('VALIDATION_ERROR', 'New password must be at least 8 characters.')
    }
    passwords[user.email] = newPassword
    user.mustChangePassword = false
    writeSession(sessionForUser(user))
    return ok({ ...user })
  }

  async requestEmailChange(
    newEmail: string,
  ): Promise<ServiceResponse<ChangeEmailPendingResult>> {
    await delay()
    const stored = readStoredSession()
    if (!stored) return fail('AUTH_INVALID', 'Not signed in.')
    if (stored.user.role !== UserRole.Admin) {
      return fail('FORBIDDEN', 'Only the admin can change the portal email.')
    }
    const next = newEmail.trim().toLowerCase()
    const current = stored.user.email.trim().toLowerCase()
    if (!next || next === current) {
      return fail(
        'VALIDATION_ERROR',
        'New email must be different from the current email.',
      )
    }
    if (findUser(next)) {
      return fail(
        'EMAIL_IN_USE',
        'That email already belongs to another account.',
      )
    }
    mockEmailChangePending.set(stored.user.id, {
      currentEmail: current,
      newEmail: next,
    })
    mockEmailChangeCodes.set(next, '424242')
    return ok({
      sent: true,
      message: 'Check the new inbox for a verification code.',
      newEmail: next,
      dryRun: true,
      expiresInSeconds: 600,
    })
  }

  async verifyEmailChange(
    newEmail: string,
    code: string,
  ): Promise<ServiceResponse<ChangeEmailVerifyResult>> {
    await delay()
    const stored = readStoredSession()
    if (!stored) return fail('AUTH_INVALID', 'Not signed in.')
    if (stored.user.role !== UserRole.Admin) {
      return fail('FORBIDDEN', 'Only the admin can change the portal email.')
    }
    const next = newEmail.trim().toLowerCase()
    const pending = mockEmailChangePending.get(stored.user.id)
    const expected = mockEmailChangeCodes.get(next)
    if (
      !pending ||
      pending.newEmail !== next ||
      !expected ||
      code.trim() !== expected
    ) {
      return fail('AUTH_INVALID', 'Invalid or expired verification code.')
    }
    if (findUser(next)) {
      mockEmailChangePending.delete(stored.user.id)
      mockEmailChangeCodes.delete(next)
      return fail(
        'EMAIL_IN_USE',
        'That email already belongs to another account.',
      )
    }
    const user = users.find((entry) => entry.id === stored.user.id)
    if (!user) return fail('AUTH_INVALID', 'User not found.')
    const oldEmail = user.email
    const pwd = passwords[oldEmail]
    delete passwords[oldEmail]
    if (pwd) passwords[next] = pwd
    user.email = next
    mockEmailChangePending.delete(stored.user.id)
    mockEmailChangeCodes.delete(next)
    writeSession(null)
    return ok({
      email: next,
      loggedOut: true,
      message: 'Admin email updated. Sign in again with your new address.',
    })
  }

  async getBranding(): Promise<ServiceResponse<PortalBranding>> {
    await delay(40)
    return ok({ ...branding })
  }

  async updateBranding(input: {
    portalName?: string
    logoDataUrl?: string | null
  }): Promise<ServiceResponse<PortalBranding>> {
    await delay()
    if (input.portalName !== undefined) {
      branding = {
        ...branding,
        portalName: input.portalName.trim() || 'wIoT',
      }
    }
    if (input.logoDataUrl !== undefined) {
      branding = {
        ...branding,
        logoDataUrl: input.logoDataUrl,
      }
    }
    return ok({ ...branding })
  }

  async getDeviceActionOverrides(): Promise<
    ServiceResponse<DeviceActionOverridesPayload>
  > {
    await delay(40)
    return ok({
      overrides: deviceActionOverrides.map((row) => ({ ...row })),
      updatedAt: null,
    })
  }

  async updateDeviceActionOverrides(
    overrides: DeviceActionOverrideDto[],
  ): Promise<ServiceResponse<DeviceActionOverridesPayload>> {
    await delay()
    const byId = new Map<string, DeviceActionOverrideDto>()
    for (const row of overrides) {
      if (!row?.id) continue
      byId.set(row.id, { ...row })
    }
    deviceActionOverrides = [...byId.values()]
    return ok({
      overrides: deviceActionOverrides.map((row) => ({ ...row })),
      updatedAt: new Date().toISOString(),
    })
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
    const fresh = users.find((entry) => entry.id === stored.user.id)
    if (!fresh) {
      writeSession(null)
      return ok(null)
    }
    const session: AuthSession = { ...stored, user: { ...fresh } }
    writeSession(session)
    return ok(session)
  }
}

/** Test helper — mock OTP issued by requestOtp for known demo users. */
export function peekMockOtpCode(email: string): string | undefined {
  return mockOtpCodes.get(email.trim().toLowerCase())
}

/** Test helper — temp password from forgotPassword (mock dry-run). */
export function peekMockTempPassword(email: string): string | undefined {
  return mockTempPasswords.get(email.trim().toLowerCase())
}

/** Shared portal user list for mock User Directory + auth. */
export function listMockPortalUsers(): User[] {
  return users.map((user) => ({ ...user }))
}

/** Remove a mock portal user (and password entry) by id. */
export function removeMockPortalUser(userId: string): boolean {
  const index = users.findIndex((entry) => entry.id === userId)
  if (index < 0) return false
  const [removed] = users.splice(index, 1)
  if (removed) {
    delete passwords[removed.email]
  }
  return true
}
