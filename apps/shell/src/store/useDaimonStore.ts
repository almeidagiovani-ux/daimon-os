import { create } from 'zustand'
import type {
  Agent,
  Approval,
  ApprovalStatus,
  DaimonState,
  OrchestratorHealth,
  PresenceMode,
  SystemOneDecision,
  Task,
  TimelineEvent,
} from '@daimon/protocol'
import { createPlan, getOrchestratorHealth, triageObjective } from '../lib/orchestrator'

const now = () => new Date().toISOString()
const makeId = () => globalThis.crypto?.randomUUID?.() ?? `local-${Date.now()}-${Math.random().toString(16).slice(2)}`

const initialAgents: Agent[] = [
  {
    id: 'agent-aria',
    name: 'Aria',
    role: 'Planejamento',
    status: 'working',
    currentTask: 'Organizar contexto e próximos passos',
    estimatedCostUsd: 0.018,
    accent: 'amber',
  },
  {
    id: 'agent-noa',
    name: 'Noa',
    role: 'Pesquisa',
    status: 'available',
    currentTask: 'Disponível para uma tarefa',
    estimatedCostUsd: 0.009,
    accent: 'sage',
  },
  {
    id: 'agent-eli',
    name: 'Eli',
    role: 'Revisão',
    status: 'waiting',
    currentTask: 'Aguardando material para revisar',
    estimatedCostUsd: 0.012,
    accent: 'plum',
  },
]

const initialTask: Task = {
  id: 'task-welcome',
  objective: 'Preparar o espaço de trabalho para a primeira tarefa',
  assignees: ['Aria'],
  status: 'running',
  evidence: 'Tarefa demonstrativa, sem execução externa.',
  createdAt: now(),
  estimatedCostUsd: 0.018,
}

const initialTimeline: TimelineEvent[] = [
  {
    id: 'event-session',
    occurredAt: now(),
    actor: 'Sistema local',
    action: 'Iniciou a sessão de demonstração',
    result: 'Estado carregado apenas em memória.',
  },
  {
    id: 'event-policy',
    occurredAt: now(),
    actor: 'Política simulada',
    action: 'Manteve ações sensíveis sob aprovação',
    result: 'Nenhuma ferramenta ou arquivo foi acessado.',
  },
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
  submitObjective: (objective: string) => Promise<void>
  resolveApproval: (id: string, status: Exclude<ApprovalStatus, 'pending'>) => void
}

const presenceLabels: Record<PresenceMode, string> = {
  listening: 'ouvindo',
  thinking: 'pensando',
  working: 'trabalhando',
  awaiting_approval: 'aguardando aprovação',
}

function timelineEvent(actor: string, action: string, result: string): TimelineEvent {
  return { id: makeId(), occurredAt: now(), actor, action, result }
}

function agentNameForRole(role: string, agents: Agent[]) {
  const match = agents.find((agent) => role.toLocaleLowerCase().includes(agent.role.toLocaleLowerCase()))
  if (match) return match.name
  if (role.toLocaleLowerCase().includes('giovani')) return 'Giovani'
  return role
}

