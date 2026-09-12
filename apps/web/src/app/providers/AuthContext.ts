import { createContext } from 'react'
import type {
  AuthSession,
  LoginCredentials,
  OtpRequestResult,
  PortalBranding,
  RegisterInput,
  RegisterPendingResult,
  ChangeEmailPendingResult,
  UpdateProfileInput,
  User,
  UserRole,
} from '@/domain/types'

export interface AuthContextValue {
  session: AuthSession | null
  isLoading: boolean
  isAuthenticated: boolean
  role: UserRole | null
  mustChangePassword: boolean
  branding: PortalBranding | null
  login: (credentials: LoginCredentials) => Promise<string | null>
  register: (
    input: RegisterInput,
  ) => Promise<{ error: string | null; result?: RegisterPendingResult }>
  verifyRegister: (email: string, code: string) => Promise<string | null>
  resendRegisterOtp: (
    email: string,
  ) => Promise<{ error: string | null; message?: string }>
  forgotPassword: (
    email: string,
  ) => Promise<{ error: string | null; message?: string }>
  requestOtp: (
    email: string,
  ) => Promise<{ error: string | null; result?: OtpRequestResult }>
  verifyOtp: (email: string, code: string) => Promise<string | null>
  updateProfile: (input: UpdateProfileInput) => Promise<string | null>
  changePassword: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<string | null>
  requestEmailChange: (
    newEmail: string,
  ) => Promise<{ error: string | null; result?: ChangeEmailPendingResult }>
  verifyEmailChange: (
    newEmail: string,
    code: string,
  ) => Promise<{ error: string | null; message?: string }>
  getBranding: () => Promise<{
    error: string | null
    branding?: PortalBranding
  }>
  updateBranding: (input: {
    portalName?: string
    logoDataUrl?: string | null
  }) => Promise<{ error: string | null; branding?: PortalBranding }>
  refreshSession: () => Promise<void>
  logout: () => Promise<void>
  hasRole: (...roles: UserRole[]) => boolean
  user: User | null
}

export const AuthContext = createContext<AuthContextValue | null>(null)
