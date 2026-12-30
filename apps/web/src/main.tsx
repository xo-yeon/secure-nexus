import { StrictMode, useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight, Check, CheckCircle2, ChevronDown, CircleUserRound, CodeXml, Copy,
  Eye, EyeOff, FileSearch, FolderLock, KeyRound, Layers3, LockKeyhole,
  LogOut, RefreshCw, ShieldCheck, Terminal, UsersRound,
} from 'lucide-react'
import { ApiError, demoInfo, health, issueDemoToken, verifyAccount, type Mode } from './api'
import 'pretendard/dist/web/variable/pretendardvariable.css'
import './styles.css'
import { Questions } from './Questions'
import { Demo } from './Demo'
import { Evaluations } from './Evaluations'

const accounts = [
  { id: 'u_dev1', name: '개발자', icon: CodeXml, color: 'blue' },
  { id: 'u_hr1', name: '인사 담당자', icon: UsersRound, color: 'purple' },
  { id: 'u_admin1', name: '문서 관리자', icon: FolderLock, color: 'orange' },
  { id: 'u_audit1', name: '감사 담당자', icon: FileSearch, color: 'teal' },
] as const

type Account = (typeof accounts)[number]
type Sessions = Partial<Record<Account['id'], string>>

function Header() {
  const [status, setStatus] = useState<Mode | 'offline' | 'checking'>('checking')
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const request = new AbortController()
    health(request.signal).then(mode => {
      if (!request.signal.aborted) setStatus(mode)
    }).catch(() => {
      if (!request.signal.aborted) setStatus('offline')
    })
    return () => request.abort()
  }, [refresh])

  const online = status === 'fake' || status === 'live'
  return <header>
    <div className="header-inner">
      <div className="brand"><Layers3 size={30} strokeWidth={2.5} />SecureNexus</div>
      <div className="health" role="status">
        <i className={'dot ' + status} />
        {online ? 'API 연결됨' : status === 'checking' ? '확인 중' : 'API 연결 실패'}
        {online && <span className="mode">{status.toUpperCase()}</span>}
        <button className="icon-btn" aria-label="API 상태 새로고침" disabled={status === 'checking'}
          onClick={() => { setStatus('checking'); setRefresh(refresh + 1) }}>
          <RefreshCw size={16} />
        </button>
      </div>
    </div>
  </header>
}

function TokenHelp({ account }: { account: Account }) {
  const [feedback, setFeedback] = useState('')
  const command = '.venv/bin/python -m scripts.demo_token ' + account.id + ' | pbcopy'

  async function copy() {
    try {
      await navigator.clipboard.writeText(command)
      setFeedback('명령어를 복사했습니다.')
    } catch {
      setFeedback('명령어를 선택해 직접 복사하세요.')
    }
  }

  return <details>
    <summary><Terminal size={17} />토큰 발급 방법<ChevronDown className="caret" size={17} /></summary>
    <p>macOS 터미널에서 프로젝트 루트로 이동해 아래 명령을 실행하세요. 발급된 데모 토큰이 클립보드에 복사됩니다.</p>
    <div className="command">
      <code>{command}</code>
      <button className="icon-btn" aria-label="발급 명령어 복사" onClick={copy}><Copy size={17} /></button>
    </div>
    <span role="status">{feedback}</span>
  </details>
}

type PanelProps = {
  account: Account
  token?: string
  demoPrefix: string | null
  save: (token?: string) => void
  open: () => void
  enter: () => void
  notice: string
}

