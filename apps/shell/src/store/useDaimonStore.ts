import { create } from 'zustand'
import type {
  Agent,
  Approval,
  ApprovalStatus,
  DaimonState,
  MemoryInput,
  OrchestratorHealth,
  PersistedObjective,
  PresenceMode,
  SystemOneDecision,
  Task,
} from '@daimon/protocol'
import {
  createMemory as createLocalMemory,
  createPlan,
  deleteMemory as deleteLocalMemory,
  getOrchestratorHealth,
  listMemories,
  listObjectives,
  listTimeline,
  triageObjective,
  updateMemory as updateLocalMemory,
} from '../lib/orchestrator'

const now = () => new Date().toISOString()
const makeId = () => globalThis.crypto?.randomUUID?.() ?? `local-${Date.now()}-${Math.random().toString(16).slice(2)}`

const initialAgents: Agent[] = [
  { id: 'agent-aria', name: 'Aria', role: 'Planejamento', status: 'working', currentTask: 'Organizar contexto e próximos passos', estimatedCostUsd: 0.018, accent: 'amber' },
  { id: 'agent-noa', name: 'Noa', role: 'Pesquisa', status: 'available', currentTask: 'Disponível para uma tarefa', estimatedCostUsd: 0.009, accent: 'sage' },
  { id: 'agent-eli', name: 'Eli', role: 'Revisão', status: 'waiting', currentTask: 'Aguardando material para revisar', estimatedCostUsd: 0.012, accent: 'plum' },
]

const initialApproval: Approval = {
  id: 'approval-demo',
  title: 'Permitir mudança para “trabalhando”',
  description: 'Demonstra o fluxo de aprovação. A decisão só altera a interface local.',
  requestedBy: 'Aria · Coordenadora simulada',
  status: 'pending',
  createdAt: now(),
}

interface DaimonActions {
  setPresence: (presence: PresenceMode) => void
  refreshHealth: () => Promise<void>
  refreshWorkspace: () => Promise<void>
  loadMoreTimeline: () => Promise<void>
  createMemory: (memory: MemoryInput) => Promise<void>
  updateMemory: (id: string, memory: MemoryInput) => Promise<void>
  deleteMemory: (id: string) => Promise<void>
  submitObjective: (objective: string) => Promise<void>
  resolveApproval: (id: string, status: Exclude<ApprovalStatus, 'pending'>) => void
}

function agentNameForRole(role: string) {
  const match = initialAgents.find((agent) => role.toLocaleLowerCase().includes(agent.role.toLocaleLowerCase()))
  if (match) return match.name
  if (role.toLocaleLowerCase().includes('giovani')) return 'Giovani'
  return role
}

const taskRows = (objectives: PersistedObjective[]): Task[] => objectives.flatMap((record) =>
  (record.plan?.tasks ?? []).map((plannedTask, index) => ({
    id: `${record.id}-${plannedTask.id || index}`,
    objective: plannedTask.title,
    assignees: [agentNameForRole(plannedTask.assignee)],
    status: record.triage?.risk === 'high' ? 'waiting_approval' as const : 'running' as const,
    evidence: `${record.plan?.simulated ? 'Plano simulado' : `Plano recebido de ${record.plan?.provider ?? 'provedor'}`}. Nenhuma ferramenta foi executada.`,
    createdAt: record.updatedAt,
    estimatedCostUsd: 0,
    decision: record.triage ?? undefined,
    nextStep: plannedTask.nextStep,
  })),
).slice(0, 18)

export const useDaimonStore = create<DaimonState & DaimonActions>((set, get) => ({
  presence: 'listening',
  agents: initialAgents,
  tasks: [],
  approvals: [initialApproval],
  budget: {
    simulated: true,
    capUsd: 0.5,
    spentUsd: 0.039,
    lines: [
      { label: 'Aria · planejamento', amountUsd: 0.018, share: 42 },
      { label: 'Noa · pesquisa', amountUsd: 0.009, share: 23 },
      { label: 'Eli · revisão', amountUsd: 0.012, share: 30 },
    ],
  },
  timeline: [],
  timelineTotal: 0,
  objectives: [],
  memories: [],
  latestDecision: null,
  latestPlan: null,
  orchestratorHealth: null,
  isSubmitting: false,
  errorMessage: null,

  setPresence: (presence) => set({ presence }),

  refreshHealth: async () => {
    try {
      const health: OrchestratorHealth = await getOrchestratorHealth()
      set({ orchestratorHealth: health })
    } catch {
      set({ orchestratorHealth: null })
    }
  },

  refreshWorkspace: async () => {
    try {
      const [health, objectivePage, timelinePage, memoryPage] = await Promise.all([
        getOrchestratorHealth(), listObjectives(), listTimeline(), listMemories(),
      ])
      const objectives = objectivePage.items
      const newest = objectives[0]
      set({
        orchestratorHealth: health,
        objectives,
        timeline: timelinePage.items,
        timelineTotal: timelinePage.total,
        memories: memoryPage.items,
        tasks: taskRows(objectives),
        latestDecision: newest?.triage ?? null,
        latestPlan: newest?.plan ?? null,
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

  submitObjective: async (objective) => {
    const cleanObjective = objective.trim()
    if (!cleanObjective || get().isSubmitting) return
    set({ presence: 'thinking', isSubmitting: true, errorMessage: null })
    try {
      const triage: SystemOneDecision = await triageObjective(cleanObjective)
      set({ latestDecision: triage, presence: 'working' })
      await get().refreshWorkspace()
      const plan = await createPlan(cleanObjective, triage)
      set({ latestPlan: plan, presence: triage.risk === 'high' ? 'awaiting_approval' : 'working' })
      await get().refreshWorkspace()
      const currentTasks = get().tasks
      const needsApproval = triage.risk === 'high'
      const firstTaskId = currentTasks.find((task) => task.id.startsWith(`${triage.objectiveId}-`))?.id
      const approval: Approval | null = needsApproval
        ? {
            id: makeId(),
            taskId: firstTaskId,
            title: 'Revisar plano de risco elevado',
            description: 'O plano aguarda aprovação explícita. Nenhuma ferramenta ou ação externa foi executada.',
            requestedBy: `System One · ${triage.provider}`,
            status: 'pending',
            createdAt: now(),
          }
        : null
      set((state) => ({
        approvals: approval ? [approval, ...state.approvals] : state.approvals,
        agents: state.agents.map((agent) => {
          const assigned = currentTasks.find((task) => task.assignees.includes(agent.name))
          return assigned
            ? { ...agent, status: needsApproval ? 'waiting' : 'working', currentTask: assigned.objective }
            : agent
        }),
      }))
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Falha inesperada ao falar com o orquestrador.'
      set({ presence: 'listening', errorMessage: message })
      await get().refreshWorkspace()
    } finally {
      set({ isSubmitting: false })
    }
  },

  resolveApproval: (id, status) => {
    const approval = get().approvals.find((item) => item.id === id)
    if (!approval || approval.status !== 'pending') return
    set((state) => ({
      presence: 'listening',
      approvals: state.approvals.map((item) => (item.id === id ? { ...item, status } : item)),
      tasks: approval.taskId
        ? state.tasks.map((task) => task.id === approval.taskId
          ? {
              ...task,
              status: status === 'approved' ? 'running' : 'rejected',
              evidence: status === 'approved'
                ? 'Aprovação registrada localmente. A tarefa ainda não executa ferramentas.'
                : 'Plano recusado na demonstração. Nenhuma ação foi executada.',
            }
          : task)
        : state.tasks,
    }))
  },
}))
