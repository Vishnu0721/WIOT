import type {
  CepRule,
  CepRuleCreateInput,
  CepRulePatchInput,
  ServiceResponse,
} from '@/domain/types'
import type { ICepService } from '@/services/interfaces'
import { ApiClient } from '@/services/http/apiClient'
import { getStoredAccessToken } from '@/services/http/HttpAuthService'

export class HttpCepService implements ICepService {
  private readonly client: ApiClient

  constructor(client?: ApiClient) {
    this.client = client ?? new ApiClient(() => getStoredAccessToken())
  }

  listRules(): Promise<ServiceResponse<CepRule[]>> {
    return this.client.request<CepRule[]>('/api/v1/cep/rules')
  }

  createRule(input: CepRuleCreateInput): Promise<ServiceResponse<CepRule>> {
    return this.client.request<CepRule>('/api/v1/cep/rules', {
      method: 'POST',
      body: JSON.stringify(input),
    })
  }

  patchRule(
    ruleId: string,
    input: CepRulePatchInput,
  ): Promise<ServiceResponse<CepRule>> {
    return this.client.request<CepRule>(
      `/api/v1/cep/rules/${encodeURIComponent(ruleId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(input),
      },
    )
  }

  deleteRule(
    ruleId: string,
  ): Promise<ServiceResponse<{ id: string; deleted: boolean }>> {
    return this.client.request<{ id: string; deleted: boolean }>(
      `/api/v1/cep/rules/${encodeURIComponent(ruleId)}`,
      { method: 'DELETE' },
    )
  }
}
