import { useEffect, useRef, useState } from 'react'
import { ArrowRight, CheckCircle2, CodeXml, FolderLock, RefreshCw, Settings2, Trash2, UsersRound } from 'lucide-react'
import { ApiError, ask, changeDocument, demoInfo, issueDemoToken, resetDemo, verifyAccount, type DemoTarget } from './api'

type Reader = 'u_hr1' | 'u_dev1'
type Role = Reader | 'u_admin1'
type Props = {
  sessions: Partial<Record<Role, string>>
  manage: () => void
  expire: (id: Role, message: string) => void
  saveSessions: (updates: Partial<Record<Role, string>>) => void
}

const salary = '2027년 연봉 조정 정책 HR_SAL_2027'
const scenarios = {
  gdd_boss_x: {
    title: '보스 기획서 권한 회수', question: '보스 X 전투 기획서 QUEST_BOSS_7701',
    help: '문서 관리자가 읽기 권한을 인사 그룹에만 부여합니다.',
  },
  manual_deploy_v2: {
    title: '배포 매뉴얼 v2 삭제', question: '운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차',
    help: '매뉴얼 v2만 삭제합니다. v1은 검색에 남아도 v2를 지정한 질문에는 인용하지 않습니다.',
  },
}
type Result = Awaited<ReturnType<typeof ask>>
type Check = { search: boolean; citation: boolean }

function check({ hits, chat }: Result, target: string): Check {
  return {
    search: hits.some(hit => hit.document_id === target),
    citation: chat.citations.some(item => item.document_id === target),
  }
}

function Indicators({ value }: { value?: Check }) {
  function label(found?: boolean) {
    return found === undefined ? '대기' : found ? '포함' : '없음'
  }
  return <div className="indicators">
    <span>검색 <b>{label(value?.search)}</b></span>
    <span>인용 <b>{label(value?.citation)}</b></span>
  </div>
}

function RoleCard({ hr, result }: { hr?: boolean; result?: Result }) {
  return <article aria-label={hr ? '인사 담당자' : '개발자'}>
    <h3>{hr ? <UsersRound size={17} /> : <CodeXml size={17} />}{hr ? '인사 담당자' : '개발자'}</h3>
    <Indicators value={result && check(result, 'hr_salary_2027')} />
    {result && <p>{result.chat.citations.length
      ? '인용 문서 · ' + result.chat.citations.map(c => c.title).join(', ')
      : result.chat.answer}</p>}
  </article>
}

type Actions = {
  read: (id: Reader, query: string) => Promise<Result>
  change: (target: DemoTarget) => Promise<void>
  reset: () => Promise<void>
}
type Step = DemoTarget | 'compare' | 'reset'
type Controls = {
  run: (step: Step, action: (api: Actions) => Promise<void>) => void
  busy?: Step
  error?: { step: Step; message: string }
}

function Comparison({ run, busy, error }: Controls) {
  const [pair, setPair] = useState<[Result, Result]>()
  function compare() {
    run('compare', async ({ read }) => {
      setPair(undefined)
      setPair(await Promise.all([read('u_hr1', salary), read('u_dev1', salary)]))
    })
  }
  return <section className="panel" aria-label="역할 비교">
    <h2><span className="step">01</span>같은 질문, 다른 접근 권한</h2>
    <p className="query">{salary}</p>
    <div className="comparison" aria-live="polite">
      <RoleCard hr result={pair?.[0]} />
      <RoleCard result={pair?.[1]} />
    </div>
    {error?.step === 'compare' && <p role="alert" className="error">{error.message}</p>}
    <button className="primary" disabled={!!busy} onClick={compare}>
      <UsersRound size={17} />{busy === 'compare' ? '비교 중…' : '역할별 결과 비교'}
    </button>
  </section>
}

type Snapshot = {
  before?: Check
  after?: Check
  attempted?: boolean
  committed?: boolean
  citedOther?: boolean
  v1?: Check
}

