import { create } from 'zustand'
import type {
  Agent,
  ApprovalStatus,
  BudgetOverview,
  DaimonState,
  MemoryInput,
  PlanExecution,
  PersistedObjective,
  PlanPreparation,
  PlanResponse,
  PresenceMode,
  SystemOneDecision,
  Task,
  ToolExecutionResult,
} from '@daimon/protocol'
import {
  createMemory as createLocalMemory,
  createPlan,
  decideApproval as decideLocalApproval,
  deleteMemory as deleteLocalMemory,
  executePlan,
  executePlanTasks as executeLocalPlanTasks,
  getBudget,
  listInbox,
  getObjectiveBudget,
  getOrchestratorHealth,
  listApprovals,
  listMemories,
  listObjectives,
  listTimeline,
  triageObjective,
  updateBudget as updateLocalBudget,
  updateMemory as updateLocalMemory,
  updateObjectiveBudget as updateLocalObjectiveBudget,
} from '../lib/orchestrator'

const now = () => new Date().toISOString()

const initialAgents: Agent[] = [
  { id: 'agent-aria', name: 'Aria', role: 'Planejamento', status: 'available', currentTask: 'Disponível para uma tarefa', estimatedCostUsd: 0, accent: 'amber' },
  { id: 'agent-noa', name: 'Noa', role: 'Pesquisa', status: 'available', currentTask: 'Disponível para uma tarefa', estimatedCostUsd: 0, accent: 'sage' },
  { id: 'agent-eli', name: 'Eli', role: 'Revisão', status: 'waiting', currentTask: 'Aguardando material para revisar', estimatedCostUsd: 0, accent: 'plum' },
]

const initialBudget: BudgetOverview = {
  defaultObjectiveLimitUsd: 0.5,
  dailyLimitUsd: 2,
  dailySpentUsd: 0,
  dailyReservedUsd: 0,
  dailyRemainingUsd: 2,
  dateUtc: now().slice(0, 10),
  providerCostsToday: [],
}

interface DaimonActions {
  setPresence: (presence: PresenceMode) => void
  refreshWorkspace: () => Promise<void>
  loadMoreTimeline: () => Promise<void>
  createMemory: (memory: MemoryInput) => Promise<void>
  updateMemory: (id: string, memory: MemoryInput) => Promise<void>
  deleteMemory: (id: string) => Promise<void>
  updateBudgetSettings: (defaultObjectiveLimitUsd: number, dailyLimitUsd: number) => Promise<void>
  updateObjectiveLimit: (objectiveId: string, limitUsd: number) => Promise<void>
  selectObjectiveBudget: (objectiveId: string) => Promise<void>
  submitObjective: (objective: string, inboxItemId?: string) => Promise<boolean>
  executePlanTasks: (objectiveId: string) => Promise<void>
  resolveApproval: (id: string, status: Exclude<ApprovalStatus, 'pending' | 'expired'>, reason?: string) => Promise<void>
  setLatestToolResult: (result: ToolExecutionResult | null) => void
  setInboxNewCount: (count: number) => void
}

function agentNameForRole(role: string) {
  const match = initialAgents.find((agent) => role.toLocaleLowerCase().includes(agent.role.toLocaleLowerCase()))
  if (match) return match.name
  if (role.toLocaleLowerCase().includes('giovani')) return 'Giovani'
  return role
}

function taskRows(objectives: PersistedObjective[]): Task[] {
  return objectives.flatMap((record) => (record.plan?.tasks ?? []).map((plannedTask, index) => {
    const execution = record.planExecution?.tasks.find((item) => item.id === plannedTask.id)
    const status: Task['status'] = execution?.status === 'completed' ? 'completed'
      : execution?.status === 'manual' ? 'manual'
        : execution?.status === 'executing' ? 'running'
          : execution?.status === 'awaiting_approval' ? 'waiting_approval'
            : execution?.status === 'rejected' ? 'rejected'
              : execution?.status === 'failed' ? 'failed' : 'queued'
    const plannedEvidence = plannedTask.tool
      ? `Skill ${plannedTask.tool.skillId} / ${plannedTask.tool.commandId} declarada. Ainda não executada.`
      : 'Tarefa manual/de raciocínio. Nenhuma ferramenta foi chamada.'
    return {
      id: `${record.id}-${plannedTask.id || index}`,
      objective: plannedTask.title,
      assignees: [agentNameForRole(plannedTask.assignee)],
      status,
      evidence: execution?.evidence ?? plannedEvidence,
      createdAt: execution?.startedAt ?? record.updatedAt,
      estimatedCostUsd: record.plan?.estimatedCostUsd ?? null,
      decision: record.triage ?? undefined,
      nextStep: plannedTask.nextStep,
      planObjectiveId: record.id,
      approvalId: execution?.approvalId,
    }
  })).slice(0, 18)
}

