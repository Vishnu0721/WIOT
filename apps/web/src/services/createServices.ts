import type { AppServices } from '@/services/interfaces'
import { HttpAlertService, HttpUserService } from '@/services/http/HttpAlertService'
import { HttpAssistantService } from '@/services/http/HttpAssistantService'
import { HttpAuthService } from '@/services/http/HttpAuthService'
import { HttpCepService } from '@/services/http/HttpCepService'
import { HttpDeviceService } from '@/services/http/HttpDeviceService'
import { ApiClient, isApiModeEnabled } from '@/services/http/apiClient'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'
import { MockAlertService } from '@/services/mock/MockAlertService'
import { MockAssistantService } from '@/services/mock/MockAssistantService'
import { MockAuthService } from '@/services/mock/MockAuthService'
import { MockCepService } from '@/services/mock/MockCepService'
import { MockDeviceService } from '@/services/mock/MockDeviceService'
import { MockUserService } from '@/services/mock/MockUserService'

/** Composition root: HTTP/API by default; mock only when VITE_USE_API=false. */
export function createMockServices(): AppServices {
  const devices = new MockDeviceService()
  const alerts = new MockAlertService()
  return {
    auth: new MockAuthService(),
    devices,
    alerts,
    users: new MockUserService(),
    cep: new MockCepService(),
    assistant: new MockAssistantService(devices, alerts),
  }
}

export function createHttpServices(): AppServices {
  const client = new ApiClient(() => getStoredAccessToken())
  return {
    auth: new HttpAuthService(client),
    devices: new HttpDeviceService(client),
    alerts: new HttpAlertService(client),
    users: new HttpUserService(client),
    cep: new HttpCepService(client),
    assistant: new HttpAssistantService(client),
  }
}

export function createServices(): AppServices {
  return isApiModeEnabled() ? createHttpServices() : createMockServices()
}
