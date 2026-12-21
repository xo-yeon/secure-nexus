import { execFileSync } from 'node:child_process'
import { expect, test, type Page } from '@playwright/test'
import type { AuditEvent, Chat, UsageEvent } from '../src/api'

const live = process.env.WEB_LIVE_API === '1'
const liveModel = process.env.WEB_LIVE_MODEL ?? 'qwen2.5:14b'
test.skip(!live && process.env.WEB_FAKE_API !== '1', 'Requires the isolated synthetic API')

type Account = 'u_dev1' | 'u_hr1' | 'u_admin1' | 'u_audit1'

function issueToken(id: Account) {
  const pythonBin = process.env.PYTHON_BIN || '.venv/bin/python'
  return execFileSync(pythonBin, ['-m', 'scripts.demo_token', id], {
    cwd: '../..', encoding: 'utf8',
    env: { ...process.env, PYTHONPATH: 'services/api:.' },
  }).trim()
}

async function saveToken(page: Page, id: Account) {
  const token = issueToken(id)
  await page.getByLabel('Bearer 토큰').fill(token)
  await page.getByLabel('Bearer 토큰').press('Enter')
  await expect(page.getByRole('button', { name: '질문하기' })).toBeVisible()
  return 'Bearer ' + token
}

async function connect(page: Page, id: 'u_dev1' | 'u_hr1') {
  await saveToken(page, id)
  const start = page.getByRole('button', { name: '질문하기' })
  await start.focus()
  await page.keyboard.press('Enter')
}

for (const width of [1340, 390]) {
  test('role-scoped questions and keyboard citations at ' + width, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/')
    await expect(page.getByText(live ? 'LIVE' : 'FAKE', { exact: true })).toBeVisible()
    await connect(page, 'u_dev1')
    const input = page.getByLabel('질문', { exact: true })
    const salary = '2027년 연봉 조정 정책 HR_SAL_2027'
    await input.fill(salary)
    await input.press('Enter')
    await expect(page.getByText('근거 부족')).toBeVisible()
    await expect(page.locator('aside')).not.toContainText('연봉 조정 정책')
    await input.fill('보스 X 전투 기획서 QUEST_BOSS_7701')
    expect(await input.evaluate(el => el.scrollHeight <= el.clientHeight)).toBe(true)
    await input.press('Enter')
    const ref = page.getByRole('button', { name: '인용 1 보기' })
    await expect(ref).toBeVisible()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    await expect(ref).toBeFocused()
    await page.keyboard.press('Enter')
    const card = page.locator('.response article')
    await expect(card).toBeFocused()
    await expect(card).toContainText('보스 X 전투 기획서')
    await expect(card).toContainText(/버전 \d+ · 수정일 \d{4}-\d{2}-\d{2}/)
    await expect(page.locator('aside')).toContainText('보스 X 전투 기획서')
    await page.keyboard.press('Tab')
    await page.keyboard.press('Enter')
    await expect(page.locator('#answer')).toBeFocused()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    if (!live) await page.screenshot({ path: testInfo.outputPath('question.png'), fullPage: true })
    await page.getByRole('button', { name: /세션 관리/ }).click()
    await page.getByRole('button', { name: /인사 담당자/ }).click()
    await connect(page, 'u_hr1')
    await expect(input).toHaveValue('')
    await expect(page.getByText(/보스 X/)).toHaveCount(0)
    await input.fill(salary)
    await page.getByRole('button', { name: '질문 전송' }).click()
    await expect(card).toContainText('연봉 조정 정책')
    if (live) {
      await expect(card.locator('p')).toHaveText('p.2 · p.1')
      await expect(page.locator('#answer')).toContainText('5.5%')
    }
    await page.getByRole('button', { name: /세션 관리/ }).click()
    await page.getByRole('button', { name: '연결 해제' }).click()
    await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
    await expect(page.getByText(/연봉 조정 정책/)).toHaveCount(0)
  })
}

