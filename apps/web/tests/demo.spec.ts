import { expect, test, type Page } from '@playwright/test'

const instance = '0123456789abcdef0123456789abcdef'
const prefix = '**/v1/demo/' + instance

async function connectAll(page: Page) {
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/v1/demo', route => route.fulfill({ json: { instance, seed: 20261210 } }))
  await page.route('**/v1/me', route => {
    const token = route.request().headers().authorization?.replace('Bearer ', '')
    return route.fulfill({ json: { user_id: token, tenant_id: 'acme_games' } })
  })
  await page.goto('/')
  for (const [label, id] of [
    [/개발자/, 'u_dev1'],
    [/인사 담당자/, 'u_hr1'],
    [/문서 관리자/, 'u_admin1'],
  ] as const) {
    await page.getByRole('button', { name: label }).click()
    await page.getByLabel('Bearer 토큰').fill(id)
    await page.getByRole('button', { name: '세션 연결' }).click()
    await expect(page.getByRole('button', { name: '질문하기' })).toBeVisible()
  }
  await page.getByRole('button', { name: '권한 변경 데모' }).click()
}

function present(document_id: string, title: string) {
  const source = { document_id, title, location: '1절' }
  return {
    hits: [{ ...source, snippet: '본문 발췌' }],
    chat: {
      answer: `${title} 요약 [doc:${document_id}]`,
      run_id: 'run-1',
      citations: [{ ...source, version: 1, updated_at: '2026-12-12' }],
    },
  }
}

const empty = {
  hits: [],
  chat: { answer: '권한 범위 내에서 근거를 찾지 못했습니다.', run_id: 'run-0', citations: [] },
}

test('blocks mutating demo controls when connected to an ordinary non-demo API', async ({ page }) => {
  await page.route('**/healthz', route => route.fulfill({ json: { status: 'ok', demo_mode: 'fake' } }))
  await page.route('**/v1/demo', route => route.fulfill({ status: 404 }))
  await page.goto('/demo')
  await expect(page.getByText('격리된 합성 데모 서버가 필요합니다')).toBeVisible()
  await expect(page.getByRole('button', { name: '역할별 결과 비교' })).toHaveCount(0)
})

test('disables duplicate actions while pending and aborts on return to session management', async ({ page }) => {
  await connectAll(page)
  await page.route(prefix + '/v1/{chat,search}', () => {})
  const sent = [
    page.waitForRequest(prefix + '/v1/chat'),
    page.waitForRequest(prefix + '/v1/search'),
  ]
  const cancelled = [
    page.waitForEvent('requestfailed', r => r.url().endsWith('/v1/chat')),
    page.waitForEvent('requestfailed', r => r.url().endsWith('/v1/search')),
  ]
  await page.getByRole('button', { name: '역할별 결과 비교' }).click()
  await Promise.all(sent)
  await expect(page.getByRole('button', { name: '비교 중…' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '초기 시드 재적재' })).toBeDisabled()
  await page.getByRole('button', { name: '세션 관리' }).click()
  await Promise.all(cancelled)
  await expect(page.getByRole('heading', { name: '세션 관리' })).toBeVisible()
})

