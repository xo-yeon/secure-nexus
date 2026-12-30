const query = new URLSearchParams(window.location.search)
const state = query.get('state')
const code = query.has('error') ? null : query.get('code')
window.history.replaceState(null, '', window.location.pathname)

if (window.opener && state && query.getAll('state').length === 1 && query.getAll('code').length <= 1) {
  window.opener.postMessage({ type: 'securenexus:oidc-callback', state, code }, window.location.origin)
} else {
  document.getElementById('status')!.textContent = '이 창을 닫고 SecureNexus에서 다시 로그인을 시작하세요.'
}

export {}
