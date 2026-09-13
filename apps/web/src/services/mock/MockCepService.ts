import {
  AlertSeverity,
  CepMetric,
  CepOperator,
  fail,
  ok,
  type CepRule,
  type CepRuleCreateInput,
  type CepRulePatchInput,
  type ServiceResponse,
} from '@/domain/types'
import type { ICepService } from '@/services/interfaces'
import { delay } from '@/services/mock/data'

const mockRules: CepRule[] = [
  {
    id: 'rule-mock-cpu',
    name: 'CPU above threshold',
    metric: CepMetric.CpuPercent,
    operator: CepOperator.Gte,
    threshold: 90,
    severity: AlertSeverity.Critical,
    enabled: true,
    consecutiveEvals: 1,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  {
    id: 'rule-mock-mem',
    name: 'Memory above threshold',
    metric: CepMetric.MemoryPercent,
    operator: CepOperator.Gte,
    threshold: 90,
    severity: AlertSeverity.Warning,
    enabled: true,
    consecutiveEvals: 1,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
]

export class MockCepService implements ICepService {
  async listRules(): Promise<ServiceResponse<CepRule[]>> {
    await delay()
    return ok([...mockRules])
  }

  async createRule(
    input: CepRuleCreateInput,
  ): Promise<ServiceResponse<CepRule>> {
    await delay()
    const now = new Date().toISOString()
    const rule: CepRule = {
      id: `rule-mock-${Date.now().toString(16)}`,
      name: input.name.trim(),
      metric: input.metric,
      operator: input.operator ?? CepOperator.Gte,
      threshold: input.threshold,
      severity: input.severity ?? AlertSeverity.Warning,
      enabled: input.enabled ?? true,
      consecutiveEvals: input.consecutiveEvals ?? 1,
      createdAt: now,
      updatedAt: now,
    }
    mockRules.unshift(rule)
    return ok(rule)
  }

  async patchRule(
    ruleId: string,
    input: CepRulePatchInput,
  ): Promise<ServiceResponse<CepRule>> {
    await delay()
    const index = mockRules.findIndex((rule) => rule.id === ruleId)
    if (index < 0) {
      return fail('CEP_RULE_NOT_FOUND', `CEP rule "${ruleId}" was not found.`)
    }
    const updated: CepRule = {
      ...mockRules[index],
      ...input,
      name: input.name?.trim() ?? mockRules[index].name,
      updatedAt: new Date().toISOString(),
    }
    mockRules[index] = updated
    return ok(updated)
  }

  async deleteRule(
    ruleId: string,
  ): Promise<ServiceResponse<{ id: string; deleted: boolean }>> {
    await delay()
    const index = mockRules.findIndex((rule) => rule.id === ruleId)
    if (index < 0) {
      return fail('CEP_RULE_NOT_FOUND', `CEP rule "${ruleId}" was not found.`)
    }
    mockRules.splice(index, 1)
    return ok({ id: ruleId, deleted: true })
  }
}
