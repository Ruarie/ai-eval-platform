import { expect, test, type Page } from '@playwright/test'
import type { CaseAiJobDetail, CaseCompareSourceResult } from '../../src/api/types'

/** 真实壳层/组件通过严格内存 HTTP 适配器运行，不连接真实模型和业务数据库。 */
interface CompareFixture {
  state: { mounted: boolean; autoSources: boolean; autoJobs: boolean; autoSave: boolean; autoProfiles: boolean; autoUpload: boolean; holdJobReads: boolean; saveDelay: number }
  calls: Array<{ method: string; path: string; body?: Record<string, unknown>; aborted: boolean }>
  source: string
  profiles: Array<{ id: string; model: string }>
  complete: (index: number, overrides?: unknown) => Promise<void>
  fail: (index: number, message?: string, status?: number, code?: string) => void
  prepare: (source: string) => Promise<CaseCompareSourceResult>
  finishJob: (id: string, overrides?: Record<string, unknown>) => void
  job: (id: string) => CaseAiJobDetail | undefined
  putJob: (id: string, job: CaseAiJobDetail) => void
  setCount: () => number
  navigate: (path: string) => Promise<unknown>
  route: () => { path: string; query: Record<string, string> }
  setTheme: (value: 'light' | 'dark') => void
}
declare global { interface Window { __modelCaseCompareFixture: CompareFixture } }

/** 即便夹具失效，任何实际业务 HTTP 也被拦截，不能穿透 Vite 代理。 */
async function setup(page: Page, query = '') {
  const errors: string[] = [], requests: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => { requests.push(route.request().url()); return route.abort() })
  await page.goto(`/tests/model-case-compare-fixture.html?${query}`)
  await expect.poll(() => page.evaluate(() => Boolean(window.__modelCaseCompareFixture))).toBe(true)
  if (!query.includes('task_id')) await expect(page.getByRole('heading', { name: '同需求 · 双模型用例对比', exact: true })).toBeVisible()
  if (query.includes('job_id') && !query.includes('hold=1')) await expect(page.locator('.mc-results')).toBeVisible()
  return { errors, requests }
}

/** 只查询已实际发出的请求，不在点击后假定请求体已经存在。 */
async function calls(page: Page, path: string, method = 'post') {
  return page.evaluate(({ path, method }) => window.__modelCaseCompareFixture.calls.filter(call => call.path === path && call.method === method), { path, method })
}
async function requestIndex(page: Page, path: string, last = true) {
  return page.evaluate(({ path, last }) => {
    const rows = window.__modelCaseCompareFixture.calls.map((call, index) => ({ ...call, index })).filter(call => call.path === path)
    return rows[last ? rows.length - 1 : 0]?.index ?? -1
  }, { path, last })
}

/** Naive Select 的真实可点击选择区与弹出选项，不能把推荐视作已选择。 */
async function chooseModels(page: Page) {
  for (const [index, label] of ['内置模型（隔离样例） · demo-platform', '个人模型（隔离样例） · demo-personal'].entries()) {
    await page.locator('.mc-models .n-select').nth(index).click()
    await page.locator('.n-base-select-menu:visible .n-base-select-option').filter({ hasText: label }).click()
    await expect(page.locator('.n-base-select-menu:visible')).toHaveCount(0)
    await expect(page.locator('.mc-models .n-select').nth(index)).toContainText(label)
  }
}
async function prepareForm(page: Page) {
  await chooseModels(page)
  await page.getByRole('textbox', { name: '需求正文', exact: true }).fill(await page.evaluate(() => window.__modelCaseCompareFixture.source))
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '已核对原文规则', exact: true })).toBeVisible()
}
async function start(page: Page) {
  await prepareForm(page)
  await page.getByRole('checkbox', { name: '已核对原文规则', exact: true }).check()
  await page.getByRole('button', { name: '开始双模型生成', exact: true }).click()
}

test('默认是用例生成对比，无隐式需求/模型选择，历史查询独立且只读', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.getByRole('textbox', { name: '需求正文', exact: true })).toHaveValue('')
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await expect(page.locator('.mc-run')).toHaveCount(0)
  await page.getByRole('link', { name: '历史评测查询', exact: true }).click()
  await expect(page.getByText('历史模型对比', { exact: true })).toBeVisible()
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
  expect(ctx.requests).toEqual([]); expect(ctx.errors).toEqual([])
})

