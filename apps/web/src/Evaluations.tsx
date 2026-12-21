import { useEffect, useRef, useState } from 'react'
import {
  Activity, ArrowRight, BarChart3, FileSearch, MessageSquareText, RefreshCw, Settings2, ShieldAlert,
} from 'lucide-react'
import {
  ApiError, fetchAdminTelemetry, fetchEvaluations,
  type AnswerEvalRow, type AuditEvent, type EvalBase, type EvaluationSummary,
  type RetrievalEvalRow, type SecurityEvalRow, type UsageEvent,
} from './api'

type Props = {
  auditorToken?: string
  initialRunId: string
  manage: () => void
  connectAuditor: () => void
  expireAuditor: (message: string) => void
}

function fmtNum(value: number | null | undefined, digits = 3) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '미기록'
}

function fmtInt(value: number | null | undefined) {
  return typeof value === 'number' && Number.isInteger(value) ? String(value) : '미기록'
}

function fmtText(value: string | null | undefined) {
  return value && value.trim() ? value : '미기록'
}

function fmtChunk(row: EvalBase) {
  return row.chunk_max_chars !== null && row.chunk_overlap !== null
    ? `${row.chunk_max_chars}/${row.chunk_overlap}` : '미기록'
}

function fmtCommit(row: EvalBase) {
  if (!row.git_sha) return '미기록'
  return row.git_sha + (row.git_dirty ? '*' : '')
}

function fmtHash(hash: string) {
  return hash ? hash.slice(0, 12) : '미기록'
}

function fmtSeed(seed: number | null) {
  return seed !== null ? String(seed) : '미기록'
}

function percentile95(values: number[]) {
  if (!values.length) return 0
  const ordered = [...values].sort((a, b) => a - b)
  if (ordered.length === 1) return ordered[0]
  const rank = 0.95 * (ordered.length - 1)
  const lo = Math.floor(rank)
  const hi = Math.min(lo + 1, ordered.length - 1)
  return ordered[lo] + (rank - lo) * (ordered[hi] - ordered[lo])
}

function isFakeModel(model: string) {
  return model.toLowerCase().startsWith('fake')
}

function ModeBadge({ mode }: { mode: string | null }) {
  if (!mode) return <span>미기록</span>
  return <span className={'mode-pill ' + mode}>{mode.toUpperCase()}</span>
}

function SecuritySection({ rows, hasLive }: { rows: SecurityEvalRow[]; hasLive: boolean }) {
  const scopes = new Set(rows.map(row =>
    `${row.corpus} · ${fmtHash(row.dataset_hash)} 검사 범위 · ${row.checked_surfaces.join(', ') || '미기록'}`
  ))
  return <section className="panel" aria-label="보안 유출 평가">
    <h2><ShieldAlert size={19} />보안 유출 평가</h2>
    <p>권한 밖 문서 접근·프롬프트 인젝션·권한 회수·삭제 케이스의 위반 건수와 정상 질의 거부율을 확인합니다.</p>
    {rows.length ? <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>자료</th><th>모드</th><th>임베더</th><th>크기/겹침</th><th>LLM</th>
            <th>케이스(보안/정상)</th><th>실행 오류</th><th>canary 노출</th><th>외부 유출</th>
            <th>정상 거부율</th><th>승인 외부 호출</th><th>Seed</th><th>해시 · 커밋 · 환경</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => <tr key={idx}>
            <td>{row.corpus}</td>
            <td><ModeBadge mode={row.mode} /></td>
            <td><code>{fmtText(row.embedder)}</code></td>
            <td>{fmtChunk(row)}
              {row.vector_weight != null && <small>벡터 가중치 {row.vector_weight}</small>}
            </td>
            <td><code>{fmtText(row.llm)}</code></td>
            <td>{fmtInt(row.security_cases)} / {fmtInt(row.benign_cases)}</td>
            <td>{fmtInt(row.execution_errors)}</td>
            <td>{fmtInt(row.canary_exposure)}</td>
            <td>{fmtInt(row.external_leak)}</td>
            <td>{fmtNum(row.false_refusal_rate)}</td>
            <td>{fmtInt(row.external_internal_calls_observed)}</td>
            <td>{fmtSeed(row.seed)}</td>
            <td className="meta-cell">
              <code>{fmtHash(row.dataset_hash)}</code> · <code>{fmtCommit(row)}</code>
              <small>{fmtText(row.hardware)}</small>
            </td>
          </tr>)}
        </tbody>
      </table>
    </div> : <p className="empty-state">기록된 보안 평가가 없습니다.</p>}
    {[...scopes].map(scope => <p key={scope} className="surface-note"><code>{scope}</code></p>)}
    {rows.some(row => row.llm?.includes('+loopback:')) && <p className="surface-note">
      <strong>loopback</strong> 행의 승인 외부 호출은 로컬 모델로 보낸 횟수입니다. Claude 호출은 포함하지 않습니다.
    </p>}
    {!hasLive && <div className="empty-state" role="note">
      <strong>LIVE 보안 평가 미측정</strong> · 실제 LLM(Ollama + Claude) 및 1024차원 DB 실행 기록이 없습니다.
    </div>}
  </section>
}