function SessionPanel({ account, token, demoPrefix, save, open, enter, notice }: PanelProps) {
  const [draft, setDraft] = useState('')
  const [visible, setVisible] = useState(false)
  const [message, setMessage] = useState(notice)
  const [verified, setVerified] = useState(false)
  const [pending, setPending] = useState(false)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])

  function disconnect() {
    request.current?.abort()
    setPending(false)
    setMessage('')
    save()
  }

  async function quickEnter() {
    if (!demoPrefix || pending) return
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setVerified(false)
    setMessage('')
    try {
      const issued = await issueDemoToken(demoPrefix, account.id, controller.signal)
      if (controller.signal.aborted) return
      await verifyAccount(account.id, issued, controller.signal)
      if (controller.signal.aborted) return
      save(issued)
      setVisible(false)
      setDraft('')
      enter()
    } catch (error) {
      if (controller.signal.aborted) return
      setMessage(error instanceof TypeError || error instanceof DOMException || !(error instanceof Error)
        ? 'API 연결을 확인하고 다시 시도하세요.' : error.message)
    } finally {
      if (!controller.signal.aborted) setPending(false)
    }
  }

  async function connect(event: FormEvent) {
    event.preventDefault()
    const value = token ?? draft.trim().replace(/^Bearer\s+/i, '')
    if (!value || pending) return
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setVerified(false)
    setMessage('')
    try {
      await verifyAccount(account.id, value, controller.signal)
      if (controller.signal.aborted) return
      save(value)
      setVisible(false)
      setDraft('')
      if (token) {
        setVerified(true)
        setMessage('세션이 유효합니다.')
      }
    } catch (error) {
      if (controller.signal.aborted) return
      if (error instanceof ApiError && error.status === 401) {
        save()
        setDraft('')
        setVisible(false)
      }
      setMessage(error instanceof TypeError || error instanceof DOMException || !(error instanceof Error)
        ? 'API 연결을 확인하고 다시 시도하세요.' : error.message)
    } finally {
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <section className="panel auth">
    <div className="panel-title">
      <h2><KeyRound size={20} />토큰 인증</h2>
      <span className={'badge' + (token ? ' verified' : '')}>
        <i className="dot" />{token ? '연결됨' : '미연결'}
      </span>
    </div>
    <form onSubmit={connect}>
      {token ? <>
        <div className="connected"><CheckCircle2 size={23} />
          <div><strong>{account.name} 세션 연결됨</strong><p>acme_games / {account.id}</p></div>
        </div>
        <button type="button" className="primary start" disabled={pending} onClick={open}>
          질문하기 <ArrowRight size={18} />
        </button>
        <div className="actions">
          <button type="submit" disabled={pending} className="secondary"><RefreshCw size={16}/>{pending ? '확인 중…' : '세션 확인'}</button>
          <button type="button" className="secondary" onClick={disconnect}><LogOut size={16}/> 연결 해제</button>
        </div>
      </> : <>
        {demoPrefix && <div className="quick-entry">
          <button type="button" className="primary" disabled={pending} onClick={quickEnter}>
            {pending ? '세션 연결 중…' : '토큰 없이 바로 진입'}<ArrowRight size={18} />
          </button>
          <div className="divider"><span>또는 Bearer 토큰 직접 입력</span></div>
        </div>}
        <label htmlFor="token">Bearer 토큰</label>
        <div className="input">
          <input id="token" autoComplete="off" spellCheck={false} autoCapitalize="none"
            type={visible ? 'text' : 'password'} value={draft} readOnly={pending}
            placeholder={account.id + '의 토큰을 붙여넣으세요'}
            onChange={event => { setDraft(event.target.value); setMessage('') }} />
          <button type="button" className="icon-btn" aria-label={visible ? '토큰 숨기기' : '토큰 보기'}
            onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={19} /> : <Eye size={19} />}</button>
        </div>
        <button type="submit" className={demoPrefix ? 'secondary' : 'primary'} disabled={pending || !draft.trim()}>
          {pending ? '토큰 확인 중…' : '세션 연결'}<ArrowRight size={18} />
        </button>
      </>}
      {message && <p className={verified ? 'success' : 'error'} role="status">{message}</p>}
      <p className="note"><LockKeyhole size={15} />토큰은 메모리에만 보관되며 새로고침하면 삭제됩니다.</p>
    </form>
    <TokenHelp account={account} />
  </section>
}

type Route = 'home' | 'demo' | 'evaluations'

function currentRoute(): Route {
  if (location.pathname === '/demo') return 'demo'
  if (location.pathname === '/evaluations') return 'evaluations'
  return 'home'
}

function currentRunId(): string {
  return new URLSearchParams(location.search).get('run_id') ?? ''
}

