import type { AppServices } from '@/services/interfaces'
import { HttpAlertService, HttpUserService } from '@/services/http/HttpAlertService'
import { HttpAuthService } from '@/services/http/HttpAuthService'
import { HttpDeviceService } from '@/services/http/HttpDeviceService'
import { isApiModeEnabled } from '@/services/http/apiClient'
import { MockAlertService } from '@/services/mock/MockAlertService'
import { MockAuthService } from '@/services/mock/MockAuthService'
import { MockDeviceService } from '@/services/mock/MockDeviceService'
import { MockUserService } from '@/services/mock/MockUserService'

/** Composition root: mock by default; HTTP when VITE_USE_API=true. */
export function createMockServices(): AppServices {
  return {
    auth: new MockAuthService(),
    devices: new MockDeviceService(),
    alerts: new MockAlertService(),
    users: new MockUserService(),
  }
}

export function createHttpServices(): AppServices {
  return {
    auth: new HttpAuthService(),
    devices: new HttpDeviceService(),
    alerts: new HttpAlertService(),
    users: new HttpUserService(),
  }
}

export function createServices(): AppServices {
  return isApiModeEnabled() ? createHttpServices() : createMockServices()
}
