import { fail, ok, type ServiceResponse } from '@/domain/types'
import type { IDeviceService } from '@/services/interfaces'
import type { Device, MetricSample, RunningApp } from '@/domain/types'
import {
  buildMockMetricHistory,
  delay,
  getMockRunningApps,
  mockDevices,
} from '@/services/mock/data'

export class MockDeviceService implements IDeviceService {
  async listDevices(): Promise<ServiceResponse<Device[]>> {
    await delay()
    return ok([...mockDevices])
  }

  async getDevice(deviceId: string): Promise<ServiceResponse<Device>> {
    await delay()
    const device = mockDevices.find((entry) => entry.id === deviceId)
    if (!device) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    return ok(device)
  }

  async getMetricHistory(
    deviceId: string,
    hours = 6,
  ): Promise<ServiceResponse<MetricSample[]>> {
    await delay()
    const device = mockDevices.find((entry) => entry.id === deviceId)
    if (!device) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    return ok(buildMockMetricHistory(device, hours))
  }

  async getRunningApps(
    deviceId: string,
  ): Promise<ServiceResponse<RunningApp[]>> {
    await delay()
    const exists = mockDevices.some((entry) => entry.id === deviceId)
    if (!exists) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    return ok(getMockRunningApps(deviceId))
  }
}
