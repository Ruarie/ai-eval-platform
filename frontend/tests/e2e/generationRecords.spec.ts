import { expect, test, type Page, type Route } from '@playwright/test'
import type { CaseAiJobDetail, CaseCompareRun, CaseSet, GenerationRecord, TestCase } from '../../src/api/types'

const candidate = (name = '恢复的登录候选'): TestCase => ({ id: 'candidate', code: 'TC-001', name,
  module: '账户', submodule: '登录', feature_point: 'FR-101 正确密码登录', strategy: '正向', priority: 'HX',
  precondition: '已有启用账号', steps: '1. 输入正确账号密码\n2. 点击登录', expected: '显示首页且返回成功状态' })
const requestSnapshot = { source_text: 'FR-101 使用正确密码登录后展示首页', source_truncated: true,
  max_count: 10, strategy_weights: { positive: 100, negative: 0, boundary: 0, equivalence: 0, state: 0, scenario: 0 } }
const compareRun = (id: string): CaseCompareRun => ({ profile_id: id, profile_name: `模型 ${id}`, model: `model-${id}`,
  ok: true, error: null, elapsed_ms: 120, items: [candidate(`模型 ${id} 的候选`)], checks: [],
  dropped: { dropped_unknown_strategy: 0, dropped_over_quota: 0 }, usage: { prompt_tokens: 10, completion_tokens: 20, total_tokens: 30 } })

