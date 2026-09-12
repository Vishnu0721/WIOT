import type { ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '@/app/providers/useAuth'
import { UserRole } from '@/domain/types'

export function ProtectedRoute() {
  const { isAuthenticated, isLoading, mustChangePassword } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="state-block" role="status">
        Loading session…
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  if (
    mustChangePassword &&
    location.pathname !== '/settings' &&
    !location.pathname.startsWith('/settings/')
  ) {
    return <Navigate to="/settings" replace />
  }

  return <Outlet />
}

interface RoleGateProps {
  roles: UserRole[]
  children: ReactNode
  fallback?: ReactNode
}

export function RoleGate({ roles, children, fallback = null }: RoleGateProps) {
  const { hasRole } = useAuth()
  if (!hasRole(...roles)) {
    return <>{fallback}</>
  }
  return <>{children}</>
}

export { UserRole }
