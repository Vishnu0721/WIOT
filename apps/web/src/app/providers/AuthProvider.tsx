import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type {
  AuthSession,
  LoginCredentials,
  PortalBranding,
  RegisterInput,
  UpdateProfileInput,
  UserRole,
} from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { AuthContext, type AuthContextValue } from '@/app/providers/AuthContext'
import { onUnauthorized } from '@/services/http/apiClient'
import { clearStoredSession } from '@/services/http/HttpAuthService'

interface AuthProviderProps {
  children: ReactNode
}

export function AuthProvider({ children }: AuthProviderProps) {
  const { auth } = useServices()
  const [session, setSession] = useState<AuthSession | null>(null)
  const [branding, setBranding] = useState<PortalBranding | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    let cancelled = false

    async function hydrate() {
      setIsLoading(true)
      const [sessionResult, brandingResult] = await Promise.all([
        auth.getSession(),
        auth.getBranding(),
      ])
      if (cancelled) return

      if (sessionResult.ok) {
        setSession(sessionResult.data)
      } else {
        setSession(null)
      }
      if (brandingResult.ok) {
        setBranding(brandingResult.data)
      }
      setIsLoading(false)
    }

    void hydrate()

    return () => {
      cancelled = true
    }
  }, [auth])

  useEffect(() => {
    return onUnauthorized(() => {
      clearStoredSession()
      setSession(null)
    })
  }, [])

  const login = useCallback(
    async (credentials: LoginCredentials) => {
      const result = await auth.login(credentials)
      if (!result.ok) {
        return result.error.message
      }
      setSession(result.data)
      return null
    },
    [auth],
  )

  const register = useCallback(
    async (input: RegisterInput) => {
      const result = await auth.register(input)
      if (!result.ok) {
        return { error: result.error.message }
      }
      return { error: null, result: result.data }
    },
    [auth],
  )

  const verifyRegister = useCallback(
    async (email: string, code: string) => {
      const result = await auth.verifyRegister(email, code)
      if (!result.ok) {
        return result.error.message
      }
      setSession(result.data)
      return null
    },
    [auth],
  )

  const resendRegisterOtp = useCallback(
    async (email: string) => {
      const result = await auth.resendRegisterOtp(email)
      if (!result.ok) {
        return { error: result.error.message }
      }
      return { error: null, message: result.data.message }
    },
    [auth],
  )

  const forgotPassword = useCallback(
    async (email: string) => {
      const result = await auth.forgotPassword(email)
      if (!result.ok) {
        return { error: result.error.message }
      }
      return { error: null, message: result.data.message }
    },
    [auth],
  )

  const requestOtp = useCallback(
    async (email: string) => {
      const result = await auth.requestOtp(email)
      if (!result.ok) {
        return { error: result.error.message }
      }
      return { error: null, result: result.data }
    },
    [auth],
  )

  const verifyOtp = useCallback(
    async (email: string, code: string) => {
      const result = await auth.verifyOtp(email, code)
      if (!result.ok) {
        return result.error.message
      }
      setSession(result.data)
      return null
    },
    [auth],
  )

  const updateProfile = useCallback(
    async (input: UpdateProfileInput) => {
      const result = await auth.updateProfile(input)
      if (!result.ok) {
        return result.error.message
      }
      setSession((prev) =>
        prev ? { ...prev, user: result.data } : prev,
      )
      return null
    },
    [auth],
  )

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const result = await auth.changePassword(currentPassword, newPassword)
      if (!result.ok) {
        return result.error.message
      }
      setSession((prev) =>
        prev ? { ...prev, user: result.data } : prev,
      )
      return null
    },
    [auth],
  )

  const requestEmailChange = useCallback(
    async (newEmail: string) => {
      const result = await auth.requestEmailChange(newEmail)
      if (!result.ok) {
        return { error: result.error.message }
      }
      return { error: null, result: result.data }
    },
    [auth],
  )

  const verifyEmailChange = useCallback(
    async (newEmail: string, code: string) => {
      const result = await auth.verifyEmailChange(newEmail, code)
      if (!result.ok) {
        return { error: result.error.message }
      }
      // Safer: drop local session so the admin must sign in on the new address.
      await auth.logout()
      setSession(null)
      return { error: null, message: result.data.message }
    },
    [auth],
  )

  const getBranding = useCallback(async () => {
    const result = await auth.getBranding()
    if (!result.ok) {
      return { error: result.error.message }
    }
    setBranding(result.data)
    return { error: null, branding: result.data }
  }, [auth])

  const updateBranding = useCallback(
    async (input: {
      portalName?: string
      logoDataUrl?: string | null
    }) => {
      const result = await auth.updateBranding(input)
      if (!result.ok) {
        return { error: result.error.message }
      }
      setBranding(result.data)
      return { error: null, branding: result.data }
    },
    [auth],
  )

  const refreshSession = useCallback(async () => {
    const result = await auth.getSession()
    if (result.ok) {
      setSession(result.data)
    }
  }, [auth])

  const logout = useCallback(async () => {
    await auth.logout()
    setSession(null)
  }, [auth])

  const hasRole = useCallback(
    (...roles: UserRole[]) => {
      if (!session) return false
      return roles.includes(session.user.role)
    },
    [session],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      isLoading,
      isAuthenticated: Boolean(session),
      role: session?.user.role ?? null,
      mustChangePassword: Boolean(session?.user.mustChangePassword),
      user: session?.user ?? null,
      branding,
      login,
      register,
      verifyRegister,
      resendRegisterOtp,
      forgotPassword,
      requestOtp,
      verifyOtp,
      updateProfile,
      changePassword,
      requestEmailChange,
      verifyEmailChange,
      getBranding,
      updateBranding,
      refreshSession,
      logout,
      hasRole,
    }),
    [
      session,
      branding,
      isLoading,
      login,
      register,
      verifyRegister,
      resendRegisterOtp,
      forgotPassword,
      requestOtp,
      verifyOtp,
      updateProfile,
      changePassword,
      requestEmailChange,
      verifyEmailChange,
      getBranding,
      updateBranding,
      refreshSession,
      logout,
      hasRole,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
