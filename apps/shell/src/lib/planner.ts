import type {
  Difficulty,
  RiskLevel,
  SystemOneDecision,
  TaskCategory,
  TeamFormation,
} from '@daimon/protocol'

const matches = (text: string, expression: RegExp) => expression.test(text)

export function classifyObjective(objective: string): SystemOneDecision {
  const normalized = objective.toLocaleLowerCase('pt-BR')
  let category: TaskCategory = 'general'

  if (matches(normalized, /criar|escrever|construir|montar|desenhar|implementar/)) {
    category = 'creation'
  } else if (matches(normalized, /pesquisar|buscar|procurar|fontes|referências/)) {
    category = 'research'
  } else if (matches(normalized, /analisar|comparar|avaliar|investigar|revisar/)) {
    category = 'analysis'
  } else if (matches(normalized, /executar|alterar|instalar|publicar|enviar|apagar/)) {
    category = 'operations'
  }

  const hasSensitiveAction = matches(
    normalized,
    /apagar|excluir|publicar|deploy|pagamento|senha|credencial|produção|enviar para todos/,
  )
  const difficulty: Difficulty =
    normalized.length > 150 || matches(normalized, /várias etapas|múltiplas|sistema completo/)
      ? 'high'
      : normalized.length > 58 || matches(normalized, /comparar|integração|arquitetura/)
        ? 'medium'
        : 'low'
  const risk: RiskLevel = hasSensitiveAction ? 'high' : category === 'operations' ? 'medium' : 'low'
  const confidence = Math.max(0.58, Math.min(0.94, 0.92 - Math.max(0, normalized.length - 70) * 0.0015 - (risk === 'high' ? 0.12 : 0)))
  const formation: TeamFormation =
    risk === 'high' || difficulty === 'high'
      ? 'council'
      : difficulty === 'medium'
        ? 'team'
        : category === 'analysis' || category === 'research'
          ? 'duo'
          : 'solo'

  const recommendations = [
    {
      role: formation === 'solo' ? 'Executor' : 'Operário',
      model: 'modelo econômico (simulado)',
      reason: 'Capacidade suficiente para o primeiro rascunho.',
    },
  ]

  if (formation !== 'solo') {
    recommendations.push({
      role: 'Revisor',
      model: 'modelo supervisor (simulado)',
      reason: risk === 'high' ? 'Revisão reforçada antes de qualquer ação.' : 'Conferência do resultado e das evidências.',
    })
  }
  if (formation === 'council') {
    recommendations.push({
      role: 'Coordenador',
      model: 'modelo de coordenação (simulado)',
      reason: 'Divisão de etapas com decisão humana nos limites sensíveis.',
    })
  }

  const formationLabels: Record<TeamFormation, string> = {
    solo: 'Solo sugerido',
    duo: 'Dupla sugerida',
    team: 'Equipe sugerida',
    council: 'Conselho sugerido',
  }
  return {
    simulated: true,
    category,
    difficulty,
    risk,
    confidence,
    formation,
    rationale: `${formationLabels[formation]} pela combinação local de tipo, tamanho e risco.`,
    recommendations,
  }
}
