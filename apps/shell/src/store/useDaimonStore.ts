import { create } from 'zustand'
import type {
  Agent,
  Approval,
  ApprovalStatus,
  DaimonState,
  PresenceMode,
  Task,
  TimelineEvent,
} from '@daimon/protocol'
import { classifyObjective } from '../lib/planner'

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
  submitObjective: (objective: string) => void
  resolveApproval: (id: string, status: Exclude<ApprovalStatus, 'pending'>) => void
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

  setPresence: (presence) => {
    if (get().presence === presence) return
    const actor = 'Giovani · demonstração'
    const labels: Record<PresenceMode, string> = {
      listening: 'ouvindo',
      thinking: 'pensando',
      working: 'trabalhando',
      awaiting_approval: 'aguardando aprovação',
    }
    const event: TimelineEvent = {
      id: makeId(),
      occurredAt: now(),
      actor,
      action: `Mudou o estado para ${labels[presence]}`,
      result: 'Alteração local de demonstração.',
    }
    set((state) => ({ presence, timeline: [event, ...state.timeline].slice(0, 8) }))
  },

  submitObjective: (objective) => {
    const cleanObjective = objective.trim()
    if (!cleanObjective) return
    const decision = classifyObjective(cleanObjective)
    const taskId = makeId()
    const taskCost = decision.difficulty === 'high' ? 0.072 : decision.difficulty === 'medium' ? 0.039 : 0.018
    const needsApproval = decision.risk === 'high'
    const assigned =
      decision.formation === 'solo'
        ? ['Aria']
        : decision.formation === 'duo'
          ? ['Aria', 'Noa']
          : ['Aria', 'Noa', 'Eli']
    const task: Task = {
      id: taskId,
      objective: cleanObjective,
      assignees: assigned,
      status: needsApproval ? 'waiting_approval' : 'running',
      evidence: needsApproval
        ? 'Plano aguardando revisão simulada. Nenhuma ação foi executada.'
        : 'Plano de trabalho gerado localmente. Nenhum agente real foi iniciado.',
      createdAt: now(),
      estimatedCostUsd: taskCost,
      decision,
    }
    const event: TimelineEvent = {
      id: makeId(),
      occurredAt: now(),
      actor: 'System One · simulado',
      action: 'Classificou um novo objetivo',
      result: `${decision.category} · risco ${decision.risk} · confiança ${Math.round(decision.confidence * 100)}%.`,
    }
    const approval: Approval | null = needsApproval
      ? {
          id: makeId(),
          taskId,
          title: 'Revisar plano de risco elevado',
          description: 'A classificação local sinalizou uma ação sensível. Nenhuma ferramenta foi chamada.',
          requestedBy: 'System One · simulado',
          status: 'pending',
          createdAt: now(),
        }
      : null

    set((state) => ({
      presence: needsApproval ? 'awaiting_approval' : 'thinking',
      latestDecision: decision,
      tasks: [task, ...state.tasks].slice(0, 6),
      approvals: approval ? [approval, ...state.approvals] : state.approvals,
      budget: {
        ...state.budget,
        spentUsd: state.budget.spentUsd + taskCost,
        lines: state.budget.lines.map((line, index) =>
          index === 0 ? { ...line, amountUsd: line.amountUsd + taskCost } : line,
        ),
      },
      timeline: [event, ...state.timeline].slice(0, 8),
      agents: state.agents.map((agent, index) => ({
        ...agent,
        status: index < assigned.length ? (needsApproval ? 'waiting' : 'working') : agent.status,
        currentTask: index < assigned.length ? cleanObjective : agent.currentTask,
      })),
    }))

    if (!needsApproval) {
      window.setTimeout(() => {
        if (get().presence === 'thinking') set({ presence: 'working' })
      }, 700)
    }
  },

  resolveApproval: (id, status) => {
    const approval = get().approvals.find((item) => item.id === id)
    if (!approval || approval.status !== 'pending') return
    const decisionText = status === 'approved' ? 'Aprovação aceita' : 'Aprovação recusada'
    const event: TimelineEvent = {
      id: makeId(),
      occurredAt: now(),
      actor: 'Giovani · demonstração',
      action: decisionText,
      result: approval.title,
    }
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
