import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { invoke, isTauri } from '@tauri-apps/api/core'
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  Bell,
  Check,
  ChevronRight,
  CircleHelp,
  Clock3,
  Command,
  FileText,
  Inbox,
  Layers3,
  LockKeyhole,
  Plus,
  Play,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
  Wrench,
  Workflow,
  X,
  type LucideIcon,
} from 'lucide-react'
import type { ApprovalRequest, SystemOneDecision, TaskStatus } from '@daimon/protocol'
import { PresenceOrb } from './components/PresenceOrb'
import { BudgetPanel } from './components/BudgetPanel'
import { MemoryPanel } from './components/MemoryPanel'
import { SkillsPanel } from './components/SkillsPanel'
import { InboxPanel } from './components/InboxPanel'
import { Badge } from './components/ui/badge'
import { Button } from './components/ui/button'
import { useDaimonStore } from './store/useDaimonStore'
import { formatCurrency, formatTime } from './lib/utils'

interface NavItem {
  id: string
  label: string
  icon: LucideIcon
  count?: number
}

const statusLabels: Record<TaskStatus, string> = {
  queued: 'Na fila',
  running: 'Em andamento',
  waiting_approval: 'Aguardando aprovação',
  completed: 'Concluída',
  manual: 'Manual',
  failed: 'Falhou',
  rejected: 'Recusada',
}

const categoryLabels: Record<SystemOneDecision['category'], string> = {
  creation: 'Criação',
  research: 'Pesquisa',
  analysis: 'Análise',
  operations: 'Operação',
  general: 'Geral',
}

const difficultyLabels: Record<SystemOneDecision['difficulty'], string> = {
  low: 'Baixa',
  medium: 'Média',
  high: 'Alta',
}

const riskLabels: Record<SystemOneDecision['risk'], string> = {
  low: 'Baixo',
  medium: 'Médio',
  high: 'Alto',
}

const formatApiCost = (amount: number) =>
  new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  }).format(amount)

const formationLabels: Record<SystemOneDecision['formation'], string> = {
  solo: 'Solo',
  duo: 'Dupla',
  team: 'Equipe',
  council: 'Conselho',
}

function SectionTitle({
  eyebrow,
  title,
  trailing,
}: {
  eyebrow?: string
  title: string
  trailing?: ReactNode
}) {
  return (
    <div className="section-title-row">
      <div>
        {eyebrow && <div className="section-eyebrow">{eyebrow}</div>}
        <h2>{title}</h2>
      </div>
      {trailing}
    </div>
  )
}

