import {
  CommandStatus,
  fail,
  ok,
  type ServiceResponse,
} from '@/domain/types'
import type { IDeviceService } from '@/services/interfaces'
import type {
  Device,
  DeviceCommand,
  MetricSample,
  QueueCommandInput,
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
    input: QueueCommandInput,
  ): Promise<ServiceResponse<DeviceCommand>> {
    await delay()
    const exists = mockDevices.some((entry) => entry.id === deviceId)
    if (!exists) {
      return fail('DEVICE_NOT_FOUND', `Device "${deviceId}" was not found.`)
    }
    if (input.type === 'ota') {
      if (!input.otaVersion || !input.otaUrl || !input.otaSha256) {
        return fail(
          'COMMAND_UNSUPPORTED',
          'OTA requires otaVersion, otaUrl, and otaSha256.',
        )
      }
    }
    if (
      input.type === 'stop_process' ||
      input.type === 'suspend_process' ||
      input.type === 'resume_process' ||
      input.type === 'set_process_priority'
    ) {
      if (!input.processPid && !input.processName?.trim()) {
        return fail(
          'COMMAND_UNSUPPORTED',
          'Process commands require processPid and/or processName.',
        )
      }
    }
    if (input.type === 'set_process_priority' && !input.processPriority) {
      return fail(
        'COMMAND_UNSUPPORTED',
        'Set priority requires processPriority.',
      )
    }
    if (input.type === 'execute_shell' && !input.shellTarget?.trim()) {
      return fail('COMMAND_UNSUPPORTED', 'execute_shell requires shellTarget.')
    }
    if (input.type === 'start_process' && !input.processExecutable?.trim()) {
      return fail(
        'COMMAND_UNSUPPORTED',
        'start_process requires processExecutable.',
      )
    }
    if (input.type === 'free_cpu') {
      if (
        input.freeCpuThreshold == null ||
        input.freeCpuLimit == null ||
        !input.freeCpuAction
      ) {
        return fail(
          'COMMAND_UNSUPPORTED',
          'free_cpu requires freeCpuThreshold, freeCpuLimit, and freeCpuAction.',
        )
      }
    }
    const command: DeviceCommand = {
      id: `cmd-mock-${Date.now().toString(16)}`,
      deviceId,
      type: input.type,
      status: CommandStatus.Queued,
      requestedBy: 'user-admin',
      createdAt: new Date().toISOString(),
      note:
        input.note ??
        (input.type === 'ota'
          ? `Queued OTA ${input.otaVersion} in mock mode.`
          : 'Queued in mock mode (no live agent webhook).'),
    }
    mockCommands.unshift(command)
    return ok(command)
  }

  async deleteCommand(
    deviceId: string,
    commandId: string,
  ): Promise<ServiceResponse<{ commandId: string; deviceId: string }>> {
    await delay()
    const index = mockCommands.findIndex(
      (command) => command.id === commandId && command.deviceId === deviceId,
    )
    if (index < 0) {
      return fail(
        'COMMAND_NOT_FOUND',
        'That command was not found for this device.',
      )
    }
    mockCommands.splice(index, 1)
    return ok({ commandId, deviceId })
  }
}
