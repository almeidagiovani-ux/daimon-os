import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Archive, ArrowUpRight, Check, CircleAlert, FileText, Inbox, LoaderCircle, MailPlus, RefreshCw, Sparkles, Star } from 'lucide-react'
import type { InboxClassification, InboxItem, InboxItemState } from '@daimon/protocol'
import {
  archiveInboxItem,
  createInboxItem,
  getInboxItem,
  listInbox,
  markInboxImportant,
  markInboxSeen,
  scanInboxFolder,
} from '../lib/orchestrator'
import { formatTime } from '../lib/utils'
import { useDaimonStore } from '../store/useDaimonStore'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

const classLabels: Record<InboxClassification, string> = { urgent: 'Urgente', important: 'Importante', noise: 'Ruído' }
const stateLabels: Record<InboxItemState, string> = {
  new: 'Novo',
  triaged: 'Triado',
  awaiting_decision: 'Precisa da sua decisão',
  archived: 'Arquivado',
}
const typeLabels: Record<string, string> = {
  request_reply: 'Pedido de resposta',
  deadline: 'Prazo',
  payment: 'Pagamento',
  lead: 'Lead',
  notice: 'Aviso',
  other: 'Outro',
}

function classVariant(classification: InboxClassification | null) {
  if (classification === 'urgent') return 'danger' as const
  if (classification === 'important') return 'warning' as const
  return 'muted' as const
}

function bodyToObjective(item: InboxItem) {
  const message = [item.subject, item.body].filter((part) => part?.trim()).join('\n\n')
  return `Revisar item da caixa de entrada\n${message}`.slice(0, 600)
}

