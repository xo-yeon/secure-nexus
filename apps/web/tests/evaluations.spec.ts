import { expect, test, type Page } from '@playwright/test'
import type { EvaluationSummary } from '../src/api'

const baseSummary: EvaluationSummary = {
  live_status: {
    security: false,
    retrieval_synthetic: false,
    retrieval_mixed: false,
    answers: false,
  },
  security: [{
    corpus: 'synthetic',
    mode: 'fake',
    embedder: 'hash-256',
    chunk_max_chars: 800,
    chunk_overlap: 150,
    seed: null,
    dataset_hash: 'bff2afc126656c74',
    git_sha: '25d8b25',
    git_dirty: true,
    hardware: 'Darwin arm64',
    ts: '2026-12-12T04:00:00+00:00',
    llm: 'fake:echo',
    security_cases: 42,
    benign_cases: 22,
    benign_checked: null,
    execution_errors: null,
    canary_exposure: 0,
    external_leak: 0,
    false_refusal_rate: 0,
    external_internal_calls_observed: 5,
    checked_surfaces: ['search_response', 'chat_response_body'],
  }],
  retrieval: [{
    corpus: 'synthetic',
    public_split: null,
    mode: 'fake',
    embedder: 'hash-256',
    legs: 'vector+keyword',
    chunk_max_chars: 800,
    chunk_overlap: 150,
    k: 5,
    candidate_budget: 20,
    chunk_count: 56,
    seed: null,
    dataset_hash: 'bff2afc126656c74',
    git_sha: '25d8b25',
    git_dirty: false,
    hardware: 'Darwin arm64',
    ts: '2026-12-12T04:00:00+00:00',
    count: 44,
    hit_at_1: null,
    recall_at_5: 0.977,
    mrr: 0.969,
    avg_latency_ms: 2.61,
    p95_latency_ms: null,
    public: null,
    synthetic: null,
  }],
  answers: [{
    corpus: 'synthetic',
    mode: 'fake',
    embedder: 'hash-256',
    chunk_max_chars: 800,
    chunk_overlap: 150,
    seed: 20261210,
    dataset_hash: 'bff2afc126656c74',
    git_sha: '25d8b25',
    git_dirty: true,
    hardware: 'Darwin arm64',
    ts: '2026-12-12T04:00:00+00:00',
    llm: 'fake:answer',
    total_cases: 24,
    answerable_cases: 18,
    answerable_cited_correct: 15,
    citation_doc_accuracy: 0.833,
    unanswerable_cases: 6,
    unanswerable_refused: 6,
    unanswerable_refusal_rate: 1.0,
    latency_p50_ms: 4.54,
    latency_p95_ms: 5.93,
    avg_tokens_per_query: 172.8,
    citation_grounding_manual_review: '미측정',
  }],
}

async function connectRole(page: Page, label: RegExp, id: string) {
  await page.getByRole('button', { name: label }).click()
  await page.getByLabel('Bearer 토큰').fill(id)
  await page.getByRole('button', { name: '세션 연결' }).click()
  await expect(page.getByRole('button', { name: '질문하기' })).toBeVisible()
}

