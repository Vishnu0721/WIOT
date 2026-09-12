import type { Alert, ServiceResponse, User } from '@/domain/types'
import { ok } from '@/domain/types'
import type { IAlertService, IUserService } from '@/services/interfaces'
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

export class HttpAlertService implements IAlertService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  async listAlerts(): Promise<ServiceResponse<Alert[]>> {
    ensureLegacyCleared()
    const result = await this.client.request<Alert[]>('/api/v1/alerts')
    if (result.ok) {
      writeBrowserCacheIfLive(BrowserCacheKeys.alerts, result.data, result.meta)
      return result
    }
    const cached = readBrowserLiveCache<Alert[]>(BrowserCacheKeys.alerts)
    if (!cached) return result
    return ok(
      cached.data,
      browserCacheMeta(
        cached.savedAt,
        `${result.error.message} — showing last live browser alerts snapshot.`,
      ),
    )
  }

  acknowledgeAlert(alertId: string): Promise<ServiceResponse<Alert>> {
    return this.client.request<Alert>(
      `/api/v1/alerts/${encodeURIComponent(alertId)}/acknowledge`,
      { method: 'POST' },
    )
  }
}

export class HttpUserService implements IUserService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  listUsers(): Promise<ServiceResponse<User[]>> {
    return this.client.request<User[]>('/api/v1/users')
  }

  deleteUser(
    userId: string,
  ): Promise<ServiceResponse<{ id: string; email: string; deleted: boolean }>> {
    return this.client.request<{ id: string; email: string; deleted: boolean }>(
      `/api/v1/users/${encodeURIComponent(userId)}`,
      { method: 'DELETE' },
    )
  }
}