test('原文准备只读，规则/条数/六策略显式确认后才入队一次', async ({ page }) => {
  const ctx = await setup(page)
  await prepareForm(page)
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
  await expect(page.locator('.mc-rule-list article')).toHaveCount(3)
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('checkbox', { name: '已核对原文规则', exact: true }).check()
  await page.getByRole('spinbutton', { name: '每模型条数上限', exact: true }).fill('81')
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('spinbutton', { name: '每模型条数上限', exact: true }).fill('45')
  await page.getByRole('spinbutton', { name: '正向策略百分比', exact: true }).fill('41')
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('spinbutton', { name: '正向策略百分比', exact: true }).fill('40')
  await page.getByRole('button', { name: '开始双模型生成', exact: true }).click()
  await expect(page.locator('.mc-results')).toBeVisible()
  const posted = await calls(page, '/api/case-sets/ai-compare')
  expect(posted).toHaveLength(1)
  expect(posted[0].body?.profile_ids).toEqual(['a', 'b'])
  expect(posted[0].body?.confirmed_requirements).toHaveLength(3)
  expect(posted[0].body?.source_sha256).toMatch(/^[a-f0-9]{64}$/)
  expect(ctx.requests).toEqual([]); expect(ctx.errors).toEqual([])
})

test('无编号来源可人工摘录原文，改摘要或勾选范围后必须重新确认', async ({ page }) => {
  const ctx = await setup(page)
  const source = '订单说明😀\n订单列表按创建时间从新到旧排序。', evidence = '订单列表按创建时间从新到旧排序。'
  await chooseModels(page)
  await page.getByRole('textbox', { name: '需求正文', exact: true }).fill(source)
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect(page.locator('.mc-requirements-prepare')).toContainText('未识别到明确编号、列表或约束')
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('textbox', { name: '补充原文片段', exact: true }).fill('新编写而非来源中的规则')
  await page.getByRole('button', { name: '添加原文规则', exact: true }).click()
  await expect(page.locator('.mc-rule-list article')).toHaveCount(0)
  await page.getByRole('textbox', { name: '补充原文片段', exact: true }).fill(evidence)
  await page.getByRole('button', { name: '添加原文规则', exact: true }).click()
  await expect(page.locator('.mc-rule-list article')).toHaveCount(1)
  await page.getByRole('checkbox', { name: '已核对原文规则', exact: true }).check()
  await page.getByRole('textbox', { name: '规则摘要 MANUAL-1', exact: true }).fill('列表排序校验')
  await expect(page.getByRole('checkbox', { name: '已核对原文规则', exact: true })).not.toBeChecked()
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('checkbox', { name: '已核对原文规则', exact: true }).check()
  await page.getByRole('checkbox', { name: '确认规则 MANUAL-1', exact: true }).uncheck()
  await expect(page.getByRole('checkbox', { name: '已核对原文规则', exact: true })).toBeDisabled()
  await page.getByRole('checkbox', { name: '确认规则 MANUAL-1', exact: true }).check()
  await expect(page.getByRole('checkbox', { name: '已核对原文规则', exact: true })).not.toBeChecked()
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
  await page.getByRole('checkbox', { name: '已核对原文规则', exact: true }).check()
  await page.getByRole('button', { name: '开始双模型生成', exact: true }).click()
  await expect(page.locator('.mc-results')).toBeVisible()
  const posted = await calls(page, '/api/case-sets/ai-compare')
  expect(posted).toHaveLength(1)
  const start = [...source.slice(0, source.indexOf(evidence))].length
  expect(posted[0].body?.confirmed_requirements).toEqual([{ id: 'MANUAL-1', title: '列表排序校验', evidence, start, end: start + [...evidence].length }])
  expect(ctx.requests).toEqual([]); expect(ctx.errors).toEqual([])
})

