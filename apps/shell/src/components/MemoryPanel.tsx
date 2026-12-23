import { useState, type FormEvent } from 'react'
import { Check, Pencil, Plus, ShieldCheck, Trash2, X } from 'lucide-react'
import type { MemoryInput, MemoryRecord, MemoryType } from '@daimon/protocol'
import { useDaimonStore } from '../store/useDaimonStore'
import { formatTime } from '../lib/utils'
import { Button } from './ui/button'

const typeLabels: Record<MemoryType, string> = {
  person: 'Pessoa',
  project: 'Projeto',
  preference: 'Preferência',
  decision: 'Decisão',
  fact: 'Fato',
}

const emptyDraft: MemoryInput = { type: 'fact', title: '', content: '', evidence: '' }

export function MemoryPanel() {
  const memories = useDaimonStore((state) => state.memories)
  const createMemory = useDaimonStore((state) => state.createMemory)
  const updateMemory = useDaimonStore((state) => state.updateMemory)
  const deleteMemory = useDaimonStore((state) => state.deleteMemory)
  const [draft, setDraft] = useState<MemoryInput>(emptyDraft)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deletePendingId, setDeletePendingId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function edit(record: MemoryRecord) {
    setEditingId(record.id)
    setDraft({ type: record.type, title: record.title, content: record.content, evidence: record.evidence })
    setError(null)
  }

  function cancelEdit() {
    setEditingId(null)
    setDraft(emptyDraft)
    setError(null)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (editingId) await updateMemory(editingId, draft)
      else await createMemory(draft)
      cancelEdit()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Não foi possível salvar a memória local.')
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: string) {
    setBusy(true)
    setError(null)
    try {
      await deleteMemory(id)
      setDeletePendingId(null)
      if (editingId === id) cancelEdit()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Não foi possível apagar a memória local.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="memory-content">
      <div className="memory-heading">
        <div>
          <div className="section-eyebrow">ARMAZENAMENTO LOCAL</div>
          <h2>Memória</h2>
          <p>Registros guardados neste dispositivo. A memória não é anexada nem enviada aos provedores.</p>
        </div>
        <span className="memory-private"><ShieldCheck size={14} /> SQLite local</span>
      </div>

      <form className="memory-form" onSubmit={(event) => void submit(event)}>
        <label>Tipo
          <select value={draft.type} onChange={(event) => setDraft({ ...draft, type: event.target.value as MemoryType })}>
            {Object.entries(typeLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select>
        </label>
        <label>Título
          <input required maxLength={160} value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} placeholder="Ex.: Preferência de planejamento" />
        </label>
        <label className="memory-form-wide">Conteúdo
          <textarea required maxLength={5000} rows={3} value={draft.content} onChange={(event) => setDraft({ ...draft, content: event.target.value })} placeholder="O que deve ficar registrado localmente?" />
        </label>
        <label className="memory-form-wide">Fonte ou evidência
          <input required maxLength={1000} value={draft.evidence} onChange={(event) => setDraft({ ...draft, evidence: event.target.value })} placeholder="De onde veio esta informação?" />
        </label>
        {error && <p className="memory-error" role="alert">{error}</p>}
        <div className="memory-form-actions">
          {editingId && <Button type="button" variant="ghost" size="sm" onClick={cancelEdit}><X size={13} /> Cancelar edição</Button>}
          <Button type="submit" disabled={busy}><Plus size={14} /> {busy ? 'Salvando…' : editingId ? 'Salvar alterações' : 'Adicionar memória'}</Button>
        </div>
      </form>

      <div className="memory-list" aria-live="polite">
        {memories.length === 0 ? (
          <div className="memory-empty">Ainda não há memórias locais. Os registros criados aqui ficam disponíveis após reiniciar o orquestrador.</div>
        ) : memories.map((record) => (
          <article className="memory-record" key={record.id}>
            <div className="memory-record-main">
              <div className="memory-record-meta"><span>{typeLabels[record.type]}</span><time>Atualizada {formatTime(record.updatedAt)}</time></div>
              <h3>{record.title}</h3>
              <p>{record.content}</p>
              <small>Fonte · {record.evidence}</small>
            </div>
            <div className="memory-record-actions">
              <button type="button" aria-label={`Editar ${record.title}`} onClick={() => edit(record)} disabled={busy}><Pencil size={14} /></button>
              {deletePendingId === record.id ? (
                <div className="memory-delete-confirm"><span>Apagar esta memória?</span><button type="button" onClick={() => void remove(record.id)} disabled={busy}><Check size={13} /> Apagar</button><button type="button" onClick={() => setDeletePendingId(null)}><X size={13} /> Cancelar</button></div>
              ) : <button type="button" aria-label={`Apagar ${record.title}`} onClick={() => setDeletePendingId(record.id)} disabled={busy}><Trash2 size={14} /></button>}
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}
