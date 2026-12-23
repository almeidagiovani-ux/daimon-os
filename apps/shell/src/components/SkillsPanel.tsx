import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { ArrowUpRight, Check, CircleAlert, LoaderCircle, LockKeyhole, ShieldCheck, Wrench } from 'lucide-react'
import type { SkillCommand, SkillManifest, SkillsCatalog, ToolExecutionResult } from '@daimon/protocol'
import { executeTool, listSkills } from '../lib/orchestrator'
import { useDaimonStore } from '../store/useDaimonStore'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

const riskLabels = { low: 'Baixo', medium: 'Médio', high: 'Alto' } as const
const permissionLabels: Record<string, string> = {
  read_files: 'Ler arquivos',
  write_files: 'Escrever arquivos',
  network: 'Rede pública',
  process: 'Processos',
}

function defaultsFor(command: SkillCommand) {
  return Object.fromEntries(Object.entries(command.parameters).map(([name, schema]) => [
    name,
    schema.default ?? (schema.type === 'boolean' ? false : schema.type === 'integer' || schema.type === 'number' ? 0 : ''),
  ]))
}

function parameterLabel(name: string, required: boolean) {
  const humanName = name === 'relativePath' ? 'Caminho relativo' : name === 'content' ? 'Texto' : name === 'url' ? 'URL pública' : name
  return required ? `${humanName} · obrigatório` : humanName
}

function ResultView({ result }: { result: ToolExecutionResult }) {
  const approval = result.status === 'approval_required'
  const failed = result.status === 'error'
  const prettyResult = result.result === undefined ? '' : JSON.stringify(result.result, null, 2)
  return (
    <div className={`tool-result ${failed ? 'tool-result-error' : approval ? 'tool-result-pending' : ''}`} aria-live="polite">
      <div className="tool-result-heading">
        {failed ? <CircleAlert size={14} /> : approval ? <LockKeyhole size={14} /> : <Check size={14} />}
        <strong>{failed ? 'Comando não executado' : approval ? 'Aprovação necessária' : 'Execução concluída'}</strong>
      </div>
      {result.evidence && <p>{result.evidence}</p>}
      {result.message && <p>{result.message}</p>}
      {approval && result.approval && <p>Pedido {result.approval.id.slice(0, 8)} enviado ao painel Aprovações. A autorização libera uma única execução.</p>}
      {prettyResult && <pre>{prettyResult}</pre>}
    </div>
  )
}

