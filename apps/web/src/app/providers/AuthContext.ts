import { createContext } from 'react'
import type { AuthSession, LoginCredentials, UserRole } from '@/domain/types'

export interface AuthContextValue {
  session: AuthSession | null
  isLoading: boolean
  isAuthenticated: boolean
  role: UserRole | null
  login: (credentials: LoginCredentials) => Promise<string | null>
  logout: () => Promise<void>
  hasRole: (...roles: UserRole[]) => boolean
}

export const AuthContext = createContext<AuthContextValue | null>(null)