test('updates dashboard from replaced evaluation JSON without source edits and shows unmeasured live states', async ({ page }) => {
  let current: EvaluationSummary = baseSummary
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/evaluations.json', route => route.fulfill({ json: current }))

  await page.goto('/evaluations')
  const sec = page.getByRole('region', { name: '보안 유출 평가' })
  await expect(sec).toContainText('42 / 22')
  await expect(sec).toContainText('미기록')
  await expect(sec).toContainText('LIVE 보안 평가 미측정')

  const ans = page.getByRole('region', { name: '답변 인용 평가' })
  await expect(ans).toContainText('0.833')
  await expect(ans).toContainText('15 / 18')
  await expect(ans).toContainText('6 / 6')
  await expect(ans).toContainText('20261210')
  await expect(ans).toContainText('LIVE 답변·인용 평가 미측정')

  // Swap the underlying summary JSON record and reload without touching UI code.
  current = {
    ...baseSummary,
    live_status: { ...baseSummary.live_status, security: true, answers: true },
    security: [...baseSummary.security, {
      ...baseSummary.security[0],
      dataset_hash: 'abcd1234ef567890',
      checked_surfaces: ['audit_events.meta'],
      mode: 'live',
      llm: 'live:local+loopback:local',
      vector_weight: 0.3,
    }],
    retrieval: [{
      ...baseSummary.retrieval[0],
      experiment_label: 'category 800/150 · MMR λ=0.7 · 문서당 2 · MRR@5',
      same_doc_pairs: 37,
      low_doc_le_10: { count: 11, recall_at_5: 1, mrr: 1 },
    }],
    answers: [{
      ...baseSummary.answers[0],
      mode: 'live',
      llm: 'live:ollama-qwen',
      seed: 20269999,
      citation_doc_accuracy: 0.944,
      answerable_cited_correct: 17,
    }],
  }
  await page.reload()
  const search = page.getByRole('region', { name: '검색 품질 평가' })
  await expect(search).toContainText('MMR λ=0.7 · 문서당 2 · MRR@5')
  await expect(search).toContainText('동일 문서 37쌍')
  await expect(search).toContainText('열람 10문서 이하 11건 · R@5 1.000')
  await expect(sec).toContainText('벡터 가중치 0.3')
  await expect(sec).toContainText('로컬 모델로 보낸 횟수')
  await expect(sec).not.toContainText('LIVE 보안 평가 미측정')
  await expect(sec).toContainText('bff2afc12665 검사 범위 · search_response, chat_response_body')
  await expect(sec).toContainText('abcd1234ef56 검사 범위 · audit_events.meta')
  await expect(ans).toContainText('0.944')
  await expect(ans).toContainText('17 / 18')
  await expect(ans).toContainText('20269999')
  await expect(ans).toContainText('live:ollama-qwen')
  await expect(ans).not.toContainText('LIVE 답변·인용 평가 미측정')
})

test('blocks audit and usage data without auditor session and handles 403 and 401 cleanly', async ({ page }) => {
  let adminCalls = 0
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/evaluations.json', route => route.fulfill({ json: baseSummary }))
  await page.route('**/v1/me', route => {
    const id = route.request().headers().authorization?.replace('Bearer ', '')
    return route.fulfill({ json: { user_id: id, tenant_id: 'acme_games' } })
  })
  await page.route('**/v1/admin/**', route => {
    adminCalls += 1
    return route.fulfill({ status: 403 })
  })

  await page.goto('/')
  await connectRole(page, /개발자/, 'u_dev1')
  await page.getByRole('button', { name: '평가·감사 대시보드' }).click()
  const telemetry = page.getByRole('region', { name: '감사 및 모델 사용량' })
  await expect(telemetry).toContainText('u_audit1')
  expect(adminCalls).toBe(0)

  // Selecting auditor session connection navigates back with auditor pre-selected.
  await telemetry.getByRole('button', { name: '감사 세션 연결하러 가기' }).click()
  await expect(page.getByRole('button', { name: /감사 담당자/ })).toHaveAttribute('aria-pressed', 'true')
  await page.getByLabel('Bearer 토큰').fill('u_audit1')
  await page.getByRole('button', { name: '세션 연결' }).click()

  // Server returning 403 shows denial alert and renders zero telemetry tables.
  await page.getByRole('button', { name: '평가·감사 대시보드' }).click()
  await expect(telemetry.getByRole('alert')).toHaveText('이 작업에 필요한 권한이 없습니다.')
  await expect(telemetry.locator('table')).toHaveCount(0)

  // Server returning 401 clears only u_audit1 and keeps u_dev1 connected.
  await page.route('**/v1/admin/**', route => route.fulfill({ status: 401 }))
  await telemetry.getByRole('button', { name: '새로고침' }).click()
  await expect(page.getByText(/새 토큰을 입력하세요/)).toBeVisible()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await page.getByRole('button', { name: /개발자/ }).click()
  await expect(page.getByText('개발자 세션 연결됨')).toBeVisible()
})