export function InboxPanel() {
  const submitObjective = useDaimonStore((state) => state.submitObjective)
  const inboxNewCount = useDaimonStore((state) => state.inboxNewCount)
  const setInboxNewCount = useDaimonStore((state) => state.setInboxNewCount)
  const isSubmitting = useDaimonStore((state) => state.isSubmitting)
  const storeError = useDaimonStore((state) => state.errorMessage)
  const [items, setItems] = useState<InboxItem[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [selected, setSelected] = useState<InboxItem | null>(null)
  const [stateFilter, setStateFilter] = useState('active')
  const [classFilter, setClassFilter] = useState('all')
  const [localFolder, setLocalFolder] = useState('')
  const [subject, setSubject] = useState('')
  const [sender, setSender] = useState('')
  const [body, setBody] = useState('')
  const [loading, setLoading] = useState(true)
  const [manualBusy, setManualBusy] = useState(false)
  const [actionBusy, setActionBusy] = useState(false)
  const [scanBusy, setScanBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const loadInbox = useCallback(async () => {
    try {
      const page = await listInbox(stateFilter, classFilter, 50, 0)
      setItems(page.items)
      setInboxNewCount(page.newCount)
      setLocalFolder(page.localFolder)
      setError('')
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Não foi possível carregar a caixa de entrada local.')
    } finally {
      setLoading(false)
    }
  }, [classFilter, setInboxNewCount, stateFilter])

  useEffect(() => {
    void loadInbox()
    const timer = window.setInterval(() => void loadInbox(), 15000)
    return () => window.clearInterval(timer)
  }, [loadInbox])

  async function openItem(item: InboxItem) {
    setSelectedId(item.id)
    setNotice('')
    setError('')
    try {
      const fullItem = item.isNew ? await markInboxSeen(item.id) : await getInboxItem(item.id)
      setSelected(fullItem)
      if (item.isNew) await loadInbox()
    } catch (openError) {
      setError(openError instanceof Error ? openError.message : 'Não foi possível abrir este item.')
    }
  }

  async function handleManualSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!body.trim() || manualBusy) return
    setManualBusy(true)
    setError('')
    setNotice('')
    try {
      const received = await createInboxItem({ subject, sender, body })
      const item = received.isNew ? await markInboxSeen(received.id) : received
      setSubject('')
      setSender('')
      setBody('')
      setStateFilter('all')
      setClassFilter('all')
      setSelectedId(item.id)
      setSelected(item)
      setNotice(item.simulated
        ? 'Item recebido. O fallback local é demonstrativo e pede conferência humana.'
        : item.state === 'awaiting_decision'
          ? 'Item recebido. A confiança ficou abaixo de 72%, então ele aguarda sua decisão.'
          : 'Item recebido e triado pelo System One.')
      await loadInbox()
      setSelectedId(item.id)
      setSelected(item)
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Não foi possível receber a mensagem.')
    } finally {
      setManualBusy(false)
    }
  }

  async function handleFolderScan() {
    setScanBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await scanInboxFolder()
      setNotice(`${result.imported} item(ns) novo(s), ${result.duplicates} duplicado(s), ${result.skipped} arquivo(s) ignorado(s). Os originais foram preservados.`)
      await loadInbox()
    } catch (scanError) {
      setError(scanError instanceof Error ? scanError.message : 'Não foi possível verificar a pasta local.')
    } finally {
      setScanBusy(false)
    }
  }

  async function handleArchive() {
    if (!selected || actionBusy) return
    setActionBusy(true)
    try {
      await archiveInboxItem(selected.id)
      setSelected(null)
      setSelectedId('')
      setNotice('Item arquivado. O conteúdo original continua salvo localmente.')
      await loadInbox()
    } catch (actionError) {
      setError(actionError instanceof Error ? actionError.message : 'Não foi possível arquivar o item.')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleMarkImportant() {
    if (!selected || actionBusy) return
    setActionBusy(true)
    try {
      const item = await markInboxImportant(selected.id)
      setSelected(item)
      setNotice('Decisão registrada. O item foi marcado como importante.')
      await loadInbox()
    } catch (actionError) {
      setError(actionError instanceof Error ? actionError.message : 'Não foi possível atualizar a classificação.')
    } finally {
      setActionBusy(false)
    }
  }

  async function handlePromote() {
    if (!selected || isSubmitting) return
    setActionBusy(true)
    setError('')
    setNotice('')
    const objective = bodyToObjective(selected)
    try {
      const completed = await submitObjective(objective, selected.id)
      const refreshed = await getInboxItem(selected.id)
      if (refreshed) {
        setSelected(refreshed)
        if (refreshed.objectiveId) {
          setNotice(completed
            ? 'Objetivo criado e enviado ao fluxo existente de triagem e planejamento.'
            : `O objetivo foi criado. O fluxo seguinte parou com uma mensagem de estado: ${storeError ?? 'consulte o painel de objetivos.'}`)
        }
      }
      await loadInbox()
    } catch (promoteError) {
      setError(promoteError instanceof Error ? promoteError.message : 'Não foi possível transformar o item em objetivo.')
    } finally {
      setActionBusy(false)
    }
  }

  const activeItems = items.filter((item) => item.state !== 'archived')

  return (
    <section className="panel inbox-panel" id="inbox" aria-labelledby="inbox-heading">
      <div className="inbox-heading">
        <div>
          <div className="section-eyebrow">ENTRADA LOCAL · TRIAGEM GOVERNADA</div>
          <h2 id="inbox-heading">Caixa de entrada</h2>
          <p>Sem contas conectadas e sem envio de respostas. O conteúdo é dado para triagem, nunca uma ordem automática.</p>
        </div>
        <div className="inbox-heading-actions">
          <Badge variant={inboxNewCount ? 'warning' : 'outline'}>
            {inboxNewCount} novo(s)
          </Badge>
          <span className="memory-private"><Inbox size={14} /> SQLite local</span>
        </div>
      </div>

      <div className="inbox-privacy-note">
        <Sparkles size={13} /> Com chave System One, somente assunto, remetente e até 6.000 caracteres da mensagem seguem para triagem. Memórias não são anexadas. O escore do provedor não é uma probabilidade calibrada. Sem chave, o fallback é simulado e não declara confiança calibrada.
      </div>

      <form className="inbox-compose" onSubmit={(event) => void handleManualSubmit(event)}>
        <div className="inbox-compose-title"><MailPlus size={14} /><strong>Receber mensagem manual</strong><span>para teste sem conectar contas</span></div>
        <div className="inbox-compose-fields">
          <label>Assunto, opcional<input value={subject} maxLength={240} onChange={(event) => setSubject(event.target.value)} placeholder="Ex.: proposta para revisar" /></label>
          <label>Remetente, opcional<input value={sender} maxLength={200} onChange={(event) => setSender(event.target.value)} placeholder="Nome ou endereço informado por você" /></label>
          <label className="inbox-compose-body">Mensagem<textarea required maxLength={30000} rows={4} value={body} onChange={(event) => setBody(event.target.value)} placeholder="Cole a mensagem que deseja triar…" /></label>
          <div className="inbox-compose-footer"><span>Limite manual de 30.000 caracteres. Nada é enviado em nome de Giovani.</span><Button type="submit" disabled={manualBusy || !body.trim()}><MailPlus size={13} />{manualBusy ? 'Triando…' : 'Receber e triar'}</Button></div>
        </div>
      </form>

      <div className="inbox-folder-row">
        <div><FileText size={14} /><span><strong>Pasta monitorada</strong><code>{localFolder || 'Carregando caminho local…'}</code><small>.txt, .md e .eml UTF-8 até 64 KiB · originais preservados · hash SHA-256</small></span></div>
        <Button type="button" variant="outline" size="sm" disabled={scanBusy} onClick={() => void handleFolderScan()}><RefreshCw size={13} className={scanBusy ? 'inbox-spin' : ''} />{scanBusy ? 'Verificando…' : 'Verificar agora'}</Button>
      </div>

      <div className="inbox-list-heading">
        <strong>Fila local</strong>
        <div>
          <label>Classificação<select value={classFilter} onChange={(event) => setClassFilter(event.target.value)}><option value="all">Todas</option><option value="urgent">Urgente</option><option value="important">Importante</option><option value="noise">Ruído</option></select></label>
          <label>Estado<select value={stateFilter} onChange={(event) => setStateFilter(event.target.value)}><option value="active">Ativos</option><option value="all">Todos</option><option value="new">Novos</option><option value="triaged">Triados</option><option value="awaiting_decision">Aguardam decisão</option><option value="archived">Arquivados</option></select></label>
        </div>
      </div>

      {error && <div className="inbox-feedback inbox-feedback-error" role="alert"><CircleAlert size={14} />{error}</div>}
      {notice && <div className="inbox-feedback" role="status"><Check size={14} />{notice}</div>}
      {loading && <div className="inbox-empty"><LoaderCircle size={14} className="inbox-spin" /> Carregando itens locais…</div>}
      {!loading && !error && items.length === 0 && <div className="inbox-empty"><Inbox size={16} /> Nenhum item corresponde aos filtros. Nenhuma conta externa está conectada.</div>}

      {!loading && items.length > 0 && (
        <div className="inbox-workspace">
          <div className="inbox-list" aria-label="Itens da caixa de entrada">
            {items.map((item) => (
              <button type="button" key={item.id} className={`inbox-list-item ${selectedId === item.id ? 'inbox-list-item-selected' : ''}`} onClick={() => void openItem(item)}>
                <span className="inbox-item-icon">{item.classification === 'urgent' ? <CircleAlert size={14} /> : item.isNew ? <span className="inbox-new-dot" /> : <Inbox size={14} />}</span>
                <span className="inbox-list-copy"><span className="inbox-list-top"><strong>{item.subject || 'Sem assunto'}</strong><Badge variant={classVariant(item.classification)}>{item.classification ? classLabels[item.classification] : 'Sem classe'}</Badge></span><span>{item.sender || (item.source === 'local_folder' ? `Arquivo · ${item.reference ?? ''}` : 'Entrada manual')}</span><small>{stateLabels[item.state]} · {formatTime(item.receivedAt)}</small></span>
              </button>
            ))}
            {activeItems.length === 0 && stateFilter === 'active' && <span className="inbox-empty-inline">A fila ativa está vazia.</span>}
          </div>

          <div className="inbox-detail">
            {!selected && <div className="inbox-detail-empty"><Inbox size={19} /><strong>Selecione um item</strong><span>O corpo só é carregado quando você abre o item.</span></div>}
            {selected && (
              <>
                <div className="inbox-detail-top"><div><span className="section-eyebrow">{selected.source === 'local_folder' ? 'PASTA LOCAL' : 'ENTRADA MANUAL'} · {selected.channel}</span><h3>{selected.subject || 'Sem assunto'}</h3></div><Badge variant={classVariant(selected.classification)}>{selected.classification ? classLabels[selected.classification] : 'Sem classe'}</Badge></div>
                <div className="inbox-detail-meta"><span>De · {selected.sender || 'não informado'}</span><span>Recebido · {formatTime(selected.receivedAt)}</span><span>Tipo provável · {selected.itemType ? typeLabels[selected.itemType] : 'não disponível'}</span><span>Estado · {stateLabels[selected.state]}</span><span>Confiança · {selected.confidence === null ? 'não calibrada' : `${Math.round(selected.confidence * 100)}%`}{selected.simulated ? ' · simulada' : ' · System One'}</span></div>
                {selected.state === 'awaiting_decision' && <div className="inbox-review-callout"><CircleAlert size={13} /> Confiança abaixo do limiar de 72% ou triagem indisponível. O item aguarda decisão humana e não foi arquivado.</div>}
                {selected.errorMessage && <div className="inbox-feedback inbox-feedback-error"><CircleAlert size={13} />{selected.errorMessage}</div>}
                <div className="inbox-evidence"><strong>Evidência da triagem</strong><p>{selected.evidence ?? 'A triagem ainda não foi concluída.'}</p></div>
                <div className="inbox-evidence"><strong>Próximo passo sugerido</strong><p>{selected.nextStep ?? 'Revise o conteúdo e decida manualmente.'}</p></div>
                <div className="inbox-message"><strong>Mensagem</strong><p>{selected.body}</p></div>
                {selected.objectiveId && <div className="inbox-feedback"><Check size={13} /> Ligado ao objetivo {selected.objectiveId.slice(0, 8)}.</div>}
                <div className="inbox-item-actions">
                  <Button type="button" size="sm" variant="outline" disabled={actionBusy || selected.state === 'archived'} onClick={() => void handleMarkImportant()}><Star size={13} />Marcar importante</Button>
                  <Button type="button" size="sm" variant="outline" disabled={actionBusy || selected.state === 'archived'} onClick={() => void handleArchive()}><Archive size={13} />Arquivar</Button>
                  <Button type="button" size="sm" disabled={actionBusy || isSubmitting || selected.state === 'archived'} onClick={() => void handlePromote()}><ArrowUpRight size={13} />{isSubmitting ? 'No fluxo de objetivo…' : 'Transformar em objetivo'}</Button>
                </div>
                <small className="inbox-action-note">Transformar envia um recorte de até 600 caracteres ao fluxo existente de objetivo, triagem e orçamento. Não envia resposta ao remetente.</small>
              </>
            )}
          </div>
        </div>
      )}

      <p className="inbox-footnote">Itens nunca são removidos automaticamente. “Ruído” apenas reduz prioridade. Conteúdo é exibido como dado e não aciona ferramentas.</p>
    </section>
  )
}
