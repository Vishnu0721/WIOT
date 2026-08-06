import type { Alert, ServiceResponse, User } from '@/domain/types'
import type { IAlertService, IUserService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'

export class HttpAlertService implements IAlertService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  listAlerts(): Promise<ServiceResponse<Alert[]>> {
    return this.client.request<Alert[]>('/api/v1/alerts')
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
}