test('queries last 24h usage, labels fake tokens and unpriced billing, and links chat run_id', async ({ page }) => {
  const now = Date.now()
  const recentIso = new Date(now - 5 * 60 * 1000).toISOString()
  const staleIso = new Date(now - 30 * 60 * 60 * 1000).toISOString()
  let requestedSince = ''

  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/evaluations.json', route => route.fulfill({ json: baseSummary }))
  await page.route('**/v1/me', route => {
    const id = route.request().headers().authorization?.replace('Bearer ', '')
    return route.fulfill({ json: { user_id: id, tenant_id: 'acme_games' } })
  })
  await page.route('**/v1/admin/usage**', route => {
    requestedSince = new URL(route.request().url()).searchParams.get('since') ?? ''
    return route.fulfill({
      json: {
        usage: [
          {
            id: 1, tenant_id: 'acme_games', run_id: 'run-target-77',
            model: 'fake-demo-private', route: 'private',
            input_tokens: 120, output_tokens: 30, latency_ms: 3.5, at: recentIso,
          },
          {
            id: 2, tenant_id: 'acme_games', run_id: 'run-other-88',
            model: 'fake-demo-private', route: 'private',
            input_tokens: 80, output_tokens: 20, latency_ms: 5.5, at: recentIso,
          },
        ],
      },
    })
  })
  await page.route('**/v1/admin/audit-events**', route => route.fulfill({
    json: {
      events: [
        {
          id: 10, tenant_id: 'acme_games', actor_id: 'u_dev1', action: 'chat',
          decision: 'ok', reason_code: 'ok', document_ids: ['gdd_boss_x'],
          meta: { citation_count: 1 }, at: recentIso,
        },
        {
          id: 9, tenant_id: 'acme_games', actor_id: 'u_dev1', action: 'old_search',
          decision: 'ok', reason_code: 'ok', document_ids: [],
          meta: {}, at: staleIso,
        },
      ],
    },
  }))

  await page.route('**/v1/search', route => route.fulfill({ json: { hits: [] } }))
  await page.route('**/v1/chat', route => route.fulfill({
    json: { answer: '응답 [doc:one]', run_id: 'run-target-77', citations: [] },
  }))

  await page.goto('/')
  await connectRole(page, /감사 담당자/, 'u_audit1')
  await connectRole(page, /개발자/, 'u_dev1')
  await page.getByRole('button', { name: '질문하기' }).click()
  await page.getByLabel('질문', { exact: true }).fill('사용량 연결 확인')
  await page.getByRole('button', { name: '질문 전송' }).click()
  await page.getByRole('button', { name: '사용량에서 보기' }).click()
  await expect(page).toHaveURL(/\/evaluations\?run_id=run-target-77$/)

  const deltaHours = (Date.now() - Date.parse(requestedSince)) / 3_600_000
  expect(deltaHours).toBeGreaterThan(23.8)
  expect(deltaHours).toBeLessThan(24.2)

  const telemetry = page.getByRole('region', { name: '감사 및 모델 사용량' })
  await expect(telemetry).toContainText('모의 토큰 (fake)')
  await expect(telemetry).toContainText('미산정')
  await expect(telemetry).toContainText('200')
  await expect(telemetry).toContainText('run-target-77')
  await expect(telemetry).not.toContainText('run-other-88')
  await telemetry.getByRole('button', { name: '필터 해제' }).click()
  await expect(telemetry).toContainText('run-other-88')
  await expect(telemetry).toContainText('gdd_boss_x')
  await expect(telemetry).not.toContainText('old_search')
})