function ApprovalRow({ approval }: { approval: ApprovalRequest }) {
  const resolveApproval = useDaimonStore((state) => state.resolveApproval)
  const latestToolResult = useDaimonStore((state) => state.latestToolResult)
  const [busy, setBusy] = useState(false)
  const pending = approval.status === 'pending'
  const approved = approval.status === 'approved'
  const statusLabel = pending ? 'Pendente' : approved ? 'Aprovada' : approval.status === 'rejected' ? 'Recusada' : 'Expirada'
  const statusVariant = pending ? 'warning' : approved ? 'success' : approval.status === 'rejected' ? 'danger' : 'muted'
  const typeLabel = approval.type === 'spend_above_limit'
    ? 'Gasto acima do limite'
    : approval.type === 'execute_plan'
      ? 'Continuar planejamento de risco alto'
      : approval.tool ? `${approval.tool.commandName} · uso único` : 'Ação externa futura'
  const matchingToolResult = approval.tool && latestToolResult?.approvalId === approval.id ? latestToolResult : null

  async function decide(status: 'approved' | 'rejected') {
    setBusy(true)
    try {
      await resolveApproval(approval.id, status)
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className={`approval-item ${pending ? 'approval-pending' : ''}`}>
      <div className="approval-icon">
        {pending ? <LockKeyhole size={17} /> : approved ? <Check size={17} /> : <X size={17} />}
      </div>
      <div className="approval-content">
        <div className="approval-topline">
          <h3>{typeLabel}</h3>
          <Badge variant={statusVariant}>{statusLabel}</Badge>
        </div>
        <p>{approval.description}</p>
        <div className="approval-meta">
          <span>{approval.objective ?? 'Ação sem objetivo vinculado'}</span>
          <span>Classificação {approval.category ?? 'não informada'} · dificuldade {approval.difficulty ?? 'não informada'}</span>
          <span>Risco {approval.risk ? riskLabels[approval.risk] : '—'} · confiança {approval.confidence === null ? 'não informada' : `${Math.round(approval.confidence * 100)}%`}</span>
          <span><Clock3 size={12} /> Solicitada {formatTime(approval.createdAt)}</span>
        </div>
        {approval.tool && <div className="approval-tool-details"><span>Skill · {approval.tool.skillName}</span><span>Comando · {approval.tool.commandName}</span><span>Parâmetros · {approval.tool.parameterSummary}</span><span>Permissões · {approval.tool.permissions.join(', ') || 'nenhuma'} · risco {riskLabels[approval.tool.risk]} · uma execução</span></div>}
        {!approval.tool && <div className="approval-cost"><strong>{approval.estimatedCostUsd === null ? 'Custo estimado não informado' : `Estimativa ${formatApiCost(approval.estimatedCostUsd)}`}</strong><span>{approval.estimateBasis}</span></div>}
        {pending && <div className="approval-expiry">Válida até {formatTime(approval.expiresAt)} · decisão registrada como Giovani</div>}
        {!pending && <div className="approval-expiry">Decidida por {approval.decidedBy ?? 'Daimon OS'} · {approval.decidedAt ? formatTime(approval.decidedAt) : 'sem horário'}{approval.decisionReason ? ` · ${approval.decisionReason}` : ''}</div>}
        {pending && (
          <div className="approval-actions">
            <Button size="sm" disabled={busy} onClick={() => void decide('approved')}>
              <Check size={14} /> {busy ? 'Registrando…' : approval.tool ? 'Aprovar e executar uma vez' : 'Aprovar e continuar'}
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void decide('rejected')}>
              <X size={14} /> Recusar
            </Button>
          </div>
        )}
        {matchingToolResult && <div className="approval-tool-result"><span>{matchingToolResult.status === 'completed' ? matchingToolResult.evidence : matchingToolResult.message ?? 'A execução foi concluída.'}</span><Button type="button" variant="ghost" size="sm" onClick={() => document.getElementById('skills')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>Ver em Skills <ArrowUpRight size={12} /></Button></div>}
      </div>
    </article>
  )
}

function App() {
  const presence = useDaimonStore((state) => state.presence)
  const setPresence = useDaimonStore((state) => state.setPresence)
  const agents = useDaimonStore((state) => state.agents)
  const tasks = useDaimonStore((state) => state.tasks)
  const objectives = useDaimonStore((state) => state.objectives)
  const approvals = useDaimonStore((state) => state.approvals)
  const timeline = useDaimonStore((state) => state.timeline)
  const timelineTotal = useDaimonStore((state) => state.timelineTotal)
  const latestDecision = useDaimonStore((state) => state.latestDecision)
  const latestPlan = useDaimonStore((state) => state.latestPlan)
  const executePlanTasks = useDaimonStore((state) => state.executePlanTasks)
  const isExecutingPlan = useDaimonStore((state) => state.isExecutingPlan)
  const orchestratorHealth = useDaimonStore((state) => state.orchestratorHealth)
  const isSubmitting = useDaimonStore((state) => state.isSubmitting)
  const errorMessage = useDaimonStore((state) => state.errorMessage)
  const refreshWorkspace = useDaimonStore((state) => state.refreshWorkspace)
  const loadMoreTimeline = useDaimonStore((state) => state.loadMoreTimeline)
  const submitObjective = useDaimonStore((state) => state.submitObjective)
  const inboxNewCount = useDaimonStore((state) => state.inboxNewCount)
  const [objective, setObjective] = useState('')
  const [activeNav, setActiveNav] = useState('overview')
  const [desktopReady, setDesktopReady] = useState(() => !isTauri())
  const [desktopStarting, setDesktopStarting] = useState(false)
  const [desktopStartupError, setDesktopStartupError] = useState('')

  const connectDesktopOrchestrator = useCallback(async () => {
    setDesktopStarting(true)
    setDesktopStartupError('')
    try {
      const status = await invoke<{ connected: boolean }>('ensure_orchestrator')
      if (!status.connected) throw new Error('O orquestrador local não confirmou a conexão.')
      setDesktopReady(true)
      await refreshWorkspace()
    } catch (error) {
      setDesktopReady(false)
      setDesktopStartupError(error instanceof Error ? error.message : 'Não foi possível iniciar o orquestrador local.')
    } finally {
      setDesktopStarting(false)
    }
  }, [refreshWorkspace])

  useEffect(() => {
    if (isTauri()) {
      void connectDesktopOrchestrator()
      return
    }
    void refreshWorkspace()
  }, [connectDesktopOrchestrator, refreshWorkspace])

  const pendingApprovals = approvals.filter((approval) => approval.status === 'pending').length
  const latestObjective = latestPlan?.objectiveId ? objectives.find((item) => item.id === latestPlan.objectiveId) : undefined
  const latestExecution = latestObjective?.planExecution
  const finishedTaskCount = latestExecution?.tasks.filter((task) => ['completed', 'manual', 'rejected', 'failed'].includes(task.status)).length ?? 0
  const navItems: NavItem[] = [
    { id: 'overview', label: 'Visão geral', icon: Command },
    { id: 'agents', label: 'Equipe', icon: Users },
    { id: 'tasks', label: 'Tarefas', icon: Workflow },
    { id: 'approvals', label: 'Aprovações', icon: ShieldCheck, count: pendingApprovals },
    { id: 'memory', label: 'Memória', icon: Layers3 },
    { id: 'skills', label: 'Skills', icon: Wrench },
    { id: 'inbox', label: 'Caixa de entrada', icon: Inbox, count: inboxNewCount },
  ]

  function navigateTo(id: string) {
    setActiveNav(id)
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!objective.trim() || isSubmitting) return
    void submitObjective(objective).then((submitted) => { if (submitted) setObjective('') })
  }

  const systemOneLabel = latestDecision
    ? latestDecision.simulated
      ? 'System One · simulado'
      : `System One · ${latestDecision.provider}${latestDecision.model ? ` · ${latestDecision.model}` : ''}`
    : orchestratorHealth?.providers.system_one.configured
      ? `System One · ${orchestratorHealth.providers.system_one.provider}`
      : 'System One · simulado'
  const orchestratorLabel = desktopStarting
    ? 'ORQUESTRADOR · INICIANDO'
    : desktopStartupError
      ? 'ORQUESTRADOR · INDISPONÍVEL'
      : orchestratorHealth?.mode === 'real'
        ? 'ORQUESTRADOR · CONECTADO'
        : orchestratorHealth?.mode === 'partial'
          ? 'ORQUESTRADOR · PARCIAL'
          : orchestratorHealth?.mode === 'simulated'
            ? 'ORQUESTRADOR · SIMULADO'
            : 'ORQUESTRADOR · INDISPONÍVEL'

  const demoPrompts = [
    'Organize as próximas etapas deste projeto',
    'Compare duas opções para a próxima tarefa',
  ]
  const dateLabel = new Intl.DateTimeFormat('pt-BR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(new Date())

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Navegação principal">
        <button className="brand-lockup" onClick={() => navigateTo('overview')} aria-label="Daimon, início">
          <span className="brand-mark"><span /><span /><span /></span>
          <span className="brand-wordmark">daimon<span>os</span></span>
          <span className="brand-version">0.1</span>
        </button>
        <div className="workspace-switcher">
          <span className="workspace-avatar">G</span>
          <span className="workspace-name"><strong>Espaço local</strong><small>Sessão de demonstração</small></span>
          <ChevronRight size={15} />
        </div>
        <div className="nav-label">ESPAÇO DE TRABALHO</div>
        <nav className="main-nav">
          {navItems.map(({ id, label, icon: Icon, count }) => (
            <button
              key={id}
              className={`nav-item ${activeNav === id ? 'active' : ''}`}
              onClick={() => navigateTo(id)}
              aria-current={activeNav === id ? 'page' : undefined}
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {count ? <span className="nav-count">{count}</span> : null}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-local-card">
            <span className="local-shield"><ShieldCheck size={16} /></span>
            <div><strong>Orquestrador local</strong><small>{orchestratorHealth ? orchestratorHealth.mode === 'real' ? 'Dois provedores configurados' : orchestratorHealth.mode === 'partial' ? 'Configuração parcial' : 'Fallback simulado' : 'Serviço indisponível'}</small></div>
            <span className="local-indicator" />
          </div>
          <button className="nav-item help-link" onClick={() => navigateTo('limits')}>
            <CircleHelp size={17} strokeWidth={1.8} /><span>Sobre este protótipo</span>
          </button>
          <div className="sidebar-user">
            <span className="user-avatar">G</span>
            <div><strong>Giovani</strong><small>Responsável pelo espaço</small></div>
            <button className="user-more" aria-label="Mais opções"><span>···</span></button>
          </div>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="breadcrumb"><span>Espaço local</span><ChevronRight size={14} /><strong>Visão geral</strong></div>
          <div className="topbar-right">
            <span className="environment-pill"><span /> {orchestratorLabel}</span>
            <button className="icon-button notification-button" aria-label={`${pendingApprovals} aprovações pendentes`} onClick={() => navigateTo('approvals')}>
              <Bell size={17} />{pendingApprovals > 0 && <i />}
            </button>
            <span className="topbar-date">{dateLabel}</span>
          </div>
        </header>

        <main className="workspace-content" id="overview">
          <div className="page-heading">
            <div>
              <div className="page-overline"><span className="heading-mark"><Sparkles size={13} /></span> BOM DIA, GIOVANI</div>
              <h1>O que vamos <em>fazer</em> hoje?</h1>
              <p>Um espaço compartilhado para transformar objetivos em trabalho coordenado.</p>
            </div>
            <Button variant="outline" size="sm" onClick={() => navigateTo('limits')}>
              <FileText size={15} /> Sobre esta versão
            </Button>
          </div>

          <section className="hero-grid" aria-label="Presença e novo objetivo">
            <PresenceOrb mode={presence} onChange={setPresence} />

            <section className="command-card" aria-labelledby="command-heading">
              <div className="command-card-head">
                <div className="section-kicker"><span className="kicker-line" /> NOVO OBJETIVO</div>
                <Badge variant={latestDecision?.simulated === false ? 'success' : 'muted'}>{systemOneLabel}</Badge>
              </div>
              <h2 id="command-heading">Pode começar por aqui.</h2>
              <p className="command-intro">Descreva o que você quer alcançar. A shell envia o objetivo ao orquestrador local para triagem e planejamento.</p>
              <form onSubmit={handleSubmit} className="command-form">
                <label className="sr-only" htmlFor="objective-input">Seu objetivo para o Daimon</label>
                <textarea
                  id="objective-input"
                  value={objective}
                  onChange={(event) => setObjective(event.target.value)}
                  placeholder="Ex.: mapeie as etapas para revisar a documentação do projeto…"
                  rows={3}
                  maxLength={600}
                />
                <div className="composer-footer">
                  <span><LockKeyhole size={13} /> A chave permanece no servidor local</span>
                  <Button type="submit" disabled={!objective.trim() || isSubmitting || !desktopReady || desktopStarting}>
                    {isSubmitting ? 'Analisando…' : 'Analisar objetivo'} <ArrowRight size={15} />
                  </Button>
                </div>
              </form>
              {desktopStartupError && (
                <div className="desktop-startup-error" role="alert">
                  <span>{desktopStartupError}</span>
                  <Button variant="outline" size="sm" disabled={desktopStarting} onClick={() => void connectDesktopOrchestrator()}>
                    {desktopStarting ? 'Iniciando…' : 'Tentar novamente'}
                  </Button>
                </div>
              )}
              {errorMessage && <div className="orchestrator-error" role="alert">{errorMessage}</div>}
              <div className="prompt-suggestions">
                <span>EXPERIMENTE</span>
                {demoPrompts.map((prompt) => (
                  <button key={prompt} onClick={() => setObjective(prompt)}>{prompt}<ArrowUpRight size={12} /></button>
                ))}
              </div>

              <div className="decision-card" aria-live="polite">
                <div className="decision-head">
                  <span className="decision-icon"><Activity size={15} /></span>
                  <div><strong>{latestDecision ? (latestDecision.simulated ? 'Triagem simulada concluída' : 'Triagem do provedor concluída') : 'Triagem pronta para iniciar'}</strong><small>{latestDecision ? latestDecision.rationale : 'A classificação será exibida após o envio do objetivo'}</small></div>
                  {latestDecision?.simulated && <span className="decision-simulated">SIM</span>}
                </div>
                <div className="decision-stats">
                  <div><span>TIPO</span><strong>{latestDecision ? categoryLabels[latestDecision.category] : '—'}</strong></div>
                  <div><span>DIFICULDADE</span><strong>{latestDecision ? difficultyLabels[latestDecision.difficulty] : '—'}</strong></div>
                  <div><span>RISCO</span><strong className={latestDecision?.risk === 'high' ? 'text-warning' : ''}>{latestDecision ? riskLabels[latestDecision.risk] : '—'}</strong></div>
                  <div><span>CONFIANÇA</span><strong>{latestDecision?.confidence === null || !latestDecision ? '—' : `${Math.round(latestDecision.confidence * 100)}%`}</strong></div>
                  <div><span>FORMAÇÃO</span><strong>{latestDecision ? formationLabels[latestDecision.formation] : '—'}</strong></div>
                </div>
                {latestDecision && (
                  <div className="recommendations">
                    {latestDecision.recommendations.map((item) => (
                      <span key={item.role}><b>{item.role}</b>{item.model}</span>
                    ))}
                  </div>
                )}
                {latestDecision?.costUsd !== null && latestDecision?.costUsd !== undefined && (
                  <small className="provider-cost">System One informou {formatApiCost(latestDecision.costUsd)}.</small>
                )}
                {latestDecision?.providerCost !== null && latestDecision?.providerCost !== undefined && (
                  <small className="provider-cost">System One informou {latestDecision.providerCost} {latestDecision.costUnit ?? 'unidades do provedor'}.</small>
                )}
                {latestPlan && (
                  <div className="plan-summary">
                    <div><strong>{latestPlan.simulated ? 'Plano demonstrativo' : `Plano · ${latestPlan.provider}${latestPlan.model ? ` · ${latestPlan.model}` : ''}`}</strong><span>{latestPlan.summary}</span></div>
                    {latestPlan.nextSteps.length > 0 && <small>Próximo: {latestPlan.nextSteps[0]}</small>}
                    {latestPlan.estimatedCostUsd !== null && <small>Estimativa anterior ao provedor: {formatApiCost(latestPlan.estimatedCostUsd)}</small>}
                    <small>{latestPlan.estimateBasis}</small>
                    {latestPlan.costUsd === null && <small>Custo real em USD não informado.</small>}
                    {latestPlan.costUsd !== null && <small>Custo informado pela API: {formatApiCost(latestPlan.costUsd)}</small>}
                    {latestPlan.providerCost !== null && <small>Custo informado pela API: {latestPlan.providerCost} {latestPlan.costUnit ?? 'unidades do provedor'}</small>}
                    {latestExecution && <small>Execução {latestExecution.status.replace('_', ' ')} · {finishedTaskCount}/{latestExecution.tasks.length} tarefas processadas · skills {latestExecution.skillTasksStarted}/{latestExecution.limits.maxExecutableTasksPerPlan} · chamadas {latestExecution.toolCalls}/{latestExecution.limits.maxToolCallsPerObjective}{latestExecution.stopReason ? ` · ${latestExecution.stopReason}` : ''}</small>}
                    <div className="plan-execution-controls">
                      {latestExecution?.status === 'awaiting_approval' ? (
                        <Button type="button" size="sm" variant="outline" onClick={() => navigateTo('approvals')}><LockKeyhole size={13} /> Revisar aprovação da tarefa</Button>
                      ) : latestExecution?.status !== 'completed' && latestExecution?.status !== 'stopped' && (
                        <Button type="button" size="sm" disabled={isExecutingPlan || latestExecution?.status === 'limit_reached'} onClick={() => latestPlan.objectiveId && void executePlanTasks(latestPlan.objectiveId)}>
                          <Play size={13} /> {isExecutingPlan ? 'Processando tarefas…' : latestExecution?.status === 'limit_reached' ? 'Limite de execução atingido' : 'Processar tarefas do plano'}
                        </Button>
                      )}
                      <small>Skills passam pelo broker; aprovações pausam a sequência. Tarefas sem skill permanecem manuais.</small>
                    </div>
                  </div>
                )}
              </div>
            </section>
          </section>

          <div className="section-divider"><span>SESSÃO ATUAL</span><span>EXECUÇÃO GOVERNADA · EVIDÊNCIA LOCAL</span></div>

          <section className="middle-grid">
            <section className="panel team-panel" id="agents" aria-labelledby="team-heading">
              <SectionTitle
                eyebrow="COLABORAÇÃO"
                title="Equipe"
                trailing={<Button variant="ghost" size="sm" className="view-all" onClick={() => navigateTo('agents')}>Ver equipe <ArrowRight size={14} /></Button>}
              />
              <div className="team-summary"><span className="avatar-stack"><i>A</i><i>N</i><i>E</i></span><span>3 agentes de demonstração</span><Badge variant="success">{agents.filter((agent) => agent.status === 'working').length} em atividade</Badge></div>
              <div className="agent-list">
                {agents.map((agent, index) => (
                  <article className="agent-row" key={agent.id}>
                    <div className={`agent-avatar accent-${agent.accent}`}>{agent.name.slice(0, 1)}<i className={`agent-presence agent-${agent.status}`} /></div>
                    <div className="agent-main"><div className="agent-title"><strong>{agent.name}</strong><span>{agent.role}</span></div><p>{agent.currentTask}</p></div>
                    <div className="agent-cost"><strong>{formatCurrency(agent.estimatedCostUsd)}</strong><span>estimado</span></div>
                    <span className={`agent-state state-${agent.status}`}>{agent.status === 'working' ? 'Ativo' : agent.status === 'waiting' ? 'Em espera' : 'Disponível'}</span>
                    {index === 0 && <span className="agent-lead">COORD.</span>}
                  </article>
                ))}
              </div>
              <button className="text-action" onClick={() => navigateTo('tasks')}><Plus size={14} /> Ver como agentes podem ser associados a uma tarefa <ArrowRight size={13} /></button>
            </section>

            <section className="panel tasks-panel" id="tasks" aria-labelledby="tasks-heading">
              <SectionTitle eyebrow="QUADRO DE TRABALHO" title="Tarefas" trailing={<Badge variant="outline">{objectives.length} objetivo{objectives.length === 1 ? '' : 's'} · {tasks.length} tarefas</Badge>} />
              <div className="task-list">
                {tasks.length === 0 && <div className="task-empty">Ainda não há tarefas de plano persistidas. Objetivos e triagens permanecem salvos mesmo sem um plano concluído.</div>}
                {tasks.map((task, index) => (
                  <article className="task-card" key={task.id}>
                    <div className="task-index">{String(index + 1).padStart(2, '0')}</div>
                    <div className="task-main">
                      <div className="task-status-row"><Badge variant={task.status === 'waiting_approval' ? 'warning' : task.status === 'rejected' || task.status === 'failed' ? 'danger' : task.status === 'completed' ? 'success' : 'muted'}>{statusLabels[task.status]}</Badge><span>{formatTime(task.createdAt)}</span></div>
                      <h3>{task.objective}</h3>
                      <p>{task.evidence}</p>
                      <div className="task-assignees"><Users size={13} /> {task.assignees.join(' · ')} <span className="task-estimate"><Wallet size={12} /> {task.estimatedCostUsd === null ? 'custo estimado não informado' : `${formatCurrency(task.estimatedCostUsd)} estimado`}</span></div>
                    </div>
                    <button className="task-open" aria-label={`Detalhes de ${task.objective}`}><ChevronRight size={17} /></button>
                  </article>
                ))}
              </div>
              <div className="task-board-foot"><span><span className="tiny-pulse" /> QUADRO LOCAL</span><button onClick={() => navigateTo('approvals')}>Aprovações <span>{pendingApprovals}</span></button></div>
            </section>
          </section>

          <section className="bottom-grid">
            <section className="panel approvals-panel" id="approvals" aria-labelledby="approvals-heading">
              <SectionTitle
                eyebrow="CONTROLE HUMANO"
                title="Aprovações"
                trailing={<Badge variant={pendingApprovals ? 'warning' : 'success'}>{pendingApprovals ? `${pendingApprovals} pendente${pendingApprovals === 1 ? '' : 's'}` : 'Em dia'}</Badge>}
              />
              <p className="panel-description">Pedidos persistidos no SQLite. Aprovações de orçamento liberam planejamento; pedidos de ferramenta autorizam somente o comando descrito, uma vez.</p>
              <div className="approval-list">
                {approvals.map((approval) => <ApprovalRow key={approval.id} approval={approval} />)}
              </div>
              {approvals.filter((approval) => approval.status === 'pending').length === 0 && <div className="empty-state"><ShieldCheck size={18} /><span>Nenhum pedido pendente. Decisões anteriores permanecem na lista.</span></div>}
            </section>

            <section className="panel budget-panel" aria-labelledby="budget-heading">
              <SectionTitle eyebrow="CUSTO E LIMITES" title="Orçamento" />
              <BudgetPanel />
            </section>
          </section>

          <section className="panel timeline-panel" aria-labelledby="timeline-heading">
            <SectionTitle eyebrow="TRILHA AUDITÁVEL · SQLITE LOCAL" title="Linha do tempo" trailing={<Badge variant="outline"><span className="timeline-lock"><LockKeyhole size={11} /></span> Persistente neste dispositivo</Badge>} />
            <div className="timeline-list">
              {timeline.length === 0 && <div className="timeline-empty">Nenhum evento registrado ainda.</div>}
              {timeline.map((event, index) => (
                <article className="timeline-event" key={event.id}>
                  <span className={`timeline-mark ${index === 0 ? 'timeline-current' : ''}`}><span /></span>
                  <time>{formatTime(event.occurredAt)}</time>
                  <div className="timeline-description"><strong>{event.action}</strong><span>{event.result}</span>{event.objective && <small title={event.objective}>Objetivo · {event.objective}</small>}</div>
                  <div className="timeline-actor"><span className="actor-dot" />{event.actor}</div>
                </article>
              ))}
            </div>
            {timeline.length < timelineTotal && <Button variant="outline" size="sm" onClick={() => void loadMoreTimeline()}>Carregar eventos anteriores</Button>}
          </section>

          <section className="panel memory-panel" id="memory" aria-label="Memória local">
            <MemoryPanel />
          </section>

          <SkillsPanel />

          <InboxPanel />

          <footer className="prototype-footer" id="limits">
            <div><span className="footer-brand-mark"><Sparkles size={14} /></span><strong>Daimon OS</strong><span>Fundação e interface de demonstração</span></div>
            <div><span><span className="footer-status-dot" /> Shell → API local</span><span>SQLite local · memória não enviada a provedores</span><button onClick={() => navigateTo('overview')}>Voltar ao início <ArrowUpRight size={12} /></button></div>
          </footer>
        </main>
      </div>
    </div>
  )
}

export default App
