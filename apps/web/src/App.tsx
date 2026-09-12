import { Suspense, lazy, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from '@/app/providers/AuthProvider'
import { RealtimeProvider } from '@/app/providers/RealtimeProvider'
import { ServicesProvider } from '@/app/providers/ServicesProvider'
import { AppShell } from '@/app/layout/AppShell'
import { ProtectedRoute } from '@/app/routing/ProtectedRoute'
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { RegisterPage } from '@/pages/RegisterPage'
import { ErrorBoundary } from '@/shared/ui/ErrorBoundary'

const DevicesPage = lazy(async () => {
  const module = await import('@/pages/DevicesPage')
  return { default: module.DevicesPage }
})
const DeviceDetailPage = lazy(async () => {
  const module = await import('@/pages/DeviceDetailPage')
  return { default: module.DeviceDetailPage }
})
const DeviceWebhookPage = lazy(async () => {
  const module = await import('@/pages/DeviceWebhookPage')
  return { default: module.DeviceWebhookPage }
})
const AlertsPage = lazy(async () => {
  const module = await import('@/pages/AlertsPage')
  return { default: module.AlertsPage }
})
const SettingsPage = lazy(async () => {
  const module = await import('@/pages/SettingsPage')
  return { default: module.SettingsPage }
})
// Assistant route intentionally omitted until you ask to restore it.

function RouteFallback() {
  return (
    <div className="skeleton-block skeleton-block--page" role="status" aria-live="polite">
      <span className="sr-only">Loading page…</span>
      <div className="skeleton-row" />
      <div className="skeleton-row" />
      <div className="skeleton-row skeleton-row--tall" />
    </div>
  )
}

function LazyPage({ children }: { children: ReactNode }) {
  return <Suspense fallback={<RouteFallback />}>{children}</Suspense>
}

export default function App() {
  return (
    <ServicesProvider>
      <AuthProvider>
        <RealtimeProvider>
        <BrowserRouter>
          <a className="skip-link" href="#main-content">
            Skip to content
          </a>
          <ErrorBoundary title="Portal failed to render">
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route path="/register" element={<RegisterPage />} />

              <Route element={<ProtectedRoute />}>
                <Route element={<AppShell />}>
                  <Route
                    path="devices"
                    element={
                      <LazyPage>
                        <DevicesPage />
                      </LazyPage>
                    }
                  />
                  <Route
                    path="devices/:deviceId"
                    element={
                      <LazyPage>
                        <DeviceDetailPage />
                      </LazyPage>
                    }
                  />
                  <Route
                    path="devices/:deviceId/webhook"
                    element={
                      <LazyPage>
                        <DeviceWebhookPage />
                      </LazyPage>
                    }
                  />
                  <Route
                    path="alerts"
                    element={
                      <LazyPage>
                        <AlertsPage />
                      </LazyPage>
                    }
                  />
                  <Route
                    path="settings"
                    element={
                      <LazyPage>
                        <SettingsPage />
                      </LazyPage>
                    }
                  />
                </Route>
              </Route>

              <Route path="/404" element={<NotFoundPage />} />
              <Route path="*" element={<Navigate to="/404" replace />} />
            </Routes>
          </ErrorBoundary>
        </BrowserRouter>
        </RealtimeProvider>
      </AuthProvider>
    </ServicesProvider>
  )
}