test('异步作业未完成不展示假进度；连点不会重复调用模型', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoJobs = false })
  await start(page)
  await expect.poll(async () => (await calls(page, '/api/case-sets/ai-compare')).length).toBe(1)
  await expect(page.getByRole('button', { name: '两个模型生成中…', exact: true })).toBeDisabled()
  await expect(page.locator('.mc-results')).toHaveCount(0)
  await expect(page.locator('main.model-case-compare')).toContainText('job-1 已入队')
  await page.getByRole('button', { name: '两个模型生成中…', exact: true }).evaluate(button => { (button as HTMLButtonElement).click(); (button as HTMLButtonElement).click() })
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(1)
  await page.evaluate(() => window.__modelCaseCompareFixture.finishJob('job-1'))
  await expect(page.locator('.mc-results')).toBeVisible()
})

test('八字段、不同角色/输入、长文与结构提示完整展示，结构分不作胜者', async ({ page }) => {
  const ctx = await setup(page, 'job_id=history')
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(8)
  const card = page.locator('#compare-a-0')
  expect(await card.locator('.mc-fields dt').allTextContents()).toEqual(['模块', '子模块', '测试点描述', '用例描述', '前提条件', '操作步骤', '预期结果', '用例分类'])
  await card.locator('.mc-extra summary').click()
  await expect(card.locator('.mc-extra')).toContainText('0')
  await expect(card.locator('.mc-extra')).toContainText('false')
  await expect(page.locator('#compare-a-1')).toContainText('当前成员不是订单属主')
  await expect(page.locator('#compare-a-2')).toContainText('1000')
  await expect(page.locator('#compare-b-2')).toContainText('1001')
  await page.locator('#compare-a-3 .mc-findings summary').click()
  await expect(page.locator('#compare-a-3 .mc-findings')).toContainText('预期笼统')
  await expect(page.locator('#compare-a-3 .mc-findings blockquote')).toHaveText('成功')
  await page.getByRole('button', { name: '展开预期结果全文', exact: true }).click()
  await expect(page.locator('#compare-b-3 .mc-fields .mc-clamped')).toHaveCount(7)
  await expect(page.locator('.mc-run').first()).toContainText('88 分（辅助）')
  await expect(page.locator('.mc-run').last()).toContainText('未提供')
  await expect(page.getByText('旧结构总结不应当在新工作台展示为胜者', { exact: true })).toHaveCount(0)
  expect(ctx.errors).toEqual([]); expect(ctx.requests).toEqual([])
})

test('预期文字不同只标提示，错误业务分支索引不强配，遗漏候选仍完整', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__modelCaseCompareFixture, job = fixture.job('history')!
    job.result!.runs![1].items[0].expected = '订单仍待审批'
    job.result!.comparison!.alignment_rows!.push({ a_index: 1, b_index: 2, kind: 'possible', expected_diff: true, reason: '坏历史强配建议' })
    fixture.putJob('difference', job); void fixture.navigate('/model-compare?job_id=difference')
  })
  await expect(page.locator('.mc-results')).toBeVisible()
  await expect(page.locator('.mc-alignment').first()).toContainText('预期文字不同 · 待核对原文')
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(8)
  await page.getByRole('combobox', { name: '对照筛选', exact: true }).selectOption('expected')
  await expect(page.locator('.mc-alignment')).toHaveCount(1)
  await expect(page.locator('.mc-alignment')).toContainText('可能对应')
})

test('搜索/对照筛选不丢选择，清空筛选后候选仍可逐条采纳', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.getByRole('checkbox', { name: '选择 A-2', exact: true }).check()
  await page.getByRole('checkbox', { name: '选择 B-3', exact: true }).check()
  await page.getByRole('searchbox', { name: '查找测试点', exact: true }).fill('不存在的测试点')
  await expect(page.locator('.mc-alignment')).toHaveCount(0)
  await expect(page.locator('.mc-adoption')).toContainText('已选择 2/80 条')
  await page.getByRole('searchbox', { name: '查找测试点', exact: true }).fill('')
  await page.getByRole('combobox', { name: '对照筛选', exact: true }).selectOption('exact')
  await expect(page.locator('.mc-alignment')).toHaveCount(1)
  await page.getByRole('combobox', { name: '对照筛选', exact: true }).selectOption('all')
  await expect(page.getByRole('checkbox', { name: '选择 A-2', exact: true })).toBeChecked()
  await expect(page.getByRole('checkbox', { name: '选择 B-3', exact: true })).toBeChecked()
})