/** 生产页面与 HTTP 客户端使用纯内存夹具，不调用模型、不修改生产配置或业务数据。 */
async function setup(page: Page, options: { empty?: boolean; confirmed?: boolean; createDelayMs?: number; saveDelayMs?: number } = {}) {
  const sets: CaseSet[] = options.empty ? [] : ['a', 'b'].map(id => ({ id, name: `用例集${id.toUpperCase()}`,
    status: options.confirmed ? 'confirmed' : 'generated', revision: 2, generated_count: 1, confirmed_count: 0,
    checks: [], cases: [{ ...candidate(`原始用例${id.toUpperCase()}`), id: `row-${id}` }], column_schema: [] }))
  const jobs: Record<string, CaseAiJobDetail> = {
    gen: { job_id: 'gen', kind: 'generate', status: 'succeeded', request: structuredClone(requestSnapshot),
      result: { items: [candidate()], source_truncated: true, checks: [{ code: 'SOURCE', level: 'warning', message: '仍需人工核对需求覆盖' }] } },
    cmp: { job_id: 'cmp', kind: 'compare', status: 'succeeded', request: { ...structuredClone(requestSnapshot), profile_ids: ['a', 'b'] },
      result: { runs: [compareRun('a'), compareRun('b')], source_truncated: true,
        comparison: { winner: 'tie', summary: '历史对比结果，仅描述这一批候选', scores: [], shared_points: [], only_a: [], only_b: [] } } },
    review: { job_id: 'review', kind: 'review', status: 'succeeded', request: { source_text: '旧需求', case_set_id: 'a', revision: 1 },
      result: { revision: 1, case_count: 1, score: 99, verdict: 'pass', summary: '仅适用于当次修订', issues: [] } },
    failed: { job_id: 'failed', kind: 'generate', status: 'failed', request: structuredClone(requestSnapshot), error: { code: 'TIMEOUT', message: '模型响应超时' } },
    running: { job_id: 'running', kind: 'generate', status: 'running', request: structuredClone(requestSnapshot) },
  }
  const records: GenerationRecord[] = Object.values(jobs).map(job => ({ id: job.job_id, source: 'case_ai', kind: job.kind,
    status: job.status, created_at: '2026-12-03T10:00:00Z', started_at: null, finished_at: null,
    creator_id: 'owner', creator_name: '测试账号', case_set_id: job.kind === 'review' ? 'a' : null,
    case_set_name: job.kind === 'review' ? '用例集A' : null, case_set_status: 'generated',
    progress: null, error: job.error || null, can_cancel: false, can_retry: ['succeeded', 'failed'].includes(job.status), has_result: job.status === 'succeeded' }))
  records.push({ ...records[0], id: 'other-task', source: 'task', status: 'running', creator_id: 'other', creator_name: '另一账号',
    progress: { done: 1, total: 3, message: '第一批完成' }, can_cancel: false, can_retry: false, has_result: false })
  const state = { failList: false, failRetry: false, failSave: false, failCreate: false, holdList: false,
    uncertainCreate: false, uncertainSave: false, receipts: {} as Record<string, { operation: string; case_set_id: string }>,
    receiptResults: {} as Record<string, unknown>, receiptQueries: [] as string[],
    listCalls: [] as URL[], retries: [] as string[], writes: [] as { path: string; body: Record<string, unknown> }[],
    creates: [] as { name: string; cases: TestCase[]; source_job_id?: string; save_intent_id?: string }[], saves: [] as { cases: TestCase[]; source_job_id?: string; save_intent_id?: string }[],
    held: [] as Route[], records, jobs, sets }
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, async route => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()
    if (path === '/api/case-sets/generation-records') {
      state.listCalls.push(url)
      if (state.holdList) { state.held.push(route); return }
      if (state.failList) return route.fulfill({ status: 502, json: { code: 'UPSTREAM', message: '记录查询暂不可用' } })
      const q = (url.searchParams.get('q') || '').toLowerCase()
      const rows = records.map(record => {
        const setId = jobs[record.id]?.result?.saved_case_set_id || record.case_set_id
        const set = sets.find(item => item.id === setId)
        return { ...record, case_set_id: set?.id || null, case_set_name: set?.name || null, case_set_status: set?.status || null }
      }).filter(record => (!url.searchParams.get('status') || record.status === url.searchParams.get('status'))
        && (!url.searchParams.get('kind') || record.kind === url.searchParams.get('kind'))
        && `${record.id} ${record.creator_name} ${record.case_set_name}`.toLowerCase().includes(q))
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 50)
      return route.fulfill({ json: { items: rows.slice(offset, offset + limit), total: rows.length } })
    }
    if (path.startsWith('/api/case-sets/ai-jobs/')) {
      const id = path.split('/')[4]
      if (path.endsWith('/retry')) {
        state.retries.push(id)
        if (state.failRetry) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '模型已经失效，无法重试' } })
        records.unshift({ ...records.find(record => record.id === id)!, id: `retry-${state.retries.length}`, status: 'queued', has_result: false, can_retry: false, error: null })
        return route.fulfill({ status: 202, json: { job_id: `retry-${state.retries.length}`, status: 'queued' } })
      }
      return route.fulfill({ status: jobs[id] ? 200 : 404, json: jobs[id] || { code: 'NOT_FOUND', message: '作业不存在' } })
    }
    if (path.startsWith('/api/case-sets/adoption-intents/')) {
      const id = path.split('/').at(-1)!
      state.receiptQueries.push(id)
      return route.fulfill({ status: state.receipts[id] ? 200 : 404, json: state.receipts[id] || { code: 'NOT_FOUND', message: '回执尚不可见' } })
    }
    if (path === '/api/case-sets/from-candidates') {
      // 模拟异步保存请求较慢到达，断言必须等待真实请求与保存结果，不能依赖点击返回。
      if (options.createDelayMs) await new Promise(resolve => setTimeout(resolve, options.createDelayMs))
      const body = route.request().postDataJSON()
      state.creates.push(body)
      if (state.failCreate) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '候选保存失败' } })
      const set: CaseSet = { id: `new-${state.creates.length}`, name: body.name, revision: 1, status: 'generated',
        generated_count: body.cases.length, confirmed_count: 0, checks: [], column_schema: [],
        cases: body.cases.map((item: TestCase, index: number) => ({ ...item, id: `saved-${index}` })) }
      sets.unshift(set)
      if (body.save_intent_id) state.receipts[body.save_intent_id] = { operation: 'create', case_set_id: set.id }
      if (body.source_job_id) jobs[body.source_job_id].result!.saved_case_set_id = set.id
      if (state.uncertainCreate) { state.uncertainCreate = false; return route.fulfill({ status: 502, json: { code: 'UPSTREAM', message: '保存响应未确认' } }) }
      return route.fulfill({ status: 201, json: set })
    }
    if (path === '/api/case-sets/ai-generate') {
      const job: CaseAiJobDetail = { job_id: 'fresh', kind: 'generate', status: 'succeeded', request: structuredClone(requestSnapshot), result: { items: [candidate('新调用的候选')], checks: [] } }
      jobs.fresh = job
      return route.fulfill({ status: 202, json: { job_id: 'fresh', status: 'queued' } })
    }
    if (path.endsWith('/cases') && method === 'PUT') {
      // 本地行已追加不代表保存请求到达；显式延迟复现 CI 较慢时的重试断言竞态。
      if (options.saveDelayMs) await new Promise(resolve => setTimeout(resolve, options.saveDelayMs))
      const body = route.request().postDataJSON()
      state.saves.push(body)
      if (state.failSave) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '保存失败，本地草稿保留' } })
      if (body.save_intent_id && state.receiptResults[body.save_intent_id]) return route.fulfill({ json: state.receiptResults[body.save_intent_id] })
      const set = sets.find(item => item.id === path.split('/')[3])!
      if (body.expected_revision !== set.revision) return route.fulfill({ status: 409, json: { code: 'CONCURRENCY', message: '修订冲突' } })
      set.revision++
      set.cases = body.cases.map((item: TestCase, index: number) => ({ ...item, id: item.id || `saved-${index}` }))
      if (body.source_job_id) jobs[body.source_job_id].result!.saved_case_set_id = set.id
      if (body.save_intent_id) {
        state.receipts[body.save_intent_id] = { operation: 'append', case_set_id: set.id }
        state.receiptResults[body.save_intent_id] = { items: set.cases, revision: set.revision, checks: [] }
      }
      if (state.uncertainSave) { state.uncertainSave = false; return route.fulfill({ status: 502, json: { code: 'UPSTREAM', message: '保存响应未确认' } }) }
      return route.fulfill({ json: { items: set.cases, revision: set.revision, checks: [] } })
    }
    if (path === '/api/case-sets') return route.fulfill({ json: { items: sets } })
    if (path.startsWith('/api/case-sets/')) {
      if (method === 'POST') { state.writes.push({ path, body: route.request().postDataJSON() }); return route.fulfill({ status: 405, json: { code: 'VALIDATION', message: '隔离夹具禁止额外写操作' } }) }
      const set = sets.find(item => item.id === path.split('/')[3])
      return route.fulfill({ status: set ? 200 : 404, json: set || { code: 'NOT_FOUND', message: '用例集已删除' } })
    }
    if (path === '/api/auth/me') return route.fulfill({ json: { id: 'owner', username: '测试账号', role: 'user' } })
    if (path === '/api/profiles') return route.fulfill({ json: [] })
    if (path === '/api/tasks') return route.fulfill({ json: { items: [{ id: 'legacy', kind: 'benchmark', status: 'succeeded', created_at: '2026-12-03T10:00:00Z', creator_id: 'owner', creator_name: '测试账号', report_id: 'old-report', config: {}, events: [] }], total: 1 } })
    if (path === '/api/tasks/legacy') return route.fulfill({ json: { id: 'legacy', kind: 'benchmark', status: 'succeeded', created_at: '2026-12-03T10:00:00Z', creator_id: 'owner', creator_name: '测试账号', report_id: 'old-report', config: {}, events: [] } })
    if (path.startsWith('/api/tasks/')) return route.fulfill({ json: { id: path.split('/')[3], kind: 'testcase', status: 'running', creator_id: 'other', created_at: '2026-12-03T10:00:00Z', config: {}, events: [] } })
    return route.fulfill({ json: {} })
  })
  await page.goto('/tests/cases-audit-fixture.html')
  await expect(page.getByRole('button', { name: '打开生成记录' })).toBeVisible()
  if (sets.length) await expect(page.locator('.data-row')).toHaveCount(1)
  return { ...state, state, pageErrors }
}

