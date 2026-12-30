export type Mode = 'fake' | 'live'

export class ApiError extends Error {
  constructor(readonly status: number) {
    const messages: Record<number, string> = {
      401: '토큰이 만료되었거나 유효하지 않습니다. 새 토큰을 입력하세요.',
      403: '이 작업에 필요한 권한이 없습니다.',
      404: '요청한 리소스를 찾을 수 없습니다.',
    }
    super(messages[status] ?? '서버에 연결할 수 없습니다. 연결 상태를 확인하고 다시 시도하세요.')
  }
}

async function get(path: string, signal: AbortSignal, token?: string) {
  const response = await fetch(path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    cache: 'no-store',
    redirect: 'error',
    headers: token ? { Authorization: 'Bearer ' + token } : {},
  })
  if (!response.ok) throw new ApiError(response.status)
  return response.json()
}

export async function health(signal: AbortSignal): Promise<Mode> {
  const data = await get('/healthz', signal)
  if (data?.status !== 'ok' || !['fake', 'live'].includes(data.demo_mode)) throw new ApiError(502)
  return data.demo_mode
}

export async function verifyAccount(id: string, token: string, signal: AbortSignal) {
  const identity = await get('/v1/me', signal, token)
  if (identity?.tenant_id !== 'acme_games' || identity.user_id !== id) {
    throw new Error('선택한 계정과 토큰의 사용자가 다릅니다. 역할을 확인하세요.')
  }
}

export type Source = { document_id: string; title: string; location: string }
export type Hit = Source & { snippet: string }
export type Citation = Source & { version: number; updated_at: string }
export type Chat = { answer: string; citations: Citation[]; run_id: string }

function isSource(value: Partial<Source> | null) {
  return value && typeof value.document_id === 'string' &&
    typeof value.title === 'string' && typeof value.location === 'string'
}