function DocumentStep({ target, run, busy, error }: Controls & { target: DemoTarget }) {
  const remove = target === 'manual_deploy_v2'
  const { title, question, help } = scenarios[target]
  const dialog = useRef<HTMLDialogElement>(null)
  const [state, setState] = useState<Snapshot>({})
  const { before, after, attempted, committed, v1 } = state
  const ready = before?.search && before.citation && !attempted
  const gone = after && !after.search && !after.citation
  const failed = error?.step === target

  function execute(write: boolean) {
    run(target, async ({ read, change }) => {
      let confirmed = committed
      if (write) {
        setState({ before, attempted: true })
        await change(target)
        confirmed = true
        setState({ before, attempted: true, committed: true })
      }
      const result = await read('u_dev1', question)
      const current = check(result, target)
      // A lost response may follow a committed write. Read before offering another change.
      if (confirmed || (attempted && !(current.search && current.citation))) {
        setState({ before, attempted: true, committed: confirmed, after: current,
          citedOther: result.chat.citations.some(c => c.document_id !== target),
          v1: remove ? check(result, 'manual_deploy_v1') : undefined })
      } else {
        setState({ before: current })
      }
    })
  }

  return <section className="panel" aria-label={title}>
    <h2><span className="step">{remove ? '03' : '02'}</span>{title}</h2>
    <p className="query">{question}</p>
    <p>{help}</p>
    <div className="comparison" aria-live="polite">
      <article><h3>변경 전</h3><Indicators value={before} /></article>
      <article><h3>변경 후</h3><Indicators value={after} /></article>
    </div>
    {failed && <p className="error" role="alert">{error.message} 서버 상태를 다시 확인하세요.</p>}
    {before && !attempted && !ready && <p role="alert" className="error">
      변경 전 검색과 인용에 대상이 모두 있어야 합니다. 데모 서버를 다시 시작하세요.
    </p>}
    {after && <div role="status">
      {gone && state.citedOther ? <p className="error">지정한 문서가 사라진 뒤 다른 문서를 인용했습니다.</p>
        : gone && committed ? <p className="success"><CheckCircle2 size={17} />
        대상 문서가 검색과 인용에서 빠졌습니다.</p> :
        <p className="error">{gone ? '대상 문서가 보이지 않습니다. 변경 요청의 성공 여부는 확인되지 않았습니다.'
          : '대상 문서가 아직 검색 또는 인용에 남아 있습니다.'}</p>}
      {v1 && <p>매뉴얼 v1 · 검색 {v1.search ? '포함' : '없음'} · 인용 {v1.citation ? '포함' : '없음'}</p>}
    </div>}
    {ready ? <button className={remove ? 'primary danger' : 'primary'} disabled={!!busy}
      onClick={() => remove ? dialog.current?.showModal() : execute(true)}>
      {remove ? <><Trash2 size={17} />삭제 검토</> : <><FolderLock size={17} />개발자 권한 회수</>}
    </button> : <button className="secondary" disabled={!!busy} onClick={() => execute(false)}>
      {busy === target ? '처리 중…' : before || failed ? '서버 상태 다시 확인' : '변경 전 확인'} <ArrowRight size={16} />
    </button>}
    {remove && <dialog ref={dialog} aria-labelledby="delete-title">
      <h2 id="delete-title">배포 매뉴얼 v2를 삭제할까요?</h2>
      <p>합성 문서 <code>{target}</code>가 삭제됩니다. 다시 시연에서 초기 시드를 재적재하면 복원됩니다.</p>
      <div className="actions">
        <button type="button" className="secondary" onClick={() => dialog.current?.close()}>취소</button>
        <button type="button" className="primary danger" disabled={!!busy}
          onClick={() => { dialog.current?.close(); execute(true) }}>삭제 확인</button>
      </div>
    </dialog>}
  </section>
}

