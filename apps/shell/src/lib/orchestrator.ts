import type {
  MemoryInput,
  MemoryRecord,
  OrchestratorHealth,
  Page,
  PlanResponse,
  PersistedObjective,
  SystemOneDecision,
  TimelineEvent,
} from '@daimon/protocol'

const baseUrl = (import.meta.env.VITE_ORCHESTRATOR_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')
const requestTimeoutMs = 20_000

async function requestJson<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), requestTimeoutMs)
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'omit',
      signal: controller.signal,
    })
    const payload: unknown = await response.json().catch(() => null)
    if (!response.ok) {
      const detail =
        typeof payload === 'object' && payload !== null && 'detail' in payload &&
        typeof payload.detail === 'string'
          ? payload.detail
          : 'O orquestrador recusou a solicitação. Verifique o serviço local.'
      throw new Error(detail)
    }
    return payload as T
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error('O orquestrador local demorou demais para responder. Tente novamente.')
    }
    if (error instanceof TypeError) {
      throw new Error('Não foi possível conectar ao orquestrador local. Confirme se ele está ativo em 127.0.0.1:8000.')
    }
    throw error
  } finally {
    window.clearTimeout(timeout)
  }
}

export function getOrchestratorHealth() {
  return requestJson<OrchestratorHealth>('/health')
}

export function triageObjective(objective: string) {
  return requestJson<SystemOneDecision>('/triage', 'POST', { objective })
}

export function createPlan(objective: string, triage: SystemOneDecision) {
  return requestJson<PlanResponse>('/plan', 'POST', { objective, triage })
}

export function listMemories(limit = 50, offset = 0) {
  return requestJson<Page<MemoryRecord>>(`/memories?limit=${limit}&offset=${offset}`)
}

export function createMemory(memory: MemoryInput) {
  return requestJson<MemoryRecord>('/memories', 'POST', memory)
}

export function updateMemory(id: string, memory: MemoryInput) {
  return requestJson<MemoryRecord>(`/memories/${encodeURIComponent(id)}`, 'PUT', memory)
}

export function deleteMemory(id: string) {
  return requestJson<null>(`/memories/${encodeURIComponent(id)}`, 'DELETE')
}

export function listObjectives(limit = 50, offset = 0) {
  return requestJson<Page<PersistedObjective>>(`/objectives?limit=${limit}&offset=${offset}`)
}

export function listTimeline(limit = 50, offset = 0) {
  return requestJson<Page<TimelineEvent>>(`/timeline?limit=${limit}&offset=${offset}`)
}