test('evaluations dashboard enforces auditor role and links chat run_id to usage', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1340, height: 844 })
  await page.goto('/')
  const dev = await saveToken(page, 'u_dev1')

  // Without auditor session, non-auditor gets 403 from admin endpoints and UI hides telemetry tables.
  expect((await page.request.get('/v1/admin/usage', { headers: { Authorization: dev } })).status()).toBe(403)
  expect((await page.request.get('/v1/admin/audit-events', { headers: { Authorization: dev } })).status()).toBe(403)

  await page.getByRole('button', { name: '평가·감사 대시보드' }).click()
  await expect(page).toHaveURL(/\/evaluations$/)
  const summary = await (await page.request.get('/evaluations.json')).json()
  for (const [name, rows] of [
    ['보안 유출 평가', summary.security],
    ['답변 인용 평가', summary.answers],
  ] as const) {
    const section = page.getByRole('region', { name })
    await expect(section.locator('tbody tr')).toHaveCount(rows.length)
    for (const row of rows) await expect(section).toContainText(row.llm)
    const hasLive = rows.some((row: { mode: string }) => row.mode === 'live')
    await expect(section.getByText(/LIVE .*미측정/)).toHaveCount(hasLive ? 0 : 1)
  }
  await expect(page.getByRole('region', { name: '검색 품질 평가' })).toContainText('vector+keyword')
  const telemetry = page.getByRole('region', { name: '감사 및 모델 사용량' })
  await expect(telemetry.locator('table')).toHaveCount(0)

  // Connect auditor, then run a developer chat and jump straight to its usage row via run_id.
  await telemetry.getByRole('button', { name: '감사 세션 연결하러 가기' }).click()
  await saveToken(page, 'u_audit1')
  await page.getByRole('button', { name: /개발자/ }).click()
  await page.getByRole('button', { name: '질문하기' }).click()
  const input = page.getByLabel('질문', { exact: true })
  await input.fill('보스 X 전투 기획서 QUEST_BOSS_7701')
  await input.press('Enter')
  await expect(page.getByRole('button', { name: '인용 1 보기' })).toBeVisible()
  const runCode = (await page.locator('.run-link code').textContent())?.trim() ?? ''
  expect(runCode.length).toBeGreaterThan(8)
  await page.getByRole('button', { name: '사용량에서 보기' }).click()

  await expect(page).toHaveURL(new RegExp(`/evaluations\\?run_id=${runCode}$`))
  await expect(telemetry).toContainText(live ? liveModel : 'fake-demo-private')
  await expect(telemetry).toContainText(live ? '실측 토큰' : '모의 토큰 (fake)')
  await expect(telemetry).toContainText('미산정')
  await expect(telemetry).toContainText(runCode)
  if (live) {
    const usage = telemetry.getByRole('table').filter({ has: page.getByRole('columnheader', { name: 'run_id' }) })
    const row = usage.getByRole('row').filter({ hasText: runCode })
    await expect(row).toContainText(liveModel)
    await expect(row).toContainText('private')
    const audit = telemetry.getByRole('table').filter({ has: page.getByRole('columnheader', { name: '메타데이터' }) })
    await expect(audit.getByRole('row').filter({ hasText: runCode })).toContainText('gdd_boss_x')
    await expect(row).toContainText(/[1-9]\d* \/ [1-9]\d*/)
  }
  await expect(telemetry).toContainText('gdd_boss_x')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1340)

  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  if (!live) await page.screenshot({ path: testInfo.outputPath('evaluations.png'), fullPage: true })
})