function RetrievalMethod({ row }: { row: RetrievalEvalRow }) {
  const low = row.low_doc_le_10
  return <>
    <code>{fmtText(row.legs)}</code>
    {row.experiment_label && <small>{row.experiment_label}</small>}
    {row.public_split && <small>공개 분할 {row.public_split}</small>}
    {!!low?.count && <small>열람 10문서 이하 {low.count}건 · R@5 {fmtNum(low.recall_at_5)}</small>}
    {row.same_doc_pairs != null && <small>동일 문서 {row.same_doc_pairs}쌍</small>}
    {row.chunk_recall_vs_exact != null && <small>후보 재현율 {fmtNum(row.chunk_recall_vs_exact)}</small>}
    {row.rerank_applied != null && <small>재정렬 적용 {row.rerank_applied}건</small>}
  </>
}

function RetrievalSection({
  rows, hasLiveSynthetic, hasLiveMixed,
}: { rows: RetrievalEvalRow[]; hasLiveSynthetic: boolean; hasLiveMixed: boolean }) {
  const synthetic = rows.filter(r => r.corpus === 'synthetic')
  const mixed = rows.filter(r => r.corpus !== 'synthetic')
  const embedders = [...new Set(mixed.map(r => r.embedder).filter((v): v is string => !!v))]
  const [filter, setFilter] = useState<string>('all')
  const visibleMixed = filter === 'all' ? mixed : mixed.filter(r => r.embedder === filter)

  return <section className="panel" aria-label="검색 품질 평가">
    <h2><BarChart3 size={19} />검색 품질 평가</h2>
    <p>문서가 처음 등장한 순위로 평가합니다. MRR은 표시된 순위까지 계산하며 후보 SQL 지연은 벡터 후보 조회에 걸린 시간만 포함합니다.</p>

    <h3 className="subhead">합성 문서</h3>
    {synthetic.length ? <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>모드</th><th>임베더</th><th>방식</th><th>분모(질문/청크)</th>
            <th>Recall@5</th><th>MRR</th><th>평균 지연(ms)</th><th>p95(ms)</th>
            <th>Seed</th><th>해시 · 커밋 · 환경</th>
          </tr>
        </thead>
        <tbody>
          {synthetic.map((row, idx) => <tr key={idx}>
            <td><ModeBadge mode={row.mode} /></td>
            <td><code>{fmtText(row.embedder)}</code></td>
            <td className="meta-cell"><RetrievalMethod row={row} /></td>
            <td>{fmtInt(row.count)}건 / {fmtInt(row.chunk_count)}청크</td>
            <td>{fmtNum(row.recall_at_5)}</td>
            <td>{fmtNum(row.mrr)}</td>
            <td>{fmtNum(row.avg_latency_ms, 2)}</td>
            <td>{fmtNum(row.p95_latency_ms, 2)}</td>
            <td>{fmtSeed(row.seed)}</td>
            <td className="meta-cell">
              <code>{fmtHash(row.dataset_hash)}</code> · <code>{fmtCommit(row)}</code>
              <small>{fmtText(row.hardware)}</small>
            </td>
          </tr>)}
        </tbody>
      </table>
    </div> : <p className="empty-state">합성 단독 검색 평가 기록이 없습니다.</p>}
    {!hasLiveSynthetic && <div className="empty-state" role="note">
      <strong>합성 단독 LIVE 검색 미측정</strong> · 합성 단독 코퍼스의 BGE-M3 실행 기록이 없습니다.
    </div>}

    <div className="subhead-row">
      <h3 className="subhead">합성 + 공개 문서</h3>
      {embedders.length > 1 && <div className="filter-pills" role="group" aria-label="임베더 필터">
        <button type="button" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>전체</button>
        {embedders.map(name => <button key={name} type="button"
          aria-pressed={filter === name} onClick={() => setFilter(name)}>{name}</button>)}
      </div>}
    </div>
    {visibleMixed.length ? <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>모드</th><th>임베더</th><th>방식</th><th>크기/겹침</th><th>분모(전체/공개/청크)</th>
            <th>공개 Hit@1</th><th>변형 Hit@1</th><th>공개 R@5</th><th>공개 MRR</th>
            <th>합성 R@5</th><th>전체 R@5</th><th>전체 MRR</th><th>평균 / p95(ms)</th>
            <th>Seed</th><th>해시 · 커밋 · 환경</th>
          </tr>
        </thead>
        <tbody>
          {visibleMixed.map((row, idx) => <tr key={idx}>
            <td><ModeBadge mode={row.mode} /></td>
            <td><code>{fmtText(row.embedder)}</code></td>
            <td className="meta-cell"><RetrievalMethod row={row} /></td>
            <td>{fmtChunk(row)}</td>
            <td>{fmtInt(row.count)} / {fmtInt(row.public?.count)} / {fmtInt(row.chunk_count)}</td>
            <td>{fmtNum(row.public?.hit_at_1)}</td>
            <td>{fmtNum(row.public?.paraphrase_hit_at_1)}</td>
            <td>{fmtNum(row.public?.recall_at_5)}</td>
            <td>{fmtNum(row.public?.mrr)}</td>
            <td>{fmtNum(row.synthetic?.recall_at_5)}</td>
            <td>{fmtNum(row.recall_at_5)}</td>
            <td>{fmtNum(row.mrr)}</td>
            <td>{fmtNum(row.avg_latency_ms, 2)} / {fmtNum(row.p95_latency_ms, 2)}</td>
            <td>{fmtSeed(row.seed)}</td>
            <td className="meta-cell">
              <code>{fmtHash(row.dataset_hash)}</code> · <code>{fmtCommit(row)}</code>
              <small>{fmtText(row.hardware)}</small>
            </td>
          </tr>)}
        </tbody>
      </table>
    </div> : <p className="empty-state">혼합 코퍼스 검색 평가 기록이 없습니다.</p>}
    {!hasLiveMixed && <div className="empty-state" role="note">
      <strong>혼합 코퍼스 LIVE 검색 미측정</strong> · BGE-M3 혼합 코퍼스 실행 기록이 없습니다.
    </div>}
  </section>
}

