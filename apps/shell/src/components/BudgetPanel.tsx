import { useEffect, useState, type FormEvent } from 'react'
import { CircleHelp, Wallet } from 'lucide-react'
import { Button } from './ui/button'
import { useDaimonStore } from '../store/useDaimonStore'
import { formatCurrency } from '../lib/utils'

export function BudgetPanel() {
  const budget = useDaimonStore((state) => state.budget)
  const objectives = useDaimonStore((state) => state.objectives)
  const objectiveBudget = useDaimonStore((state) => state.objectiveBudget)
  const latestEstimate = useDaimonStore((state) => state.latestEstimate)
  const latestPlan = useDaimonStore((state) => state.latestPlan)
  const updateBudgetSettings = useDaimonStore((state) => state.updateBudgetSettings)
  const updateObjectiveLimit = useDaimonStore((state) => state.updateObjectiveLimit)
  const selectObjectiveBudget = useDaimonStore((state) => state.selectObjectiveBudget)
  const [defaultLimit, setDefaultLimit] = useState(String(budget.defaultObjectiveLimitUsd))
  const [dailyLimit, setDailyLimit] = useState(String(budget.dailyLimitUsd))
  const [objectiveLimit, setObjectiveLimit] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    setDefaultLimit(String(budget.defaultObjectiveLimitUsd))
    setDailyLimit(String(budget.dailyLimitUsd))
  }, [budget.defaultObjectiveLimitUsd, budget.dailyLimitUsd])

  useEffect(() => {
    if (!selectedId && objectives[0]) setSelectedId(objectives[0].id)
    if (selectedId && objectives.some((item) => item.id === selectedId)) void selectObjectiveBudget(selectedId)
  }, [objectives, selectedId, selectObjectiveBudget])

  useEffect(() => {
    if (objectiveBudget?.objectiveId === selectedId) setObjectiveLimit(String(objectiveBudget.limitUsd))
  }, [objectiveBudget, selectedId])

  async function saveGlobal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      await updateBudgetSettings(Number(defaultLimit), Number(dailyLimit))
      setMessage('Limites padrão e diário salvos.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Não foi possível salvar os limites.')
    } finally {
      setSaving(false)
    }
  }

  async function saveObjective(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedId) return
    setSaving(true)
    setMessage(null)
    try {
      await updateObjectiveLimit(selectedId, Number(objectiveLimit))
      setMessage('Limite específico salvo.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Não foi possível salvar o limite do objetivo.')
    } finally {
      setSaving(false)
    }
  }

  const dailyPercent = budget.dailyLimitUsd > 0
    ? Math.min(100, ((budget.dailySpentUsd + budget.dailyReservedUsd) / budget.dailyLimitUsd) * 100)
    : 0

  return (
    <div className="budget-content">
      <div className="budget-live-totals">
        <div><span>Gasto real hoje · UTC</span><strong>{formatCurrency(budget.dailySpentUsd)}</strong></div>
        <div><span>Teto diário</span><strong>{formatCurrency(budget.dailyLimitUsd)}</strong></div>
        <div><span>Reservado em execução</span><strong>{formatCurrency(budget.dailyReservedUsd)}</strong></div>
      </div>
      <div className="budget-meter" role="meter" aria-label="Gasto real e reservado no dia" aria-valuemin={0} aria-valuemax={budget.dailyLimitUsd} aria-valuenow={budget.dailySpentUsd + budget.dailyReservedUsd}>
        <span style={{ width: `${dailyPercent}%` }} />
      </div>
      <div className="budget-scale"><span>Disponível hoje {formatCurrency(budget.dailyRemainingUsd)}</span><span>{budget.dateUtc} UTC</span></div>
      {budget.providerCostsToday.map((item) => (
        <p className="budget-provider-cost" key={item.unit}>Custo do provedor informado hoje: {item.amount} {item.unit}. Não somado em USD.</p>
      ))}

      <form className="budget-settings-form" onSubmit={(event) => void saveGlobal(event)}>
        <label>Limite padrão por objetivo · USD
          <input type="number" min="0" step="0.01" required value={defaultLimit} onChange={(event) => setDefaultLimit(event.target.value)} />
        </label>
        <label>Teto diário · USD
          <input type="number" min="0" step="0.01" required value={dailyLimit} onChange={(event) => setDailyLimit(event.target.value)} />
        </label>
        <Button type="submit" size="sm" disabled={saving}>Salvar limites</Button>
      </form>

      <form className="budget-objective-form" onSubmit={(event) => void saveObjective(event)}>
        <label>Objetivo
          <select value={selectedId} onChange={(event) => setSelectedId(event.target.value)} disabled={objectives.length === 0}>
            {objectives.length === 0 && <option value="">Nenhum objetivo persistido</option>}
            {objectives.map((item) => <option value={item.id} key={item.id}>{item.objective}</option>)}
          </select>
        </label>
        <label>Limite específico · USD
          <input type="number" min="0" step="0.01" required value={objectiveLimit} onChange={(event) => setObjectiveLimit(event.target.value)} disabled={!selectedId} placeholder="Usar limite padrão" />
        </label>
        <Button type="submit" size="sm" variant="outline" disabled={saving || !selectedId}>Salvar para este objetivo</Button>
      </form>

      {objectiveBudget && objectiveBudget.objectiveId === selectedId && (
        <div className="budget-objective-summary">
          <span>Objetivo · real {formatCurrency(objectiveBudget.spentUsd)} · reservado {formatCurrency(objectiveBudget.reservedUsd)} · restante {formatCurrency(objectiveBudget.remainingUsd)}</span>
          <small>Estimativa registrada {objectiveBudget.estimatedCostUsd === null ? 'não informada' : formatCurrency(objectiveBudget.estimatedCostUsd)} · custo real {objectiveBudget.planState === 'completed' ? objectiveBudget.actualCostUsd === null ? 'não informado' : formatCurrency(objectiveBudget.actualCostUsd) : objectiveBudget.planState === 'running' ? 'aguardando resposta' : 'ainda não registrado'}</small>
          {objectiveBudget.providerCost !== null && <small>Provedor informou {objectiveBudget.providerCost} {objectiveBudget.costUnit ?? 'unidades'}.</small>}
        </div>
      )}

      {latestEstimate && (
        <div className="budget-estimate-card">
          <strong>Estimativa antes do System Two</strong>
          <span>{latestEstimate.amountUsd === null ? 'Custo estimado não informado' : formatCurrency(latestEstimate.amountUsd)}</span>
          <small>{latestEstimate.basis}</small>
        </div>
      )}
      {latestPlan && (
        <div className="budget-actual-card">
          <strong>Custo real depois da resposta</strong>
          <span>{latestPlan.costUsd === null ? 'Não informado em USD' : formatCurrency(latestPlan.costUsd)}</span>
          {latestPlan.providerCost !== null && <small>O provedor informou {latestPlan.providerCost} {latestPlan.costUnit ?? 'unidades'}.</small>}
        </div>
      )}
      <p className="budget-note"><CircleHelp size={13} /> <Wallet size={13} /> Preço estimado exige tarifas configuradas por mil tokens. Sem tarifa, o portão pede aprovação. Datas e teto diário usam UTC.</p>
      {message && <div className="budget-message" role="status">{message}</div>}
    </div>
  )
}
