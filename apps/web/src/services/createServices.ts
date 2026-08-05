import type { AppServices } from '@/services/interfaces'
import { MockAlertService } from '@/services/mock/MockAlertService'
import { MockAuthService } from '@/services/mock/MockAuthService'
import { MockDeviceService } from '@/services/mock/MockDeviceService'
import { MockUserService } from '@/services/mock/MockUserService'

/** Composition root: swap mock implementations for HTTP adapters in Part 2. */
export function createMockServices(): AppServices {
  return {
    auth: new MockAuthService(),
    devices: new MockDeviceService(),
    alerts: new MockAlertService(),
    users: new MockUserService(),
  }
}