const record = (page: Page, id: string) => page.locator(`[data-record-id="${id}"]`)
async function openRecords(page: Page) { await page.getByRole('button', { name: '打开生成记录' }).click(); await expect(record(page, 'gen')).toBeVisible() }
async function closeRecords(page: Page) { await page.locator('.n-drawer').filter({ has: page.locator('.records-intro') }).getByRole('button', { name: 'close', exact: true }).click(); await expect(page.locator('.records-intro')).toBeHidden() }
async function closeCandidates(page: Page) { await page.locator('.n-drawer').filter({ has: page.locator('.candidate-list') }).getByRole('button', { name: '取消', exact: true }).click(); await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeHidden() }
async function restore(page: Page, id = 'gen') { await openRecords(page); await record(page, id).getByRole('button', { name: '继续审核候选' }).click() }

test('入口在空库、普通草稿、已入库只读和未完成任务状态均可使用', async ({ page }) => {
  const ctx = await setup(page, { empty: true })
  await openRecords(page)
  await expect(page.getByText('处理完成不代表质量通过或已经入库。', { exact: false })).toBeVisible()
  await expect(record(page, 'other-task')).toContainText('33%')
  await expect(record(page, 'other-task').getByRole('button', { name: '取消任务' })).toHaveCount(0)
  await expect(record(page, 'running')).toContainText('尚无细分进度')
  await expect(record(page, 'running')).not.toContainText('0%')
  expect(ctx.pageErrors).toEqual([])
})