export const useDaimonStore = create<DaimonState & DaimonActions>((set, get) => ({
  presence: 'listening',
  agents: initialAgents,
  tasks: [initialTask],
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
  timeline: initialTimeline,
  latestDecision: null,
  latestPlan: null,
  orchestratorHealth: null,
  isSubmitting: false,
  errorMessage: null,

  setPresence: (presence) => {
    if (get().presence === presence) return
    const event = timelineEvent(
      'Giovani · demonstração',
      `Mudou o estado para ${presenceLabels[presence]}`,
      'Alteração local de demonstração.',
    )
    set((state) => ({ presence, timeline: [event, ...state.timeline].slice(0, 8) }))
  },

  refreshHealth: async () => {
    try {
      const health: OrchestratorHealth = await getOrchestratorHealth()
      set({ orchestratorHealth: health })
    } catch {
      set({ orchestratorHealth: null })
    }
  },

  submitObjective: async (objective) => {
    const cleanObjective = objective.trim()
    if (!cleanObjective || get().isSubmitting) return
    set({
      presence: 'thinking',
      isSubmitting: true,
      errorMessage: null,
      latestDecision: null,
      latestPlan: null,
    })

    let decision: SystemOneDecision | null = null
    try {
      const triage = await triageObjective(cleanObjective)
      decision = triage
      const triageActor = `System One · ${triage.provider}${triage.simulated ? ' · simulado' : ''}`
      set((state) => ({
        latestDecision: triage,
        presence: 'working',
        timeline: [
          timelineEvent(
            triageActor,
            'Classificou um novo objetivo',
            `${triage.category} · risco ${triage.risk}${triage.confidence === null ? '' : ` · confiança ${Math.round(triage.confidence * 100)}%`}.`,
          ),
          ...state.timeline,
        ].slice(0, 8),
      }))

      const plan = await createPlan(cleanObjective, triage)
      const taskId = makeId()
      const needsApproval = triage.risk === 'high'
      const tasks: Task[] = plan.tasks.map((plannedTask, index) => ({
        id: `${taskId}-${plannedTask.id || index}`,
        objective: plannedTask.title,
        assignees: [agentNameForRole(plannedTask.assignee, get().agents)],
        status: needsApproval ? 'waiting_approval' : 'running',
        evidence: `${plan.simulated ? 'Plano simulado' : `Plano recebido de ${plan.provider}`}. Nenhuma ferramenta foi executada.`,
        createdAt: now(),
        estimatedCostUsd: 0,
        decision: triage,
        nextStep: plannedTask.nextStep,
      }))
      const approval: Approval | null = needsApproval
        ? {
            id: makeId(),
            taskId: tasks[0]?.id,
            title: 'Revisar plano de risco elevado',
            description: 'O plano aguarda aprovação explícita. Nenhuma ferramenta ou ação externa foi executada.',
            requestedBy: `System One · ${triage.provider}`,
            status: 'pending',
            createdAt: now(),
          }
        : null
      const planActor = `System Two · ${plan.provider}${plan.simulated ? ' · simulado' : ''}`
      const planResult = plan.costUsd === null ? plan.model ?? 'sem custo informado' : `${plan.costUsd.toFixed(6)} USD informado pela API`
      set((state) => ({
        presence: needsApproval ? 'awaiting_approval' : 'working',
        latestPlan: plan,
        tasks: [...tasks, ...state.tasks].slice(0, 6),
        approvals: approval ? [approval, ...state.approvals] : state.approvals,
        timeline: [
          timelineEvent(planActor, 'Preparou um plano revisável', planResult),
          ...state.timeline,
        ].slice(0, 8),
        agents: state.agents.map((agent) => {
          const assigned = tasks.some((task) => task.assignees.includes(agent.name))
          return assigned
            ? { ...agent, status: needsApproval ? 'waiting' : 'working', currentTask: tasks.find((task) => task.assignees.includes(agent.name))?.objective ?? agent.currentTask }
            : agent
        }),
      }))
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Falha inesperada ao falar com o orquestrador.'
      const actor = decision ? `System Two · ${decision.provider}` : 'Orquestrador local'
      set((state) => ({
        presence: 'listening',
        errorMessage: message,
        timeline: [timelineEvent(actor, 'Não concluiu o pedido', message), ...state.timeline].slice(0, 8),
      }))
    } finally {
      set({ isSubmitting: false })
    }
  },

  resolveApproval: (id, status) => {
    const approval = get().approvals.find((item) => item.id === id)
    if (!approval || approval.status !== 'pending') return
    const decisionText = status === 'approved' ? 'Aprovação aceita' : 'Aprovação recusada'
    const event = timelineEvent('Giovani · demonstração', decisionText, approval.title)
    set((state) => ({
      presence: 'listening',
      approvals: state.approvals.map((item) => (item.id === id ? { ...item, status } : item)),
      tasks: approval.taskId
        ? state.tasks.map((task) =>
            task.id === approval.taskId
              ? {
                  ...task,
                  status: status === 'approved' ? 'running' : 'rejected',
                  evidence:
                    status === 'approved'
                      ? 'Aprovação registrada localmente. A tarefa ainda não executa ferramentas.'
                      : 'Plano recusado na demonstração. Nenhuma ação foi executada.',
                }
              : task,
          )
        : state.tasks,
      timeline: [event, ...state.timeline].slice(0, 8),
    }))
  },
}))

