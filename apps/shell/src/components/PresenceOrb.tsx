import { Activity, Check, Headphones, LoaderCircle, Sparkles } from 'lucide-react'
import type { PresenceMode } from '@daimon/protocol'
import { Button } from './ui/button'

const modes: { id: PresenceMode; label: string; icon: typeof Headphones }[] = [
  { id: 'listening', label: 'Ouvindo', icon: Headphones },
  { id: 'thinking', label: 'Pensando', icon: Sparkles },
  { id: 'working', label: 'Trabalhando', icon: Activity },
  { id: 'awaiting_approval', label: 'Aprovação', icon: Check },
]

const modeCopy: Record<PresenceMode, { title: string; detail: string }> = {
  listening: { title: 'Estou ouvindo', detail: 'Pronto para receber um objetivo.' },
  thinking: { title: 'Estou pensando', detail: 'Organizando um plano local simulado.' },
  working: { title: 'Estou trabalhando', detail: 'A equipe simulada está em movimento.' },
  awaiting_approval: { title: 'Preciso de você', detail: 'Há uma decisão aguardando revisão.' },
}

interface PresenceOrbProps {
  mode: PresenceMode
  onChange: (mode: PresenceMode) => void
}

export function PresenceOrb({ mode, onChange }: PresenceOrbProps) {
  const current = modeCopy[mode]
  return (
    <section className={`presence-card mode-${mode}`} aria-labelledby="presence-title">
      <div className="section-kicker">
        <span className="live-dot" /> PRESENÇA DO DAIMON
        <span className="demo-label">SIMULAÇÃO</span>
      </div>
      <div className="orb-stage" aria-hidden="true">
        <div className="orb-halo" />
        <div className="orb-ring orb-ring-one"><i /></div>
        <div className="orb-ring orb-ring-two"><i /></div>
        <div className="orb-ring orb-ring-three"><i /></div>
        <div className="orb-core"><span /><span /><span /></div>
        <div className="orb-spark orb-spark-a" />
        <div className="orb-spark orb-spark-b" />
        <div className="orb-spark orb-spark-c" />
      </div>
      <div className="presence-copy">
        <div className="presence-state-icon">
          {mode === 'thinking' ? <LoaderCircle size={16} className="spin" /> : <Sparkles size={16} />}
        </div>
        <div>
          <h2 id="presence-title">{current.title}</h2>
          <p>{current.detail}</p>
        </div>
      </div>
      <div className="presence-modes" aria-label="Demonstrar estados do assistente">
        {modes.map(({ id, label, icon: Icon }) => (
          <Button
            key={id}
            size="sm"
            variant={mode === id ? 'secondary' : 'ghost'}
            aria-pressed={mode === id}
            onClick={() => onChange(id)}
          >
            <Icon size={14} /> {label}
          </Button>
        ))}
      </div>
      <div className="presence-footnote"><span className="tiny-pulse" /> ESTADO LOCAL · SEM AGENTES CONECTADOS</div>
    </section>
  )
}
