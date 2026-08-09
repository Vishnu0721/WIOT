import type {
  Device,
  MetricSample,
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
}