test('人工覆盖须选择具体用例，编号线索不自动算覆盖或双方漏测', async ({ page }) => {
  await setup(page, 'job_id=history')
  await expect(page.locator('.mc-coverage-summary')).toContainText('A 覆盖 0/3 条，B 覆盖 0/3 条')
  await page.getByRole('combobox', { name: 'REQ-001 模型 A 覆盖判断', exact: true }).selectOption('covered')
  await expect(page.locator('.mc-coverage-summary')).toContainText('A 覆盖 0/3 条')
  await page.locator('[aria-label="REQ-001 模型 A 依据用例"]').click()
  await page.locator('.n-base-select-menu:visible .n-base-select-option').filter({ hasText: 'A-1 审批订单' }).click()
  await page.getByRole('heading', { name: '原文规则与人工覆盖判断', exact: true }).click()
  await expect(page.locator('.mc-coverage-summary')).toContainText('A 覆盖 1/3 条')
  await page.getByRole('combobox', { name: 'REQ-002 模型 A 覆盖判断', exact: true }).selectOption('uncovered')
  await page.getByRole('combobox', { name: 'REQ-002 模型 B 覆盖判断', exact: true }).selectOption('uncovered')
  await expect(page.locator('.mc-coverage-summary')).toContainText('双方均标未覆盖 1 条')
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
})

test('失败侧只能未知，不把超时作为未覆盖的低分模型', async ({ page }) => {
  await setup(page, 'job_id=failed-side')
  await expect(page.locator('.mc-run').last()).toContainText('本侧失败')
  await expect(page.getByRole('combobox', { name: 'REQ-001 模型 B 覆盖判断', exact: true })).toBeDisabled()
  await expect(page.locator('.mc-coverage-summary')).toContainText('B 覆盖 0/3 条；双方均标未覆盖 0 条')
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(4)
})

test('400 保存失败后保留选中内容，延迟重试仅创建一份草稿且不入库', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSave = false })
  for (const name of ['选择 A-1', '选择 A-2', '选择 B-3']) await page.getByRole('checkbox', { name, exact: true }).check()
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/from-candidates')).length).toBe(1)
  const index = await requestIndex(page, '/api/case-sets/from-candidates')
  await page.evaluate(index => window.__modelCaseCompareFixture.fail(index, '保存被拒绝，可重试', 400), index)
  await expect(page.getByRole('alert')).toContainText('保存被拒绝，可重试')
  await expect(page.locator('.mc-adoption')).toContainText('已选择 3/80 条')
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSave = true; window.__modelCaseCompareFixture.state.saveDelay = 250 })
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/from-candidates')).length).toBe(2)
  await expect(page.locator('.mc-success')).toContainText('已保存 3 条为草稿，尚未入库')
  const saves = await calls(page, '/api/case-sets/from-candidates')
  expect(saves[1].body?.source_job_id).toBe('history')
  expect(saves[1].body?.cases).toHaveLength(3)
  expect(saves[1].body?.cases).toEqual(saves[0].body?.cases)
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.setCount())).toBe(1)
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.calls.filter(call => call.path.endsWith('/confirm')))).toEqual([])
  await expect(page.getByRole('checkbox', { name: '选择 A-1', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '保存选中用例为新草稿', exact: true })).toBeDisabled()
})