function App() {
  const [selected, setSelected] = useState<Account>(accounts[0])
  const [sessions, setSessions] = useState<Sessions>({})
  const [asking, setAsking] = useState(false)
  const [notice, setNotice] = useState('')
  const [route, setRoute] = useState<Route>(currentRoute)
  const [runId, setRunId] = useState<string>(currentRunId)
  const [demoPrefix, setDemoPrefix] = useState<string | null>(null)
  const active = sessions[selected.id]

  useEffect(() => {
    const controller = new AbortController()
    demoInfo(controller.signal).then(info => {
      if (!controller.signal.aborted) setDemoPrefix(info.prefix)
    }).catch(() => {
      if (!controller.signal.aborted) setDemoPrefix(null)
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    function syncRoute() {
      setAsking(false)
      setRoute(currentRoute())
      setRunId(currentRunId())
    }
    window.addEventListener('popstate', syncRoute)
    return () => window.removeEventListener('popstate', syncRoute)
  }, [])

  function navigate(next: Route, targetRunId = '') {
    const path = next === 'demo' ? '/demo'
      : next === 'evaluations' ? ('/evaluations' + (targetRunId ? '?run_id=' + encodeURIComponent(targetRunId) : ''))
      : '/'
    history.pushState(null, '', path)
    setAsking(false)
    setRoute(next)
    setRunId(targetRunId)
    window.scrollTo(0, 0)
  }

  function save(token?: string) {
    setNotice('')
    setSessions(current => ({ ...current, [selected.id]: token }))
  }

  function expireAccount(id: Account['id'], message: string) {
    setSelected(accounts.find(account => account.id === id)!)
    setSessions(current => ({ ...current, [id]: undefined }))
    setNotice(message)
    navigate('home')
  }

  if (route === 'demo') return <>
    <Header />
    <Demo sessions={sessions} manage={() => navigate('home')} expire={expireAccount}
      saveSessions={updates => setSessions(current => ({ ...current, ...updates }))} />
  </>

  if (route === 'evaluations') return <>
    <Header />
    <Evaluations auditorToken={sessions.u_audit1} initialRunId={runId}
      manage={() => navigate('home')}
      connectAuditor={() => {
        setSelected(accounts.find(account => account.id === 'u_audit1')!)
        setNotice('')
        navigate('home')
      }}
      expireAuditor={message => expireAccount('u_audit1', message)} />
  </>

  if (asking && active) return <>
    <Header />
    <Questions key={selected.id} token={active} roleName={selected.name}
      manage={() => setAsking(false)}
      inspectRun={id => navigate('evaluations', id)}
      expire={message => {
        save()
        setNotice(message)
        setAsking(false)
      }} />
  </>
  return <>
    <Header />
    <main>
      <div className="hero">
        <div className="art" aria-hidden="true">
          <div className="plate bottom" /><div className="plate middle" /><div className="plate top" />
          <ShieldCheck className="shield" size={92} strokeWidth={1.55} />
        </div>
        <h1>세션 관리</h1>
        <p>역할을 선택하고 발급받은 토큰으로 세션을 연결하세요.</p>
        <div className="hero-links">
          <button className="demo-link" onClick={() => navigate('demo')}>권한 변경 데모 <ArrowRight size={16} /></button>
          <button className="demo-link" onClick={() => navigate('evaluations')}>평가·감사 대시보드 <ArrowRight size={16} /></button>
        </div>
      </div>
      <div className="panels">
        <section className="panel roles">
          <div className="panel-title">
            <h2><CircleUserRound size={20} />역할 선택</h2>
            <span className="tenant">acme_games</span>
          </div>
          <div className="accounts">
            {accounts.map(account => <button key={account.id}
              aria-pressed={selected === account} onClick={() => { setSelected(account); setNotice('') }}>
              <span className={'tile ' + account.color}><account.icon size={21} /></span>
              <span><strong>{account.name}</strong><small>{account.id}</small></span>
              {sessions[account.id] && <span className="saved">연결됨</span>}
              <span className="choice">{selected === account && <Check size={13} strokeWidth={3} />}</span>
            </button>)}
          </div>
        </section>
        <SessionPanel key={selected.id} account={selected} token={sessions[selected.id]}
          demoPrefix={demoPrefix} save={save} open={() => setAsking(true)}
          enter={() => selected.id === 'u_audit1' ? navigate('evaluations') : setAsking(true)}
          notice={notice} />
      </div>
    </main>
  </>
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
