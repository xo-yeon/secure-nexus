import { randomUUID } from 'node:crypto'
import { expect, test, type FrameLocator, type Page } from '@playwright/test'

const moduleOrigin = 'http://localhost:8010'
const loginPassword = 'acme-portal-local'
const frameTitle = 'SecureNexus 문서 질문 창'

async function enterCompanyCredentials(page: Page, user: string) {
  await page.locator('#username').fill(user)
  await page.locator('#password').fill(loginPassword)
  await page.locator('#kc-login').click()
}

async function loginToPortal(page: Page, user: string, name: string) {
  await page.goto('/')
  await page.getByRole('button', { name: '포털 로그인' }).click()
  await enterCompanyCredentials(page, user)
  await expect(page.getByRole('status').filter({ hasText: `${name} 님` })).toBeVisible()
}

async function openWidget(page: Page) {
  await page.getByRole('button', { name: '문서에 질문하기', exact: true }).click()
  const element = page.locator(`iframe[title="${frameTitle}"]`)
  await expect(element).toBeVisible()
  return { element, frame: element.contentFrame() }
}

async function ask(frame: FrameLocator, question: string) {
  await frame.getByRole('textbox', { name: '질문', exact: true }).fill(question)
  await frame.getByRole('button', { name: '질문 전송' }).click()
}

async function expectCitation(frame: FrameLocator, title: string) {
  await expect(frame.getByRole('heading', { name: /답변에 인용된 문서/ })).toBeVisible()
  await expect(frame.locator('.response article strong').filter({ hasText: title })).toBeVisible()
  await expect(frame.locator('.results').getByText(title, { exact: true })).toBeVisible()
}

async function expectUnavailable(frame: FrameLocator, title: string) {
  await expect(frame.getByRole('heading', { name: '근거 부족' })).toBeVisible()
  await expect(frame.getByText(title, { exact: true })).toHaveCount(0)
}

test('admin uploads, portal employees get different evidence, ACL changes apply to the same session', async ({ browser }) => {
  const adminContext = await browser.newContext()
  const devContext = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const hrContext = await browser.newContext()
  const reference = `ACME_BOSS_${randomUUID().slice(0, 8).toUpperCase()}`
  const title = `별자리 보스 기획서 ${reference}`
  const question = `${reference} 보스의 취약 조건을 알려줘`

  try {
    const admin = await adminContext.newPage()
    await admin.goto(moduleOrigin + '/admin.html')
    const popupPromise = admin.waitForEvent('popup')
    await admin.getByRole('button', { name: '회사 계정으로 계속' }).click()
    await enterCompanyCredentials(await popupPromise, 'sujin')
    await expect(admin.getByRole('heading', { name: '문서 올리기' })).toBeVisible()
    await admin.getByLabel('파일', { exact: true }).setInputFiles({
      name: 'boss-planning.md', mimeType: 'text/markdown',
      buffer: Buffer.from(`# 별자리 보스\n\n${reference} 보스의 취약 조건은 보라색 방패가 꺼지고 북쪽 문이 열리는 시점이다.`),
    })
    await admin.getByLabel('문서 제목').fill(title)
    await admin.getByLabel('보안 등급').selectOption('confidential')
    await admin.getByRole('checkbox', { name: 'dev', exact: true }).check()
    await admin.getByRole('button', { name: '올리기', exact: true }).click()
    await expect(admin.getByRole('status').filter({ hasText: '문서를 올렸습니다.' })).toBeVisible()
    const row = admin.getByRole('row').filter({ hasText: title })
    await expect(row.getByText('검색 가능')).toBeVisible()
    await expect(admin.getByText('보라색 방패', { exact: false })).toHaveCount(0)

    const developer = await devContext.newPage()
    await loginToPortal(developer, 'minsu', '민수')
    const { frame: dev, element } = await openWidget(developer)
    const bounds = await element.boundingBox()
    expect(bounds !== null && bounds.width <= 390).toBe(true)
    expect(await element.evaluate(node => (node as HTMLIFrameElement).contentDocument === null)).toBe(true)
    await dev.getByRole('button', { name: '회사 계정으로 계속' }).click()
    await expect(dev.getByRole('textbox', { name: '질문', exact: true })).toBeVisible()
    const before = developer.waitForRequest(request => request.url() === moduleOrigin + '/v1/chat')
    await ask(dev, question)
    await expectCitation(dev, title)
    const firstAuthorization = await (await before).headerValue('authorization')

    const humanResources = await hrContext.newPage()
    await loginToPortal(humanResources, 'jiyoung', '지영')
    const { frame: hr } = await openWidget(humanResources)
    await hr.getByRole('button', { name: '회사 계정으로 계속' }).click()
    await ask(hr, question)
    await expectUnavailable(hr, title)

    await row.getByRole('button', { name: '권한 변경' }).click()
    const editor = admin.locator('form').filter({ has: admin.getByRole('button', { name: '권한 저장' }) })
    await editor.getByRole('checkbox', { name: 'dev', exact: true }).uncheck()
    await editor.getByRole('checkbox', { name: 'hr', exact: true }).check()
    await editor.getByRole('button', { name: '권한 저장' }).click()
    await expect(admin.getByRole('status').filter({ hasText: '권한을 저장했습니다.' })).toBeVisible()
    await expect(row.getByText('hr', { exact: true })).toBeVisible()

    const after = developer.waitForRequest(request => request.url() === moduleOrigin + '/v1/chat')
    await ask(dev, question)
    await expectUnavailable(dev, title)
    const secondAuthorization = await (await after).headerValue('authorization')
    expect(Boolean(firstAuthorization) && firstAuthorization === secondAuthorization).toBe(true)
    await ask(hr, question)
    await expectCitation(hr, title)

    await dev.getByRole('textbox', { name: '질문', exact: true }).focus()
    await developer.keyboard.press('Escape')
    await expect(element).toBeHidden()
    await expect(developer.getByRole('button', { name: '문서에 질문하기', exact: true })).toBeFocused()

    admin.once('dialog', dialog => dialog.accept())
    await row.getByRole('button', { name: '삭제' }).click()
    await expect(row).toHaveCount(0)
  } finally {
    await Promise.all([adminContext.close(), devContext.close(), hrContext.close()])
  }
})

