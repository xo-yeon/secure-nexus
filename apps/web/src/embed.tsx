import { createRoot } from 'react-dom/client'
import { X } from 'lucide-react'
import 'pretendard/dist/web/variable/pretendardvariable.css'
import './styles.css'
import './module.css'
import { LoginGate } from './LoginGate'
import { Questions } from './Questions'

function findPortalOrigin() {
  if (window === window.parent) return null
  try {
    return new URL(decodeURIComponent(window.location.hash.slice(1))).origin
  } catch {
    return null
  }
}

const portalOrigin = findPortalOrigin()
function close() {
  if (portalOrigin) window.parent.postMessage({ type: 'securenexus:close' }, portalOrigin)
}
window.addEventListener('keydown', event => { if (event.key === 'Escape') close() })

createRoot(document.getElementById('root')!).render(<div className="module-shell">
  <header className="module-header">
    <strong>SecureNexus</strong>
    {portalOrigin && <button type="button" onClick={close} aria-label="질문 창 닫기"><X size={19} /></button>}
  </header>
  <LoginGate title="문서에 질문하기">
    {(token, expire) => <Questions token={token} expire={expire} />}
  </LoginGate>
</div>)