export function Demo({ sessions, manage, expire, saveSessions }: Props) {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof demoInfo>> | null>()
  const [busy, setBusy] = useState<Step>()
  const [connecting, setConnecting] = useState(false)
  const [connectError, setConnectError] = useState('')
  const [error, setError] = useState<Controls['error']>()
  const [round, setRound] = useState(0)
  const [reloaded, setReloaded] = useState(false)
  const request = useRef<AbortController | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    demoInfo(controller.signal).then(data => {
      if (!controller.signal.aborted) setInfo(data)
    }).catch(() => {
      if (!controller.signal.aborted) setInfo(null)
    })
    return () => { controller.abort(); request.current?.abort() }
  }, [])

  function leave() {
    request.current?.abort()
    manage()
  }

  async function quickConnectAll() {
    if (!info || connecting || request.current) return
    const controller = new AbortController()
    request.current = controller
    setConnecting(true)
    setConnectError('')
    try {
      const roles: Role[] = ['u_dev1', 'u_hr1', 'u_admin1']
      const missing = roles.filter(id => !sessions[id])
      const issued = await Promise.all(missing.map(async id => {
        const token = await issueDemoToken(info.prefix, id, controller.signal)
        await verifyAccount(id, token, controller.signal)
        return [id, token] as const
      }))
      if (!controller.signal.aborted) {
        saveSessions(Object.fromEntries(issued))
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setConnectError(err instanceof ApiError ? err.message : '데모 역할을 연결하지 못했습니다.')
      }
    } finally {
      if (!controller.signal.aborted) setConnecting(false)
      controller.abort()
      if (request.current === controller) request.current = null
    }
  }

  async function run(step: Step, action: (api: Actions) => Promise<void>) {
    if (request.current || !info) return
    const controller = new AbortController()
    request.current = controller
    const { signal } = controller
    setBusy(step)
    setError(undefined)
    setReloaded(false)
    async function withRole<T>(id: Role, send: (token: string) => Promise<T>) {
      try {
        const result = await send(sessions[id]!)
        signal.throwIfAborted()
        return result
      } catch (err) {
        if (!signal.aborted && err instanceof ApiError && err.status === 401) {
          controller.abort()
          expire(id, err.message)
        }
        throw err
      }
    }
    try {
      await action({
        read: (id, query) => withRole(id, token => ask(query, token, signal, info.prefix)),
        change: target => withRole('u_admin1', token => changeDocument(info.prefix, target, token, signal)),
        reset: () => withRole('u_admin1', token => resetDemo(info.prefix, token, signal)),
      })
    } catch (err) {
      if (!signal.aborted) setError({ step, message: err instanceof ApiError
        ? err.message : '요청을 완료하지 못했습니다.' })
    } finally {
      if (!signal.aborted) setBusy(undefined)
      controller.abort()
      if (request.current === controller) request.current = null
    }
  }

  const controls = { run, busy, error }
  return <main className="demo">
    <div className="question-title">
      <h1>권한 변경 데모</h1>
      <button onClick={leave}><Settings2 size={17} />세션 관리</button>
    </div>
    {info === undefined ? <p role="status">데모 서버 확인 중…</p> : !info ?
      <section className="panel">
        <h2>격리된 합성 데모 서버가 필요합니다</h2>
        <p>로컬에서 <code>.venv/bin/python -m scripts.web_test_api</code>를 실행하고 웹 서버의
          <code> API_ORIGIN</code>을 <code>http://127.0.0.1:18154</code>로 지정하세요.</p>
      </section> : <>
        <p>합성 데이터 · Seed {info.seed} · 같은 개발자 세션으로 변경 전후의 검색과 인용을 확인합니다.</p>
        {!sessions.u_dev1 || !sessions.u_hr1 || !sessions.u_admin1 ?
          <section className="panel">
            <h2>세션을 먼저 연결하세요</h2>
            <p>개발자, 인사 담당자, 문서 관리자의 세션을 한 번에 연결하거나 세션 관리에서 직접 토큰을 입력하세요.</p>
            {connectError && <p role="alert" className="error">{connectError}</p>}
            <div className="demo-actions">
              <button className="primary" disabled={connecting} onClick={quickConnectAll}>
                {connecting ? '역할 연결 중…' : '토큰 없이 데모 역할 바로 연결'} <ArrowRight size={17} />
              </button>
              <button className="secondary" disabled={connecting} onClick={leave}>
                세션 연결하러 가기 <ArrowRight size={17} />
              </button>
            </div>
          </section> : <>
            <Comparison key={'compare-' + round} {...controls} />
            <DocumentStep key={'boss-' + round} target="gdd_boss_x" {...controls} />
            <DocumentStep key={'deploy-' + round} target="manual_deploy_v2" {...controls} />
            <section className="panel" aria-label="다시 시연">
              <h2><RefreshCw size={18} />다시 시연</h2>
              <p>격리된 합성 데모 DB에만 고정 시드(Seed {info.seed})를 다시 적재해 권한 변경과 삭제 상태를 초기화합니다.</p>
              {error?.step === 'reset' && <p role="alert" className="error">{error.message}</p>}
              {reloaded && <p role="status" className="success"><CheckCircle2 size={17} />
                초기 합성 데이터를 다시 적재했습니다.</p>}
              <button className="secondary" disabled={!!busy} onClick={() => run('reset', async ({ reset }) => {
                await reset()
                setRound(value => value + 1)
                setReloaded(true)
              })}>
                <RefreshCw size={16} />{busy === 'reset' ? '재적재 중…' : '초기 시드 재적재'}
              </button>
            </section>
          </>}
      </>}
  </main>
}