test('采纳最多 80 条，全选超限不截断或清空原选择，保存保留完整分支', async ({ page }) => {
  const ctx = await setup(page)
  await page.evaluate(() => {
    const fixture = window.__modelCaseCompareFixture, job = fixture.job('history')!
    const left = job.result!.runs![0].items[0], right = job.result!.runs![1].items[0]
    job.result!.runs![0].items = Array.from({ length: 79 }, (_, index) => ({ ...left, name: `分支 A ${index}`, 输入金额: index }))
    job.result!.runs![1].items = Array.from({ length: 2 }, (_, index) => ({ ...right, name: `分支 B ${index}`, 输入金额: 100 + index }))
    job.request.max_count = 79; job.result!.snapshot!.max_count = 79
    fixture.putJob('large', job); void fixture.navigate('/model-compare?job_id=large')
  })
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(81)
  await page.getByRole('checkbox', { name: '选择 B-1', exact: true }).check()
  await page.getByRole('button', { name: '选择两侧全部', exact: true }).click()
  await expect(page.locator('.mc-adoption')).toContainText('已选择 1/80 条')
  await expect(page.getByRole('checkbox', { name: '选择 B-1', exact: true })).toBeChecked()
  await page.getByRole('button', { name: '只选 A', exact: true }).click()
  await page.getByRole('checkbox', { name: '选择 B-1', exact: true }).check()
  await expect(page.locator('.mc-adoption')).toContainText('已选择 80/80 条')
  await page.getByRole('checkbox', { name: '选择 B-2', exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '选择 B-2', exact: true })).not.toBeChecked()
  await expect(page.locator('.mc-adoption')).toContainText('已选择 80/80 条')
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect(page.locator('.mc-success')).toContainText('已保存 80 条为草稿，尚未入库')
  const posted = await calls(page, '/api/case-sets/from-candidates')
  expect(posted).toHaveLength(1)
  expect(posted[0].body?.cases).toHaveLength(80)
  expect((posted[0].body?.cases as Array<{ 输入金额: number }>).map(item => item.输入金额)).toEqual([...Array.from({ length: 79 }, (_, index) => index), 100])
  expect(ctx.requests).toEqual([]); expect(ctx.errors).toEqual([])
})

test('保存连点和离开保护单飞，未得到真实结果不离开或重建草稿', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSave = false })
  await page.getByRole('checkbox', { name: '选择 A-1', exact: true }).check()
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/from-candidates')).length).toBe(1)
  await page.getByRole('button', { name: '保存草稿中…', exact: true }).evaluate(button => (button as HTMLButtonElement).click())
  await page.evaluate(() => window.__modelCaseCompareFixture.navigate('/cases'))
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.route().path)).toBe('/model-compare')
  expect(await calls(page, '/api/case-sets/from-candidates')).toHaveLength(1)
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), await requestIndex(page, '/api/case-sets/from-candidates'))
  await expect(page.locator('.mc-success')).toBeVisible()
})

test('网络/5xx 不确定保存结果锁住重试，仍保留选中候选', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSave = false })
  await page.getByRole('checkbox', { name: '选择 A-1', exact: true }).check()
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/from-candidates')).length).toBe(1)
  await page.evaluate(index => window.__modelCaseCompareFixture.fail(index, '保存响应未确认', 502, 'UPSTREAM'), await requestIndex(page, '/api/case-sets/from-candidates'))
  await expect(page.locator('.mc-adoption')).toContainText('保存结果暂未确认')
  await expect(page.locator('.mc-adoption')).toContainText('已选择 1/80 条')
  await expect(page.getByRole('button', { name: '保存选中用例为新草稿', exact: true })).toBeDisabled()
  expect(await calls(page, '/api/case-sets/from-candidates')).toHaveLength(1)
  const first = (await calls(page, '/api/case-sets/from-candidates'))[0].body!
  expect(first.save_intent_id).toBeTruthy()
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSave = true })
  await page.getByRole('button', { name: '核对保存结果', exact: true }).click()
  await expect(page.locator('.mc-success')).toBeVisible()
  const saves = await calls(page, '/api/case-sets/from-candidates')
  expect(saves).toHaveLength(2)
  expect(saves[1].body).toEqual(first)
  expect(await calls(page, `/api/case-sets/adoption-intents/${first.save_intent_id}`, 'get')).toHaveLength(1)
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.setCount())).toBe(1)
})

test('已保存后明确另存时使用新的保存意图', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.getByRole('checkbox', { name: '选择 A-1', exact: true }).check()
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect(page.locator('.mc-success')).toBeVisible()
  await page.getByRole('button', { name: '另存新草稿', exact: true }).click()
  await page.getByRole('checkbox', { name: '已审核选中候选', exact: true }).check()
  await page.getByRole('button', { name: '保存选中用例为新草稿', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/from-candidates')).length).toBe(2)
  await expect(page.locator('.mc-success')).toBeVisible()
  const saves = await calls(page, '/api/case-sets/from-candidates')
  expect(saves[0].body?.save_intent_id).toBeTruthy()
  expect(saves[1].body?.save_intent_id).not.toBe(saves[0].body?.save_intent_id)
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.setCount())).toBe(2)
})