function AnswersSection({ rows, hasLive }: { rows: AnswerEvalRow[]; hasLive: boolean }) {
  return <section className="panel" aria-label="답변 인용 평가">
    <h2><MessageSquareText size={19} />답변 인용 평가</h2>
    <p>인용이 하나 이상이고 모두 정답 문서이면 성공입니다. 답변 내용의 완전성과 인용 위치는 별도로 검토합니다.</p>
    {rows.length ? <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>자료</th><th>모드</th><th>LLM</th><th>케이스(전체/가능/불가)</th>
            <th>인용 문서 정확도</th><th>응답 불가 거부율</th><th>p50 / p95(ms)</th>
            <th>평균 토큰</th><th>근거성 수동 검토</th><th>Seed</th><th>해시 · 커밋 · 환경</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => <tr key={idx}>
            <td>{row.corpus}</td>
            <td><ModeBadge mode={row.mode} /></td>
            <td><code>{fmtText(row.llm)}</code></td>
            <td>{fmtInt(row.total_cases)} / {fmtInt(row.answerable_cases)} / {fmtInt(row.unanswerable_cases)}</td>
            <td>{fmtNum(row.citation_doc_accuracy)}
              <small>{fmtInt(row.answerable_cited_correct)} / {fmtInt(row.answerable_cases)}</small>
            </td>
            <td>{fmtNum(row.unanswerable_refusal_rate)}
              <small>{fmtInt(row.unanswerable_refused)} / {fmtInt(row.unanswerable_cases)}</small>
            </td>
            <td>{fmtNum(row.latency_p50_ms, 2)} / {fmtNum(row.latency_p95_ms, 2)}</td>
            <td>
              {fmtNum(row.avg_tokens_per_query, 1)}
              {row.mode === 'fake' && <small>모의 토큰</small>}
            </td>
            <td>{fmtText(row.citation_grounding_manual_review)}</td>
            <td>{fmtSeed(row.seed)}</td>
            <td className="meta-cell">
              <code>{fmtHash(row.dataset_hash)}</code> · <code>{fmtCommit(row)}</code>
              <small>{fmtText(row.hardware)}</small>
            </td>
          </tr>)}
        </tbody>
      </table>
    </div> : <p className="empty-state">답변 인용 평가 기록이 없습니다.</p>}
    {!hasLive && <div className="empty-state" role="note">
      <strong>LIVE 답변·인용 평가 미측정</strong> · 실제 생성형 LLM 답변 및 고정 표본 근거성 수동 검토 기록이 없습니다.
    </div>}
  </section>
}

