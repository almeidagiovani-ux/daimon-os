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
  simulated: true
  category: TaskCategory
  difficulty: Difficulty
  risk: RiskLevel
  confidence: number
  formation: TeamFormation
  rationale: string
  recommendations: SystemOneRecommendation[]
}

export interface TimelineEvent {
  id: string
  occurredAt: string
  actor: string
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
  latestDecision: SystemOneDecision | null
}