test('来源变化立即失效，旧结果和选择保留但不可采纳；恢复条件后才能继续', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.getByRole('checkbox', { name: '选择 A-2', exact: true }).check()
  await page.locator('.mc-conditions > summary').click()
  await page.getByRole('textbox', { name: '需求正文', exact: true }).fill('FR-999 新需求必须重新确认')
  await expect(page.locator('.mc-results > [role="alert"]')).toContainText('当前条件已变化')
  await expect(page.getByRole('checkbox', { name: '选择 A-2', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: '恢复这轮条件和结果', exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '选择 A-2', exact: true })).toBeChecked()
  await expect(page.getByRole('checkbox', { name: '选择 A-2', exact: true })).toBeEnabled()
  await expect(page.getByRole('textbox', { name: '需求正文', exact: true })).toHaveValue(await page.evaluate(() => window.__modelCaseCompareFixture.source))
})

test('新一轮失败不会覆盖上一轮结果，确认弹窗未回答不调用模型', async ({ page }) => {
  await setup(page, 'job_id=history')
  await page.getByRole('checkbox', { name: '选择 A-1', exact: true }).check()
  await page.locator('.mc-conditions > summary').click()
  await page.getByRole('button', { name: '开始双模型生成', exact: true }).click()
  await expect(page.getByRole('button', { name: '保留当前内容', exact: true })).toBeVisible()
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
  await page.getByRole('button', { name: '保留当前内容', exact: true }).click()
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoJobs = false })
  await page.getByRole('button', { name: '开始双模型生成', exact: true }).click()
  await page.getByRole('button', { name: '继续', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/ai-compare')).length).toBe(1)
  await page.evaluate(() => {
    const fixture = window.__modelCaseCompareFixture, old = fixture.job('history')!
    fixture.finishJob('job-1', { runs: old.result!.runs!.map(run => ({ ...run, ok: false, items: [], error: { code: 'TIMEOUT', message: '隔离失败' } })) })
  })
  await expect(page.getByRole('alert').first()).toContainText('这一轮两侧都未生成成功')
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(8)
  await expect(page.locator('.mc-adoption')).toContainText('已选择 1/80 条')
  await page.getByRole('button', { name: '恢复这轮条件和结果', exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '选择 A-1', exact: true })).toBeEnabled()
})

test('本人旧作业恢复只读，缺快照不补造规则/参数/用量', async ({ page }) => {
  const ctx = await setup(page, 'job_id=legacy')
  await expect(page.locator('.mc-case:not(.mc-case-empty)')).toHaveCount(8)
  await expect(page.locator('.mc-coverage-summary')).toHaveCount(0)
  await expect(page.locator('.mc-coverage')).toContainText('没有已确认规则清单')
  await expect(page.locator('.mc-run')).toContainText(['未提供', '未提供'])
  await expect(page.locator('.mc-snapshot')).toHaveCount(0)
  expect(await calls(page, '/api/case-sets/ai-compare')).toHaveLength(0)
  expect(ctx.errors).toEqual([]); expect(ctx.requests).toEqual([])
})

test('裁剪历史不当完整需求重新生成，草稿删除不妨碍结果查看或重建重复草稿', async ({ page }) => {
  await setup(page, 'job_id=truncated')
  await page.locator('.mc-conditions > summary').click()
  await expect(page.getByRole('button', { name: '开始双模型生成', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '重新解析原文规则', exact: true })).toBeDisabled()
  await page.getByRole('radio', { name: '上传需求文件', exact: true }).check()
  await page.getByRole('radio', { name: '粘贴需求文本', exact: true }).check()
  await expect(page.getByRole('button', { name: '解析原文规则', exact: true })).toBeDisabled()
  await page.evaluate(() => { void window.__modelCaseCompareFixture.navigate('/model-compare?job_id=deleted') })
  await page.getByRole('button', { name: '继续', exact: true }).click()
  await expect(page.locator('.mc-results')).toContainText('这轮已有采纳记录')
  await expect(page.locator('.mc-results > [role="alert"]')).toHaveCount(0)
  await expect(page.getByRole('checkbox', { name: '选择 A-1', exact: true })).toBeDisabled()
  expect(await calls(page, '/api/case-sets/from-candidates')).toHaveLength(0)
})

