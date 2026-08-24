import type {
  Device,
  DeviceCommand,
  MetricSample,
  QueueCommandInput,
  RunningApp,
  ServiceResponse,
} from '@/domain/types'
import { ok } from '@/domain/types'
import type { IDeviceService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'
import {
  BrowserCacheKeys,
  browserCacheMeta,
  clearLegacyBrowserFleetCache,
  readBrowserLiveCache,
  writeBrowserCacheIfLive,
} from '@/services/http/browserCache'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'

let legacyCleared = false

function ensureLegacyCleared(): void {
  if (legacyCleared) return
  legacyCleared = true
  clearLegacyBrowserFleetCache()
}

function encodeDeviceId(deviceId: string): string {
  return encodeURIComponent(deviceId)
}

function clearDeviceBrowserCache(deviceId: string): void {
  try {
    window.localStorage.removeItem(`wiot.fleetCache.v1:${BrowserCacheKeys.devices}`)
    window.localStorage.removeItem(
      `wiot.fleetCache.v1:${BrowserCacheKeys.device(deviceId)}`,
    )
    window.localStorage.removeItem(`wiot.fleetCache.v1:${BrowserCacheKeys.alerts}`)
  } catch {
    // ignore
  }
}

function withLiveBrowserFallback<T>(
  key: string,
  result: ServiceResponse<T>,
): ServiceResponse<T> {
  ensureLegacyCleared()
  if (result.ok) {
    writeBrowserCacheIfLive(key, result.data, result.meta)
    return result
  }
  const cached = readBrowserLiveCache<T>(key)
  if (!cached) return result
  return ok(
    cached.data,
    browserCacheMeta(
      cached.savedAt,
      `${result.error.message} — showing last live browser snapshot.`,
    ),
  )
}

export class HttpDeviceService implements IDeviceService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  async listDevices(): Promise<ServiceResponse<Device[]>> {
    const result = await this.client.request<Device[]>('/api/v1/devices')
    return withLiveBrowserFallback(BrowserCacheKeys.devices, result)
  }

  async getDevice(deviceId: string): Promise<ServiceResponse<Device>> {
    const result = await this.client.request<Device>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}`,
    )
    const keyed = withLiveBrowserFallback(BrowserCacheKeys.device(deviceId), result)
    if (keyed.ok) return keyed

    if (!result.ok) {
      const list = readBrowserLiveCache<Device[]>(BrowserCacheKeys.devices)
      const match = list?.data.find((device) => device.id === deviceId)
      if (match && list) {
        return ok(
          match,
          browserCacheMeta(
            list.savedAt,
            `${result.error.message} — showing device from last live browser list.`,
          ),
        )
      }
    }
    return result
  }

  async getMetricHistory(
    deviceId: string,
    hours = 6,
  ): Promise<ServiceResponse<MetricSample[]>> {
    const query = new URLSearchParams({ hours: String(hours) })
    const result = await this.client.request<MetricSample[]>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/metrics?${query}`,
    )
    return withLiveBrowserFallback(
      BrowserCacheKeys.metrics(deviceId, hours),
      result,
    )
  }

  getRunningApps(deviceId: string): Promise<ServiceResponse<RunningApp[]>> {
    return this.client.request<RunningApp[]>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/apps`,
    )
  }

  async updateDevice(
    deviceId: string,
    name: string,
  ): Promise<ServiceResponse<Device>> {
    const result = await this.client.request<Device>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ name }),
      },
    )
    if (result.ok) {
      clearDeviceBrowserCache(deviceId)
    }
    return result
  }

  async deleteDevice(
    deviceId: string,
  ): Promise<ServiceResponse<{ deviceId: string }>> {
    const result = await this.client.request<{ deviceId: string }>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}`,
      { method: 'DELETE' },
    )
    if (result.ok) {
      clearDeviceBrowserCache(deviceId)
    }
    return result
  }

  listCommands(deviceId: string): Promise<ServiceResponse<DeviceCommand[]>> {
    return this.client.request<DeviceCommand[]>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/commands`,
    )
  }

  queueCommand(
    deviceId: string,
    input: QueueCommandInput,
  ): Promise<ServiceResponse<DeviceCommand>> {
    return this.client.request<DeviceCommand>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/commands`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      },
    )
  }

  async deleteCommand(
    deviceId: string,
    commandId: string,
  ): Promise<ServiceResponse<{ commandId: string; deviceId: string }>> {
    return this.client.request<{ commandId: string; deviceId: string }>(
      `/api/v1/devices/${encodeDeviceId(deviceId)}/commands/${encodeURIComponent(commandId)}`,
      { method: 'DELETE' },
    )
  }
}
