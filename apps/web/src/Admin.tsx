import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import 'pretendard/dist/web/variable/pretendardvariable.css'
import './styles.css'
import './module.css'
import { adminRequest, type Classification, type IndexStatus, type ManagedDocument } from './adminApi'
import { ApiError } from './api'
import { LoginGate } from './LoginGate'

const classifications: Record<Classification, string> = { internal: '내부', confidential: '기밀', restricted: '제한' }
const statuses: Record<IndexStatus, string> = {
  indexed: '검색 가능', duplicate: '중복 문서', excluded: '검색 제외', needs_reindex: '재수집 필요',
}
const PAGE_SIZE = 30

function GroupFields({ groups, selected = [] }: { groups: string[]; selected?: string[] }) {
  return <fieldset className="document-groups">
    <legend>볼 수 있는 부서</legend>
    {groups.length ? groups.map(group => <label key={group}>
      <input type="checkbox" name="groups" value={group} defaultChecked={selected.includes(group)} />{group}
    </label>) : <p>먼저 관리자에게 부서 등록을 요청하세요.</p>}
  </fieldset>
}

type DocumentPage = { documents: ManagedDocument[]; next_offset: number | null }
type UploadResult = { classification: Classification; classification_upgraded: boolean; status: IndexStatus }

function DocumentAdmin({ token, expire }: { token: string; expire: () => void }) {
  const [page, setPage] = useState<DocumentPage>()
  const [groups, setGroups] = useState<string[]>([])
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [editing, setEditing] = useState<ManagedDocument>()
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const operation = useRef<AbortController | null>(null)
  const editor = useRef<HTMLHeadingElement | null>(null)

  useEffect(() => {
    const request = new AbortController()
    Promise.all([
      adminRequest<DocumentPage>(`/v1/admin/documents?limit=${PAGE_SIZE}&offset=${offset}`, token, request.signal),
      adminRequest<{ groups: string[] }>('/v1/admin/groups', token, request.signal),
    ]).then(([result, departments]) => {
      if (request.signal.aborted) return
      setPage(result)
      setGroups(departments.groups)
    }).catch(cause => {
      if (request.signal.aborted) return
      if (cause instanceof ApiError && cause.status === 401) return expire()
      setError(cause instanceof ApiError ? cause.message : '문서 목록을 불러오지 못했습니다.')
    })
    return () => request.abort()
  }, [token, expire, offset, revision])
  useEffect(() => () => operation.current?.abort(), [])
  useEffect(() => { if (editing) editor.current?.focus() }, [editing])

  async function mutate(action: (signal: AbortSignal) => Promise<string>) {
    if (operation.current) return
    const request = new AbortController()
    operation.current = request
    setPending(true)
    setMessage('')
    setError('')
    try {
      const result = await action(request.signal)
      if (request.signal.aborted) return
      setMessage(result)
      setEditing(undefined)
      setRevision(value => value + 1)
    } catch (cause) {
      if (request.signal.aborted) return
      if (cause instanceof ApiError && cause.status === 401) return expire()
      setError(cause instanceof ApiError ? cause.message : '요청을 처리하지 못했습니다.')
    } finally {
      operation.current = null
      if (!request.signal.aborted) setPending(false)
    }
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    void mutate(async signal => {
      const result = await adminRequest<UploadResult>('/v1/admin/documents', token, signal, { method: 'POST', body: data })
      form.reset()
      setOffset(0)
      return result.classification_upgraded
        ? `개인정보 유형을 감지해 등급을 ‘${classifications[result.classification]}’으로 올렸습니다. ${statuses[result.status]}`
        : `문서를 올렸습니다. ${statuses[result.status]}`
    })
  }

  function updateGroups(event: FormEvent<HTMLFormElement>, doc: ManagedDocument) {
    event.preventDefault()
    const groups = new FormData(event.currentTarget).getAll('groups')
    void mutate(async signal => {
      const result = await adminRequest<{ reindex_ids: string[] }>(
        '/v1/documents/' + encodeURIComponent(doc.document_id) + '/acl', token, signal, {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ groups }),
        },
      )
      return result.reindex_ids.length ? '권한을 저장했습니다. 일부 문서는 재수집이 필요합니다.' : '권한을 저장했습니다.'
    })
  }

  function remove(doc: ManagedDocument) {
    if (!window.confirm(`‘${doc.title}’ 문서와 보관한 원본을 삭제할까요?`)) return
    void mutate(async signal => {
      const result = await adminRequest<{ reindex_ids: string[] }>(
        '/v1/documents/' + encodeURIComponent(doc.document_id), token, signal, { method: 'DELETE' },
      )
      if (page?.documents.length === 1 && offset > 0) setOffset(offset - PAGE_SIZE)
      return result.reindex_ids.length ? '문서를 삭제했습니다. 일부 문서는 재수집이 필요합니다.' : '문서를 삭제했습니다.'
    })
  }

  return <main className="document-admin">
    <h1>문서 관리</h1>
    {error && <p role="alert" className="error">{error}</p>}
    {message && <p role="status">{message}</p>}
    {!page && !error && <p role="status">문서 목록을 확인하고 있습니다.</p>}
    {!page && error && <button type="button" onClick={() => { setError(''); setRevision(revision + 1) }}>다시 확인</button>}
    {page && <>
      <form className="document-form panel" onSubmit={upload}>
        <h2>문서 올리기</h2>
        <label>파일 <input required type="file" name="file" accept=".pdf,.docx,.md,.markdown" /></label>
        <p>PDF, Word, Markdown · 10MiB 이하 · PDF 최대 200쪽</p>
        <label>문서 제목 <input name="title" type="text" maxLength={200} placeholder="비워 두면 파일명 사용" /></label>
        <label>보안 등급 <select name="classification">
          {Object.entries(classifications).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
        </select></label>
        <p>제한 등급 문서는 보관하며 검색과 AI 답변에서 제외합니다.</p>
        <GroupFields groups={groups} />
        <button className="primary" disabled={pending || !groups.length}>올리기</button>
      </form>
      <section className="panel document-list" aria-label="등록 문서">
        <h2>등록 문서</h2>
        {!page.documents.length ? <p>등록된 문서가 없습니다.</p> : <div className="document-table">
          <table>
            <thead><tr><th scope="col">문서</th><th scope="col">등급</th><th scope="col">부서</th>
              <th scope="col">상태</th><th scope="col">관리</th></tr></thead>
            <tbody>{page.documents.map(doc => <tr key={doc.document_id}>
              <th scope="row">{doc.title}</th>
              <td>{classifications[doc.classification]}</td><td>{doc.groups.join(', ') || '—'}</td>
              <td>{statuses[doc.status]}</td>
              <td><div className="document-actions">
                <button type="button" onClick={() => { setError(''); setEditing(doc) }} disabled={pending}>권한 변경</button>
                <button type="button" onClick={() => remove(doc)} disabled={pending}>삭제</button>
              </div></td>
            </tr>)}</tbody>
          </table>
        </div>}
        {(offset > 0 || page.next_offset !== null) && <nav className="document-actions" aria-label="문서 목록 페이지">
          <button type="button" disabled={offset === 0 || pending} onClick={() => setOffset(offset - PAGE_SIZE)}>이전</button>
          <button type="button" disabled={page.next_offset === null || pending}
            onClick={() => { if (page.next_offset !== null) setOffset(page.next_offset) }}>다음</button>
        </nav>}
      </section>
    </>}
    {editing && <form key={editing.document_id} className="panel document-form" onSubmit={event => updateGroups(event, editing)}>
      <h2 ref={editor} tabIndex={-1}>권한 변경 · {editing.title}</h2>
      <GroupFields groups={groups} selected={editing.groups} />
      <div className="document-actions"><button className="primary" disabled={pending}>권한 저장</button>
        <button type="button" disabled={pending} onClick={() => setEditing(undefined)}>취소</button></div>
    </form>}
  </main>
}

createRoot(document.getElementById('root')!).render(<div className="module-shell">
  <header className="module-header"><strong>SecureNexus</strong></header>
  <LoginGate title="문서 관리">
    {(token, expire) => <DocumentAdmin token={token} expire={expire} />}
  </LoginGate>
</div>)
