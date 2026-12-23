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
  | 'manual'
  | 'failed'
  | 'rejected'

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired'
export type ApprovalType = 'execute_plan' | 'spend_above_limit' | 'external_action'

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
export type InboxClassification = 'urgent' | 'important' | 'noise'
export type InboxItemState = 'new' | 'triaged' | 'awaiting_decision' | 'archived'
export type InboxItemType = 'request_reply' | 'deadline' | 'payment' | 'lead' | 'notice' | 'other'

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

export interface InboxItem {
  id: string
  source: 'manual' | 'local_folder'
  channel: string
  sender: string
  subject: string
  body?: string
  reference: string | null
  receivedAt: string
  state: InboxItemState
  classification: InboxClassification | null
  itemType: InboxItemType | null
  confidence: number | null
  probabilities: Partial<Record<InboxClassification, number>>
  evidence: string | null
  nextStep: string | null
  simulated: boolean
  isNew: boolean
  errorMessage: string | null
  objectiveId: string | null
  createdAt: string
  updatedAt: string
}

export interface InboxPage extends Page<InboxItem> {
  newCount: number
  localFolder: string
  acceptedExtensions: string[]
}

export interface InboxInput {
  subject?: string
  sender?: string
  body: string
}

export interface InboxScanResult {
  imported: number
  duplicates: number
  skipped: number
}

export interface PersistedObjective {
  id: string
  objective: string
  status: 'received' | 'triaged' | 'planned' | 'error'
  triage: SystemOneDecision | null
  plan: PlanResponse | null
  planExecution?: PlanExecution | null
  planState: 'not_started' | 'ready' | 'pending_approval' | 'running' | 'completed' | 'failed' | 'rejected' | 'expired'
  budgetLimitUsd: number | null
  estimatedCostUsd: number | null
  estimateBasis: string | null
  estimateModel: string | null
  actualCostUsd: number | null
  providerCost: number | null
  costUnit: string | null
  costRecordedAt: string | null
  currentApprovalId: string | null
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
  estimatedCostUsd: number | null
  decision?: SystemOneDecision
  nextStep?: string
  planObjectiveId?: string
  approvalId?: string | null
}

export interface ApprovalRequest {
  id: string
  type: ApprovalType
  objectiveId: string | null
  objective: string | null
  category: string | null
  difficulty: string | null
  confidence: number | null
  description: string
  estimatedCostUsd: number | null
  estimateBasis: string
  risk: RiskLevel | null
  status: ApprovalStatus
  requestedBy: string
  decidedBy: string | null
  decidedAt: string | null
  decisionReason: string | null
  createdAt: string
  expiresAt: string
  tool?: ToolApprovalInfo | null
}

export interface ToolApprovalInfo {
  skillId: string
  skillName: string
  commandId: string
  commandName: string
  parameterSummary: string
  permissions: ToolPermission[]
  risk: RiskLevel
  singleUse: true
}

export type ToolPermission = 'read_files' | 'write_files' | 'network' | 'process'

export interface SkillParameter {
  type: 'string' | 'integer' | 'number' | 'boolean'
  required: boolean
  default?: unknown
  description: string
  maxLength?: number
  minLength?: number
  minimum?: number
  maximum?: number
  enum?: unknown[]
}

export interface SkillCommand {
  id: string
  name: string
  description: string
  parameters: Record<string, SkillParameter>
  permissions: ToolPermission[]
  risk: RiskLevel
  requiresApproval: boolean
  limits: Record<string, number>
}

export interface SkillManifest {
  id: string
  name: string
  description: string
  commands: SkillCommand[]
}

export interface SkillsCatalog {
  items: SkillManifest[]
  total: number
  errors: Array<{ manifest: string; message: string }>
  allowedPermissions: ToolPermission[]
  workspace: string
  executionLimits?: {
    maxExecutableTasksPerPlan: number
    maxToolCallsPerObjective: number
  }
}

export interface ToolExecutionResult {
  status: 'completed' | 'approval_required' | 'error'
  skillId: string
  commandId: string
  approvalId?: string
  result?: unknown
  evidence?: string
  message?: string
  approval?: ApprovalRequest
}

export interface ToolExecutionRequest {
  skillId: string
  commandId: string
  parameters: Record<string, unknown>
  actor?: string
}

export interface CostEstimate {
  amountUsd: number | null
  model: string | null
  basis: string
  inputTokens: number | null
  outputTokens: number
  pricingSource: 'configured' | 'simulated' | 'unavailable'
  simulated: boolean
}

export interface BudgetOverview {
  defaultObjectiveLimitUsd: number
  dailyLimitUsd: number
  dailySpentUsd: number
  dailyReservedUsd: number
  dailyRemainingUsd: number
  dateUtc: string
  providerCostsToday: Array<{ unit: string; amount: number }>
}

export interface ObjectiveBudget {
  objectiveId: string
  limitUsd: number
  spentUsd: number
  reservedUsd: number
  remainingUsd: number
  estimatedCostUsd: number | null
  estimateBasis: string | null
  estimateModel: string | null
  actualCostUsd: number | null
  providerCost: number | null
  costUnit: string | null
  planState: string
}

export type PlanPreparation =
  | { status: 'ready'; objectiveId: string; estimateId: string; estimate: CostEstimate; budget: BudgetOverview & { objective: ObjectiveBudget } }
  | { status: 'approval_required'; approval: ApprovalRequest; estimate: CostEstimate; budget: BudgetOverview & { objective: ObjectiveBudget } }

export interface ApprovalDecisionResult {
  approval: ApprovalRequest
  plan: PlanResponse | null
  toolResult?: ToolExecutionResult | null
  execution?: PlanExecution | null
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
  tool?: PlanSkillCall
}

export interface PlanSkillCall {
  skillId: string
  commandId: string
  parameters: Record<string, unknown>
}

export type PlanTaskExecutionStatus = 'pending' | 'executing' | 'awaiting_approval' | 'completed' | 'manual' | 'rejected' | 'failed'

export interface PlanTaskExecution extends PlanTask {
  status: PlanTaskExecutionStatus
  position: number
  startedAt: string | null
  finishedAt: string | null
  actor: string | null
  evidence: string | null
  timelineEventId: string | null
  approvalId: string | null
  callCount: number
}

export interface PlanExecution {
  objectiveId: string
  status: 'not_started' | 'running' | 'awaiting_approval' | 'completed' | 'stopped' | 'limit_reached'
  actor: string | null
  startedAt: string | null
  updatedAt: string | null
  stopReason: string | null
  toolCalls: number
  skillTasksStarted: number
  limits: {
    maxExecutableTasksPerPlan: number
    maxToolCallsPerObjective: number
  }
  tasks: PlanTaskExecution[]
}

export interface PlanResponse {
  objectiveId?: string | null
  simulated: boolean
  provider: string
  model: string | null
  costUsd: number | null
  providerCost: number | null
  costUnit: string | null
  estimatedCostUsd: number | null
  estimateBasis: string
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
  approvals: ApprovalRequest[]
  budget: BudgetOverview
  objectiveBudget: ObjectiveBudget | null
  latestEstimate: CostEstimate | null
  timeline: TimelineEvent[]
  timelineTotal: number
  objectives: PersistedObjective[]
  memories: MemoryRecord[]
  latestDecision: SystemOneDecision | null
  latestPlan: PlanResponse | null
  orchestratorHealth: OrchestratorHealth | null
  latestToolResult: ToolExecutionResult | null
  inboxNewCount: number
  isSubmitting: boolean
  isExecutingPlan: boolean
  errorMessage: string | null
}
