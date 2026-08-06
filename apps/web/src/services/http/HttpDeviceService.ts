import type {
  Device,
  MetricSample,
  RunningApp,
  ServiceResponse,
} from '@/domain/types'
import type { IDeviceService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'

function encodeDeviceId(deviceId: string): string {
  return encodeURIComponent(deviceId)
}

export class HttpDeviceService implements IDeviceService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  listDevices(): Promise<ServiceResponse<Device[]>> {
    return this.client.request<Device[]>('/api/v1/devices')
  }

  getDevice(deviceId: string): Promise<ServiceResponse<Device>> {
    return this.client.request<Device>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}`,
    )
  }

  getMetricHistory(
    deviceId: string,
    hours = 6,
  ): Promise<ServiceResponse<MetricSample[]>> {
    const query = new URLSearchParams({ hours: String(hours) })
    return this.client.request<MetricSample[]>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/metrics?${query}`,
    )
  }

  getRunningApps(deviceId: string): Promise<ServiceResponse<RunningApp[]>> {
    return this.client.request<RunningApp[]>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/apps`,
    )
  }
}
