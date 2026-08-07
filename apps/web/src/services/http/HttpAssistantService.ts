import type { AssistantChatReply, ServiceResponse } from '@/domain/types'
import type { IAssistantService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'

export class HttpAssistantService implements IAssistantService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  chat(message: string): Promise<ServiceResponse<AssistantChatReply>> {
    return this.client.request<AssistantChatReply>('/api/v1/assistant/chat', {
      method: 'POST',
      body: JSON.stringify({ message }),
    })
  }
}
