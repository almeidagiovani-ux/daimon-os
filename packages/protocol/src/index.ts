export type PresenceMode =
  | 'listening'
  | 'thinking'
  | 'working'
  | 'awaiting_approval'

export type AgentStatus = 'available' | 'working' | 'waiting'

export type TaskStatus =
  | 'queued'
  | 'running'
  | 'waiting_approval'
  | 'completed'
  | 'rejected'

export type ApprovalStatus = 'pending' | 'approved' | 'rejected'

export type TeamFormation = 'solo' | 'duo' | 'team' | 'council'

export type TaskCategory =
  | 'creation'
  | 'research'
  | 'analysis'
  | 'operations'
  | 'general'

export type Difficulty = 'low' | 'medium' | 'high'

export type RiskLevel = 'low' | 'medium' | 'high'
export type MemoryType = 'person' | 'project' | 'preference' | 'decision' | 'fact'

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface MemoryRecord {
  id: string
  type: MemoryType
  title: string
  content: string
  evidence: string
  createdAt: string
  updatedAt: string
}

export type MemoryInput = Pick<MemoryRecord, 'type' | 'title' | 'content' | 'evidence'>

export interface PersistedObjective {
  id: string
  objective: string
  status: 'received' | 'triaged' | 'planned' | 'error'
  triage: SystemOneDecision | null
  plan: PlanResponse | null
  createdAt: string
  updatedAt: string
}

export interface Agent {
  id: string
  name: string
  role: string
  status: AgentStatus
  currentTask: string
  estimatedCostUsd: number
  accent: 'amber' | 'sage' | 'plum'
}

export interface Task {
  id: string
  objective: string
  assignees: string[]
  status: TaskStatus
  evidence: string
  createdAt: string
  estimatedCostUsd: number
  decision?: SystemOneDecision
  nextStep?: string
}

export interface Approval {
  id: string
  taskId?: string
  title: string
  description: string
  requestedBy: string
  status: ApprovalStatus
  createdAt: string
}

export interface BudgetLine {
  label: string
  amountUsd: number
  share: number
}

export interface SessionBudget {
  simulated: true
  capUsd: number
  spentUsd: number
  lines: BudgetLine[]
}

export interface SystemOneRecommendation {
  role: string
  model: string
  reason: string
}

export interface SystemOneDecision {
  objectiveId?: string | null
  simulated: boolean
  provider: string
  model: string | null
  costUsd: number | null
  providerCost: number | null
  costUnit: string | null
  usage: Record<string, number>
  category: TaskCategory
  difficulty: Difficulty
  risk: RiskLevel
  confidence: number | null
  probabilities: Record<string, number>
  formation: TeamFormation
  rationale: string
  recommendations: SystemOneRecommendation[]
}

export interface PlanTask {
  id: string
  title: string
  assignee: string
  nextStep: string
}

export interface PlanResponse {
  objectiveId?: string | null
  simulated: boolean
  provider: string
  model: string | null
  costUsd: number | null
  providerCost: number | null
  costUnit: string | null
  usage: Record<string, number>
  summary: string
  tasks: PlanTask[]
  nextSteps: string[]
}

export interface ProviderHealth {
  provider: string
  model: string | null
  configured: boolean
}

export interface OrchestratorHealth {
  status: 'ok'
  mode: 'simulated' | 'partial' | 'real'
  providers: {
    system_one: ProviderHealth
    system_two: ProviderHealth
  }
}

export interface TimelineEvent {
  id: string
  occurredAt: string
  eventType: string
  actor: string
  summary: string
  objectiveId: string | null
  objective: string | null
  action: string
  result: string
}

export interface DaimonState {
  presence: PresenceMode
  agents: Agent[]
  tasks: Task[]
  approvals: Approval[]
  budget: SessionBudget
  timeline: TimelineEvent[]
  timelineTotal: number
  objectives: PersistedObjective[]
  memories: MemoryRecord[]
  latestDecision: SystemOneDecision | null
  latestPlan: PlanResponse | null
  orchestratorHealth: OrchestratorHealth | null
  isSubmitting: boolean
  errorMessage: string | null
}