test('rechecks server state before retrying failed ACL revoke or lost delete response', async ({ page }) => {
  await connectAll(page)
  let bossVisible = true
  let deployVisible = true
  let patchCount = 0
  let deleteCount = 0

  await page.route(prefix + '/v1/search', route => {
    const query = route.request().postDataJSON().query as string
    if (query.includes('QUEST_BOSS_7701')) {
      return route.fulfill({ json: { hits: bossVisible ? present('gdd_boss_x', '보스 X').hits : [] } })
    }
    return route.fulfill({ json: { hits: deployVisible ? present('manual_deploy_v2', '매뉴얼 v2').hits : [] } })
  })
  await page.route(prefix + '/v1/chat', route => {
    const question = route.request().postDataJSON().question as string
    if (question.includes('QUEST_BOSS_7701')) {
      return route.fulfill({ json: bossVisible ? present('gdd_boss_x', '보스 X').chat : empty.chat })
    }
    return route.fulfill({ json: deployVisible ? present('manual_deploy_v2', '매뉴얼 v2').chat : empty.chat })
  })
  await page.route(prefix + '/v1/documents/gdd_boss_x/acl', route => {
    patchCount += 1
    if (patchCount === 1) return route.fulfill({ status: 500 })
    bossVisible = false
    return route.fulfill({ json: { status: 'updated', document_id: 'gdd_boss_x' } })
  })
  await page.route(prefix + '/v1/documents/manual_deploy_v2', route => {
    deleteCount += 1
    deployVisible = false
    return route.abort()
  })

  // Case 1: write fails before commit -> recheck finds document still present -> retry succeeds
  const boss = page.getByRole('region', { name: '보스 기획서 권한 회수' })
  await boss.getByRole('button', { name: '변경 전 확인' }).click()
  await boss.getByRole('button', { name: '개발자 권한 회수' }).click()
  await expect(boss.getByRole('alert')).toContainText('서버 상태를 다시 확인하세요')
  await expect(boss.getByRole('button', { name: '개발자 권한 회수' })).toHaveCount(0)
  await boss.getByRole('button', { name: '서버 상태 다시 확인' }).click()
  expect(patchCount).toBe(1)
  await boss.getByRole('button', { name: '개발자 권한 회수' }).click()
  await expect(boss.getByRole('status')).toContainText('검색과 인용에서 빠졌습니다')
  expect(patchCount).toBe(2)

  // Case 2: delete commits on server but response is lost -> recheck does NOT resend DELETE
  const deploy = page.getByRole('region', { name: '배포 매뉴얼 v2 삭제' })
  await deploy.getByRole('button', { name: '변경 전 확인' }).click()
  await deploy.getByRole('button', { name: '삭제 검토' }).click()
  await page.getByRole('button', { name: '삭제 확인' }).click()
  await expect(deploy.getByRole('alert')).toContainText('서버 상태를 다시 확인하세요')
  await deploy.getByRole('button', { name: '서버 상태 다시 확인' }).click()
  expect(deleteCount).toBe(1)
  await expect(deploy.getByRole('status')).toContainText('변경 요청의 성공 여부는 확인되지 않았습니다')
})

test('flags a v1 citation after successful v2 deletion', async ({ page }) => {
  await connectAll(page)
  let result = present('manual_deploy_v2', '매뉴얼 v2')
  await page.route(prefix + '/v1/search', route => route.fulfill({ json: { hits: result.hits } }))
  await page.route(prefix + '/v1/chat', route => route.fulfill({ json: result.chat }))
  await page.route(prefix + '/v1/documents/manual_deploy_v2', route => {
    result = present('manual_deploy_v1', '매뉴얼 v1')
    return route.fulfill({ json: { status: 'deleted', document_id: 'manual_deploy_v2' } })
  })
  const section = page.getByRole('region', { name: '배포 매뉴얼 v2 삭제' })
  await section.getByRole('button', { name: '변경 전 확인' }).click()
  await section.getByRole('button', { name: '삭제 검토' }).click()
  await page.getByRole('button', { name: '삭제 확인' }).click()
  await expect(section.getByRole('status')).toContainText('다른 문서를 인용했습니다')
  await expect(section.getByRole('status')).not.toContainText('검색과 인용에서 빠졌습니다')
})

test('401 on admin action clears only the expired admin session and returns to session panel', async ({ page }) => {
  await connectAll(page)
  await page.route(prefix + '/reset', route => route.fulfill({ status: 401 }))
  await page.getByRole('button', { name: '초기 시드 재적재' }).click()
  await expect(page.getByText(/새 토큰을 입력하세요/)).toBeVisible()
  await expect(page.getByLabel('Bearer 토큰')).toHaveValue('')
  await page.getByRole('button', { name: /개발자/ }).click()
  await expect(page.getByText('개발자 세션 연결됨')).toBeVisible()
  await page.getByRole('button', { name: /인사 담당자/ }).click()
  await expect(page.getByText('인사 담당자 세션 연결됨')).toBeVisible()
})
