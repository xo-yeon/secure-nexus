import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { loadOidcConfig, signIn, type OidcConfig } from './oidc'
import type { Mode } from './api'

type Session = { token: string; expiresIn: number }
type Props = {
  title: string
  children: (token: string, expire: () => void, mode: Mode) => ReactNode
}

export function LoginGate({ title, children }: Props) {
  const [config, setConfig] = useState<OidcConfig>()
  const [session, setSession] = useState<Session>()
  const [status, setStatus] = useState<'loading' | 'ready' | 'connecting' | 'unavailable'>('loading')
  const [message, setMessage] = useState('')
  const [attempt, setAttempt] = useState(0)
  const login = useRef<AbortController | null>(null)

  useEffect(() => {
    const request = new AbortController()
    loadOidcConfig(AbortSignal.any([request.signal, AbortSignal.timeout(8_000)])).then(value => {
      if (request.signal.aborted) return
      setConfig(value)
      setStatus('ready')
    }).catch(error => {
      if (request.signal.aborted) return
      setMessage(error instanceof Error ? error.message : '회사 로그인 설정을 읽지 못했습니다.')
      setStatus('unavailable')
    })
    return () => request.abort()
  }, [attempt])

  useEffect(() => () => login.current?.abort(), [])

  const expire = useCallback(() => {
    setSession(undefined)
    setMessage('세션이 끝났습니다. 회사 계정으로 다시 연결하세요.')
  }, [])

  useEffect(() => {
    if (!session) return
    const timer = window.setTimeout(expire, session.expiresIn * 1000)
    return () => window.clearTimeout(timer)
  }, [session, expire])

  async function connect() {
    if (!config || login.current) return
    const request = new AbortController()
    login.current = request
    setStatus('connecting')
    setMessage('')
    try {
      const result = await signIn(config, request.signal)
      if (!request.signal.aborted) setSession(result)
    } catch (error) {
      if (!request.signal.aborted) setMessage(error instanceof Error ? error.message : '로그인에 실패했습니다.')
    } finally {
      login.current = null
      if (!request.signal.aborted) setStatus('ready')
    }
  }

  if (session && config) return <>
    <div className="module-session">
      {config.demo_mode === 'fake' && <span>모의 AI</span>}
      <button type="button" onClick={() => setSession(undefined)}>연결 종료</button>
    </div>
    {children(session.token, expire, config.demo_mode)}
  </>

  return <main className="module-login">
    <h1>{title}</h1>
    {status === 'loading' && <p role="status">회사 로그인 설정을 확인하고 있습니다.</p>}
    {status === 'connecting' && <p role="status">팝업에서 회사 로그인을 완료하세요.</p>}
    {message && <p className="error" role="alert">{message}</p>}
    {status === 'unavailable'
      ? <button type="button" onClick={() => { setMessage(''); setStatus('loading'); setAttempt(attempt + 1) }}>다시 확인</button>
      : <button className="primary" type="button" onClick={connect} disabled={status !== 'ready'}>회사 계정으로 계속</button>}
  </main>
}
