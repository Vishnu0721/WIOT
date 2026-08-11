import {
  CommandStatus,
  fail,
  ok,
  type ServiceResponse,
} from '@/domain/types'
import type { IDeviceService } from '@/services/interfaces'
import type {
  CommandType,
  Device,
  DeviceCommand,
  MetricSample,
  RunningApp,
} from '@/domain/types'
import {
  buildMockMetricHistory,
  delay,
  getMockRunningApps,
  mockDevices,
} from '@/services/mock/data'

const mockCommands: DeviceCommand[] = []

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

  async updateDevice(
    deviceId: string,
    name: string,
  ): Promise<ServiceResponse<Device>> {
    await delay()
    const index = mockDevices.findIndex((entry) => entry.id === deviceId)
    if (index < 0) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    const label = name.trim()
    if (!label) {
      return fail('VALIDATION_ERROR', 'Device name cannot be empty.')
    }
    const updated: Device = {
      ...mockDevices[index],
      name: label,
      hostname: label,
    }
    mockDevices[index] = updated
    return ok(updated)
  }

  async deleteDevice(
    deviceId: string,
  ): Promise<ServiceResponse<{ deviceId: string }>> {
    await delay()
    const index = mockDevices.findIndex((entry) => entry.id === deviceId)
    if (index < 0) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    mockDevices.splice(index, 1)
    return ok({ deviceId })
  }

  async listCommands(
    deviceId: string,
  ): Promise<ServiceResponse<DeviceCommand[]>> {
    await delay()
    const exists = mockDevices.some((entry) => entry.id === deviceId)
    if (!exists) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    return ok(mockCommands.filter((command) => command.deviceId === deviceId))
  }

  async queueCommand(
    deviceId: string,
    type: CommandType,
    note?: string,
  ): Promise<ServiceResponse<DeviceCommand>> {
    await delay()
    const exists = mockDevices.some((entry) => entry.id === deviceId)
    if (!exists) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    if (type !== 'restart') {
      return fail(
        'COMMAND_UNSUPPORTED',
        `Command type "${type}" is not deliverable in mock mode.`,
      )
    }
    const command: DeviceCommand = {
      id: `cmd-mock-${Date.now().toString(16)}`,
      deviceId,
      type,
      status: CommandStatus.Queued,
      requestedBy: 'user-admin',
      createdAt: new Date().toISOString(),
      note: note ?? 'Queued in mock mode (no live agent webhook).',
    }
    mockCommands.unshift(command)
    return ok(command)
  }
}