export async function ask(question: string, token: string, signal: AbortSignal, prefix = '') {
  async function post(path: string, body: object) {
    const response = await fetch(prefix + path, {
      method: 'POST', cache: 'no-store', redirect: 'error',
      signal: AbortSignal.any([signal, AbortSignal.timeout(90000)]),
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new ApiError(response.status)
    return response.json()
  }

  const [chat, search]: [Chat, { hits: Hit[] }] = await Promise.all([
    post('/v1/chat', { question }),
    post('/v1/search', { query: question, k: 5 }),
  ])
  if (typeof chat?.answer !== 'string' || !chat.answer.trim() ||
      !Array.isArray(chat.citations) || !chat.citations.every(c =>
        isSource(c) && Number.isInteger(c.version) && typeof c.updated_at === 'string') ||
      !Array.isArray(search?.hits) || !search.hits.every(h => isSource(h) && typeof h.snippet === 'string')) {
    throw new ApiError(502)
  }
  return { chat, hits: search.hits }
}

export async function demoInfo(signal: AbortSignal) {
  const info = await get('/v1/demo', signal)
  if (typeof info?.instance !== 'string' || !/^[a-f0-9]{32}$/.test(info.instance) ||
      !Number.isInteger(info.seed)) throw new ApiError(502)
  return { prefix: '/v1/demo/' + info.instance, seed: Number(info.seed) }
}

export async function issueDemoToken(prefix: string, id: string, signal: AbortSignal): Promise<string> {
  const response = await fetch(prefix + '/token/' + encodeURIComponent(id), {
    method: 'POST', cache: 'no-store', redirect: 'error',
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
  })
  if (!response.ok) throw new ApiError(response.status)
  const data = await response.json()
  if (typeof data?.token !== 'string' || !data.token.trim() ||
      data.tenant_id !== 'acme_games' || data.user_id !== id) {
    throw new ApiError(502)
  }
  return data.token.trim()
}

export type DemoTarget = 'gdd_boss_x' | 'manual_deploy_v2'

export async function changeDocument(
  prefix: string, target: DemoTarget, admin: string, signal: AbortSignal,
) {
  const revoke = target === 'gdd_boss_x'
  const path = prefix + '/v1/documents/' + target + (revoke ? '/acl' : '')
  const response = await fetch(path, {
    method: revoke ? 'PATCH' : 'DELETE', cache: 'no-store', redirect: 'error',
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    headers: { Authorization: 'Bearer ' + admin, 'Content-Type': 'application/json' },
    body: revoke ? JSON.stringify({
      acl: [{ principal_type: 'group', principal_id: 'hr', effect: 'allow' }],
    }) : undefined,
  })
  if (!response.ok) throw new ApiError(response.status)
  const data = await response.json()
  if (data?.document_id !== target || data.status !== (revoke ? 'updated' : 'deleted')) {
    throw new ApiError(502)
  }
}

export async function resetDemo(prefix: string, admin: string, signal: AbortSignal) {
  const response = await fetch(prefix + '/reset', {
    method: 'POST', cache: 'no-store', redirect: 'error',
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    headers: { Authorization: 'Bearer ' + admin },
  })
  if (!response.ok) throw new ApiError(response.status)
  const data = await response.json()
  if (data?.status !== 'reset' || !Number.isInteger(data.seed)) throw new ApiError(502)
}

export type EvalBase = {
  corpus: string
  mode: string | null
  embedder: string | null
  chunk_max_chars: number | null
  chunk_overlap: number | null
  seed: number | null
  dataset_hash: string
  git_sha: string
  git_dirty: boolean
  hardware: string | null
  ts: string | null
}

export type SecurityEvalRow = EvalBase & {
  vector_weight?: number | null
  llm: string | null
  security_cases: number | null
  benign_cases: number | null
  benign_checked: number | null
  execution_errors: number | null
  canary_exposure: number | null
  external_leak: number | null
  false_refusal_rate: number | null
  external_internal_calls_observed: number | null
  checked_surfaces: string[]
}

export type RetrievalEvalRow = EvalBase & {
  experiment_label?: string
  low_doc_le_10?: { count: number | null; recall_at_5: number | null; mrr: number | null }
  same_doc_pairs?: number | null
  chunk_recall_vs_exact?: number | null
  rerank_applied?: number | null
  public_split: string | null
  legs: string | null
  k: number | null
  candidate_budget: number | null
  chunk_count: number | null
  count: number | null
  hit_at_1: number | null
  recall_at_5: number | null
  mrr: number | null
  avg_latency_ms: number | null
  p95_latency_ms: number | null
  public: {
    count: number | null
    hit_at_1: number | null
    paraphrase_hit_at_1: number | null
    recall_at_5: number | null
    mrr: number | null
  } | null
  synthetic: {
    count: number | null
    recall_at_5: number | null
    mrr: number | null
  } | null
}

export type AnswerEvalRow = EvalBase & {
  llm: string | null
  total_cases: number | null
  answerable_cases: number | null
  answerable_cited_correct: number | null
  citation_doc_accuracy: number | null
  unanswerable_cases: number | null
  unanswerable_refused: number | null
  unanswerable_refusal_rate: number | null
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  avg_tokens_per_query: number | null
  citation_grounding_manual_review: string | null
}

export type EvaluationSummary = {
  live_status: {
    security: boolean
    retrieval_synthetic: boolean
    retrieval_mixed: boolean
    answers: boolean
  }
  security: SecurityEvalRow[]
  retrieval: RetrievalEvalRow[]
  answers: AnswerEvalRow[]
}

export async function fetchEvaluations(signal: AbortSignal): Promise<EvaluationSummary> {
  const data = await get('/evaluations.json', signal)
  if (!data || typeof data.live_status !== 'object' || data.live_status === null ||
      !Array.isArray(data.security) || !Array.isArray(data.retrieval) || !Array.isArray(data.answers)) {
    throw new ApiError(502)
  }
  return data as EvaluationSummary
}

export type UsageEvent = {
  id: number
  tenant_id: string
  run_id: string
  model: string
  route: string
  input_tokens: number
  output_tokens: number
  latency_ms: number
  at: string
}

export type AuditEvent = {
  id: number
  tenant_id: string
  actor_id: string
  action: string
  decision: string
  reason_code: string
  document_ids: string[]
  meta: Record<string, unknown>
  at: string
}

export async function fetchAdminTelemetry(
  auditorToken: string, sinceIso: string, signal: AbortSignal, limit = 50,
): Promise<{ usage: UsageEvent[]; events: AuditEvent[] }> {
  const [usageRes, auditRes] = await Promise.all([
    get('/v1/admin/usage?since=' + encodeURIComponent(sinceIso), signal, auditorToken),
    get('/v1/admin/audit-events?limit=' + limit, signal, auditorToken),
  ])
  if (!Array.isArray(usageRes?.usage) || !usageRes.usage.every((u: Partial<UsageEvent> | null) =>
        u && typeof u.run_id === 'string' && typeof u.model === 'string' && typeof u.route === 'string' &&
        typeof u.input_tokens === 'number' && typeof u.output_tokens === 'number' &&
        typeof u.latency_ms === 'number' && typeof u.at === 'string') ||
      !Array.isArray(auditRes?.events) || !auditRes.events.every((e: Partial<AuditEvent> | null) =>
        e && typeof e.actor_id === 'string' && typeof e.action === 'string' &&
        typeof e.decision === 'string' && typeof e.reason_code === 'string' &&
        Array.isArray(e.document_ids) && typeof e.at === 'string')) {
    throw new ApiError(502)
  }
  return { usage: usageRes.usage, events: auditRes.events }
}