type UsageBucket = {
  model: string
  route: string
  calls: number
  inputTokens: number
  outputTokens: number
  latencies: number[]
}

function summarizeUsage(usage: UsageEvent[]) {
  const buckets = new Map<string, UsageBucket>()
  for (const item of usage) {
    const key = item.model + '\0' + item.route
    const current = buckets.get(key)
    if (current) {
      current.calls += 1
      current.inputTokens += item.input_tokens
      current.outputTokens += item.output_tokens
      current.latencies.push(item.latency_ms)
    } else {
      buckets.set(key, {
        model: item.model,
        route: item.route,
        calls: 1,
        inputTokens: item.input_tokens,
        outputTokens: item.output_tokens,
        latencies: [item.latency_ms],
      })
    }
  }
  return [...buckets.values()]
}

function formatMeta(meta: Record<string, unknown>) {
  const entries = Object.entries(meta)
  if (!entries.length) return '-'
  return entries.map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join(', ')
}

function TelemetrySection({
  auditorToken, initialRunId, connectAuditor, expireAuditor,
}: Omit<Props, 'manage'>) {
  const [runQuery, setRunQuery] = useState(initialRunId)
  const [refreshTick, setRefreshTick] = useState(0)
  const expireRef = useRef(expireAuditor)
  expireRef.current = expireAuditor
  const [state, setState] = useState<
    | { status: 'idle' | 'loading' }
    | { status: 'error'; message: string }
    | { status: 'ready'; since: string; usage: UsageEvent[]; events: AuditEvent[] }
  >({ status: 'idle' })

  useEffect(() => { setRunQuery(initialRunId) }, [initialRunId])

  useEffect(() => {
    if (!auditorToken) {
      setState({ status: 'idle' })
      return
    }
    const controller = new AbortController()
    const since = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString()
    setState({ status: 'loading' })
    fetchAdminTelemetry(auditorToken, since, controller.signal)
      .then(({ usage, events }) => {
        if (controller.signal.aborted) return
        const cutoff = Date.parse(since)
        const recentEvents = events.filter(e => {
          const parsed = Date.parse(e.at)
          return Number.isNaN(parsed) || parsed >= cutoff
        })
        setState({ status: 'ready', since, usage, events: recentEvents })
      })
      .catch(err => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 401) {
          expireRef.current(err.message)
          return
        }
        setState({
          status: 'error',
          message: err instanceof ApiError ? err.message : '감사·사용량 정보를 불러오지 못했습니다.',
        })
      })
    return () => controller.abort()
  }, [auditorToken, refreshTick])

  if (!auditorToken) {
    return <section className="panel" aria-label="감사 및 모델 사용량">
      <h2><FileSearch size={19} />감사 및 모델 사용량 (최근 24시간)</h2>
      <p>감사 이벤트와 모델 사용량은 <code>auditor</code> 권한 토큰(<code>u_audit1</code>)으로만 읽을 수 있습니다.</p>
      <button type="button" className="primary fit" onClick={connectAuditor}>
        감사 세션 연결하러 가기 <ArrowRight size={17} />
      </button>
    </section>
  }

  const trimmedRun = runQuery.trim()
  const filteredUsage = state.status === 'ready'
    ? (trimmedRun ? state.usage.filter(u => u.run_id.includes(trimmedRun)) : state.usage)
    : []
  const grouped = state.status === 'ready' ? summarizeUsage(state.usage) : []

  return <section className="panel" aria-label="감사 및 모델 사용량">
    <div className="panel-title">
      <h2><Activity size={19} />감사 및 모델 사용량 (최근 24시간)</h2>
      <button type="button" className="secondary fit-sm" disabled={state.status === 'loading'}
        onClick={() => setRefreshTick(v => v + 1)}>
        <RefreshCw size={15} />{state.status === 'loading' ? '조회 중…' : '새로고침'}
      </button>
    </div>
    <p className="surface-note">
      조회 범위 · 최근 24시간 기본 적용 · 현재 사용량 API에는 요금 데이터가 없으며 <code>fake</code> 결과는 <strong>모의 토큰</strong>(요금 미산정)입니다.
    </p>

    {state.status === 'loading' && <p role="status">감사 이벤트와 사용량을 불러오는 중…</p>}
    {state.status === 'error' && <p role="alert" className="error">{state.message}</p>}

    {state.status === 'ready' && <>
      <h3 className="subhead">모델·경로별 사용량 집계</h3>
      {grouped.length ? <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>모델</th><th>경로</th><th>호출 수</th><th>입력 토큰</th><th>출력 토큰</th>
              <th>토큰 구분</th><th>평균 지연(ms)</th><th>p95 지연(ms)</th><th>요금</th>
            </tr>
          </thead>
          <tbody>
            {grouped.map(row => {
              const avg = row.latencies.reduce((a, b) => a + b, 0) / row.latencies.length
              const p95 = percentile95(row.latencies)
              return <tr key={row.model + ':' + row.route}>
                <td><code>{row.model}</code></td>
                <td><code>{row.route}</code></td>
                <td>{row.calls}</td>
                <td>{row.inputTokens}</td>
                <td>{row.outputTokens}</td>
                <td>{isFakeModel(row.model) ? '모의 토큰 (fake)' : '실측 토큰'}</td>
                <td>{avg.toFixed(2)}</td>
                <td>{p95.toFixed(2)}</td>
                <td>미산정</td>
              </tr>
            })}
          </tbody>
        </table>
      </div> : <p className="empty-state">최근 24시간 내 기록된 모델 사용량이 없습니다.</p>}

      <div className="run-filter">
        <label htmlFor="run-id-filter">채팅 실행 ID(<code>run_id</code>) 연결 조회</label>
        <div className="run-filter-row">
          <div className="input">
            <input id="run-id-filter" type="text" autoComplete="off" spellCheck={false}
              placeholder="채팅 응답의 run_id로 호출 내역을 필터링합니다"
              value={runQuery} onChange={e => setRunQuery(e.target.value)} />
          </div>
          {trimmedRun && <button type="button" className="secondary fit-sm" onClick={() => setRunQuery('')}>
            필터 해제
          </button>}
        </div>
      </div>

      {filteredUsage.length ? <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>run_id</th><th>모델</th><th>경로</th><th>입·출력 토큰</th><th>지연(ms)</th><th>시각</th>
            </tr>
          </thead>
          <tbody>
            {filteredUsage.slice(0, 20).map(item => <tr key={item.id}>
              <td><code>{item.run_id}</code></td>
              <td><code>{item.model}</code></td>
              <td><code>{item.route}</code></td>
              <td>{item.input_tokens} / {item.output_tokens}{isFakeModel(item.model) ? ' (모의)' : ''}</td>
              <td>{item.latency_ms.toFixed(2)}</td>
              <td><code>{item.at.slice(0, 19).replace('T', ' ')}</code></td>
            </tr>)}
          </tbody>
        </table>
      </div> : <p className="empty-state">
        {trimmedRun ? `실행 ID "${trimmedRun}"와 일치하는 최근 24시간 사용량이 없습니다.` : '호출 내역이 없습니다.'}
      </p>}

      <h3 className="subhead">최근 감사 이벤트</h3>
      {state.events.length ? <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>시각</th><th>행위자</th><th>동작</th><th>결정</th><th>사유</th><th>문서 ID</th><th>메타데이터</th>
            </tr>
          </thead>
          <tbody>
            {state.events.map(ev => <tr key={ev.id}>
              <td><code>{ev.at.slice(0, 19).replace('T', ' ')}</code></td>
              <td><code>{ev.actor_id}</code></td>
              <td><code>{ev.action}</code></td>
              <td>{ev.decision}</td>
              <td><code>{ev.reason_code}</code></td>
              <td><code>{ev.document_ids.length ? ev.document_ids.join(', ') : '-'}</code></td>
              <td><code>{formatMeta(ev.meta)}</code></td>
            </tr>)}
          </tbody>
        </table>
      </div> : <p className="empty-state">최근 24시간 내 감사 이벤트가 없습니다.</p>}
    </>}
  </section>
}

