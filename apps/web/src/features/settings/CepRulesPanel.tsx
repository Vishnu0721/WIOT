import { useState } from 'react'
import {
  AlertSeverity,
  CepMetric,
  CepOperator,
  type CepRule,
  type CepRuleCreateInput,
} from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { invalidateResources } from '@/shared/lib/resourceBus'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'

const METRIC_OPTIONS: { value: CepMetric; label: string }[] = [
  { value: CepMetric.CpuPercent, label: 'CPU %' },
  { value: CepMetric.MemoryPercent, label: 'Memory %' },
  { value: CepMetric.OfflineSeconds, label: 'Offline seconds' },
]

const OPERATOR_OPTIONS: { value: CepOperator; label: string }[] = [
  { value: CepOperator.Gte, label: '≥' },
  { value: CepOperator.Gt, label: '>' },
  { value: CepOperator.Lte, label: '≤' },
  { value: CepOperator.Lt, label: '<' },
  { value: CepOperator.Eq, label: '=' },
]

const SEVERITY_OPTIONS: AlertSeverity[] = [
  AlertSeverity.Info,
  AlertSeverity.Warning,
  AlertSeverity.Critical,
]

function metricLabel(metric: CepMetric): string {
  return METRIC_OPTIONS.find((item) => item.value === metric)?.label ?? metric
}

function operatorLabel(operator: CepOperator): string {
  return OPERATOR_OPTIONS.find((item) => item.value === operator)?.label ?? operator
}

const emptyForm: CepRuleCreateInput = {
  name: '',
  metric: CepMetric.CpuPercent,
  operator: CepOperator.Gte,
  threshold: 90,
  severity: AlertSeverity.Warning,
  enabled: true,
  consecutiveEvals: 1,
}