export function SkillsPanel() {
  const latestToolResult = useDaimonStore((state) => state.latestToolResult)
  const setLatestToolResult = useDaimonStore((state) => state.setLatestToolResult)
  const refreshWorkspace = useDaimonStore((state) => state.refreshWorkspace)
  const [catalog, setCatalog] = useState<SkillsCatalog | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [selectedSkillId, setSelectedSkillId] = useState('local-files')
  const [selectedCommandId, setSelectedCommandId] = useState('list_directory')
  const [parameters, setParameters] = useState<Record<string, unknown>>({})
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    let active = true
    void listSkills().then((response) => {
      if (active) {
        setCatalog(response)
        setLoadError('')
      }
    }).catch((error: unknown) => {
      if (active) setLoadError(error instanceof Error ? error.message : 'Não foi possível listar as skills.')
    }).finally(() => {
      if (active) setLoading(false)
    })
    return () => { active = false }
  }, [])

  const selectedSkill = useMemo(
    () => catalog?.items.find((skill) => skill.id === selectedSkillId) ?? catalog?.items[0] ?? null,
    [catalog, selectedSkillId],
  )
  const selectedCommand = selectedSkill?.commands.find((command) => command.id === selectedCommandId) ?? selectedSkill?.commands[0] ?? null

  useEffect(() => {
    if (selectedSkill && selectedSkill.id !== selectedSkillId) setSelectedSkillId(selectedSkill.id)
  }, [selectedSkill, selectedSkillId])

  useEffect(() => {
    if (selectedCommand) setParameters(defaultsFor(selectedCommand))
  }, [selectedCommand, selectedSkill?.id])

  async function submit(event: FormEvent<HTMLFormElement>, skill: SkillManifest, command: SkillCommand) {
    event.preventDefault()
    setBusy(true)
    setActionError('')
    try {
      const result = await executeTool({ skillId: skill.id, commandId: command.id, parameters, actor: 'Giovani' })
      setLatestToolResult(result)
      if (result.status === 'approval_required') await refreshWorkspace()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : 'Não foi possível executar o comando da skill.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel skills-panel" id="skills" aria-labelledby="skills-heading">
      <div className="skills-heading">
        <div>
          <div className="section-eyebrow">FERRAMENTAS LOCAIS · ACESSO GOVERNADO</div>
          <h2 id="skills-heading">Skills</h2>
          <p>Comandos tipados passam pelo broker local. Arquivos ficam na pasta de trabalho configurada, e permissões elevadas pedem uma aprovação de uso único.</p>
        </div>
        <span className="memory-private"><ShieldCheck size={14} /> Broker local</span>
      </div>

      {loading && <div className="skills-empty"><LoaderCircle size={15} className="tool-spinner" /> Carregando manifesto de skills…</div>}
      {!loading && loadError && <div className="skills-empty skills-error" role="alert"><CircleAlert size={15} /> {loadError}</div>}
      {!loading && !loadError && catalog && (
        <>
          <div className="skills-policy">
            <span><LockKeyhole size={12} /> Permissões concedidas nesta sessão</span>
            <div>{catalog.allowedPermissions.length ? catalog.allowedPermissions.map((permission) => <Badge key={permission} variant="outline">{permissionLabels[permission] ?? permission}</Badge>) : <Badge variant="muted">Nenhuma</Badge>}</div>
          </div>
          {catalog.items.length === 0 && <div className="skills-empty">Nenhum manifesto válido foi carregado. Comandos de manifestos inválidos ficam indisponíveis.</div>}
          {catalog.errors.map((error) => <div className="skills-manifest-error" role="status" key={error.manifest}><CircleAlert size={13} /><span><strong>{error.manifest}</strong> · {error.message}</span></div>)}
          <div className="skills-grid">
            {catalog.items.map((skill) => (
              <article className={`skill-card ${selectedSkill?.id === skill.id ? 'skill-card-selected' : ''}`} key={skill.id}>
                <div className="skill-card-top">
                  <span className="skill-icon"><Wrench size={15} /></span>
                  <div><h3>{skill.name}</h3><span>{skill.id}</span></div>
                </div>
                <p>{skill.description}</p>
                <div className="skill-command-list">
                  {skill.commands.map((command) => (
                    <button
                      type="button"
                      className={`skill-command-choice ${selectedSkill?.id === skill.id && selectedCommand?.id === command.id ? 'selected' : ''}`}
                      key={command.id}
                      onClick={() => { setSelectedSkillId(skill.id); setSelectedCommandId(command.id) }}
                    >
                      <span><strong>{command.name}</strong><small>{command.description}</small></span>
                      <Badge variant={command.risk === 'high' ? 'danger' : command.risk === 'medium' ? 'warning' : 'muted'}>Risco {riskLabels[command.risk]}</Badge>
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>

          {selectedSkill && selectedCommand && (
            <form className="skill-execution" onSubmit={(event) => void submit(event, selectedSkill, selectedCommand)}>
              <div className="skill-execution-title">
                <div><span className="section-eyebrow">TESTE MANUAL</span><h3>{selectedSkill.name} · {selectedCommand.name}</h3></div>
                <Badge variant={selectedCommand.requiresApproval || selectedCommand.risk === 'high' ? 'warning' : 'outline'}>
                  {selectedCommand.requiresApproval || selectedCommand.risk === 'high' ? 'Exige aprovação' : 'Execução local'}
                </Badge>
              </div>
              <p>{selectedCommand.description}</p>
              <div className="skill-permissions">
                <span>Permissões pedidas</span>
                {selectedCommand.permissions.map((permission) => <Badge key={permission} variant="outline">{permissionLabels[permission] ?? permission}</Badge>)}
                {selectedCommand.permissions.length === 0 && <Badge variant="muted">Nenhuma</Badge>}
              </div>
              <div className="skill-form-fields">
                {Object.entries(selectedCommand.parameters).map(([name, schema]) => (
                  <label className={name === 'content' ? 'skill-field-wide' : ''} key={name}>
                    {parameterLabel(name, schema.required)}
                    {schema.type === 'boolean' ? (
                      <input type="checkbox" checked={Boolean(parameters[name])} onChange={(event) => setParameters((current) => ({ ...current, [name]: event.target.checked }))} />
                    ) : name === 'content' ? (
                      <textarea maxLength={schema.maxLength} rows={4} value={String(parameters[name] ?? '')} onChange={(event) => setParameters((current) => ({ ...current, [name]: event.target.value }))} />
                    ) : (
                      <input
                        type={schema.type === 'integer' || schema.type === 'number' ? 'number' : 'text'}
                        required={schema.required}
                        maxLength={schema.type === 'string' ? schema.maxLength : undefined}
                        value={String(parameters[name] ?? '')}
                        placeholder={name === 'relativePath' ? 'Ex.: notas/ideias.txt' : name === 'url' ? 'https://example.org/' : undefined}
                        onChange={(event) => setParameters((current) => ({
                          ...current,
                          [name]: schema.type === 'integer' ? Number.parseInt(event.target.value, 10) || 0 : schema.type === 'number' ? Number(event.target.value) : event.target.value,
                        }))}
                      />
                    )}
                    <small>{schema.description}</small>
                  </label>
                ))}
              </div>
              {actionError && <div className="skills-manifest-error" role="alert"><CircleAlert size={13} /> {actionError}</div>}
              <div className="skill-execution-actions">
                <span>Limites declarados: {Object.entries(selectedCommand.limits).map(([key, value]) => `${key} ${value}`).join(' · ') || 'sem limite adicional'}</span>
                <Button type="submit" disabled={busy}><ArrowUpRight size={14} /> {busy ? 'Executando…' : 'Executar comando'}</Button>
              </div>
            </form>
          )}
          {latestToolResult && <ResultView result={latestToolResult} />}
          <p className="skills-footnote">Conteúdo de arquivos e páginas é exibido apenas como resultado. Não é encaminhado automaticamente aos provedores.</p>
        </>
      )}
    </section>
  )
}