test('已入库的只读集合仍能查看记录，不借成功状态改变集合', async ({ page }) => {
  const ctx = await setup(page, { confirmed: true })
  await openRecords(page)
  await expect(record(page, 'review')).toContainText('已确认入库')
  expect(ctx.sets[0].status).toBe('confirmed')
  expect(ctx.state.writes).toEqual([])
})

test('统一分页和状态过滤在服务端执行，失败不会伪装为空列表', async ({ page }) => {
  const ctx = await setup(page)
  ctx.records.push(...Array.from({ length: 55 }, (_, index) => ({ ...ctx.records[0], id: `older-${index}` })))
  await openRecords(page)
  await expect(page.getByText('第 1 页 · 共 61 项')).toBeVisible()
  await page.getByRole('button', { name: '下一页', exact: true }).last().click()
  await expect(page.getByText('第 2 页 · 共 61 项')).toBeVisible()
  // 页码先于网络响应更新；等待真实分页请求与第二页条目，避免把旧请求误作当前请求。
  await expect.poll(() => ctx.listCalls.at(-1)?.searchParams.get('offset')).toBe('50')
  await expect(record(page, 'older-44')).toBeVisible()
  await expect(record(page, 'gen')).toHaveCount(0)
  await page.locator('.records-filters .n-select').last().click()
  await page.getByText('处理失败', { exact: true }).last().click()
  await expect(record(page, 'failed')).toBeVisible()
  await expect(page.getByText('第 1 页 · 共 1 项')).toBeVisible()
  await expect.poll(() => ctx.listCalls.at(-1)?.searchParams.get('status')).toBe('failed')
  ctx.state.failList = true
  await page.getByRole('button', { name: '刷新记录' }).click()
  await expect(page.getByRole('alert')).toContainText('记录查询暂不可用')
  await expect(record(page, 'failed')).toBeVisible()
  await expect(page.getByText('没有符合筛选条件的记录')).toHaveCount(0)
})

test('重试须再次确认，新作业入队不复活历史记录，失败不报成功', async ({ page }) => {
  const ctx = await setup(page)
  await openRecords(page)
  await record(page, 'failed').getByRole('button', { name: '重新生成' }).click()
  expect(ctx.retries).toEqual([])
  ctx.state.failRetry = true
  await page.getByRole('button', { name: '确认重试' }).click()
  await expect(page.getByText('模型已经失效，无法重试')).toBeVisible()
  expect(ctx.records.some(row => row.id.startsWith('retry-'))).toBe(false)
  await record(page, 'failed').getByRole('button', { name: '重新生成' }).click()
  ctx.state.failRetry = false
  await page.getByRole('button', { name: '确认重试' }).click()
  await expect(record(page, 'retry-2')).toContainText('排队中')
  expect(ctx.jobs.failed.status).toBe('failed')
})

test('恢复原候选及裁剪警告，保存失败保留人工编辑，成功才关联草稿', async ({ page }) => {
  const ctx = await setup(page)
  await restore(page)
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('恢复的登录候选')
  await expect(page.getByText('需求超过 20000 字符，仅前 20000 字符参与生成；', { exact: false })).toBeVisible()
  expect(ctx.creates).toEqual([])
  await page.getByRole('textbox', { name: '候选 1 用例描述' }).fill('人工审核后的候选')
  ctx.state.failCreate = true
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.getByText('候选保存失败', { exact: true })).toBeVisible()
  expect(ctx.creates[0].source_job_id).toBe('gen')
  expect(ctx.jobs.gen.result?.saved_case_set_id).toBeUndefined()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('人工审核后的候选')
  ctx.state.failCreate = false
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.locator('.main-dataset-title')).toContainText('需求用例-')
  expect(ctx.jobs.gen.result?.saved_case_set_id).toBe('new-2')
  expect(ctx.sets[0].status).toBe('generated')
  expect(ctx.state.writes).toEqual([])
})