export function CepRulesPanel() {
  const { cep } = useServices()
  const query = useAsyncResource(() => cep.listRules(), [cep], {
    invalidateOn: ['cep'],
  })
  const [form, setForm] = useState<CepRuleCreateInput>(emptyForm)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  async function createRule() {
    const name = form.name.trim()
    if (!name) {
      setError('Rule name is required.')
      return
    }
    setCreating(true)
    setError(null)
    setMessage(null)
    const result = await cep.createRule({ ...form, name })
    setCreating(false)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    setForm(emptyForm)
    setMessage(`Created “${result.data.name}”.`)
    invalidateResources('cep', 'alerts')
  }

  async function patchRule(
    rule: CepRule,
    patch: Parameters<typeof cep.patchRule>[1],
  ) {
    setBusyId(rule.id)
    setError(null)
    setMessage(null)
    const result = await cep.patchRule(rule.id, patch)
    setBusyId(null)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    setMessage(`Updated “${result.data.name}”.`)
    invalidateResources('cep', 'alerts')
  }

  async function editThreshold(rule: CepRule) {
    const raw = window.prompt(`Threshold for “${rule.name}”`, String(rule.threshold))
    if (raw === null) return
    const threshold = Number(raw)
    if (!Number.isFinite(threshold)) {
      setError('Threshold must be a number.')
      return
    }
    await patchRule(rule, { threshold })
  }

  async function editConsecutive(rule: CepRule) {
    const raw = window.prompt(
      `Consecutive matching evals for “${rule.name}” (1–20)`,
      String(rule.consecutiveEvals),
    )
    if (raw === null) return
    const consecutiveEvals = Number.parseInt(raw, 10)
    if (!Number.isFinite(consecutiveEvals) || consecutiveEvals < 1 || consecutiveEvals > 20) {
      setError('Consecutive evals must be an integer from 1 to 20.')
      return
    }
    await patchRule(rule, { consecutiveEvals })
  }

  async function deleteRule(rule: CepRule) {
    const confirmed = window.confirm(
      `Delete CEP rule “${rule.name}”? This cannot be undone.`,
    )
    if (!confirmed) return
    setBusyId(rule.id)
    setError(null)
    setMessage(null)
    const result = await cep.deleteRule(rule.id)
    setBusyId(null)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    setMessage(`Deleted “${rule.name}”.`)
    invalidateResources('cep', 'alerts')
  }

  return (
    <section className="panel panel--settings">
      <div className="panel__header">
        <div>
          <p className="panel__eyebrow">Automation</p>
          <h2 className="panel__title">CEP alert rules</h2>
          <p className="panel__subtitle">
            Thresholds evaluated against live fleet vitals (CPU %, memory %,
            offline seconds). Changes apply on the next evaluator cycle.
          </p>
        </div>
      </div>

      {error ? (
        <div className="toast toast--danger" role="alert">
          {error}
        </div>
      ) : null}
      {message ? <div className="toast">{message}</div> : null}

      <AsyncBoundary
        isLoading={query.isLoading}
        error={query.error}
        data={query.data}
        isEmpty={query.data?.length === 0}
        emptyTitle="No CEP rules"
        emptyMessage="Create a rule below, or wait for Mongo defaults to seed."
        onRetry={query.reload}
        loadingLabel="Loading CEP rules…"
      >
        {(rules) => (
          <div className="list-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Condition</th>
                  <th>Severity</th>
                  <th>Streak</th>
                  <th>Enabled</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((rule) => (
                  <tr key={rule.id}>
                    <td>
                      <strong>{rule.name}</strong>
                    </td>
                    <td>
                      {metricLabel(rule.metric)} {operatorLabel(rule.operator)}{' '}
                      {rule.threshold}
                    </td>
                    <td>
                      <span className={`badge badge--sev-${rule.severity}`}>
                        {rule.severity}
                      </span>
                    </td>
                    <td>{rule.consecutiveEvals}</td>
                    <td>
                      <button
                        type="button"
                        className={`btn btn--sm ${rule.enabled ? 'btn--secondary' : 'btn--ghost'}`}
                        disabled={busyId === rule.id}
                        onClick={() =>
                          void patchRule(rule, { enabled: !rule.enabled })
                        }
                      >
                        {rule.enabled ? 'On' : 'Off'}
                      </button>
                    </td>
                    <td>
                      <div className="table__actions">
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          disabled={busyId === rule.id}
                          onClick={() => void editThreshold(rule)}
                        >
                          Threshold
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          disabled={busyId === rule.id}
                          onClick={() => void editConsecutive(rule)}
                        >
                          Streak
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          disabled={busyId === rule.id}
                          onClick={() => void deleteRule(rule)}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AsyncBoundary>

      <div className="cep-create">
        <h3 className="command-history__title">Add rule</h3>
        <div className="cep-create__grid">
          <label className="field">
            <span>Name</span>
            <input
              className="field__control"
              value={form.name}
              onChange={(event) =>
                setForm((prev) => ({ ...prev, name: event.target.value }))
              }
              placeholder="CPU above threshold"
            />
          </label>
          <label className="field">
            <span>Metric</span>
            <select
              className="field__control"
              value={form.metric}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  metric: event.target.value as CepMetric,
                }))
              }
            >
              {METRIC_OPTIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Operator</span>
            <select
              className="field__control"
              value={form.operator}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  operator: event.target.value as CepOperator,
                }))
              }
            >
              {OPERATOR_OPTIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Threshold</span>
            <input
              className="field__control"
              type="number"
              value={form.threshold}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  threshold: Number(event.target.value),
                }))
              }
            />
          </label>
          <label className="field">
            <span>Severity</span>
            <select
              className="field__control"
              value={form.severity}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  severity: event.target.value as AlertSeverity,
                }))
              }
            >
              {SEVERITY_OPTIONS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Consecutive evals</span>
            <input
              className="field__control"
              type="number"
              min={1}
              max={20}
              value={form.consecutiveEvals ?? 1}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  consecutiveEvals: Number.parseInt(event.target.value, 10) || 1,
                }))
              }
            />
          </label>
        </div>
        <button
          type="button"
          className="btn btn--primary btn--sm"
          disabled={creating}
          onClick={() => void createRule()}
        >
          {creating ? 'Creating…' : 'Create rule'}
        </button>
      </div>
    </section>
  )
}
