import type {
  ApprovalDecisionResult,
  ApprovalRequest,
  BudgetOverview,
  InboxInput,
  InboxItem,
  InboxPage,
  InboxScanResult,
  MemoryInput,
  MemoryRecord,
  ObjectiveBudget,
  OrchestratorHealth,
  Page,
  PlanExecution,
  PlanPreparation,
  PlanResponse,
  PersistedObjective,
  SkillsCatalog,
  SystemOneDecision,
  TimelineEvent,
  ToolExecutionRequest,
  ToolExecutionResult,
} from '@daimon/protocol'

const baseUrl = (import.meta.env.VITE_ORCHESTRATOR_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')
const requestTimeoutMs = 20_000

async function requestJson<T>(path: string, method = 'GET', body?: unknown, timeoutMs = requestTimeoutMs): Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'omit',
      signal: controller.signal,
    })
    const payload: unknown = await response.json().catch(() => null)
    if (!response.ok) {
      const detail =
        typeof payload === 'object' && payload !== null && 'detail' in payload &&
        typeof payload.detail === 'string'
          ? payload.detail
          : 'O orquestrador recusou a solicitação. Verifique o serviço local.'
      throw new Error(detail)
    }
    return payload as T
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error('O orquestrador local demorou demais para responder. Tente novamente.')
    }
    if (error instanceof TypeError) {
      throw new Error('Não foi possível conectar ao orquestrador local. Confirme se ele está ativo em 127.0.0.1:8000.')
    }
    throw error
  } finally {
    window.clearTimeout(timeout)
  }
}

export function getOrchestratorHealth() {
  return requestJson<OrchestratorHealth>('/health')
}

export function triageObjective(objective: string, inboxItemId?: string) {
  return requestJson<SystemOneDecision>('/triage', 'POST', { objective, ...(inboxItemId ? { inboxItemId } : {}) })
}

export function listInbox(state = 'all', classification = 'all', limit = 50, offset = 0) {
  const params = new URLSearchParams({ state, classification, limit: String(limit), offset: String(offset) })
  return requestJson<InboxPage>(`/inbox?${params.toString()}`)
}

export function getInboxItem(id: string) {
  return requestJson<InboxItem>(`/inbox/${encodeURIComponent(id)}`)
}

export function createInboxItem(input: InboxInput) {
  return requestJson<InboxItem>('/inbox', 'POST', input)
}

export function scanInboxFolder() {
  return requestJson<InboxScanResult>('/inbox/scan', 'POST', {})
}

export function markInboxSeen(id: string) {
  return requestJson<InboxItem>(`/inbox/${encodeURIComponent(id)}/seen`, 'POST', {})
}

export function archiveInboxItem(id: string) {
  return requestJson<InboxItem>(`/inbox/${encodeURIComponent(id)}/archive`, 'POST', {})
}

export function markInboxImportant(id: string) {
  return requestJson<InboxItem>(`/inbox/${encodeURIComponent(id)}/important`, 'POST', {})
}

export function createPlan(objective: string, triage: SystemOneDecision) {
  return requestJson<PlanPreparation>('/plan/prepare', 'POST', { objective, triage })
}

export function executePlan(objectiveId: string, estimateId: string) {
  return requestJson<PlanResponse | PlanPreparation>('/plan', 'POST', { objectiveId, estimateId })
}

export function executePlanTasks(objectiveId: string, actor = 'Giovani') {
  return requestJson<PlanExecution>(`/objectives/${encodeURIComponent(objectiveId)}/execution`, 'POST', { actor }, 60_000)
}

export function getBudget() {
  return requestJson<BudgetOverview>('/budget')
}

export function updateBudget(settings: Pick<BudgetOverview, 'defaultObjectiveLimitUsd' | 'dailyLimitUsd'>) {
  return requestJson<BudgetOverview>('/budget', 'PUT', settings)
}

export function getObjectiveBudget(objectiveId: string) {
  return requestJson<ObjectiveBudget>(`/objectives/${encodeURIComponent(objectiveId)}/budget`)
}

export function updateObjectiveBudget(objectiveId: string, limitUsd: number) {
  return requestJson<ObjectiveBudget>(`/objectives/${encodeURIComponent(objectiveId)}/budget`, 'PUT', { limitUsd })
}

export function listApprovals(status: 'pending' | 'all' = 'all', limit = 50, offset = 0) {
  return requestJson<Page<ApprovalRequest>>(`/approvals?status=${status}&limit=${limit}&offset=${offset}`)
}

export function decideApproval(id: string, decision: 'approve' | 'reject', reason?: string) {
  return requestJson<ApprovalDecisionResult>(`/approvals/${encodeURIComponent(id)}/${decision}`, 'POST', {
    decidedBy: 'Giovani',
    reason,
  })
}

export function listSkills() {
  return requestJson<SkillsCatalog>('/skills')
}

export function executeTool(request: ToolExecutionRequest) {
  return requestJson<ToolExecutionResult>('/tools/execute', 'POST', request)
}

export function listMemories(limit = 50, offset = 0) {
  return requestJson<Page<MemoryRecord>>(`/memories?limit=${limit}&offset=${offset}`)
}

export function createMemory(memory: MemoryInput) {
  return requestJson<MemoryRecord>('/memories', 'POST', memory)
}

export function updateMemory(id: string, memory: MemoryInput) {
  return requestJson<MemoryRecord>(`/memories/${encodeURIComponent(id)}`, 'PUT', memory)
}

export function deleteMemory(id: string) {
  return requestJson<null>(`/memories/${encodeURIComponent(id)}`, 'DELETE')
}

export function listObjectives(limit = 50, offset = 0) {
  return requestJson<Page<PersistedObjective>>(`/objectives?limit=${limit}&offset=${offset}`)
}

export function listTimeline(limit = 50, offset = 0) {
  return requestJson<Page<TimelineEvent>>(`/timeline?limit=${limit}&offset=${offset}`)
}