test('上传本人文件后按文件 ID 解析，原文裁剪有明确提醒', async ({ page }) => {
  await setup(page)
  await chooseModels(page)
  await page.getByRole('radio', { name: '上传需求文件', exact: true }).check()
  await page.locator('input[type="file"][aria-label="上传需求文件"]').setInputFiles({ name: '需求.txt', mimeType: 'text/plain', buffer: Buffer.from('FR-101 文件需求必须审批\n' + '正文'.repeat(10000)) })
  await expect(page.getByRole('button', { name: '解析原文规则', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect(page.locator('.mc-requirements-prepare')).toContainText('仅使用前 20000 字符')
  const prepared = await calls(page, '/api/case-sets/compare-source')
  expect(prepared[0].body?.source_doc_id).toBe('file-0')
  expect(prepared[0].body?.source_text).toBeUndefined()
})

test('上传失败可再次选择同一文件，只有真实成功后才能解析', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoUpload = false })
  await page.getByRole('radio', { name: '上传需求文件', exact: true }).check()
  const file = { name: '同一需求.txt', mimeType: 'text/plain', buffer: Buffer.from('订单需求必须审批') }
  const input = page.locator('input[type="file"][aria-label="上传需求文件"]')
  await input.setInputFiles(file)
  await expect.poll(async () => (await calls(page, '/api/files')).length).toBe(1)
  await expect(page.getByRole('button', { name: '解析原文规则', exact: true })).toBeDisabled()
  await page.evaluate(index => window.__modelCaseCompareFixture.fail(index, '上传被拒绝，可重试'), await requestIndex(page, '/api/files'))
  await expect(page.getByRole('alert')).toContainText('上传被拒绝，可重试')
  await expect(input).toHaveValue('')
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoUpload = true })
  await input.setInputFiles(file)
  await expect.poll(async () => (await calls(page, '/api/files')).length).toBe(2)
  await expect(page.getByRole('button', { name: '解析原文规则', exact: true })).toBeEnabled()
  await expect(input).toHaveValue('')
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect(page.locator('.mc-rule-list')).toContainText('订单需求必须审批')
  expect((await calls(page, '/api/case-sets/compare-source'))[0].body?.source_doc_id).toBe('file-0')
})

test('来源解析迟到不得覆盖新正文，失效后解除 busy 可继续新准备', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.autoSources = false })
  await page.getByRole('textbox', { name: '需求正文', exact: true }).fill('FR-101 原规则必须审批')
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/compare-source')).length).toBe(1)
  const index = await requestIndex(page, '/api/case-sets/compare-source')
  await page.getByRole('textbox', { name: '需求正文', exact: true }).evaluate(element => {
    const textarea = element as HTMLTextAreaElement
    textarea.value = 'FR-102 新规则必须核对金额'; textarea.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), index)
  await expect(page.locator('.mc-rule-list')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '解析原文规则', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: '解析原文规则', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/compare-source')).length).toBe(2)
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), await requestIndex(page, '/api/case-sets/compare-source'))
  await expect(page.locator('.mc-rule-list')).toContainText('新规则必须核对金额')
  await expect(page.locator('.mc-rule-list')).not.toContainText('原规则')
})

test('恢复请求乱序与卸载失效，后到旧结果不会替换新记录或继续轮询', async ({ page }) => {
  await setup(page, 'job_id=history&hold=1')
  await expect.poll(async () => (await calls(page, '/api/case-sets/ai-jobs/history', 'get')).length).toBe(1)
  const oldIndex = await requestIndex(page, '/api/case-sets/ai-jobs/history')
  await page.evaluate(() => { void window.__modelCaseCompareFixture.navigate('/model-compare?job_id=legacy') })
  await page.getByRole('button', { name: '继续', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/case-sets/ai-jobs/legacy', 'get')).length).toBe(1)
  const newIndex = await requestIndex(page, '/api/case-sets/ai-jobs/legacy')
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), newIndex)
  await expect(page.locator('.mc-results')).toBeVisible()
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), oldIndex)
  await expect(page.locator('.mc-snapshot')).toHaveCount(0)
  expect(await page.evaluate(index => window.__modelCaseCompareFixture.calls[index].aborted, oldIndex)).toBe(true)
  await page.clock.install()
  await page.evaluate(() => { window.__modelCaseCompareFixture.state.mounted = false })
  const count = await page.evaluate(() => window.__modelCaseCompareFixture.calls.filter(call => call.path.includes('/ai-jobs/')).length)
  await page.clock.runFor(2500)
  expect(await page.evaluate(() => window.__modelCaseCompareFixture.calls.filter(call => call.path.includes('/ai-jobs/')).length)).toBe(count)
})