test('新草稿响应未知时先查同一回执，不重复创建', async ({ page }) => {
  const ctx = await setup(page)
  ctx.state.uncertainCreate = true
  await restore(page)
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.locator('.candidate-notice').filter({ hasText: '保存结果暂未确认' })).toBeVisible()
  expect(ctx.creates).toHaveLength(1)
  const id = ctx.creates[0].save_intent_id
  expect(id).toBeTruthy()
  await page.getByRole('button', { name: '核对保存结果', exact: true }).click()
  await expect(page.locator('.main-dataset-title')).toContainText('需求用例-')
  expect(ctx.receiptQueries).toEqual([id])
  expect(ctx.creates).toHaveLength(1)
  expect(ctx.sets.filter(set => set.id.startsWith('new-'))).toHaveLength(1)
})

test('追加响应未知时先查回执，再以原快照和意图恢复', async ({ page }) => {
  const ctx = await setup(page)
  ctx.state.uncertainSave = true
  await restore(page)
  await page.getByRole('radio', { name: '追加到当前草稿「用例集A」', exact: true }).check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.locator('.candidate-notice').filter({ hasText: '保存结果暂未确认' })).toBeVisible()
  expect(ctx.saves).toHaveLength(1)
  const id = ctx.saves[0].save_intent_id
  expect(id).toBeTruthy()
  await page.getByRole('button', { name: '核对保存结果', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeHidden()
  expect(ctx.receiptQueries).toEqual([id])
  expect(ctx.saves).toHaveLength(2)
  expect(ctx.saves[1]).toEqual(ctx.saves[0])
  expect(ctx.sets[0].cases).toHaveLength(2)
})

test('追加回执重放后若草稿已被更新，保留本地内容并提示冲突', async ({ page }) => {
  const ctx = await setup(page)
  ctx.state.uncertainSave = true
  await restore(page)
  await page.getByRole('radio', { name: '追加到当前草稿「用例集A」', exact: true }).check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.locator('.candidate-notice').filter({ hasText: '保存结果暂未确认' })).toBeVisible()
  ctx.sets[0].revision++
  await page.getByRole('button', { name: '核对保存结果', exact: true }).click()
  await expect(page.getByText('本次采纳已保存，但草稿随后已更新或结束；本地内容已保留，请备份后刷新核对')).toBeVisible()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeVisible()
  await expect(page.getByRole('button', { name: '版本冲突，请先核对' })).toBeDisabled()
  expect(ctx.saves).toHaveLength(2)
  expect(ctx.sets[0].cases).toHaveLength(2)
})

test('刷新后可用不含正文的标识核对上次采纳', async ({ page }) => {
  const ctx = await setup(page)
  ctx.state.uncertainCreate = true
  await restore(page)
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.locator('.candidate-notice').filter({ hasText: '保存结果暂未确认' })).toBeVisible()
  const id = ctx.creates[0].save_intent_id
  const saved = await page.evaluate(() => sessionStorage.getItem('case-adoption-pending-v1'))
  expect(saved).toContain(id)
  expect(saved).not.toContain('恢复的登录候选')
  page.on('dialog', dialog => dialog.accept())
  await page.reload()
  await page.getByRole('button', { name: '核对上次保存', exact: true }).click()
  await expect(page.getByRole('link', { name: '打开上次保存的草稿', exact: true })).toBeVisible()
  expect(ctx.receiptQueries).toEqual([id])
  expect(ctx.creates).toHaveLength(1)
})

test('恢复历史对比先选模型侧，保存沿用对比作业身份且不新调用模型', async ({ page }) => {
  const ctx = await setup(page, { createDelayMs: 250 })
  await restore(page, 'cmp')
  await expect(page.getByText('历史对比结果，仅描述这一批候选')).toBeVisible()
  await expect(page.getByText('来源已裁剪到前 20000 字符，不能据此认为需求被完整覆盖。')).toBeVisible()
  await page.getByRole('button', { name: '采用这组候选', exact: true }).last().click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('模型 b 的候选')
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect.poll(() => ctx.creates[0]?.source_job_id).toBe('cmp')
  await expect(page.locator('.main-dataset-title')).toContainText('需求用例-')
  expect(ctx.creates[0].cases[0].name).toBe('模型 b 的候选')
  expect(ctx.jobs.cmp.result?.saved_case_set_id).toBe('new-1')
  expect(ctx.state.writes).toEqual([])
})

