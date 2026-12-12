import { expect, test, type Page } from '@playwright/test'

async function connect(page: Page) {
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/v1/me', route => route.fulfill({ json: { user_id: 'u_dev1', tenant_id: 'acme_games' } }))
  await page.goto('/')
  await page.getByLabel('Bearer 토큰').fill('sample')
  await page.getByRole('button', { name: '세션 연결' }).click()
  await page.getByRole('button', { name: '질문하기' }).click()
}

async function submit(page: Page) {
  const input = page.getByLabel('질문', { exact: true })
  await input.fill('검증 질문')
  await input.press('Enter')
}

test.beforeEach(async ({ page }) => connect(page))

test('group search snippets separately from verified citations and render plain text', async ({ page }) => {
  const source = { document_id: 'one', title: '자료', location: '1장' }
  await page.route('**/v1/chat', route => {
    expect(route.request().headers().authorization).toBe('Bearer sample')
    expect(route.request().postDataJSON()).toEqual({ question: '검증 질문' })
    return route.fulfill({ json: {
      answer: '<b>답변</b> [doc:one]', run_id: 'id',
      citations: [{ ...source, version: 3, updated_at: '2026-12-12' }],
    } })
  })
  await page.route('**/v1/search', route => {
    expect(route.request().headers().authorization).toBe('Bearer sample')
    expect(route.request().postDataJSON()).toEqual({ query: '검증 질문', k: 5 })
    return route.fulfill({ json: { hits: [
      { ...source, snippet: '<img src=x>' }, { ...source, location: '2장', snippet: '검색 전용' },
    ] } })
  })
  await submit(page)
  await expect(page.getByText('<b>답변</b>', { exact: false })).toBeVisible()
  await expect(page.locator('aside article')).toHaveCount(1)
  await expect(page.locator('aside')).toContainText('<img src=x>')
  await expect(page.locator('aside')).toContainText('2장')
  await expect(page.locator('.response')).not.toContainText('검색 전용')
  await expect(page.locator('.response')).toContainText('버전 3 · 수정일 2026-12-12')
})

test('cancel both calls on return to sessions and discard the draft', async ({ page }) => {
  const paths = ['chat', 'search']
  await page.route('**/v1/{search,chat}', () => {})
  const sent = paths.map(path => page.waitForRequest('**/v1/' + path))
  const cancelled = paths.map(path => page.waitForEvent('requestfailed', r => r.url().endsWith('/' + path)))
  await submit(page)
  await Promise.all(sent)
  await expect(page.getByRole('button', { name: '질문 전송' })).toBeDisabled()
  await page.getByRole('button', { name: /세션 관리/ }).click()
  await Promise.all(cancelled)
  await page.getByRole('button', { name: /인사 담당자/ }).click()
  await page.getByRole('button', { name: /개발자/ }).click()
  await page.getByRole('button', { name: '질문하기' }).click()
  await expect(page.getByLabel('질문', { exact: true })).toHaveValue('')
})

test('distinguish errors, empty results and expiration', async ({ page }) => {
  await page.route('**/v1/search', route => route.fulfill({ json: { hits: [] } }))
  await page.route('**/v1/chat', route => route.fulfill({ json: { answer: '서버 응답 제한', citations: [] } }))
  await page.route('**/v1/chat', route => route.abort(), { times: 1 })
  await submit(page)
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByText('근거 부족')).toHaveCount(0)
  await submit(page)
  await expect(page.getByText('서버 응답 제한')).toBeVisible()
  await expect(page.getByText('검색 결과가 없습니다.')).toBeVisible()
  await page.route('**/v1/search', route => route.fulfill({ status: 401 }))
  await submit(page)
  await expect(page.getByText(/새 토큰을 입력하세요/)).toBeVisible()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await expect(page.getByText('서버 응답 제한')).toHaveCount(0)
})

for (const [status, message] of [
  [403, '이 작업에 필요한 권한이 없습니다.'],
  [404, '요청한 리소스를 찾을 수 없습니다.'],
] as const) {
  test('hide partial results when chat returns ' + status, async ({ page }) => {
    await page.route('**/v1/search', route => route.fulfill({ json: { hits: [
      { document_id: 'one', title: '검색 문서', location: '1장', snippet: '검색 전용' },
    ] } }))
    await page.route('**/v1/chat', route => route.fulfill({ status }))
    await submit(page)
    await expect(page.getByRole('alert')).toHaveText(message)
    await expect(page.locator('aside')).toHaveCount(0)
    await page.getByRole('button', { name: /세션 관리/ }).click()
    await expect(page.getByText('개발자 세션 연결됨')).toBeVisible()
  })
}
