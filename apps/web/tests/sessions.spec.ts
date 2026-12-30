import { expect, test } from '@playwright/test'

const developer = { user_id: 'u_dev1', tenant_id: 'acme_games' }

test.beforeEach(async ({ page }) => {
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.goto('/')
  await expect(page.getByText('API 연결됨')).toBeVisible()
})

test('a session is scoped to its account and disappears on reload', async ({ page }) => {
  await page.route('**/v1/me', route => {
    expect(route.request().headers().authorization).toBe('Bearer sample')
    return route.fulfill({ json: developer })
  })
  await page.getByLabel('Bearer 토큰').fill('Bearer sample')
  await page.getByRole('button', { name: '세션 연결' }).click()
  await expect(page.getByText('개발자 세션 연결됨')).toBeVisible()
  await page.getByRole('button', { name: /인사 담당자/ }).click()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await page.getByLabel('Bearer 토큰').fill('sample')
  await page.getByRole('button', { name: '세션 연결' }).click()
  await expect(page.getByText(/사용자가 다릅니다/)).toBeVisible()
  await page.getByRole('button', { name: /개발자/ }).click()
  await expect(page.getByText('개발자 세션 연결됨')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await expect(page.getByText('미연결')).toBeVisible()
})

test('switching accounts cancels the pending validation', async ({ page }) => {
  const delayed = page.waitForRequest('**/v1/me')
  const aborted = page.waitForEvent('requestfailed', request => request.url().endsWith('/v1/me'))
  await page.route('**/v1/me', () => {})
  await page.getByLabel('Bearer 토큰').fill('sample')
  await page.getByRole('button', { name: '세션 연결' }).click()
  await delayed
  await page.getByRole('button', { name: /인사 담당자/ }).click()
  await aborted
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await page.getByRole('button', { name: /개발자/ }).click()
  await expect(page.getByText('미연결')).toBeVisible()
})

test('401 clears the expired session and prompts for a replacement', async ({ page }) => {
  await page.route('**/v1/me', route => route.fulfill({ status: 401 }))
  await page.route('**/v1/me', route => route.fulfill({ json: developer }), { times: 1 })
  await page.getByLabel('Bearer 토큰').fill('sample')
  await page.getByRole('button', { name: '세션 연결' }).click()
  await page.getByRole('button', { name: '세션 확인' }).click()
  await expect(page.getByText(/새 토큰을 입력하세요/)).toBeVisible()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
})

test('isolated demo allows one-click entry without manually pasting a token', async ({ page }) => {
  const instance = '0123456789abcdef0123456789abcdef'
  await page.route('**/v1/demo', route => route.fulfill({ json: { instance, seed: 20261210 } }))
  await page.route(`**/v1/demo/${instance}/token/u_dev1`, route => {
    expect(route.request().method()).toBe('POST')
    return route.fulfill({ json: { token: 'demo-jwt', user_id: 'u_dev1', tenant_id: 'acme_games' } })
  })
  await page.route('**/v1/me', route => {
    expect(route.request().headers().authorization).toBe('Bearer demo-jwt')
    return route.fulfill({ json: developer })
  })
  await page.goto('/')
  await page.getByRole('button', { name: '토큰 없이 바로 진입' }).click()
  await expect(page.getByRole('heading', { name: '문서에 질문하기' })).toBeVisible()
})
