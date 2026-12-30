import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUp, ArrowUpLeft, BookOpen, FileSearch, MessageSquareText, Settings2 } from 'lucide-react'
import { ApiError, ask, type Chat, type Hit } from './api'

type Props = {
  token: string
  roleName?: string
  manage?: () => void
  expire: (message: string) => void
  inspectRun?: (runId: string) => void
}

type State =
  | { status: 'idle' | 'pending' }
  | { status: 'failed'; message: string }
  | { status: 'done'; question: string; chat: Chat; hits: Hit[] }

function focus(id: string) {
  document.getElementById(id)?.focus()
}

function Answer({ chat }: { chat: Chat }) {
  const { citations, answer } = chat
  if (!citations.length) return <>
    <h2><MessageSquareText size={20} />근거 부족</h2>
    <p className="answer">{answer}</p>
  </>

  return <>
    <h2><MessageSquareText size={20} />답변</h2>
    <p className="answer" id="answer" tabIndex={-1}>
      {answer.split(/(\[doc:[A-Za-z0-9_.:-]+\])/g).map((part, i) => {
        if (i % 2 === 0) return part
        const n = citations.findIndex(c => c.document_id === part.slice(5, -1))
        return n < 0 ? null : <button key={i} className="ref"
          aria-label={'인용 ' + (n + 1) + ' 보기'} onClick={() => focus('citation-' + n)}>{n + 1}</button>
      })}
    </p>
    <h2><BookOpen size={19} />답변에 인용된 문서 · {citations.length}</h2>
    {citations.map((c, i) => <article id={'citation-' + i} key={c.document_id} tabIndex={-1}>
      <strong><span className="ref">{i + 1}</span>{c.title}</strong>
      <p>{c.location}</p>
      <footer>버전 {c.version} · 수정일 {c.updated_at}
        <button onClick={() => focus('answer')}><ArrowUpLeft size={15} />답변으로</button>
      </footer>
    </article>)}
  </>
}

function Results({ hits }: { hits: Hit[] }) {
  const groups = new Map<string, Hit[]>()
  for (const hit of hits) {
    const current = groups.get(hit.document_id)
    if (current) current.push(hit)
    else groups.set(hit.document_id, [hit])
  }
  return <aside className="panel results">
    <h2><FileSearch size={20} />검색 발췌 · {groups.size}</h2>
    <p>{groups.size ? '검색된 문서 중 일부만 답변에 인용될 수 있습니다.' : '검색 결과가 없습니다.'}</p>
    {[...groups].map(([id, items]) => <article key={id}>
      <strong>{items[0].title}</strong>
      {items.map((hit, index) => <div key={index}>
        <p className="location">{hit.location}</p>
        <p>{hit.snippet}</p>
      </div>)}
    </article>)}
  </aside>
}

export function Questions({ token, roleName, manage, expire, inspectRun }: Props) {
  const [draft, setDraft] = useState('')
  const [state, setState] = useState<State>({ status: 'idle' })
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    const question = draft.trim()
    if (!question || request.current) return
    const controller = new AbortController()
    request.current = controller
    setState({ status: 'pending' })
    try {
      const result = await ask(question, token, controller.signal)
      if (!controller.signal.aborted) setState({ status: 'done', question, ...result })
    } catch (error) {
      if (controller.signal.aborted) return
      controller.abort()
      if (error instanceof ApiError && error.status === 401) return expire(error.message)
      setState({ status: 'failed', message: error instanceof ApiError
        ? error.message : '요청에 실패했습니다. 연결 상태를 확인하고 다시 시도하세요.' })
    } finally {
      request.current = null
    }
  }

  const pending = state.status === 'pending'
  return <main className="questions">
    <div className="question-title">
      <h1>문서에 질문하기</h1>
      {manage && <button onClick={() => { request.current?.abort(); manage() }}>
        <Settings2 size={17} />{roleName} · 세션 관리
      </button>}
    </div>
    <form onSubmit={submit} className="composer">
      <label htmlFor="question">읽을 수 있는 문서에서 답변을 찾습니다.</label>
      <div className="input">
        <textarea rows={1} id="question" aria-label="질문" placeholder="궁금한 내용을 입력하세요"
          autoComplete="off" spellCheck={false} value={draft} readOnly={pending}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }
          }}
          onChange={event => setDraft(event.target.value)} />
        <button className="primary" disabled={pending || !draft.trim()} aria-label="질문 전송">
          <ArrowUp size={21} />
        </button>
      </div>
    </form>
    {pending && <p role="status">문서를 검색하고 답변을 작성하고 있습니다…</p>}
    {state.status === 'failed' && <p role="alert" className="error">{state.message}</p>}
    {state.status === 'done' && <div className="panels">
      <section className="panel response" aria-live="polite">
        <div className="asked">{state.question}</div>
        <Answer chat={state.chat} />
        {state.chat.run_id && inspectRun && <div className="run-link">
          <span>실행 ID · <code>{state.chat.run_id}</code></span>
          <button type="button" onClick={() => inspectRun(state.chat.run_id)}>사용량에서 보기</button>
        </div>}
      </section>
      <Results hits={state.hits} />
    </div>}
  </main>
}