test('模型目录失败可重试，不显示未启用 Agent 的配置；同 Model ID 提醒', async ({ page }) => {
  await setup(page, 'profiles=hold&same_id=1')
  await expect.poll(async () => (await calls(page, '/api/profiles', 'get')).length).toBe(1)
  await page.evaluate(index => window.__modelCaseCompareFixture.fail(index, '目录暂不可用', 502, 'UPSTREAM'), await requestIndex(page, '/api/profiles'))
  await page.getByRole('button', { name: '重新加载模型', exact: true }).click()
  await expect.poll(async () => (await calls(page, '/api/profiles', 'get')).length).toBe(2)
  await page.evaluate(index => window.__modelCaseCompareFixture.complete(index), await requestIndex(page, '/api/profiles'))
  for (const index of [0, 1]) {
    await page.locator('.mc-models .n-select').nth(index).click()
    await expect(page.locator('.n-base-select-menu:visible .n-base-select-option')).toHaveCount(2)
    await page.locator('.n-base-select-menu:visible .n-base-select-option').nth(index).click()
    await expect(page.locator('.n-base-select-menu:visible')).toHaveCount(0)
  }
  await expect(page.locator('.mc-conditions')).toContainText('Model ID 相同')
})

for (const theme of ['light', 'dark'] as const) {
  for (const width of [1440, 1280, 390]) {
    test(`${theme} ${width}px：真实组件 16px、4.5:1 语义文字、无页面横向溢出`, async ({ page }) => {
      await page.setViewportSize({ width, height: 1000 })
      const ctx = await setup(page, `job_id=history&theme=${theme}`)
      const metrics = await page.evaluate(() => {
        const parse = (text: string) => { const values = text.match(/[\d.]+/g)!.map(Number); return [values[0], values[1], values[2], values[3] ?? 1] }
        const blend = (top: number[], bottom: number[]) => top.slice(0, 3).map((value, index) => value * top[3] + bottom[index] * (1 - top[3]))
        const luminance = (color: number[]) => color.map(value => { const scaled = value / 255; return scaled <= 0.04045 ? scaled / 12.92 : ((scaled + 0.055) / 1.055) ** 2.4 }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
        const nodes = [...document.querySelectorAll('.mc-muted,.mc-warning,.mc-fields dd,.mc-fields dt,.mc-alignment-head p')].filter(node => node.getClientRects().length)
        const ratios = nodes.map(node => {
          const ancestors: Element[] = []
          for (let current: Element | null = node; current; current = current.parentElement) ancestors.unshift(current)
          let background = [255, 255, 255]
          for (const ancestor of ancestors) background = blend(parse(getComputedStyle(ancestor).backgroundColor), background)
          const color = blend(parse(getComputedStyle(node).color), background)
          const a = luminance(color), b = luminance(background)
          return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
        })
        return { width: innerWidth, scrollWidth: document.documentElement.scrollWidth,
          fontMin: Math.min(...nodes.map(node => Number.parseFloat(getComputedStyle(node).fontSize))),
          ratioMin: Math.min(...ratios), pairColumns: getComputedStyle(document.querySelector('.mc-pair')!).gridTemplateColumns.split(' ').length }
      })
      expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.width)
      expect(metrics.fontMin).toBeGreaterThanOrEqual(16)
      expect(metrics.ratioMin).toBeGreaterThanOrEqual(4.5)
      expect(metrics.pairColumns).toBe(width <= 820 ? 1 : 2)
      expect(ctx.errors).toEqual([]); expect(ctx.requests).toEqual([])
    })
  }
}