test('unlinked Keycloak account and unrelated portal callback do not establish a session', async ({ page }) => {
  await page.goto('/')
  const { frame } = await openWidget(page)
  let exchangeRequests = 0
  page.on('request', request => {
    if (request.url() === moduleOrigin + '/v1/auth/exchange') exchangeRequests += 1
  })
  const pending = page.waitForEvent('popup')
  await frame.getByRole('button', { name: '회사 계정으로 계속' }).click()
  const popup = await pending
  await popup.locator('#username').waitFor()
  await page.evaluate(({ origin, title }) => {
    const host = document.getElementById('securenexus-widget')
    const iframe = host?.shadowRoot?.querySelector<HTMLIFrameElement>(`iframe[title="${title}"]`)
    iframe?.contentWindow?.postMessage({ type: 'securenexus:oidc-callback', state: 'unrelated', code: 'test-message' }, origin)
  }, { origin: moduleOrigin, title: frameTitle })
  await expect(frame.getByRole('status').filter({ hasText: '팝업에서 회사 로그인을 완료하세요.' })).toBeVisible()
  expect(exchangeRequests).toBe(0)
  await enterCompanyCredentials(popup, 'guest')
  await expect(frame.getByRole('alert')).toContainText('등록 여부를 관리자에게 확인하세요.')
  await expect(frame.getByRole('textbox', { name: '질문', exact: true })).toHaveCount(0)
  expect(exchangeRequests).toBe(1)
})

test('an unlisted portal origin cannot frame the module', async ({ page }) => {
  const blocked = page.waitForEvent('console', message => message.text().includes('frame-ancestors'))
  await page.goto('http://127.0.0.1:8090/')
  const { frame } = await openWidget(page)
  await blocked
  await expect(frame.getByRole('button', { name: '회사 계정으로 계속' })).toHaveCount(0)
})

test('popup blocking gives the employee a recovery message', async ({ page }) => {
  await page.goto('/')
  const { frame } = await openWidget(page)
  await frame.locator('body').evaluate(() => { window.open = () => null })
  await frame.getByRole('button', { name: '회사 계정으로 계속' }).click()
  await expect(frame.getByRole('alert')).toContainText('팝업이 차단됐습니다.')
})