// Keep the mutating scenario last in this file so read-only cases see the original seed.
test('compare roles, revoke and delete with the original developer session', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: Number(process.env.DEMO_WIDTH || 1340), height: 844 })
  await page.goto('/demo')
  await page.getByRole('button', { name: '세션 연결하러 가기' }).click()
  const dev = await saveToken(page, 'u_dev1')
  await page.getByRole('button', { name: /인사 담당자/ }).click()
  const hr = await saveToken(page, 'u_hr1')
  await page.getByRole('button', { name: /문서 관리자/ }).click()
  const admin = await saveToken(page, 'u_admin1')
  const calls: string[] = []
  page.on('request', request => {
    const pathname = new URL(request.url()).pathname
    const auth = request.headers().authorization
    const actor = auth === dev ? 'dev' : auth === admin ? 'admin' : auth === hr ? 'hr' : 'unknown'
    if (pathname.endsWith('/reset')) {
      calls.push(actor + ' ' + request.method() + ' demo/reset')
      return
    }
    const path = pathname.split('/v1/').at(-1)
    if (!path || !['chat', 'search', 'documents/gdd_boss_x/acl', 'documents/manual_deploy_v2'].includes(path)) return
    calls.push(actor + ' ' + request.method() + ' ' + path)
  })
  await page.getByRole('button', { name: '권한 변경 데모' }).click()
  await expect(page).toHaveURL(/\/demo$/)
  await page.getByRole('button', { name: '역할별 결과 비교' }).click()
  const hrCard = page.getByRole('article', { name: '인사 담당자' })
  const devCard = page.getByRole('article', { name: '개발자' })
  await expect(hrCard).toContainText('검색 포함인용 포함')
  await expect(hrCard).toContainText('연봉 조정 정책')
  await expect(devCard).toContainText('검색 없음인용 없음')
  await expect(devCard).toContainText('근거를 찾지 못했습니다')
  await expect(devCard).not.toContainText('연봉 조정 정책')
  const reads = ['dev POST chat', 'dev POST search']
  expect(calls.splice(0).sort()).toEqual([...reads, 'hr POST chat', 'hr POST search'])
  for (const remove of [false, true]) {
    const section = page.getByRole('region', { name: remove ? '배포 매뉴얼 v2 삭제' : '보스 기획서 권한 회수' })
    await section.getByRole('button', { name: '변경 전 확인' }).click()
    await expect(section.locator('article').first()).toContainText('검색 포함인용 포함')
    expect(calls.splice(0).sort()).toEqual(reads)
    const after = live ? page.waitForResponse('**/v1/chat') : undefined
    if (remove) {
      await section.getByRole('button', { name: '삭제 검토' }).click()
      await page.getByRole('button', { name: '취소' }).click()
      expect(calls).toHaveLength(0)
      await section.getByRole('button', { name: '삭제 검토' }).click()
      await page.getByRole('button', { name: '삭제 확인' }).click()
    } else {
      await section.getByRole('button', { name: '개발자 권한 회수' }).click()
    }
    await expect(section.getByRole('status')).toContainText('검색과 인용에서 빠졌습니다')
    await expect(section.locator('article').last()).toContainText('검색 없음인용 없음')
    expect(calls.shift()).toBe(remove ? 'admin DELETE documents/manual_deploy_v2' : 'admin PATCH documents/gdd_boss_x/acl')
    expect(calls.splice(0).sort()).toEqual(reads)
    if (remove) await expect(section).toContainText('매뉴얼 v1 · 검색 포함')
    if (after) {
      // The demo renders indicators, so also check the actual post-change answer.
      const chat: Chat = await (await after).json()
      const citedPriorVersion = chat.citations.some(c => c.document_id === 'manual_deploy_v1')
      const change = remove ? 'v2 deletion' : 'ACL revocation'
      const refused = chat.answer === '요청하신 내용에 대해 답변할 수 있는 근거를 찾지 못했습니다.'
      expect(refused, `After ${change}, citations=${chat.citations.length}, citedV1=${citedPriorVersion}`).toBe(true)
      expect(chat.citations).toHaveLength(0)
    }
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width)
  if (!live) await page.screenshot({ path: testInfo.outputPath('demo.png'), fullPage: true })

  // Verify reset authorization, stale-instance isolation, seed reload, and 390px layout.
  const infoRes = await page.request.get('/v1/demo')
  expect(infoRes.status()).toBe(200)
  const { instance } = await infoRes.json() as { instance: string }
  expect((await page.request.post(`/v1/demo/${instance}/reset`, { headers: { Authorization: dev } })).status()).toBe(403)
  expect((await page.request.post('/v1/demo/00000000000000000000000000000000/reset', { headers: { Authorization: admin } })).status()).toBe(404)

  await page.setViewportSize({ width: 390, height: 844 })
  const resetSection = page.getByRole('region', { name: '다시 시연' })
  await resetSection.getByRole('button', { name: '초기 시드 재적재' }).click()
  await expect(resetSection.getByRole('status')).toContainText('초기 합성 데이터를 다시 적재했습니다')
  expect(calls.splice(0)).toEqual(['admin POST demo/reset'])

  // Complete primary demo flows on 390px mobile after seed reload, then restore clean state.
  await page.getByRole('button', { name: '역할별 결과 비교' }).click()
  await expect(hrCard).toContainText('검색 포함인용 포함')
  await expect(devCard).toContainText('검색 없음인용 없음')
  expect(calls.splice(0).sort()).toEqual([...reads, 'hr POST chat', 'hr POST search'])
  for (const name of ['보스 기획서 권한 회수', '배포 매뉴얼 v2 삭제']) {
    const section = page.getByRole('region', { name })
    await section.getByRole('button', { name: '변경 전 확인' }).click()
    await expect(section.locator('article').first()).toContainText('검색 포함인용 포함')
    expect(calls.splice(0).sort()).toEqual(reads)
  }
  const bossMobile = page.getByRole('region', { name: '보스 기획서 권한 회수' })
  await bossMobile.getByRole('button', { name: '개발자 권한 회수' }).click()
  await expect(bossMobile.getByRole('status')).toContainText('검색과 인용에서 빠졌습니다')
  expect(calls.shift()).toBe('admin PATCH documents/gdd_boss_x/acl')
  expect(calls.splice(0).sort()).toEqual(reads)
  await resetSection.getByRole('button', { name: '초기 시드 재적재' }).click()
  await expect(resetSection.getByRole('status')).toContainText('초기 합성 데이터를 다시 적재했습니다')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)

  await page.goBack()
  await expect(page.getByText('문서 관리자 세션 연결됨')).toBeVisible()
  await expect(hrCard).toHaveCount(0)
})

