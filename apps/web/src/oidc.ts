import type { Mode } from './api'

export type OidcConfig = {
  auth_mode: 'oidc'
  demo_mode: Mode
  authorization_endpoint: string
  client_id: string
  redirect_uri: string
}

function base64Url(bytes: Uint8Array) {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
}

function randomValue() {
  return base64Url(crypto.getRandomValues(new Uint8Array(32)))
}

export async function loadOidcConfig(signal: AbortSignal): Promise<OidcConfig> {
  const response = await fetch('/v1/auth/config', { cache: 'no-store', redirect: 'error', signal })
  if (!response.ok) throw new Error('회사 로그인 서버에 연결하지 못했습니다.')
  const config = await response.json()
  if (config.auth_mode !== 'oidc') throw new Error('관리자에게 회사 로그인 설정을 요청하세요.')
  if (typeof config.authorization_endpoint !== 'string' || typeof config.client_id !== 'string') {
    throw new Error('회사 로그인 설정을 확인하세요.')
  }
  if (config.redirect_uri !== new URL('/callback.html', window.location.origin).href) {
    throw new Error('관리자가 등록한 SecureNexus 주소로 접속하세요.')
  }
  return config
}

function waitForCode(popup: Window, state: string, authorization: URL, signal: AbortSignal) {
  return new Promise<string>((resolve, reject) => {
    const cleanup = () => {
      window.removeEventListener('message', receive)
      signal.removeEventListener('abort', abort)
      window.clearInterval(poll)
      window.clearTimeout(timeout)
    }
    const fail = (message: string) => { cleanup(); reject(new Error(message)) }
    const abort = () => fail('로그인이 취소됐습니다.')
    function receive(event: MessageEvent) {
      if (event.origin !== window.location.origin || event.source !== popup ||
          event.data?.type !== 'securenexus:oidc-callback' || event.data.state !== state) return
      if (typeof event.data.code !== 'string' || !event.data.code) return fail('회사 로그인이 완료되지 않았습니다.')
      cleanup()
      resolve(event.data.code)
    }
    const poll = window.setInterval(() => { if (popup.closed) abort() }, 450)
    const timeout = window.setTimeout(() => fail('로그인 대기 시간이 지났습니다. 다시 연결하세요.'), 180_000)
    window.addEventListener('message', receive)
    signal.addEventListener('abort', abort, { once: true })
    if (signal.aborted) return abort()
    try {
      popup.location.replace(authorization.href)
    } catch {
      fail('회사 로그인 창을 열지 못했습니다.')
    }
  })
}

export async function signIn(config: OidcConfig, signal: AbortSignal) {
  const popup = window.open('', '_blank', 'popup,width=530,height=720')
  if (!popup) throw new Error('팝업이 차단됐습니다. 팝업을 허용하고 다시 연결하세요.')
  try {
    const state = randomValue()
    const nonce = randomValue()
    const verifier = randomValue()
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
    const authorization = new URL(config.authorization_endpoint)
    authorization.search = new URLSearchParams({
      response_type: 'code', scope: 'openid', client_id: config.client_id, redirect_uri: config.redirect_uri,
      state, nonce, code_challenge: base64Url(new Uint8Array(digest)), code_challenge_method: 'S256',
    }).toString()
    signal.throwIfAborted()
    const code = await waitForCode(popup, state, authorization, signal)
    popup.close()
    const response = await fetch('/v1/auth/exchange', {
      method: 'POST', cache: 'no-store', redirect: 'error',
      signal: AbortSignal.any([signal, AbortSignal.timeout(18_000)]),
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, nonce, code_verifier: verifier }),
    })
    if (response.status === 401) throw new Error('연결할 수 없는 계정입니다. 등록 여부를 관리자에게 확인하세요.')
    if (!response.ok) throw new Error('로그인을 확인하지 못했습니다. 다시 연결하세요.')
    const data = await response.json()
    if (typeof data.access_token !== 'string' || !data.access_token ||
        !Number.isInteger(data.expires_in) || data.expires_in <= 0 || data.expires_in > 1800) {
      throw new Error('로그인 세션을 확인하지 못했습니다.')
    }
    return { token: data.access_token as string, expiresIn: data.expires_in as number }
  } finally {
    popup.close()
  }
}
