import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type { AuthSession, LoginCredentials, UserRole } from '@/domain/types'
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
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    let cancelled = false

    async function hydrate() {
      setIsLoading(true)
      const result = await auth.getSession()
      if (cancelled) return

      if (result.ok) {
        setSession(result.data)
      } else {
        setSession(null)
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
      login,
      logout,
      hasRole,
    }),
    [session, isLoading, login, logout, hasRole],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