function isPreparation(value: PlanResponse | PlanPreparation): value is PlanPreparation {
  return 'status' in value
}

function setPreparation(state: Partial<DaimonState>, result: PlanPreparation) {
  if (result.status === 'approval_required') {
    return {
      ...state,
      presence: 'awaiting_approval' as const,
      latestEstimate: result.estimate,
      budget: result.budget,
      approvals: [result.approval, ...(state.approvals ?? []).filter((approval) => approval.id !== result.approval.id)],
      objectiveBudget: result.budget.objective,
    }
  }
  return {
    ...state,
    presence: 'working' as const,
    latestEstimate: result.estimate,
    budget: result.budget,
    objectiveBudget: result.budget.objective,
  }
}

export const useDaimonStore = create<DaimonState & DaimonActions>((set, get) => ({
  presence: 'listening',
  agents: initialAgents,
  tasks: [],
  approvals: [],
  budget: initialBudget,
  objectiveBudget: null,
  latestEstimate: null,
  timeline: [],
  timelineTotal: 0,
  objectives: [],
  memories: [],
  latestDecision: null,
  latestPlan: null,
  orchestratorHealth: null,
  latestToolResult: null,
  inboxNewCount: 0,
  isSubmitting: false,
  isExecutingPlan: false,
  errorMessage: null,

  setPresence: (presence) => set({ presence }),
  setLatestToolResult: (latestToolResult) => set({ latestToolResult }),
  setInboxNewCount: (inboxNewCount) => set({ inboxNewCount }),

  refreshWorkspace: async () => {
    try {
      const [health, objectivePage, timelinePage, memoryPage, budget, approvalPage, inboxPage] = await Promise.all([
        getOrchestratorHealth(), listObjectives(), listTimeline(), listMemories(), getBudget(), listApprovals('all'), listInbox(),
      ])
      const objectives = objectivePage.items
      const newest = objectives[0]
      let objectiveBudget = null
      if (newest) {
        try {
          objectiveBudget = await getObjectiveBudget(newest.id)
        } catch {
          objectiveBudget = null
        }
      }
      set({
        orchestratorHealth: health,
        objectives,
        timeline: timelinePage.items,
        timelineTotal: timelinePage.total,
        memories: memoryPage.items,
        approvals: approvalPage.items,
        budget,
        objectiveBudget,
        tasks: taskRows(objectives),
        latestDecision: newest?.triage ?? null,
        latestPlan: newest?.plan ?? null,
        inboxNewCount: inboxPage.newCount,
        latestEstimate: newest?.estimateBasis ? {
          amountUsd: newest.estimatedCostUsd,
          model: newest.estimateModel,
          basis: newest.estimateBasis,
          inputTokens: null,
          outputTokens: 500,
          pricingSource: newest.estimateBasis.startsWith('Modo simulado') ? 'simulated' : newest.estimatedCostUsd === null ? 'unavailable' : 'configured',
          simulated: newest.estimateBasis.startsWith('Modo simulado'),
        } : null,
      })
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível ler o armazenamento local.' })
    }
  },

  loadMoreTimeline: async () => {
    const current = get().timeline
    if (current.length >= get().timelineTotal) return
    try {
      const page = await listTimeline(50, current.length)
      set((state) => ({ timeline: [...state.timeline, ...page.items], timelineTotal: page.total }))
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível carregar mais eventos.' })
    }
  },

  createMemory: async (memory) => {
    await createLocalMemory(memory)
    await get().refreshWorkspace()
  },

  updateMemory: async (id, memory) => {
    await updateLocalMemory(id, memory)
    await get().refreshWorkspace()
  },

  deleteMemory: async (id) => {
    await deleteLocalMemory(id)
    await get().refreshWorkspace()
  },

  updateBudgetSettings: async (defaultObjectiveLimitUsd, dailyLimitUsd) => {
    try {
      const budget = await updateLocalBudget({ defaultObjectiveLimitUsd, dailyLimitUsd })
      set({ budget, errorMessage: null })
      await get().refreshWorkspace()
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível salvar os limites de orçamento.' })
      throw error
    }
  },

  updateObjectiveLimit: async (objectiveId, limitUsd) => {
    try {
      const objectiveBudget = await updateLocalObjectiveBudget(objectiveId, limitUsd)
      set({ objectiveBudget, errorMessage: null })
      await get().refreshWorkspace()
      set({ objectiveBudget })
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível salvar o limite deste objetivo.' })
      throw error
    }
  },

  selectObjectiveBudget: async (objectiveId) => {
    try {
      const objectiveBudget = await getObjectiveBudget(objectiveId)
      set({ objectiveBudget })
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível carregar o orçamento do objetivo.' })
    }
  },

  submitObjective: async (objective, inboxItemId) => {
    const cleanObjective = objective.trim()
    if (!cleanObjective || get().isSubmitting) return false
    set({ presence: 'thinking', isSubmitting: true, errorMessage: null, latestEstimate: null, latestDecision: null, latestPlan: null })
    try {
      const triage: SystemOneDecision = await triageObjective(cleanObjective, inboxItemId)
      set({ latestDecision: triage, presence: 'working' })
      await get().refreshWorkspace()
      const preparation = await createPlan(cleanObjective, triage)
      set((state) => setPreparation(state, preparation))
      if (preparation.status === 'approval_required') {
        await get().refreshWorkspace()
        set({ presence: 'awaiting_approval' })
        return true
      }
      await new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve()))
      const result = await executePlan(preparation.objectiveId, preparation.estimateId)
      if (isPreparation(result)) {
        set((state) => setPreparation(state, result))
        await get().refreshWorkspace()
        set({ presence: 'awaiting_approval' })
        return true
      }
      set({ latestPlan: result, presence: triage.risk === 'high' ? 'awaiting_approval' : 'working' })
      await get().refreshWorkspace()
      return true
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Falha inesperada ao falar com o orquestrador.'
      set({ presence: 'listening', errorMessage: message })
      await get().refreshWorkspace()
      return false
    } finally {
      set({ isSubmitting: false })
    }
  },

  executePlanTasks: async (objectiveId) => {
    if (get().isExecutingPlan) return
    set({ isExecutingPlan: true, errorMessage: null, presence: 'working' })
    try {
      const execution: PlanExecution = await executeLocalPlanTasks(objectiveId)
      await get().refreshWorkspace()
      if (execution.status === 'awaiting_approval') set({ presence: 'awaiting_approval' })
      else if (execution.status === 'running') set({ presence: 'working' })
      else set({ presence: 'listening' })
    } catch (error) {
      set({ errorMessage: error instanceof Error ? error.message : 'Não foi possível executar as tarefas do plano.' })
      await get().refreshWorkspace()
      set({ presence: 'listening' })
    } finally {
      set({ isExecutingPlan: false })
    }
  },

  resolveApproval: async (id, status, reason) => {
    try {
      const result = await decideLocalApproval(id, status === 'approved' ? 'approve' : 'reject', reason)
      set((state) => ({
        approvals: state.approvals.map((approval) => approval.id === id ? result.approval : approval),
        latestPlan: result.plan ?? state.latestPlan,
        latestToolResult: result.toolResult ?? state.latestToolResult,
        errorMessage: null,
      }))
      await get().refreshWorkspace()
      if (result.plan) set({ latestPlan: result.plan, presence: 'working' })
      else if (result.execution?.status === 'awaiting_approval') set({ presence: 'awaiting_approval' })
      else if (result.execution?.status === 'running') set({ presence: 'working' })
      else set({ presence: 'listening' })
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Não foi possível registrar a decisão.'
      set({ errorMessage: message })
      await get().refreshWorkspace()
    }
  },
}))