test('生成弹窗的新调用保留 job_id，人工保存时才关联生成记录', async ({ page }) => {
  const ctx = await setup(page, { createDelayMs: 250 })
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('新的需求')
  await page.getByRole('button', { name: '推导候选用例 →', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('新调用的候选')
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect.poll(() => ctx.creates[0]?.source_job_id).toBe('fresh')
  await expect(page.locator('.main-dataset-title')).toContainText('需求用例-')
  expect(ctx.jobs.fresh.result?.saved_case_set_id).toBe('new-1')
})

test('已有候选需要确认替换，取消恢复后人工编辑仍完整', async ({ page }) => {
  await setup(page)
  await restore(page)
  await page.getByRole('textbox', { name: '候选 1 预期结果' }).fill('保留的人工修改')
  await closeCandidates(page)
  await restore(page, 'cmp')
  await expect(page.getByText('替换当前候选与来源？')).toBeVisible()
  await page.getByRole('button', { name: '保留当前候选', exact: true }).click()
  await closeRecords(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 预期结果' })).toHaveValue('保留的人工修改')
})

test('追加保存失败不重复追加，阻止替换未保存批次，重试带原 job_id', async ({ page }) => {
  const ctx = await setup(page, { saveDelayMs: 250 })
  ctx.state.failSave = true
  await restore(page)
  await page.getByRole('radio', { name: '追加到当前草稿「用例集A」', exact: true }).check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)', exact: true }).click()
  await expect(page.getByRole('button', { name: '重试保存候选', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '重试保存候选', exact: true })).toBeEnabled()
  await expect.poll(() => ctx.saves[0]?.source_job_id).toBe('gen')
  expect(ctx.saves[0].source_job_id).toBe('gen')
  expect(ctx.jobs.gen.result?.saved_case_set_id).toBeUndefined()
  await closeCandidates(page)
  await restore(page, 'cmp')
  await expect(page.getByText('当前候选已追加但尚未保存，请先保存该草稿或将这批候选改存新草稿')).toBeVisible()
  await closeRecords(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  ctx.state.failSave = false
  await page.getByRole('button', { name: '重试保存候选', exact: true }).click()
  // 追加的两行在保存前已存在，只有真实请求、采纳关联和抽屉关闭能证明重试保存完成。
  await expect.poll(() => ctx.saves[1]?.source_job_id).toBe('gen')
  await expect.poll(() => ctx.jobs.gen.result?.saved_case_set_id).toBe('a')
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeHidden()
  await expect(page.locator('.data-row')).toHaveCount(2)
  expect(ctx.saves).toHaveLength(2)
  expect(ctx.saves[1].cases).toHaveLength(2)
  expect(ctx.saves[1].source_job_id).toBe('gen')
  expect(ctx.jobs.gen.result?.saved_case_set_id).toBe('a')
})

test('查看结果集合沿用未保存草稿保护，保存失败时不切换或丢稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.jobs.gen.result!.saved_case_set_id = 'b'
  await page.getByRole('button', { name: '查看用例 TC-001 详情', exact: true }).click()
  await page.getByRole('textbox', { name: '编辑用例描述', exact: true }).fill('当前未保存的修改')
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.locator('.case-edit-dialog')).toBeHidden()
  await openRecords(page)
  await record(page, 'gen').getByRole('button', { name: '查看用例集' }).click()
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  ctx.state.failSave = true
  await page.getByRole('button', { name: '保存并切换', exact: true }).click()
  await expect(page.getByText('保存失败，本地草稿保留', { exact: true })).toBeVisible()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row [data-case-field="name"]')).toContainText('当前未保存的修改')
  ctx.state.failSave = false
  await page.getByRole('button', { name: '保存并切换', exact: true }).click()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集B')
  expect(ctx.sets.find(set => set.id === 'a')!.cases![0].name).toBe('当前未保存的修改')
})

test('历史 AI 评审详情只读，不把旧通过结论当成当前版本或触发新评审', async ({ page }) => {
  const ctx = await setup(page)
  await openRecords(page)
  await record(page, 'review').getByRole('button', { name: '查看详情' }).click()
  await expect(page.getByText('当次评审修订：1 · 用例数：1')).toBeVisible()
  await expect(page.getByText('这是历史评审结果；编辑后的用例需要对当前修订重新评审。')).toBeVisible()
  expect(ctx.sets[0].revision).toBe(2)
  expect(ctx.state.writes).toEqual([])
})

test('停用任务历史与报告保留但不显示取消和重跑，即使查看自己的历史任务', async ({ page }) => {
  await setup(page)
  await openRecords(page)
  await page.getByRole('tab', { name: '历史任务（只读）' }).click()
  await expect(page.getByRole('link', { name: '查看历史报告' })).toHaveAttribute('href', '/reports/old-report')
  await page.getByRole('button', { name: '查看详情', exact: true }).click()
  await expect(page.getByText('历史任务只读，评测与压测已停用')).toBeVisible()
  await expect(page.getByRole('button', { name: '取消任务', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '复制为新任务', exact: true })).toHaveCount(0)
  await expect(page.getByText('仅创建者可重跑')).toHaveCount(0)
  await expect(page.getByText('任务入队', { exact: true })).toHaveCount(0)
})

test('轮询只在打开且前台可见时进行，关闭后不再请求', async ({ page }) => {
  const ctx = await setup(page)
  await page.clock.install()
  await page.clock.pauseAt(new Date())
  await openRecords(page)
  const initial = ctx.listCalls.length
  await page.clock.runFor(5200)
  await expect.poll(() => ctx.listCalls.length).toBeGreaterThan(initial)
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, value: true }); document.dispatchEvent(new Event('visibilitychange')) })
  const hidden = ctx.listCalls.length
  await page.clock.runFor(6000)
  expect(ctx.listCalls.length).toBe(hidden)
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, value: false }); document.dispatchEvent(new Event('visibilitychange')) })
  await expect.poll(() => ctx.listCalls.length).toBeGreaterThan(hidden)
  await page.clock.resume()
  await closeRecords(page)
  const closed = ctx.listCalls.length
  await page.clock.fastForward(6500)
  expect(ctx.listCalls.length).toBe(closed)
})