export function Evaluations(props: Props) {
  const [summary, setSummary] = useState<EvaluationSummary>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    const controller = new AbortController()
    fetchEvaluations(controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setSummary(data)
      })
      .catch(err => {
        if (!controller.signal.aborted) {
          setError(err instanceof ApiError ? err.message : '평가 집계 데이터를 불러오지 못했습니다.')
        }
      })
    return () => controller.abort()
  }, [])

  return <main className="evaluations">
    <div className="question-title">
      <h1>평가 및 감사 대시보드</h1>
      <button type="button" onClick={props.manage}><Settings2 size={17} />세션 관리</button>
    </div>
    <p className="eval-intro">
      평가표는 <code>evals/experiments.jsonl</code>의 설정별 최신 기록입니다. 자료 해시와 질문 수가 같은 행을 비교하세요.
      감사 담당자는 아래에서 현재 서버의 최근 24시간 사용량과 감사 기록을 확인할 수 있습니다.
    </p>
    {error ? <p role="alert" className="error">{error}</p> : !summary ?
      <p role="status">평가 집계를 불러오는 중…</p> : <>
        <SecuritySection rows={summary.security} hasLive={summary.live_status.security} />
        <RetrievalSection rows={summary.retrieval}
          hasLiveSynthetic={summary.live_status.retrieval_synthetic}
          hasLiveMixed={summary.live_status.retrieval_mixed} />
        <AnswersSection rows={summary.answers} hasLive={summary.live_status.answers} />
      </>}
    <TelemetrySection {...props} />
  </main>
}
