import type { IDeviceService } from '@/services/interfaces'
import type { QueueCommandInput, ServiceResponse, DeviceCommand } from '@/domain/types'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { commandStatusLabel } from '@/shared/lib/commandStatus'

/** Shared send path used by DeviceCommands + list kebab — same API contract. */
export async function queueDeviceCommand(
  devices: IDeviceService,
  deviceId: string,
  input: QueueCommandInput,
  title: string,
): Promise<ServiceResponse<DeviceCommand> & { userMessage: string }> {
  const result = await devices.queueCommand(deviceId, input)
  invalidateResources('commands', 'device')

  if (!result.ok) {
    return { ...result, userMessage: result.error.message }
  }

  const status = commandStatusLabel(result.data.status)
  const note = result.data.note?.trim()
  const userMessage = note
    ? `“${title}” → ${status}. ${note}`
    : `“${title}” → ${status}. Waiting for agent…`

  return { ...result, userMessage }
}