test('筛选乱序和关闭后的在途响应不会覆盖当前结果', async ({ page }) => {
  const ctx = await setup(page)
  await openRecords(page)
  ctx.state.holdList = true
  await page.getByRole('button', { name: '刷新记录' }).click()
  await expect.poll(() => ctx.held.length).toBe(1)
  ctx.state.holdList = false
  await page.getByPlaceholder('搜索记录 ID、创建者或用例集').fill('failed')
  await expect(page.getByText('第 1 页 · 共 1 项')).toBeVisible()
  await ctx.held[0].fulfill({ json: { items: [], total: 0 } })
  await expect(record(page, 'failed')).toBeVisible()
  ctx.state.holdList = true
  await page.getByRole('button', { name: '刷新记录' }).click()
  await expect.poll(() => ctx.held.length).toBe(2)
  await closeRecords(page)
  await ctx.held[1].fulfill({ json: { items: ctx.records, total: ctx.records.length } })
  await expect(page.locator('.records-intro')).toBeHidden()
  expect(ctx.pageErrors).toEqual([])
})

for (const width of [1440, 1280, 390]) for (const theme of ['light', 'dark']) {
  test(`生成记录 ${width}px ${theme} 不横向溢出且字体保持可读`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const ctx = await setup(page)
    await page.evaluate(value => { document.documentElement.dataset.theme = value }, theme)
    await openRecords(page)
    const panel = page.locator('.n-drawer').filter({ has: page.locator('.records-intro') })
    const bounds = await panel.boundingBox()
    // 浏览器布局矩阵允许亚像素舍入，真实滚动宽度仍必须不溢出。
    expect(bounds!.width).toBeLessThanOrEqual(width + 1)
    expect(bounds!.x).toBeGreaterThanOrEqual(-1)
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    expect(await record(page, 'gen').locator('.record-heading').evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(15)
    expect(ctx.pageErrors).toEqual([])
  })
}