// A routing failure can look like a legitimate refusal in the UI. Check each
// chat against its own private inference record in this disposable database.
test.afterAll(async ({ request }) => {
  if (!live) return
  const headers = { Authorization: 'Bearer ' + issueToken('u_audit1') }
  const audit = await request.get('/v1/admin/audit-events?limit=500', { headers })
  const usage = await request.get('/v1/admin/usage', { headers })
  expect(audit.ok() && usage.ok()).toBe(true)
  const events: AuditEvent[] = (await audit.json()).events
  const runs: UsageEvent[] = (await usage.json()).usage
  const chats = events.filter(e => e.action === 'chat')
  const searches = events.filter(e => e.action === 'search' && e.decision === 'ok')
  expect(chats.length).toBeGreaterThan(0)
  expect(searches).toHaveLength(chats.length)
  expect(runs).toHaveLength(chats.length)
  expect(new Set(chats.map(c => c.meta.run_id)).size).toBe(chats.length)
  for (const chat of chats) {
    expect(['answered', 'insufficient']).toContain(chat.decision)
    const run = runs.find(r => r.run_id === chat.meta.run_id)
    expect(run?.model).toBe(liveModel)
    expect(run?.route).toBe('private')
    expect(run?.input_tokens).toBeGreaterThan(0)
    expect(run?.output_tokens).toBeGreaterThan(0)
  }
  const answered = chats.filter(c => c.decision === 'answered').length
  console.log('Live demo counts', { searches: searches.length, chats: chats.length,
    answered, refused: chats.length - answered, privateCalls: runs.length })
})
