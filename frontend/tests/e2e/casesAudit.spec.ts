import { expect, test, type Page, type Route } from '@playwright/test'

/** 完整用例包含页面未直接编辑的字段，检验读取与保存不会丢失业务数据。 */
function row(id = 'row-a', name = '原始用例') {
  return { id, code: 'TC-001', name, strategy: '正向', priority: 'HX', module: '账户',
    submodule: '登录', feature_point: '身份验证', precondition: '已有账号', steps: '1. 登录',
    expected: '登录成功', test_type: '回归', mapped: true, pending_complete: false, custom_field: '保留扩展数据' }
}

/** 真实页面 HTTP 夹具支持延迟与失败，不连接真实供应商或数据库。 */
async function setup(page: Page, options: {
  baseline?: boolean; agentScope?: Record<string, unknown>; expired?: boolean
  /** 登录接口下发的角色灰度模式，控制未选评审人时的真实去向。 */
  mode?: 'off' | 'audit' | 'enforce'
} = {}) {
  const saves: { id: string; cases: Record<string, unknown>[]; expected_revision: number; column_schema: Record<string, unknown>[] }[] = []
  const confirms: string[] = []
  const generations: Record<string, unknown>[] = []
  const candidateCreates: { name: string; cases: Record<string, unknown>[] }[] = []
  const imports: { id: string; mode: string | null; expectedRevision: string | null }[] = []
  const newImports: string[] = []
  const reviews: Array<{ id: string; revision: number; caseCount: number }> = []
  const held: Record<string, Route> = {}
  const holds = new Set<string>()
  let failSave = false
  let failNewImport = false
  let failCandidateCreate = false
  let failGenerate = false
  let failUpload = false
  let confirmError = ''
  let createCalls = 0
  const sets = ['a', 'b', 'c'].map(id => ({ id, task_id: id === 'b' ? 'task-b' : id === 'a' && options.agentScope ? 'task-a' : null, name: `用例集${id.toUpperCase()}`, status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [] as Record<string, unknown>[], column_schema: [{ key: 'custom_field', name: '扩展属性', type: 'text' }],
    ...(id === 'a' && options.baseline ? { requirement_baseline_id: 'baseline-1' } : {}),
    ...(id === 'a' && options.expired ? { expires_at: '2020-01-01T00:00:00Z' } : {}) }))
  const rows: Record<string, Record<string, unknown>[]> = { a: [row()], b: [row('row-b', 'B用例')], c: [row('row-c', 'C用例')] }
  await page.route(/^http:\/\/127\.0\.0\.1:\d+\/api\//, async route => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/auth/me') {
      return route.fulfill({ json: { id: 'fixture-admin', username: 'fixture-admin', display_name: 'fixture-admin', role: 'admin', role_enforcement_mode: options.mode ?? 'enforce', disabled: false } })
    }
    if (url.pathname === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    const id = url.pathname.split('/')[3]
    if (url.pathname.endsWith('/ai-review')) {
      const set = sets.find(item => item.id === id)!
      reviews.push({ id, revision: set.revision, caseCount: rows[id].length })
      return route.fulfill({ status: 202, json: { job_id: `review-${reviews.length}`, status: 'queued' } })
    }
    if (url.pathname.startsWith('/api/case-sets/ai-jobs/review-')) {
      const jobId = url.pathname.split('/')[4]
      const review = reviews[Number(jobId.replace('review-', '')) - 1]
      return route.fulfill({ json: { job_id: jobId, status: 'succeeded', result: { verdict: 'pass', score: 88,
        revision: review.revision, case_count: review.caseCount, dimensions: {}, issues: [],
        summary: '仅评审当前已保存版本', reviewed_at: '2026-12-04T04:00:00Z', source_truncated: false } } })
    }
    if (url.pathname === '/api/files') {
      if (holds.has('fileUpload')) { held.fileUpload = route; return }
      if (failUpload) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '上传失败' } })
      const filename = route.request().postData()?.match(/filename="([^"]+)"/)?.[1] || '需求.md'
      return route.fulfill({ json: { id: 'source-doc-1', filename, size: 12 } })
    }
    if (url.pathname === '/api/case-sets/from-candidates') {
      const payload = route.request().postDataJSON()
      candidateCreates.push(payload)
      if (failCandidateCreate) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '候选保存失败' } })
      if (holds.has('candidateCreate')) { held.candidateCreate = route; return }
      const created = { id: `generated-${candidateCreates.length}`, task_id: null, name: payload.name, status: 'generated',
        revision: 1, generated_count: payload.cases.length, confirmed_count: 0, checks: [], column_schema: [] }
      sets.push(created)
      rows[created.id] = payload.cases.map((item: Record<string, unknown>, i: number) => ({ ...item, id: `generated-row-${i}` }))
      return route.fulfill({ status: 201, json: { ...created, cases: rows[created.id] } })
    }
    if (url.pathname === '/api/case-sets/import') {
      newImports.push(route.request().postData() || '')
      if (failNewImport) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: '无法解析 Excel' } })
      const created = { id: 'imported', task_id: null, name: 'cases', status: 'generated',
        revision: 1, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [] }
      sets.push(created)
      rows.imported = [row('import-row', 'Excel 导入用例')]
      return route.fulfill({ status: 201, json: { case_set_id: created.id, ok: true, revision: 1,
        imported_count: 1, skipped_count: 0, generated_count: 1, checks: [], format: 'simple', mode: 'replace' } })
    }
    if (url.pathname === '/api/users') return route.fulfill({ json: { items: [], total: 0 } })
    if (url.pathname === '/api/case-sets') {
      if (route.request().method() === 'POST') {
        createCalls++
        const created = { id: 'imported', task_id: null, name: route.request().postDataJSON().name, status: 'generated',
          revision: 0, generated_count: 0, confirmed_count: 0, checks: [], column_schema: [] }
        sets.push(created)
        rows.imported = []
        return route.fulfill({ json: created })
      }
      return route.fulfill({ json: { items: sets } })
    }
    if (url.pathname === '/api/case-sets/ai-generate') {
      generations.push(route.request().postDataJSON())
      if (failGenerate) return route.fulfill({ status: 502, json: { code: 'UPSTREAM', message: '生成失败' } })
      if (holds.has('generate')) { held.generate = route; return }
      return route.fulfill({ json: { items: [row('candidate', '生成候选')] } })
    }
    if (url.pathname.startsWith('/api/tasks/')) {
      const status = url.pathname.endsWith('task-failed') ? 'failed' : url.pathname.endsWith('task-cancelled') ? 'cancelled' : 'running'
      return route.fulfill({ json: { id: url.pathname.split('/')[3], kind: 'testcase', status } })
    }
    if (url.pathname.endsWith('/cases')) {
      const payload = route.request().postDataJSON()
      saves.push({ id, cases: payload.cases, expected_revision: payload.expected_revision, column_schema: payload.column_schema })
      if (failSave) return route.fulfill({ status: 400, json: { error: { code: 'VALIDATION', message: '保存失败' } } })
      const set = sets.find(s => s.id === id)!
      if (payload.expected_revision !== set.revision) return route.fulfill({ status: 409, json: { code: 'CONCURRENCY', message: '用例已由其他操作更新，请刷新后再保存' } })
      set.column_schema = payload.column_schema
      set.revision++
      if (holds.has('save')) { held.save = route; return }
      rows[id] = saves.at(-1)!.cases.map((item, i) => ({ ...item, id: item.id || `saved-${i}` }))
      return route.fulfill({ json: { items: rows[id], revision: set.revision, checks: set.checks } })
    }
    if (url.pathname.endsWith('/confirm')) {
      const set = sets.find(s => s.id === id)!
      if (route.request().postDataJSON().expected_revision !== set.revision) return route.fulfill({ status: 409, json: { code: 'CONCURRENCY', message: '用例已由其他操作更新，请刷新后再确认' } })
      if (confirmError) return route.fulfill({ status: 400, json: { code: 'VALIDATION', message: confirmError } })
      confirms.push(id)
      set.status = 'confirmed'
      return route.fulfill({ json: set })
    }
    if (url.pathname.endsWith('/cancel')) {
      const set = sets.find(s => s.id === id)!
      if (route.request().postDataJSON().expected_revision !== set.revision) return route.fulfill({ status: 409, json: { code: 'CONCURRENCY', message: '用例已由其他操作更新，请刷新后再废弃' } })
      set.status = 'cancelled'
      return route.fulfill({ json: set })
    }
    if (url.pathname.endsWith('/import')) {
      imports.push({ id, mode: url.searchParams.get('mode'), expectedRevision: url.searchParams.get('expected_revision') })
      const set = sets.find(s => s.id === id)!
      if (Number(url.searchParams.get('expected_revision')) !== set.revision) {
        return route.fulfill({ status: 409, json: { code: 'CONCURRENCY', message: '用例已更新' } })
      }
      set.revision++
      rows[id] = [row('import-row', 'Excel 导入用例')]
      return route.fulfill({ json: { ok: true, revision: set.revision, imported_count: 1, skipped_count: 0 } })
    }
    if (url.pathname.endsWith('/export')) return route.fulfill({ body: `export:${url.searchParams.get('fmt')}` })
    if (url.pathname === `/api/case-sets/${id}`) {
      if (route.request().method() === 'PUT') return route.fulfill({ json: { ...sets.find(s => s.id === id), ...route.request().postDataJSON() } })
      if (holds.has(id)) { held[id] = route; return }
      return route.fulfill({ json: { ...sets.find(s => s.id === id), cases: rows[id], ...(id === 'a' && options.agentScope ? { agent_generation_scope: options.agentScope } : {}) } })
    }
    return route.fulfill({ json: { items: [] } })
  })
  // 灰度文案必须经过真实登录状态和 Pinia，隔离组件夹具不加载当前用户。
  await page.goto(options.mode ? '/cases' : '/tests/cases-audit-fixture.html')
  await expect(page.locator('.data-row')).toHaveCount(1)
  return { saves, confirms, generations, candidateCreates, imports, newImports, reviews, held, holds, rows, sets,
    get createCalls() { return createCalls }, failSave: () => { failSave = true }, recoverSave: () => { failSave = false },
    failNewImport: () => { failNewImport = true },
    failCandidateCreate: () => { failCandidateCreate = true }, recoverCandidateCreate: () => { failCandidateCreate = false },
    failConfirm: (message: string) => { confirmError = message },
    failGenerate: () => { failGenerate = true }, failUpload: () => { failUpload = true } }
}

test('智能体草稿显示真实批次及截断，切到历史草稿后不沿用旧范围', async ({ page }) => {
  await setup(page, { agentScope: { source_truncated: true, batches: [
    { status: 'completed', candidate_count: 2 }, { status: 'failed', candidate_count: 0 },
    { status: 'partial', candidate_count: 1 }, { status: 'not_run', candidate_count: 0 },
  ] } })
  const scope = page.getByRole('region', { name: '智能体生成范围' })
  await expect(scope).toContainText('1 / 4 批完整返回')
  await expect(scope).toContainText('部分可审')
  await expect(scope).toContainText('来源仅前 20000 字符参与生成')
  await expect(scope).toContainText('不代表业务分支覆盖')
  await page.getByText('用例集B', { exact: true }).click()
  await expect(page.locator('.data-row')).toContainText('B用例')
  await expect(scope).toContainText('历史任务没有生成范围明细')
  await expect(scope).not.toContainText('1 / 4 批完整返回')
})

test('智能体草稿可提供选定原文补生成，人工采纳前不改草稿', async ({ page }) => {
  const ctx = await setup(page, { agentScope: { source_truncated: true, batches: [{ status: 'partial', candidate_count: 1 }] } })
  const scope = page.getByRole('region', { name: '智能体生成范围' })
  await scope.getByRole('button', { name: '提供原文补生成' }).click()
  await scope.getByRole('textbox', { name: '需要补生成的需求原文' }).fill('FR-999 未处理的支付超时规则')
  await scope.getByRole('button', { name: '只为此原文补生成' }).click()
  await expect(page.getByLabel('候选 1 用例描述')).toHaveValue('生成候选')
  expect(ctx.generations).toHaveLength(1)
  expect(ctx.generations[0].source_text).toBe('FR-999 未处理的支付超时规则')
  expect(ctx.saves).toHaveLength(0)
  await expect(page.getByLabel('追加到当前草稿「用例集A」')).toBeChecked()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases.map(item => item.name)).toEqual(['原始用例', '生成候选'])
  expect(ctx.confirms).toHaveLength(0)
})

test('智能体原文补生成在切出再切回后不会接管草稿', async ({ page }) => {
  const ctx = await setup(page, { agentScope: { source_truncated: true, batches: [{ status: 'partial', candidate_count: 1 }] } })
  await page.route('**/api/case-sets/ai-jobs/late-agent-gap', route => route.fulfill({ json: {
    status: 'succeeded', result: { items: [row('late', '迟到的智能体补生成候选')] },
  } }))
  ctx.holds.add('generate')
  const scope = page.getByRole('region', { name: '智能体生成范围' })
  await scope.getByRole('button', { name: '提供原文补生成' }).click()
  await scope.getByRole('textbox', { name: '需要补生成的需求原文' }).fill('未处理的原文')
  await scope.getByRole('button', { name: '只为此原文补生成' }).click()
  await expect.poll(() => Boolean(ctx.held.generate)).toBe(true)
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=b'))
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集B')
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=a'))
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row')).toContainText('原始用例')
  await ctx.held.generate.fulfill({ status: 202, json: { job_id: 'late-agent-gap', status: 'queued' } })
  await expect(page.getByText('补生成已结束，可从生成记录查看；当前候选和草稿未改动')).toBeVisible()
  await expect(page.getByLabel('候选 1 用例描述')).toHaveCount(0)
  expect([ctx.generations.length, ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([1, 0, 0, 0])
})

test('智能体原文补生成按 Unicode 码点限制输入，不发送超限请求', async ({ page }) => {
  const ctx = await setup(page, { agentScope: { source_truncated: false, batches: [{ status: 'completed', candidate_count: 1 }] } })
  const scope = page.getByRole('region', { name: '智能体生成范围' })
  await scope.getByRole('button', { name: '提供原文补生成' }).click()
  const source = scope.getByRole('textbox', { name: '需要补生成的需求原文' })
  const submit = scope.getByRole('button', { name: '只为此原文补生成' })
  await source.fill('😀'.repeat(20_000))
  await expect(submit).toBeEnabled()
  await source.fill('😀'.repeat(20_001))
  await expect(scope.getByText('内容超出 20000 字符，请分次补充。')).toBeVisible()
  await expect(submit).toBeDisabled()
  expect(ctx.generations).toHaveLength(0)
})

test('智能体补充原文输入框随明暗主题切换并保持窄屏可读', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page, { agentScope: { source_truncated: false, batches: [{ status: 'completed', candidate_count: 1 }] } })
  const scope = page.getByRole('region', { name: '智能体生成范围' })
  await scope.getByRole('button', { name: '提供原文补生成' }).click()
  const source = scope.getByRole('textbox', { name: '需要补生成的需求原文' })
  await expect(source).toHaveCSS('background-color', 'rgba(253, 254, 255, 0.91)')
  await expect(source).toHaveCSS('color', 'rgb(17, 24, 28)')
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect(source).toHaveCSS('background-color', 'rgba(15, 17, 22, 0.93)')
  await expect(source).toHaveCSS('color', 'rgb(245, 246, 248)')
  await expect(source).toHaveCSS('font-size', '16px')
  expect(await scope.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
})

test('候选补漏只发送勾选原文，原候选编辑与选择保持不变', async ({ page }) => {
  const ctx = await setup(page)
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/case-sets/ai-generate', route => {
    posted.push(route.request().postDataJSON())
    return route.fulfill({ status: 202, json: { job_id: `gap-run-${posted.length}`, status: 'queued' } })
  })
  await page.route('**/api/case-sets/ai-jobs/gap-run-*', route => route.fulfill({ json: {
    status: 'succeeded', result: route.request().url().endsWith('-1') ? {
      items: [row('primary', '首轮原候选')], generation_scope: {
        batches: [
          { id: 'batch-1', title: '登录', status: 'completed', candidate_count: 1 },
          { id: 'batch-2', title: '支付批次', status: 'failed', candidate_count: 0, source_text: 'FR-020 支付超时回退' },
          { id: 'batch-3', title: '导出批次', status: 'not_run', candidate_count: 0, source_text: 'FR-030 未执行导出' },
        ],
        requirements: [{ id: 'REQ-001', title: '撤销规则', evidence: 'FR-040 撤销后恢复库存', candidate_count: 0 }],
        requirements_truncated: false,
      },
    } : { items: [row('gap', '只补支付超时')] },
  } }))
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('四个业务区域的全部规则')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  const gapPanel = page.getByRole('region', { name: '本轮生成范围与补漏' })
  await expect(gapPanel.getByText('批次失败（1）')).toBeVisible()
  await expect(gapPanel.getByText('批次未执行（1）')).toBeVisible()
  await expect(gapPanel.getByText('未找到候选关联线索（1）')).toBeVisible()
  await page.getByLabel('候选 1 用例描述').fill('保留人工改写，不覆盖')
  await page.getByLabel('采纳候选 1').uncheck()
  await gapPanel.getByRole('checkbox', { name: '补生成 支付批次' }).check()
  await gapPanel.getByRole('button', { name: '只为选中片段补生成' }).click()
  await expect(page.getByLabel('候选 2 用例描述')).toHaveValue('只补支付超时')
  expect(posted).toHaveLength(2)
  expect(posted[1]).toMatchObject({ source_text: 'FR-020 支付超时回退', strategy_weights: posted[0].strategy_weights, max_count: 12 })
  await expect(page.getByLabel('候选 1 用例描述')).toHaveValue('保留人工改写，不覆盖')
  await expect(page.getByLabel('采纳候选 1')).not.toBeChecked()
  await expect(page.getByText('本次补生成返回 1 条候选，尚未入库。')).toBeVisible()
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

test('候选审核直接给出需求证据和分支缺口，一键补漏只发送该需求关注点', async ({ page }) => {
  const ctx = await setup(page)
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/case-sets/ai-generate', route => {
    posted.push(route.request().postDataJSON())
    return route.fulfill({ status: 202, json: { job_id: `evidence-run-${posted.length}`, status: 'queued' } })
  })
  await page.route('**/api/case-sets/ai-jobs/evidence-run-*', route => route.fulfill({ json: {
    status: 'succeeded',
    result: route.request().url().endsWith('-1') ? {
      items: [row('initial', '管理员邀请新成员成功')],
      generation_scope: {
        batches: [{ id: 'batch-1', title: '邀请规则', status: 'completed', candidate_count: 1 }],
        requirements: [{
          id: 'REQ-001', title: 'FR-01 重复邀请返回错误',
          evidence: 'FR-01 同一邮箱重复邀请不得创建第二条记录，应返回错误；最多允许 1 条待确认记录。',
          candidate_count: 1,
        }],
        requirements_truncated: false,
      },
    } : {
      items: [{ ...row('supplement', '重复邮箱邀请返回错误'), strategy: '反向', expected: '返回错误并提示已邀请' }],
    },
  } }))

  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('FR-01 同一邮箱重复邀请应返回错误；最多允许 1 条待确认记录。')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()

  const evidence = page.getByRole('region', { name: '需求证据与分支缺口' })
  await expect(evidence.locator('.evidence-summary > div').nth(2)).toContainText('2')
  await expect(evidence.getByText('FR-01', { exact: true }).first()).toBeVisible()
  await expect(evidence.getByText('反向/异常分支', { exact: true })).toBeVisible()
  await expect(evidence.getByText('边界分支', { exact: true })).toBeVisible()
  await expect(page.locator('.candidate-evidence-line')).toContainText('词面命中：邀请')
  await expect(page.locator('.candidate-evidence-warnings')).toContainText('预期结果较笼统')
  await page.screenshot({ path: 'test-results/case-evidence-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1)
  await page.screenshot({ path: 'test-results/case-evidence-mobile.png', fullPage: true })

  await evidence.getByRole('button', { name: '补生成 FR-01 反向/异常分支' }).click()
  await expect(page.getByLabel('候选 2 用例描述')).toHaveValue('重复邮箱邀请返回错误')
  expect(posted).toHaveLength(2)
  expect(posted[1].source_text).toContain('同一邮箱重复邀请不得创建第二条记录')
  expect(posted[1].source_text).toContain('补充关注：反向/异常分支')
  await expect(evidence.getByRole('button', { name: '补生成 FR-01 反向/异常分支' })).toHaveCount(0)
  await expect(evidence.getByRole('button', { name: '补生成 FR-01 边界分支' })).toBeVisible()
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

test('显式开启后首轮只自动补漏一轮，保留原候选且不自动保存', async ({ page }) => {
  const ctx = await setup(page)
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/case-sets/ai-generate', route => {
    posted.push(route.request().postDataJSON())
    return route.fulfill({ status: 202, json: { job_id: `auto-supplement-${posted.length}`, status: 'queued' } })
  })
  await page.route('**/api/case-sets/ai-jobs/auto-supplement-*', route => route.fulfill({ json: {
    status: 'succeeded',
    result: route.request().url().endsWith('-1') ? {
      items: [row('initial', '管理员邀请新成员成功')],
      generation_scope: {
        batches: [{ id: 'batch-1', title: '邀请规则', status: 'completed', candidate_count: 1 }],
        requirements: [{
          id: 'REQ-001', title: 'FR-01 重复邀请返回错误',
          evidence: 'FR-01 同一邮箱重复邀请不得创建第二条记录，应返回错误；最多允许 1 条待确认记录。',
          candidate_count: 1,
        }],
        requirements_truncated: false,
      },
    } : {
      items: [{ ...row('automatic', '重复邮箱邀请返回错误'), strategy: '反向', expected: '返回错误并提示已邀请' }],
    },
  } }))

  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  const automatic = page.getByRole('checkbox', { name: '首轮后自动补一轮明显缺口' })
  await expect(automatic).not.toBeChecked()
  await automatic.check()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('FR-01 同一邮箱重复邀请应返回错误；最多允许 1 条待确认记录。')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()

  await expect(page.getByLabel('候选 2 用例描述')).toHaveValue('重复邮箱邀请返回错误')
  await expect(page.getByText('本次补生成返回 1 条候选，尚未入库。')).toBeVisible()
  expect(posted).toHaveLength(2)
  expect(posted[1].source_text).toContain('FR-01 同一邮箱重复邀请不得创建第二条记录')
  expect(posted[1].source_text).toContain('反向/异常分支')
  expect(posted[1].source_text).toContain('边界分支')
  expect(posted[1].max_count).toBe(12)
  await page.waitForTimeout(150)
  expect(posted).toHaveLength(2)
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

test('首轮已达 80 条时不再提示自动补漏，也不发起第二次生成', async ({ page }) => {
  const ctx = await setup(page)
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/case-sets/ai-generate', route => {
    posted.push(route.request().postDataJSON())
    return route.fulfill({ status: 202, json: { job_id: `full-candidates-${posted.length}`, status: 'queued' } })
  })
  await page.route('**/api/case-sets/ai-jobs/full-candidates-*', route => route.fulfill({ json: {
    status: 'succeeded',
    result: {
      items: Array.from({ length: 80 }, (_, index) => row(`full-${index + 1}`, `完整候选 ${index + 1}`)),
      generation_scope: {
        batches: [{ id: 'batch-1', title: '邀请规则', status: 'completed', candidate_count: 80 }],
        requirements: [{
          id: 'REQ-001', title: 'FR-01 重复邀请返回错误',
          evidence: 'FR-01 同一邮箱重复邀请不得创建第二条记录，应返回错误；最多允许 1 条待确认记录。',
          candidate_count: 80,
        }],
        requirements_truncated: false,
      },
    },
  } }))

  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByRole('checkbox', { name: '首轮后自动补一轮明显缺口' }).check()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('FR-01 同一邮箱重复邀请应返回错误；最多允许 1 条待确认记录。')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()

  await expect(page.getByLabel('候选 80 用例描述')).toHaveValue('完整候选 80')
  await expect(page.getByText('首轮发现明显分支缺口，正在自动补生成一轮，最多追加 12 条候选')).toHaveCount(0)
  await page.waitForTimeout(150)
  expect(posted).toHaveLength(1)
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

test('未读部分从原粘贴快照提取，补生成失败不吞掉候选或所选片段', async ({ page }) => {
  const ctx = await setup(page)
  const suffix = 'FR-002 本次未读取的后半段'
  const posted: Record<string, unknown>[] = []
  await page.route('**/api/case-sets/ai-generate', route => {
    posted.push(route.request().postDataJSON())
    return route.fulfill({ status: 202, json: { job_id: `unread-gap-${posted.length}`, status: 'queued' } })
  })
  let held: Route | undefined
  await page.route('**/api/case-sets/ai-jobs/unread-gap-*', route => {
    if (route.request().url().endsWith('-2')) { held = route; return }
    return route.fulfill({ json: { status: 'succeeded', result: { source_truncated: true, items: [row('primary', '首轮候选保留')] } } })
  })
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill(`${'😀'.repeat(20_000)}\n${suffix}`)
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  const gapPanel = page.getByRole('region', { name: '本轮生成范围与补漏' })
  await expect(gapPanel.getByText(/未读取来源：仅前 20000/)).toBeVisible()
  await gapPanel.getByRole('button', { name: '载入粘贴原文的下一段' }).click()
  await gapPanel.getByRole('button', { name: '只为选中片段补生成' }).click()
  await expect(gapPanel.getByRole('button', { name: '正在补生成…' })).toBeDisabled()
  await expect.poll(() => Boolean(held)).toBe(true)
  await held!.fulfill({ json: { status: 'failed', error: { code: 'UPSTREAM', message: '隔离模拟补生成失败' } } })
  await expect(page.getByText('隔离模拟补生成失败')).toBeVisible()
  expect(posted[1].source_text).toBe(suffix)
  expect(posted).toHaveLength(2)
  await expect(page.getByLabel('候选 1 用例描述')).toHaveValue('首轮候选保留')
  await expect(gapPanel.getByRole('textbox', { name: '补生成原文' })).toHaveValue(`\n${suffix}`)
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

async function stubConfirmedBaseline(page: Page) {
  const requirements = [
    { id: 'r1', req_no: 'FR-101', title: '退款超时', description: '需保留原状态。', module: '退款', priority: 'P0' },
    { id: 'r2', req_no: 'FR-102', title: '关闭退款', description: '未选择不能提交。', module: '退款', priority: 'P1' },
  ]
  const baseline = { id: 'baseline-1', name: '退款已确认基线', status: 'confirmed', requirement_count: 2, revision: 1 }
  await page.route('**/api/requirement-baselines', route => route.fulfill({ json: [baseline] }))
  await page.route('**/api/requirement-baselines/baseline-1', route => route.fulfill({ json: { ...baseline, requirements } }))
  const result = (allLinked: boolean) => ({
    baseline_id: baseline.id, baseline_name: baseline.name, baseline_version: 1, total: 2, covered: allLinked ? 2 : 0,
    coverage_percent: allLinked ? 100 : 0, p0_total: 1, p0_covered: allLinked ? 1 : 0, p0_percent: allLinked ? 100 : 0,
    linked_case_count: allLinked ? 1 : 0, unlinked_case_count: allLinked ? 0 : 1,
    requirements, uncovered: allLinked ? [] : requirements, modules: [],
  })
  return { baseline, result }
}

test('需求变更影响说明未关联风险和截断的原因明细', async ({ page }) => {
  await setup(page, { baseline: true })
  const { result } = await stubConfirmedBaseline(page)
  await page.route('**/api/case-sets/a/coverage', route => route.fulfill({ json: result(false) }))
  const target = { id: 'version-2', name: '新版需求', status: 'draft', requirement_count: 1, revision: 2 }
  const diff = { base_id: 'baseline-1', target_id: target.id, added_count: 21, changed_count: 1,
    removed_count: 0, added: Array.from({ length: 21 }, (_, i) => ({ id: `req-${i}`, req_no: `FR-${i}`,
      title: `新增需求 ${i}`, priority: 'P1', module: '退款' })), changed: [], removed: [], truncated: false }
  let showTruncated = false
  await page.route('**/api/requirement-baselines/baseline-1/versions', route => route.fulfill({ json: target }))
  await page.route('**/api/requirement-baselines/version-2/diff**', route => route.fulfill({ json: diff }))
  await page.route('**/api/requirement-baselines/version-2/impact**', route => route.fulfill({ json: {
    base_id: 'baseline-1', target_id: target.id, diff, affected_set_count: showTruncated ? 101 : 0,
    affected_case_count: showTruncated ? 51 : 0, sets: [], truncated: showTruncated,
    cases: showTruncated ? Array.from({ length: 51 }, (_, i) => ({ case_set_id: 'a', set_name: '用例集A',
      set_status: 'generated', case_item_id: `item-${i}`, case_name: `用例 ${i}`, req_no: 'FR-101',
      req_title: '退款超时', change_type: 'changed' })) : [],
  } }))

  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await page.getByRole('button', { name: '粘贴新版本需求' }).click()
  await page.getByPlaceholder('粘贴改版后的需求文本；平台只抽取 FR-/NFR-/BR-/SR- 条目并与当前版本对比。').fill('FR-101 新规则')
  await page.getByRole('button', { name: '解析并分析影响' }).click()
  await expect(page.locator('.req-change-counts')).toContainText('每类最多展示前 20 条需求')
  await expect(page.locator('.req-change-group').first().locator('.req-change-row')).toHaveCount(20)
  await expect(page.locator('.req-change-impact')).toContainText('未关联的需求仍需人工核对')
  await expect(page.locator('.req-change-impact')).toContainText('新增需求需补充用例')

  showTruncated = true
  await page.getByRole('button', { name: '重新分析' }).click()
  await page.getByRole('button', { name: '解析并分析影响' }).click()
  const impact = page.locator('.req-change-impact')
  await expect(impact).toContainText('仅返回部分影响明细，需继续核对')
  await expect(impact).toContainText('当前影响范围内没有可直接发起复核的草稿')
  await expect(impact.locator('.impact-row')).toHaveCount(10)
  await impact.getByRole('button', { name: '展开全部 51 条原因' }).click()
  await expect(impact.locator('.impact-row')).toHaveCount(51)
  await expect(impact).toContainText('集合摘要已被截断，当前不能一键发起复核')
})

test('需求变更复核按集合展示证据，只对可编辑草稿发起既有评审', async ({ page }) => {
  await setup(page, { baseline: true })
  const { result } = await stubConfirmedBaseline(page)
  await page.route('**/api/case-sets/a/coverage', route => route.fulfill({ json: result(false) }))
  const target = { id: 'version-2', name: '退款需求 V2', status: 'draft', requirement_count: 2, revision: 2 }
  const diff = {
    base_id: 'baseline-1', target_id: target.id, base_name: '退款已确认基线', target_name: target.name,
    added_count: 1, changed_count: 1, removed_count: 1,
    added: [{ id: 'r3', req_no: 'FR-103', title: '新增审批', priority: 'P1', module: '退款', fields: [] }],
    changed: [{ id: 'r1', req_no: 'FR-101', title: '退款超时', priority: 'P0', module: '退款',
      fields: [{ field: 'title', label: '标题', before: '退款 100 元直接退', after: '退款 200 元直接退' }] }],
    removed: [{ id: 'r2', req_no: 'FR-102', title: '关闭退款', priority: 'P1', module: '退款', fields: [] }],
    truncated: false,
  }
  const impact = {
    base_id: 'baseline-1', target_id: target.id, diff, affected_set_count: 4, affected_case_count: 4,
    sets: [
      { case_set_id: 'set-draft', name: '退款草稿', status: 'generated', affected_cases: 1,
        revision: 3, review_state: 'draft', expires_at: null, active_review_request_id: null, can_request_review: true },
      { case_set_id: 'set-live', name: '退款评审中', status: 'generated', affected_cases: 1,
        revision: 2, review_state: 'reviewing', expires_at: null, active_review_request_id: 'review-live', can_request_review: false },
      { case_set_id: 'set-done', name: '退款正式集', status: 'confirmed', affected_cases: 1,
        revision: 7, review_state: 'approved', expires_at: null, active_review_request_id: null, can_request_review: false },
      { case_set_id: 'set-expired', name: '超时草稿', status: 'generated', affected_cases: 1,
        revision: 5, review_state: 'draft', expires_at: '2020-01-01T00:00:00Z', active_review_request_id: null, can_request_review: false },
    ],
    cases: [
      { case_set_id: 'set-draft', set_name: '退款草稿', set_status: 'generated', case_item_id: 'case-draft',
        case_name: '退款 200 元直接退', module: '退款', submodule: '限额', feature_point: 'FR-101 边界', priority: 'HX',
        req_no: 'FR-101', req_title: '退款超时', change_type: 'changed' },
      { case_set_id: 'set-live', set_name: '退款评审中', set_status: 'generated', case_item_id: 'case-live',
        case_name: '关闭退款后状态保持', module: '退款', submodule: '关闭', feature_point: 'FR-102', priority: 'YC',
        req_no: 'FR-102', req_title: '关闭退款', change_type: 'removed' },
      { case_set_id: 'set-done', set_name: '退款正式集', set_status: 'confirmed', case_item_id: 'case-done',
        case_name: '历史退款用例', module: '退款', submodule: '', feature_point: 'FR-101', priority: 'FHX',
        req_no: 'FR-101', req_title: '退款超时', change_type: 'changed' },
      { case_set_id: 'set-expired', set_name: '超时草稿', set_status: 'generated', case_item_id: 'case-expired',
        case_name: '超时用例', module: '退款', submodule: '', feature_point: 'FR-101', priority: 'HX',
        req_no: 'FR-101', req_title: '退款超时', change_type: 'changed' },
    ],
    truncated: false,
  }
  let posted: unknown
  await page.route('**/api/requirement-baselines/baseline-1/versions', route => route.fulfill({ json: target }))
  await page.route('**/api/requirement-baselines/version-2/diff**', route => route.fulfill({ json: diff }))
  await page.route('**/api/requirement-baselines/version-2/impact**', route => route.fulfill({ json: impact }))
  await page.route('**/api/case-sets/set-draft/review-requests', route => {
    posted = route.request().postDataJSON()
    return route.fulfill({ json: { case_set_id: 'set-draft', revision: 3, review_state: 'reviewing' } })
  })

  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await page.getByRole('button', { name: '粘贴新版本需求' }).click()
  await page.getByPlaceholder('粘贴改版后的需求文本；平台只抽取 FR-/NFR-/BR-/SR- 条目并与当前版本对比。').fill('FR-101 新规则')
  await page.getByRole('button', { name: '解析并分析影响' }).click()

  const workbench = page.getByTestId('requirement-impact-workbench')
  await expect(workbench).toContainText('受影响用例集 4 个 · 用例 4 条')
  await expect(workbench).toContainText('标题：退款 100 元直接退 → 退款 200 元直接退')
  await expect(workbench.locator('[data-set-id="set-live"]')).toContainText('已有进行中的评审（review-live）')
  await expect(workbench.locator('[data-set-id="set-done"]')).toContainText('已入库且只读')
  await expect(workbench.locator('[data-set-id="set-expired"]')).toContainText('确认期限已过，不能再发起评审')

  const downloadPromise = page.waitForEvent('download')
  await workbench.getByRole('button', { name: '导出复核清单' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('需求变更复核清单-退款需求 V2.md')

  await workbench.getByLabel('选择复核 退款草稿').check()
  await workbench.getByRole('button', { name: '为所选 1 个草稿发起复核' }).click()
  await page.getByRole('button', { name: '发起复核', exact: true }).click()
  await expect.poll(() => posted).toMatchObject({ expected_revision: 3 })
  expect(String((posted as { note?: string }).note)).toContain('退款已确认基线 → 退款需求 V2')
  expect(String((posted as { note?: string }).note)).toContain('FR-101（1 条）')
  await expect(workbench.locator('[data-set-id="set-draft"]')).toContainText('已发起人工评审')
  await expect(workbench.getByRole('button', { name: '为所选 0 个草稿发起复核' })).toBeDisabled()
})

test('待复核需求不计入覆盖，逐项确认时绑定当前修订', async ({ page }) => {
  await setup(page, { baseline: true })
  const { result } = await stubConfirmedBaseline(page)
  const snapshot = result(false)
  let posted: unknown
  const requirements = snapshot.requirements.map((item, index) => ({
    ...item, stale_case_ids: [`case-${index}`], stale_case_names: [`当前正文 ${index}`],
  }))
  await page.route('**/api/case-sets/a/coverage', route => route.fulfill({
    json: { ...snapshot, case_revision: 4, requirements, uncovered: requirements },
  }))
  await page.route('**/api/case-sets/a/requirements/link', route => {
    posted = route.request().postDataJSON()
    return route.fulfill({ json: { ok: true } })
  })
  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await page.getByText('2 条需求有待复核的关联', { exact: true }).click()
  await expect(page.locator('.req-card').filter({ hasText: 'P0 覆盖率' })).toContainText('0%')
  await page.getByRole('button', { name: '核对旧关联' }).click()
  const candidate = page.locator('.req-candidate').filter({ hasText: '当前正文 0' }).getByRole('checkbox')
  await expect(candidate).not.toBeChecked()
  await candidate.check()
  await page.getByRole('button', { name: '确认关联 1 条' }).click()
  await expect.poll(() => posted).toEqual({
    baseline_id: 'baseline-1', expected_revision: 4, reverify_only: true,
    links: [{ case_item_id: 'case-0', requirement_ids: ['r1'] }],
  })
})

test('从已确认绑定基线只为选中条目补生成，人工采纳后才追加草稿', async ({ page }) => {
  const ctx = await setup(page, { baseline: true })
  const { result } = await stubConfirmedBaseline(page)
  await page.route('**/api/case-sets/a/coverage', route => route.fulfill({ json: result(false) }))
  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await page.getByRole('checkbox', { name: '补生成 FR-101' }).check()
  await page.getByRole('button', { name: '为选中需求补生成' }).click()
  await expect(page.getByLabel('候选 1 用例描述')).toHaveValue('生成候选')
  expect(ctx.generations).toHaveLength(1)
  expect(ctx.generations[0].source_text).toBe('FR-101 退款超时\n需保留原状态。')
  expect(ctx.saves).toHaveLength(0)
  await expect(page.getByLabel('追加到当前草稿「用例集A」')).toBeChecked()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases.map(item => item.name)).toEqual(['原始用例', '生成候选'])
  expect(ctx.confirms).toHaveLength(0)
})

test('绑定同一基线的两份草稿不会复用迟到的覆盖结果', async ({ page }) => {
  const ctx = await setup(page, { baseline: true })
  const { baseline, result } = await stubConfirmedBaseline(page)
  Object.assign(ctx.sets[1], { requirement_baseline_id: baseline.id })
  let oldCoverage: Route | undefined
  await page.route('**/api/case-sets/a/coverage', route => { oldCoverage = route })
  await page.route('**/api/case-sets/b/coverage', route => route.fulfill({ json: result(true) }))
  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await expect.poll(() => Boolean(oldCoverage)).toBe(true)
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=b'))
  await expect(page.getByText('需求覆盖 · 用例集B', { exact: true })).toBeVisible()
  await expect(page.getByText('当前基线全部需求都已有用例关联。')).toBeVisible()
  const lateResponse = page.waitForResponse('**/api/case-sets/a/coverage')
  await oldCoverage!.fulfill({ json: result(false) })
  await (await lateResponse).finished()
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  await expect(page.getByText('当前基线全部需求都已有用例关联。')).toBeVisible()
  await expect(page.getByRole('checkbox', { name: '补生成 FR-101' })).toHaveCount(0)
  expect(ctx.generations).toHaveLength(0)
})

test('补生成在途时切出再切回同一草稿，迟到的候选只留在生成记录', async ({ page }) => {
  const ctx = await setup(page, { baseline: true })
  const { result } = await stubConfirmedBaseline(page)
  await page.route('**/api/case-sets/a/coverage', route => route.fulfill({ json: result(false) }))
  await page.route('**/api/case-sets/ai-jobs/late-gap', route => route.fulfill({ json: {
    status: 'succeeded', result: { items: [row('late', '迟到的补生成候选')] },
  } }))
  ctx.holds.add('generate')
  await page.getByRole('button', { name: '查看需求覆盖与缺口' }).click()
  await page.getByRole('checkbox', { name: '补生成 FR-101' }).check()
  await page.getByRole('button', { name: '为选中需求补生成' }).click()
  await expect.poll(() => Boolean(ctx.held.generate)).toBe(true)
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=b'))
  await expect(page.getByText('需求覆盖 · 用例集B', { exact: true })).toBeVisible()
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=a'))
  await expect(page.getByText('需求覆盖 · 用例集A', { exact: true })).toBeVisible()
  await ctx.held.generate.fulfill({ status: 202, json: { job_id: 'late-gap', status: 'queued' } })
  await expect(page.getByText('补生成已结束，可从生成记录查看；当前候选和草稿未改动')).toBeVisible()
  await expect(page.getByLabel('候选 1 用例描述')).toHaveCount(0)
  expect([ctx.saves.length, ctx.confirms.length, ctx.candidateCreates.length]).toEqual([0, 0, 0])
})

/** 双击单元格进入现有编辑交互，再显式失焦完成编辑。 */
async function rename(page: Page, text: string, index = 0) {
  const cell = page.locator('.data-row').nth(index).locator('[data-case-field="name"]')
  await cell.click()
  await cell.click()
  await cell.getByRole('textbox').fill(text)
  await cell.getByRole('textbox').press('Tab')
}

for (const mode of ['off', 'audit', 'enforce'] as const) {
  test(`留空评审人按 ${mode} 模式说明去向并省略指派字段`, async ({ page }) => {
    await setup(page, { mode })
    const workspace = {
      case_set_id: 'a', revision: 0, review_state: 'draft', review_assignee_name: '',
      active_request: null, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
    }
    await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: workspace }))
    await page.route('**/api/users?*', route => route.fulfill({ json: { items: [], total: 0 } }))
    await page.route('**/api/case-sets/a/review-requests', route => route.fulfill({ json: workspace }))
    await page.getByRole('button', { name: '打开评审工作台' }).click()
    const select = page.locator('.rf-field', { hasText: '负责人' }).locator('.n-select')
    await expect(select).toContainText(mode === 'enforce' ? '留空进入负责人待处理队列' : '留空默认指派给自己')
    const submitted = page.waitForRequest('**/api/case-sets/a/review-requests')
    await page.getByRole('button', { name: '发起评审' }).click()
    expect((await submitted).postDataJSON()).not.toHaveProperty('assignee_id')
  })
}

test('评审负责人可重试并搜索跨页成员，停用成员不可选', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: {
    case_set_id: 'a', revision: 0, review_state: 'draft', review_assignee_name: '',
    active_request: null, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  } }))
  const users = Array.from({ length: 202 }, (_, index) => ({ id: `u-${index}`, username: `成员${index}`, disabled: index === 201 }))
  const offsets: number[] = []
  let fail = true
  let submitted: Record<string, unknown> | undefined
  await page.route('**/api/users?*', route => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'))
    offsets.push(offset)
    if (fail) { fail = false; return route.fulfill({ status: 503, json: { code: 'UPSTREAM', message: '成员读取失败' } }) }
    return route.fulfill({ json: { items: users.slice(offset, offset + 200), total: users.length } })
  })
  await page.route('**/api/case-sets/a/review-requests', route => {
    submitted = route.request().postDataJSON()
    return route.fulfill({ json: { case_set_id: 'a', revision: 0, review_state: 'reviewing',
      review_assignee_name: '成员150', active_request: null, outstanding_requests: [], comments: [], ai_runs: [], versions: [] } })
  })
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await expect(page.getByText('成员读取失败')).toBeVisible()
  await page.getByRole('button', { name: '重试读取成员' }).click()
  await expect.poll(() => offsets).toEqual([0, 0, 200])
  const select = page.locator('.rf-field', { hasText: '负责人' }).locator('.n-select')
  await select.click()
  await select.locator('input').fill('成员201')
  await expect(page.locator('.n-base-select-option', { hasText: '成员201' })).toHaveCount(0)
  await select.locator('input').fill('成员200')
  await page.locator('.n-base-select-option', { hasText: '成员200' }).click()
  await expect(select).toContainText('成员200')
  await page.getByRole('button', { name: '发起评审' }).click()
  await expect.poll(() => submitted?.assignee_id).toBe('u-200')
  await expect(page.locator('.rf-summary')).toContainText('最近 0 条评论')
})

test('切集后迟到的成员目录不会覆盖新目录', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/*/review', route => {
    const id = new URL(route.request().url()).pathname.split('/')[3]
    return route.fulfill({ json: { case_set_id: id, revision: 0, review_state: 'draft',
      review_assignee_name: '', active_request: null, outstanding_requests: [], comments: [], ai_runs: [], versions: [] } })
  })
  let first: Route | undefined
  let calls = 0
  await page.route('**/api/users?*', route => {
    calls++
    if (calls === 1) { first = route; return }
    return route.fulfill({ json: { items: [{ id: 'new', username: '新目录成员', disabled: false }], total: 1 } })
  })
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await expect.poll(() => calls).toBe(1)
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=b'))
  await expect(page.getByText('评审工作台 · 用例集B')).toBeVisible()
  await expect.poll(() => calls).toBe(2)
  await first!.fulfill({ json: { items: [{ id: 'old', username: '旧目录成员', disabled: false }], total: 1 } })
  const select = page.locator('.rf-field', { hasText: '负责人' }).locator('.n-select')
  await select.click()
  await expect(page.locator('.n-base-select-option', { hasText: '新目录成员' })).toBeVisible()
  await expect(page.locator('.n-base-select-option', { hasText: '旧目录成员' })).toHaveCount(0)
})

test('成员目录超过读取上限时明确提示且可重试', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: {
    case_set_id: 'a', revision: 0, review_state: 'draft', review_assignee_name: '',
    active_request: null, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  } }))
  await page.route('**/api/users?*', route => route.fulfill({ json: { items: [], total: 10001 } }))
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await expect(page.getByText('成员超过可读取上限，请联系管理员')).toBeVisible()
  await expect(page.getByRole('button', { name: '重试读取成员' })).toBeEnabled()
})

test('人工评审阻止未保存正文发起或批准', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: {
    case_set_id: 'a', revision: 0, review_state: 'reviewing', review_assignee_name: '',
    active_request: { id: 'request-a', status: 'pending', revision: 0, note: '', decision_note: '',
      assignee_name: '', created_by_name: '' }, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  } }))
  await rename(page, '尚未保存的正文')
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await expect(page.getByText('当前修改尚未保存，请先保存后再操作。').first()).toBeVisible()
  await expect(page.getByRole('button', { name: '通过评审' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '要求修改' })).toBeDisabled()
})

test('人工评审发送已读修订并忽略切集后的迟到结果', async ({ page }) => {
  await setup(page)
  const payloads: Record<string, unknown>[] = []
  let heldDecision: Route | undefined
  const workspace = (id: string) => ({
    case_set_id: id, revision: 0, review_state: id === 'a' ? 'reviewing' : 'draft', review_assignee_name: '',
    active_request: id === 'a' ? { id: 'request-a', status: 'pending', revision: 0, note: '', decision_note: '',
      assignee_name: '', created_by_name: '' } : null,
    outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  })
  await page.route('**/api/case-sets/*/review', route => {
    const id = new URL(route.request().url()).pathname.split('/')[3]
    return route.fulfill({ json: workspace(id) })
  })
  await page.route('**/api/case-sets/a/review-requests/request-a/decision', route => {
    payloads.push(route.request().postDataJSON())
    heldDecision = route
  })
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await page.getByRole('button', { name: '通过评审' }).click()
  await expect.poll(() => payloads.length).toBe(1)
  expect(payloads[0]).toMatchObject({ decision: 'approved', expected_revision: 0 })
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=b'))
  await expect(page.getByText('评审工作台 · 用例集B')).toBeVisible()
  await expect(page.getByRole('button', { name: '发起评审' })).toBeVisible()
  await heldDecision!.fulfill({ json: { ...workspace('a'), review_state: 'approved', active_request: null } })
  await expect(page.getByText('评审工作台 · 用例集B')).toBeVisible()
  await expect(page.getByRole('button', { name: '发起评审' })).toBeVisible()
  await expect(page.getByText('评审已通过')).toHaveCount(0)
})

test('人工评审可查看旧请求和当前正文差异', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: {
    case_set_id: 'a', revision: 1, review_state: 'draft', review_assignee_name: '', active_request: null,
    latest_request: { id: 'request-a', status: 'cancelled', revision: 0, note: '', decision_note: '',
      assignee_name: '', created_by_name: '' }, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  } }))
  await page.route('**/api/case-sets/a/review-requests/request-a/diff', route => route.fulfill({ json: {
    available: true, base_revision: 0, current_revision: 1, base_count: 1, target_count: 1,
    added_count: 0, removed_count: 0, changed_count: 1, added: [], removed: [],
    changed: [{ id: 'row-a', name: '新正文', fields: [{ field: 'name', label: '用例名称', before: '旧正文', after: '新正文' }] }],
    column_schema_before: [], column_schema_after: [], truncated: false,
  } }))
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  await expect(page.getByText('正文已更新，请刷新用例后再操作。')).toBeVisible()
  await expect(page.getByRole('button', { name: '发起评审' })).toBeDisabled()
  await page.getByRole('button', { name: '查看上次请求与当前的差异' }).click()
  await expect(page.getByText('用例名称：旧正文 → 新正文')).toBeVisible()
})

test('人工评审关闭前提示未提交的意见并保留输入', async ({ page }) => {
  await setup(page)
  await page.route('**/api/case-sets/a/review', route => route.fulfill({ json: {
    case_set_id: 'a', revision: 0, review_state: 'reviewing', review_assignee_name: '',
    active_request: { id: 'request-a', status: 'pending', revision: 0, note: '', decision_note: '',
      assignee_name: '', created_by_name: '' }, outstanding_requests: [], comments: [], ai_runs: [], versions: [],
  } }))
  await page.getByRole('button', { name: '打开评审工作台' }).click()
  const note = page.getByPlaceholder('通过可留空；要求修改时必须说明原因')
  await note.fill('请补充异常路径')
  await page.keyboard.press('Escape')
  await expect(page.getByText('尚有未提交的输入，关闭后将丢失。')).toBeVisible()
  await page.getByRole('button', { name: '继续编辑' }).click()
  await expect(note).toHaveValue('请补充异常路径')
})

async function generateCandidate(page: Page) {
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('登录功能需求')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: '候选 1 测试点描述', exact: true })).toHaveJSProperty('tagName', 'TEXTAREA')
}

/** 切走再读取原集，验证保存后的服务端快照而非页面未提交状态。 */
async function reloadFirstSet(page: Page) {
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集B')
  await page.locator('.file-node').filter({ hasText: '用例集A' }).click()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row')).toHaveCount(1)
}

test('主表按八个业务字段排序，测试策略不冒充用例分类', async ({ page }) => {
  await setup(page)
  const headers = await page.locator('th[data-case-field]').allTextContents()
  expect(headers.map(text => text.replace(/\s*\*\s*/g, '').trim())).toEqual([
    '模块', '子模块', '测试点描述', '用例描述', '前提条件', '操作步骤', '预期结果', '用例分类',
  ])
  await expect(page.getByRole('columnheader', { name: '测试策略', exact: true })).toHaveCount(0)
  await expect(page.getByRole('columnheader', { name: '优先级', exact: true })).toHaveCount(0)
  await expect(page.locator('.data-row [data-case-field="submodule"]')).toHaveText('登录')
  await expect(page.locator('.data-row [data-case-field="steps"]')).toContainText('1. 登录')
  await expect(page.locator('.metrics-strip')).toContainText('正向')
})

test('八字段编辑后保存重载不丢值，测试策略和扩展数据仍完整', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '查看用例 TC-001 详情', exact: true }).click()
  const values = {
    '编辑模块': '订单', '编辑子模块': '重复支付', '编辑测试点描述': 'FR-101 同一订单最多扣款一次',
    '编辑用例描述': '重复提交同一订单时不再次扣款', '编辑前提条件': '已登录\n订单已支付',
    '编辑操作步骤': '1. 打开同一订单\n2. 再次提交支付', '编辑预期结果': '提示订单已支付\n余额与流水均不再变化',
  }
  for (const [name, value] of Object.entries(values)) await page.getByRole('textbox', { name, exact: true }).fill(value)
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.locator('.case-edit-dialog')).toBeHidden()
  await page.locator('.data-row [data-case-field="priority"]').click()
  await page.getByLabel('选择用例 TC-001 用例分类', { exact: true }).selectOption('BL')
  await page.getByRole('button', { name: '保存用例修改', exact: true }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0]).toMatchObject({
    id: 'row-a', module: '订单', submodule: '重复支付', feature_point: 'FR-101 同一订单最多扣款一次',
    name: '重复提交同一订单时不再次扣款', precondition: '已登录\n订单已支付',
    steps: '1. 打开同一订单\n2. 再次提交支付', expected: '提示订单已支付\n余额与流水均不再变化',
    priority: 'BL', strategy: '正向', test_type: '回归', custom_field: '保留扩展数据',
  })
  await expect(page.getByRole('button', { name: '保存用例修改', exact: true })).toBeDisabled()
  await reloadFirstSet(page)
  await page.getByRole('button', { name: '查看用例 TC-001 详情', exact: true }).click()
  for (const [name, value] of Object.entries(values)) await expect(page.getByRole('textbox', { name, exact: true })).toHaveValue(value)
  await expect(page.locator('.case-edit-dialog')).toContainText('BL · 遍历')
})

for (const classification of ['HX', 'FHX', 'BJ', 'BL', 'YC']) {
  test(`用例分类 ${classification} 可选择、保存并重载`, async ({ page }) => {
    const ctx = await setup(page)
    await page.locator('.data-row [data-case-field="priority"]').click()
    const select = page.getByLabel('选择用例 TC-001 用例分类', { exact: true })
    expect(await select.locator('option').evaluateAll(options => options.map(option => (option as HTMLOptionElement).value))).toEqual(['HX', 'FHX', 'BJ', 'BL', 'YC'])
    await select.selectOption(classification)
    await page.getByRole('button', { name: '保存用例修改', exact: true }).click()
    await expect.poll(() => ctx.saves.length).toBe(1)
    expect(ctx.saves[0].cases[0].priority).toBe(classification)
    expect(ctx.saves[0].cases[0].strategy).toBe('正向')
    await reloadFirstSet(page)
    await expect(page.locator('.data-row [data-case-field="priority"] .priority-badge')).toHaveText(classification)
  })
}

test('旧空字段和历史分类不被补成虚假步骤或自动改类', async ({ page }) => {
  const ctx = await setup(page)
  delete ctx.rows.a[0].submodule
  ctx.rows.a[0].steps = ''
  ctx.rows.a[0].priority = 'ZD'
  await reloadFirstSet(page)
  await expect(page.locator('.data-row [data-case-field="submodule"]')).toHaveText('—')
  await expect(page.locator('.data-row [data-case-field="steps"]')).toHaveText('—')
  await expect(page.locator('.data-row [data-case-field="priority"]')).toHaveText('ZD（历史）')
  await rename(page, '仅修改旧用例描述')
  await page.getByRole('button', { name: '保存用例修改', exact: true }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0]).toMatchObject({ submodule: '', steps: '', priority: 'ZD', strategy: '正向' })
})

test('已入库版本可以查看完整八字段，但没有可写控件或保存入口', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].status = 'confirmed'
  ctx.rows.a[0].steps = '1. 输入账号\n2. 提交登录\n3. 查看用户信息'
  await reloadFirstSet(page)
  await page.getByRole('button', { name: '查看用例 TC-001 详情', exact: true }).click()
  await expect(page.locator('.case-edit-dialog')).toContainText('当前版本只读')
  await expect(page.getByRole('textbox', { name: '编辑子模块', exact: true })).toHaveValue('登录')
  await expect(page.getByRole('textbox', { name: '编辑测试点描述', exact: true })).toHaveJSProperty('tagName', 'TEXTAREA')
  await expect(page.getByRole('textbox', { name: '编辑操作步骤', exact: true })).toHaveValue('1. 输入账号\n2. 提交登录\n3. 查看用户信息')
  for (const name of ['编辑模块', '编辑子模块', '编辑测试点描述', '编辑用例描述', '编辑前提条件', '编辑操作步骤', '编辑预期结果']) {
    await expect(page.getByRole('textbox', { name, exact: true })).toHaveJSProperty('readOnly', true)
  }
  await expect(page.locator('.case-edit-dialog').getByRole('button', { name: '保存修改', exact: true })).toHaveCount(0)
  expect(ctx.saves).toEqual([])
})

test('搜索包含子模块、测试点和步骤，长文本展开只改变显示', async ({ page }) => {
  const ctx = await setup(page)
  const steps = Array.from({ length: 9 }, (_, index) => `${index + 1}. 检查唯一信号-${index}并记录结果`).join('\n')
  ctx.rows.a[0].steps = steps
  await reloadFirstSet(page)
  const search = page.getByRole('textbox', { name: '在当前用例集中极速筛选', exact: true })
  for (const query of ['登录', '身份验证', '唯一信号-8']) {
    await search.fill(query)
    await expect(page.locator('.data-row')).toHaveCount(1)
  }
  await search.fill('不存在的测试分支')
  await expect(page.locator('.data-row')).toHaveCount(0)
  await search.fill('')
  const text = page.locator('.data-row [data-case-field="steps"] .cell-content')
  const collapsed = (await text.boundingBox())!.height
  await page.getByRole('button', { name: '展开长文本', exact: true }).click()
  await expect.poll(async () => (await text.boundingBox())!.height).toBeGreaterThan(collapsed)
  await expect(text).toHaveText(steps)
  await page.getByRole('button', { name: '收起长文本', exact: true }).click()
  await expect.poll(async () => (await text.boundingBox())!.height).toBeLessThanOrEqual(collapsed + 1)
  expect(ctx.saves).toEqual([])
})

test('键盘导航遵循新列顺序，进入步骤时打开完整编辑', async ({ page }) => {
  await setup(page)
  await page.locator('.data-row .case-row-number').click()
  const table = page.locator('.table-container')
  await table.press('ArrowRight')
  await expect(page.locator('.data-row [data-case-field="module"]')).toHaveClass(/cell-cursor/)
  await table.press('ArrowRight')
  await expect(page.locator('.data-row [data-case-field="submodule"]')).toHaveClass(/cell-cursor/)
  await table.press('Enter')
  await expect(page.getByLabel('编辑用例 TC-001 子模块', { exact: true })).toBeFocused()
  await page.getByLabel('编辑用例 TC-001 子模块', { exact: true }).press('Escape')
  await expect(table).toBeFocused()
  for (const field of ['feature_point', 'name', 'precondition', 'steps']) {
    await table.press('ArrowRight')
    await expect(page.locator(`.data-row [data-case-field="${field}"]`)).toHaveClass(/cell-cursor/)
  }
  await table.press('Enter')
  await expect(page.getByRole('textbox', { name: '编辑操作步骤', exact: true })).toBeVisible()
})

test('Enter 和 Escape 结束行内编辑后恢复网格，描述仍可换行', async ({ page }) => {
  const ctx = await setup(page)
  const table = page.locator('.table-container')
  await page.locator('.data-row .case-row-number').click()
  await table.press('ArrowRight')
  await table.press('Enter')
  const module = page.getByLabel('编辑用例 TC-001 模块', { exact: true })
  await expect(module).toBeFocused()
  await module.fill('订单')
  await module.press('Enter')
  await expect(table).toBeFocused()
  await expect(page.locator('.data-row [data-case-field="module"]')).toHaveText('订单')
  await table.press('ArrowRight')
  await table.press('Enter')
  const submodule = page.getByLabel('编辑用例 TC-001 子模块', { exact: true })
  await submodule.fill('未保存的子模块')
  await submodule.press('Escape')
  await expect(table).toBeFocused()
  await expect(page.locator('.data-row [data-case-field="submodule"]')).toHaveText('登录')
  await table.press('ArrowRight')
  await table.press('ArrowRight')
  await table.press('Enter')
  const description = page.getByLabel('编辑用例 TC-001 用例描述', { exact: true })
  await expect(description).toBeFocused()
  await description.fill('第一行用例描述')
  await description.press('End')
  await description.press('Enter')
  await description.pressSequentially('第二行用例描述')
  await expect(description).toHaveValue('第一行用例描述\n第二行用例描述')
  await description.press('Control+Enter')
  await expect(table).toBeFocused()
  // 已有单元格光标时，搜索框里的空格不能被网格当成勾选快捷键。
  const search = page.getByRole('textbox', { name: '在当前用例集中极速筛选', exact: true })
  await search.fill('订单')
  await search.press('End')
  await search.press('Space')
  await expect(search).toHaveValue('订单 ')
  await page.getByRole('button', { name: '保存用例修改', exact: true }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0]).toMatchObject({ module: '订单', submodule: '登录', name: '第一行用例描述\n第二行用例描述' })
})

test('PRD 生成请求遵循真实后端字段契约', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('测试登录需求')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect.poll(() => ctx.generations.length).toBe(1)
  expect(Object.keys(ctx.generations[0]).sort()).toEqual(['max_count', 'source_text', 'strategy_weights'])
  expect(ctx.generations[0].source_text).toBeTruthy()
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[1]).toMatchObject({ name: '生成候选', submodule: '登录', feature_point: '身份验证', custom_field: '保留扩展数据' })
  expect(ctx.saves[0].cases[1]).not.toHaveProperty('id')
  expect(ctx.saves[0].expected_revision).toBe(0)
  expect(ctx.saves[0].column_schema).toHaveLength(1)
})

test('任务深链优先于当前用例集，保留未保存草稿并等待 Worker 生成', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '待保存的 A 草稿')
  await page.evaluate(() => (window as any).__casesRouter.push('/?task_id=task-b'))
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await page.getByRole('button', { name: '保存并切换', exact: true }).click()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集B')
  expect(ctx.saves[0]).toMatchObject({ id: 'a', cases: [{ name: '待保存的 A 草稿' }] })

  await page.evaluate(() => (window as any).__casesRouter.push('/?task_id=task-pending'))
  await expect(page.getByText('测试用例生成中')).toBeVisible()
  await expect(page.getByText('任务 task-pending 尚未生成对应用例集')).toBeVisible()
  ctx.sets[2].task_id = 'task-pending'
  await page.getByRole('button', { name: '刷新用例集' }).click()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集C')

  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=a'))
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
})

test('编辑往返保留真实 ID、固定字段和扩展数据', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '修改后的名称')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0]).toMatchObject({ ...row(), name: '修改后的名称' })
  expect(ctx.saves[0].cases[0]).not.toHaveProperty('preconditions')
})

test('保存失败阻止确认入库和保存并切换', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failSave()
  await rename(page, '未保存草稿')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  expect(ctx.confirms).toEqual([])
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  await page.getByRole('button', { name: '保存并切换', exact: true }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row')).toContainText('未保存草稿')
})

test('他人更新草稿后拒绝旧版本保存，保留本地编辑供人工核对', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '本地未保存改动')
  await page.getByRole('button', { name: '新增扩展属性列' }).click()
  await page.getByPlaceholder('如 env, api_path').fill('environment')
  await page.getByPlaceholder('如 运行环境, 接口路径').fill('运行环境')
  await page.getByRole('button', { name: '确认添加' }).click()
  ctx.sets[0].revision++
  ctx.rows.a.push(row('external', '他人新增用例'))
  const refreshed = page.waitForResponse(response => new URL(response.url()).pathname === '/api/case-sets' && response.request().method() === 'GET')
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=a'))
  await refreshed
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].expected_revision).toBe(0)
  expect(ctx.saves[0].column_schema).toHaveLength(2)
  expect(ctx.sets[0].column_schema).toHaveLength(1)
  expect(ctx.rows.a).toContainEqual(expect.objectContaining({ name: '他人新增用例' }))
  await expect(page.getByText('用例已在其他窗口更新；本地修改已保留，请备份后刷新核对')).toBeVisible()
  await expect(page.locator('.data-row')).toContainText('本地未保存改动')
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  expect(ctx.confirms).toEqual([])
})

test('确认入库检查修订号，旧页面不能确认他人更新的草稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].revision++
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect(page.getByText('用例已在其他窗口更新，请刷新核对后再确认入库')).toBeVisible()
  expect(ctx.confirms).toEqual([])
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('草稿待审')
})

for (const sample of [
  { title: '失败', revision: 0, score: 65, verdict: 'needs_fix', message: 'AI 评审未通过（65 分），请修复后重评', error: true },
  { title: '过期', revision: -1, score: 95, verdict: 'pass', message: 'AI 评审已过期，请对当前修订重新评审后入库', error: true },
  { title: '通过', revision: 0, score: 90, verdict: 'pass', message: 'AI 评审通过（90 分）', error: false },
]) {
  test(`草稿明确显示 AI 评审${sample.title}，不混同结构自检`, async ({ page }) => {
    const ctx = await setup(page)
    ctx.sets[0].checks = [{ kind: 'ai_review', revision: sample.revision, score: sample.score, verdict: sample.verdict, case_count: 1 }]
    await page.reload()
    const summary = page.getByLabel('用例草稿审核信息')
    await expect(summary).toContainText('结构自检：无提示')
    const status = summary.getByText(sample.message, { exact: true })
    await expect(status).toBeVisible()
    await expect(status).toHaveClass(new RegExp(sample.error ? 'check-error' : 'review-clear'))
  })
}

test('高分但未评审全部用例不能显示通过，入库失败保留草稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].checks = [{ kind: 'ai_review', revision: 0, score: 95, verdict: 'pass', case_count: 0 }]
  ctx.failConfirm('AI 评审未覆盖当前全部用例，请拆分并重新评审')
  await page.reload()
  await expect(page.getByLabel('用例草稿审核信息')).toContainText('AI 评审未覆盖当前全部用例，请重新评审')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect(page.getByText('AI 评审未覆盖当前全部用例，请拆分并重新评审', { exact: true })).toBeVisible()
  expect(ctx.confirms).toEqual([])
  expect(ctx.sets[0].status).toBe('generated')
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('草稿待审')
})

test('保存新修订保留旧评审并显示过期，先保存再核对不能一次直接入库', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].checks = [{ kind: 'ai_review', revision: 0, score: 95, verdict: 'pass', case_count: 1 }]
  await page.reload()
  await rename(page, '补齐断言后的新修订')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.getByLabel('用例草稿审核信息')).toContainText('AI 评审已过期，请对当前修订重新评审后入库')
  await expect(page.getByText('修改已保存，请核对最新自检提示后再次点击“确认入库”', { exact: true })).toBeVisible()
  expect(ctx.confirms).toEqual([])
  expect(ctx.sets[0].revision).toBe(1)
})

test('用例页未保存时不创建评审，保存后通过异步作业核对当前修订', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '待保存的审核步骤')
  await page.getByRole('button', { name: 'AI 评审当前用例集' }).click()
  await expect(page.getByText('有未保存的修改，请先保存后再评审。', { exact: true })).toBeVisible()
  expect(ctx.reviews).toEqual([])
  await page.locator('.n-drawer').getByRole('button', { name: 'close', exact: true }).click()
  await expect(page.locator('.n-drawer')).toBeHidden()
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeDisabled()
  await page.getByRole('button', { name: 'AI 评审当前用例集' }).click()
  await page.getByRole('button', { name: '开始评审', exact: true }).click()
  await expect(page.getByText('评审修订 r1 · 当前 r1', { exact: true })).toBeVisible()
  expect(ctx.reviews).toEqual([{ id: 'a', revision: 1, caseCount: 1 }])
  await page.locator('.n-drawer').getByRole('button', { name: 'close', exact: true }).click()
  await expect(page.locator('.n-drawer')).toBeHidden()
  await expect(page.getByLabel('用例草稿审核信息')).toContainText('AI 评审通过（88 分）')
  await rename(page, '评审之后的本地修改')
  await expect(page.getByLabel('用例草稿审核信息')).toContainText('AI 评审仅适用于已保存版本，当前修改尚未评审')
  expect(ctx.confirms).toEqual([])
})

test('其他成员正在评审时显示状态，不轮询其个人作业', async ({ page }) => {
  const ctx = await setup(page)
  let posted = 0
  let polled = 0
  await page.route('**/api/case-sets/a/ai-review', route => {
    posted++
    return route.fulfill({ status: 202, json: { status: 'in_progress' } })
  })
  await page.route('**/api/case-sets/ai-jobs/**', route => {
    polled++
    return route.abort()
  })
  await page.getByRole('button', { name: 'AI 评审当前用例集' }).click()
  await page.getByRole('button', { name: '开始评审', exact: true }).click()
  await expect(page.getByText('此修订已有成员正在评审，请稍后查看结果。', { exact: true })).toBeVisible()
  expect(posted).toBe(1)
  expect(polled).toBe(0)
  expect(ctx.confirms).toEqual([])
  await expect(page.getByLabel('用例草稿审核信息')).not.toContainText('AI 评审通过')
})

test('在途 AI 评审阻断确认并保留草稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failConfirm('当前修订的 AI 评审正在进行，请完成后再确认入库')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect(page.getByText('当前修订的 AI 评审正在进行，请完成后再确认入库', { exact: true })).toBeVisible()
  expect(ctx.confirms).toEqual([])
  expect(ctx.sets[0].status).toBe('generated')
})

test('用例保存中打开评审不发请求，保存完成也不自动消耗模型调用', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holds.add('save')
  await rename(page, '保存中的新步骤')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => !!ctx.held.save).toBe(true)
  await page.getByRole('button', { name: 'AI 评审当前用例集' }).click()
  await expect(page.getByText('正在加载、保存或确认用例，请完成后再评审。', { exact: true })).toBeVisible()
  expect(ctx.reviews).toEqual([])
  await ctx.held.save.fulfill({ json: { items: ctx.saves[0].cases, revision: 1, checks: [] } })
  await expect(page.getByRole('button', { name: '开始评审', exact: true })).toBeEnabled()
  expect(ctx.reviews).toEqual([])
  await page.getByRole('button', { name: '开始评审', exact: true }).click()
  await expect(page.getByText('评审修订 r1 · 当前 r1', { exact: true })).toBeVisible()
  expect(ctx.reviews).toEqual([{ id: 'a', revision: 1, caseCount: 1 }])
})

test('显式待澄清预期显示待补全，后端拒绝入库后仍可编辑', async ({ page }) => {
  const ctx = await setup(page)
  ctx.rows.a[0].expected = '待澄清：具体时间阈值未定义'
  ctx.rows.a[0].pending_complete = false
  ctx.failConfirm('请先补全用例再入库：第1条：待澄清内容')
  await page.reload()
  await expect(page.getByLabel('用例草稿审核信息')).toContainText('待补全 1 条')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect(page.getByText('请先补全用例再入库：第1条：待澄清内容', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeEnabled()
  expect(ctx.confirms).toEqual([])
})

test('确认期限已过的草稿不再允许编辑或入库', async ({ page }) => {
  await setup(page, { expired: true })
  await expect(page.locator('.main-toolbar .status-badge')).toHaveText('确认已超时')
  await expect(page.locator('.readonly-hint')).toHaveText('确认已超时')
  await expect(page.locator('.status-badge-amber')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '确认入库用例集' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeDisabled()
})

test('废弃草稿保留只读记录并显示真实状态', async ({ page }) => {
  await setup(page)
  await page.locator('.file-node').filter({ hasText: '用例集A' }).click({ button: 'right' })
  await page.getByText('废弃草稿用例集', { exact: true }).click()
  await page.getByRole('button', { name: '确认废弃' }).click()
  await expect(page.locator('.file-node').filter({ hasText: '用例集A' })).toContainText('已废弃')
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('已废弃')
  await expect(page.locator('.readonly-hint')).toHaveText('已废弃只读')
  await expect(page.locator('.readonly-hint')).not.toContainText('已入库')
  await expect(page.getByRole('button', { name: '新增测试用例' })).toHaveCount(0)
  await page.locator('.data-row .td-chk').first().click()
  await expect(page.getByText('该用例集仅供查看')).toBeVisible()
  await expect(page.getByRole('button', { name: /批量删除/ })).toHaveCount(0)
})

test('侧栏废弃 B 不清除当前 A 的未保存草稿', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, 'A 待保存草稿')
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click({ button: 'right' })
  await page.getByText('废弃草稿用例集', { exact: true }).click()
  await page.getByRole('button', { name: '确认废弃' }).click()
  await expect(page.locator('.file-node').filter({ hasText: '用例集B' })).toContainText('已废弃')
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row')).toContainText('A 待保存草稿')
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  expect(ctx.saves).toHaveLength(0)
})

test('旧页面不能废弃他人已更新的草稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].revision++
  await page.locator('.file-node').filter({ hasText: '用例集A' }).click({ button: 'right' })
  await page.getByText('废弃草稿用例集', { exact: true }).click()
  await page.getByRole('button', { name: '确认废弃' }).click()
  await expect(page.getByText('用例已在其他窗口更新，请刷新核对后再废弃')).toBeVisible()
  expect(ctx.sets[0].status).toBe('generated')
})

test('失败和已取消的任务深链不再显示永久生成中', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => (window as any).__casesRouter.push('/?task_id=task-failed'))
  await expect(page.getByText('测试用例生成失败')).toBeVisible()
  await page.evaluate(() => (window as any).__casesRouter.push('/?task_id=task-cancelled'))
  await expect(page.getByText('测试用例生成已取消')).toBeVisible()
})

test('迟到的用例集响应不能覆盖后来选择的用例集', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holds.add('b')
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  await expect.poll(() => !!ctx.held.b).toBe(true)
  await page.locator('.file-node').filter({ hasText: '用例集C' }).click()
  await expect(page.locator('.data-row')).toContainText('C用例')
  await ctx.held.b.fulfill({ json: { ...ctx.sets[1], cases: ctx.rows.b } })
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  await expect(page.locator('.data-row')).toContainText('C用例')
})

test('保存期间的新编辑保持待保存，新行回写服务端 ID', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '新增测试用例' }).click()
  await page.locator('.data-row').nth(1).locator('[data-case-field="name"]').getByRole('textbox').fill('新用例')
  await page.locator('.data-row').nth(1).locator('[data-case-field="name"]').getByRole('textbox').press('Tab')
  ctx.holds.add('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => !!ctx.held.save).toBe(true)
  await rename(page, '保存期间的新编辑', 1)
  await ctx.held.save.fulfill({ json: { items: ctx.saves[0].cases.map((item, i) => ({ ...item, id: item.id || `saved-${i}` })), revision: ctx.sets[0].revision } })
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  ctx.holds.delete('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  expect(ctx.saves[0].cases[1]).not.toHaveProperty('id')
  expect(ctx.saves[1].cases[1]).toMatchObject({ id: 'saved-1', name: '保存期间的新编辑' })
  expect(ctx.saves[1].expected_revision).toBe(1)
})

test('Excel 与 XMind 导出触发真实文件下载', async ({ page }) => {
  await setup(page)
  for (const [label, extension] of [['导出为 Excel (XLSX)', 'xlsx'], ['导出为 XMind 脑图', 'xmind']]) {
    await page.getByRole('button', { name: '更多操作', exact: true }).click()
    const download = page.waitForEvent('download')
    await page.getByText(label, { exact: true }).click()
    expect((await download).suggestedFilename()).toBe(`用例集A.${extension}`)
  }
})

test('Excel 导入入口将当前集修订号传给导入接口并刷新用例', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '导入 Excel 用例' }).click()
  await expect(page.getByText('导入 Excel 用例', { exact: true })).toBeVisible()
  await page.locator('.n-modal input[type=file]').setInputFiles({ name: 'cases.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from('fixture') })
  await page.getByRole('button', { name: '开始导入' }).click()
  await expect.poll(() => ctx.imports).toEqual([{ id: 'a', mode: 'append', expectedRevision: '0' }])
  await expect(page.locator('.data-row')).toContainText('Excel 导入用例')
})

test('当前集有未保存草稿时只能导入新集，导入完成仍保护原草稿', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, 'A 未保存草稿')
  await page.getByRole('button', { name: '导入 Excel 用例' }).click()
  await expect(page.getByRole('radio', { name: '导入到当前用例集' })).toBeDisabled()
  await page.locator('.n-modal input[type=file]').setInputFiles({ name: 'cases.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from('fixture') })
  await page.getByRole('button', { name: '开始导入' }).click()
  await expect.poll(() => ctx.newImports.length).toBe(1)
  expect(ctx.imports).toEqual([])
  expect(ctx.createCalls).toBe(0)
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect(page.locator('.data-row')).toContainText('A 未保存草稿')
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
})

test('新集 Excel 导入失败时不先创建空用例集，且保留文件以便重试', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failNewImport()
  await rename(page, 'A 未保存草稿')
  await page.getByRole('button', { name: '导入 Excel 用例' }).click()
  await page.locator('.n-modal input[type=file]').setInputFiles({ name: 'bad.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from('invalid') })
  await page.getByRole('button', { name: '开始导入' }).click()
  await expect.poll(() => ctx.newImports.length).toBe(1)
  expect(ctx.createCalls).toBe(0)
  expect(ctx.sets).toHaveLength(3)
  await expect(page.getByText('导入 Excel 用例', { exact: true })).toBeVisible()
  await expect(page.locator('.n-modal .n-upload-file')).toContainText('bad.xlsx')
  await expect(page.locator('.data-row')).toContainText('A 未保存草稿')
})

test('确认操作等待正在保存的请求，保存后展示最新自检并等待再次确认', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '待确认版本')
  ctx.holds.add('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => !!ctx.held.save).toBe(true)
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  expect(ctx.confirms).toEqual([])
  expect(ctx.saves).toHaveLength(1)
  await ctx.held.save.fulfill({ json: { items: ctx.saves[0].cases, revision: ctx.sets[0].revision,
    checks: [{ level: 'error', code: 'missing_step', message: '请核对新增用例步骤' }] } })
  await expect(page.locator('.review-check')).toContainText('请核对新增用例步骤')
  expect(ctx.confirms).toEqual([])
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('草稿')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect.poll(() => ctx.confirms).toEqual(['a'])
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('已确认入库')
  await expect(page.locator('.readonly-hint')).toHaveText('已入库只读')
  await page.locator('.data-row .td-chk').first().click()
  await expect(page.getByRole('button', { name: /批量删除/ })).toHaveCount(0)
})

test('直接确认未保存编辑时仅保存草稿，第二次点击才入库', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '先审核后入库')
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.locator('.main-toolbar .status-badge')).toContainText('草稿')
  expect(ctx.confirms).toEqual([])
  await page.getByRole('button', { name: '确认入库用例集' }).click()
  await expect.poll(() => ctx.confirms).toEqual(['a'])
})

test('放弃旧草稿切换后，旧保存响应不清除新用例集草稿', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, 'A提交版本')
  ctx.holds.add('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => !!ctx.held.save).toBe(true)
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  await page.getByRole('button', { name: '放弃修改', exact: true }).click()
  await expect(page.locator('.data-row')).toContainText('B用例')
  await rename(page, 'B新草稿')
  await ctx.held.save.fulfill({ json: { items: ctx.saves[0].cases, revision: ctx.sets[0].revision } })
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  ctx.holds.delete('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  expect(ctx.saves[1]).toMatchObject({ id: 'b', cases: [{ id: 'row-b', name: 'B新草稿' }] })
})

test('删除最后一行保存空数组，加载中不允许新增或确认', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '删除用例 TC-001' }).click()
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases).toEqual([])
  ctx.holds.add('b')
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  await expect.poll(() => !!ctx.held.b).toBe(true)
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '确认入库用例集' })).toBeDisabled()
  await ctx.held.b.fulfill({ json: { ...ctx.sets[1], cases: ctx.rows.b } })
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeEnabled()
})

test('真实六策略候选可筛选且保存规范名称，旧策略别名兼容加载', async ({ page }) => {
  const ctx = await setup(page)
  await page.route('**/api/case-sets/ai-generate', route => route.fulfill({ json: { items:
    ['正向', '反向', '边界', '等价类', '状态迁移', '场景'].map((strategy, i) => ({ ...row(`candidate-${i}`, `${strategy}候选`), strategy })) } }))
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('测试六策略需求')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  await page.getByRole('button', { name: '采纳并保存候选 (6 条)' }).click()
  await expect(page.getByText('✓ 6 大策略完备覆盖')).toBeVisible()
  await page.locator('.strategy-pill').filter({ hasText: '等价类' }).click()
  await expect(page.locator('.data-row')).toHaveCount(1)
  await rename(page, '修改等价类候选')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  expect(ctx.saves[1].cases[4]).toMatchObject({ name: '修改等价类候选', strategy: '等价类' })
  expect(ctx.saves[1].cases[5].strategy).toBe('状态迁移')
  ctx.rows.b[0].strategy = '等价'
  await page.locator('.file-node').filter({ hasText: '用例集B' }).click()
  // 策略不再占用业务表格列，以规范化后的筛选计数和保存结果验证旧别名。
  const equivalenceFilter = page.locator('.strategy-pill').filter({ hasText: '等价类' })
  await expect(equivalenceFilter).toContainText('1')
  await equivalenceFilter.click()
  await expect(page.locator('.data-row')).toHaveCount(1)
  await expect(page.locator('.data-row')).toContainText('B用例')
  await rename(page, '旧别名用例')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(3)
  expect(ctx.saves[2].cases[0].strategy).toBe('等价类')
})

test('用例生成入队请求保持短超时，客户端仍等待 280 秒预算', async ({ page }) => {
  await setup(page)
  // 后注册的路由优先于 setup 里的通配，模拟 Worker 入队后再返回候选。
  await page.route('**/api/case-sets/ai-generate', route => route.fulfill({
    status: 202,
    json: { job_id: 'job-1', status: 'queued' },
  }))
  await page.route('**/api/case-sets/ai-jobs/job-1', route => route.fulfill({
    json: {
      job_id: 'job-1',
      status: 'succeeded',
      result: { items: [{ name: '生成候选', strategy: '正向' }], checks: [], source_truncated: false, dropped: {} },
    },
  }))
  // 同步模型与协议档接口使用合法空响应，仅验证真实发出的请求超时配置。
  await page.route('**/api/datasets/ai-generate', route => route.fulfill({ json: { items: [] } }))
  await page.route('**/api/kb/kb-1/gold-qa/ai-generate', route => route.fulfill({
    json: { items: [], source_truncated: false },
  }))
  await page.route('**/api/case-sets/ai-coverage', route => route.fulfill({
    json: { uncovered: [], notes: '', source_truncated: false, case_count: 0 },
  }))
  await page.route('**/api/profiles/p-1/check', route => route.fulfill({ json: { ok: true, latency_ms: 1 } }))
  await page.route('**/api/profiles/fetch-models', route => route.fulfill({ json: { ok: true, models: [], total: 0 } }))
  const { timeouts, waitMs } = await page.evaluate(async () => {
    const modulePath = '/src/api/http.ts'
    const { default: http, api, CASE_AI_WAIT_MS } = await import(modulePath)
    const requests: number[] = []
    const interceptor = http.interceptors.request.use((config: { timeout: number }) => {
      requests.push(config.timeout)
      return config
    })
    try {
      await api.cases.generateCases({ source_text: '测试需求', strategy_weights: { positive: 100 }, max_count: 1 })
      await api.cases.aiFillCases('a', { case_ids: ['row-a'] })
      await api.datasets.generateRows({ instruction: '补充' })
      await api.kb.generateGoldQA('kb-1', 2)
      await api.cases.checkCoverage({ source_text: '测试需求', cases: [] })
      await api.profiles.check('p-1')
      await api.profiles.fetchModels({ protocol: 'openai_chat', base_url: 'https://unit.invalid/v1' })
      return { timeouts: requests, waitMs: CASE_AI_WAIT_MS }
    } finally { http.interceptors.request.eject(interceptor) }
  })
  // 入队本身只要 20 秒；随后轮询单次 15 秒，总等待仍覆盖 Worker 的 280 秒预算。
  // 同步模型调用按后端 120 秒单次、截断最多重试一轮取 260 秒；探活与模型目录取 45 秒。
  expect(waitMs).toBe(290000)
  expect(timeouts).toEqual([20000, 15000, 260000, 260000, 260000, 260000, 45000, 45000])
})

test('真实超时转为中文 TIMEOUT 错误，主动取消与路由中止不被误判为超时', async ({ page }) => {
  await setup(page)
  // 延迟远超 30ms 的探针，模拟同步接口在浏览器等待上限之前仍未返回。
  await page.route('**/api/probe/slow', async route => {
    await new Promise(resolve => setTimeout(resolve, 300))
    await route.fulfill({ json: {} }).catch(() => undefined)
  })
  await page.route('**/api/probe/abort-route', route => route.abort('failed'))
  const result = await page.evaluate(async () => {
    const modulePath = '/src/api/http.ts'
    const { default: http } = await import(modulePath)
    const shape = (error: any) => ({
      name: error?.name, code: error?.code, status: error?.status, message: error?.message,
    })
    const timedOut = await http.get('/api/probe/slow', { timeout: 30 }).then(() => null, error => error)
    const controller = new AbortController()
    const pending = http.get('/api/probe/aborted', { signal: controller.signal })
    controller.abort()
    const aborted = await pending.then(() => null, error => error)
    const routeAborted = await http.get('/api/probe/abort-route', { timeout: 5000 }).then(() => null, error => error)
    return { timedOut: shape(timedOut), aborted: shape(aborted), routeAborted: shape(routeAborted) }
  })
  // 超时：ApiError(code=TIMEOUT)、中文文案且不伪造 HTTP status。
  expect(result.timedOut).toMatchObject({ name: 'ApiError', code: 'TIMEOUT', message: '请求超时，请稍后重试' })
  expect(result.timedOut.status).toBeUndefined()
  // 主动取消与网络中止必须仍走错误分支（ApiError），不落为成功或 TIMEOUT。
  expect(result.aborted).toMatchObject({ name: 'ApiError' })
  expect(result.routeAborted).toMatchObject({ name: 'ApiError' })
  expect(result.aborted.code).not.toBe('TIMEOUT')
  expect(result.routeAborted.code).not.toBe('TIMEOUT')
  expect(result.aborted.status).toBeUndefined()
  expect(result.routeAborted.status).toBeUndefined()
})

test('候选完整审核后原子保存为新草稿，步骤与功能点可在详细编辑中修改', async ({ page }) => {
  const ctx = await setup(page)
  await generateCandidate(page)
  await expect(page.getByLabel('新建草稿并保存候选')).toBeChecked()
  await page.getByRole('textbox', { name: '候选 1 用例描述' }).fill('审核后登录用例')
  await page.getByRole('textbox', { name: '候选 1 子模块' }).fill('令牌管理')
  await page.getByRole('textbox', { name: '候选 1 测试点描述' }).fill('登录令牌刷新')
  await page.getByRole('textbox', { name: '候选 1 操作步骤' }).fill('1. 输入账号\n2. 提交登录')
  await page.getByRole('textbox', { name: '新草稿名称' }).fill('登录功能草稿')
  if (process.env.CASE_REVIEW_SHOTS) await page.screenshot({ path: 'test-results/cases-candidate-desktop.png', fullPage: true })
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(1)
  expect(ctx.createCalls).toBe(0)
  expect(ctx.candidateCreates[0]).toMatchObject({ name: '登录功能草稿', cases: [{
    name: '审核后登录用例', submodule: '令牌管理', feature_point: '登录令牌刷新', steps: '1. 输入账号\n2. 提交登录',
  }] })
  expect(ctx.candidateCreates[0].cases[0]).not.toHaveProperty('id')
  await expect(page.locator('.main-dataset-title')).toHaveText('登录功能草稿')
  await page.getByRole('button', { name: '详细编辑用例 TC-001' }).click()
  await page.getByRole('textbox', { name: '编辑子模块' }).fill('验证码校验')
  await page.getByRole('textbox', { name: '编辑测试点描述' }).fill('登录验证码')
  await page.getByRole('textbox', { name: '编辑操作步骤' }).fill('1. 输入验证码\n2. 验证成功')
  await page.getByRole('button', { name: '保存修改', exact: true }).last().click()
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0]).toMatchObject({ submodule: '验证码校验', feature_point: '登录验证码', steps: '1. 输入验证码\n2. 验证成功' })
})

test('原子采纳失败保留候选且不创建空集', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failCandidateCreate()
  await generateCandidate(page)
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(1)
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeVisible()
  expect(ctx.sets).toHaveLength(3)
  expect(ctx.createCalls).toBe(0)
})

test('当前草稿保存失败后可重试，候选不重复追加', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failSave()
  await generateCandidate(page)
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.getByRole('button', { name: '重试保存候选' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeDisabled()
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByLabel('追加到当前草稿「用例集A」')).toBeChecked()
  await expect(page.getByRole('button', { name: '重试保存候选' })).toBeVisible()
  ctx.recoverSave()
  await page.getByRole('button', { name: '重试保存候选' }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  expect(ctx.saves[1].cases).toHaveLength(2)
  await expect(page.locator('.data-row')).toHaveCount(2)
})

test('当前草稿修订冲突时保留候选并提示核对，不诱导重复重试', async ({ page }) => {
  const ctx = await setup(page)
  await generateCandidate(page)
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  ctx.sets[0].revision++
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await expect(page.getByRole('button', { name: '版本冲突，请先核对' })).toBeDisabled()
  await expect(page.locator('.data-row')).toHaveCount(2)
  expect(ctx.rows.a).toHaveLength(1)
})

test('已编辑候选关闭后重开仍保留，重新生成需确认覆盖', async ({ page }) => {
  await setup(page)
  await generateCandidate(page)
  await page.getByRole('textbox', { name: '候选 1 用例描述' }).fill('人工修订的候选')
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('人工修订的候选')
  await page.getByRole('button', { name: '← 返回调整 PRD' }).click()
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect(page.getByText('重新生成候选？')).toBeVisible()
  await page.getByRole('button', { name: '保留候选' }).click()
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('人工修订的候选')
})

test('覆盖重新生成失败时仍保留已编辑候选', async ({ page }) => {
  const ctx = await setup(page)
  await generateCandidate(page)
  await page.getByRole('textbox', { name: '候选 1 用例描述' }).fill('保留的人工修订')
  await page.getByRole('button', { name: '← 返回调整 PRD' }).click()
  ctx.failGenerate()
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await page.getByRole('button', { name: '覆盖并重新生成' }).click()
  await expect.poll(() => ctx.generations.length).toBe(2)
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('保留的人工修订')
})

test('原草稿未保存时新生成草稿仍可从侧栏找回', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, 'A 未保存编辑')
  await generateCandidate(page)
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(1)
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  await expect(page.locator('.file-node').filter({ hasText: '需求用例-' })).toBeVisible()
  await expect(page.locator('.data-row')).toContainText('A 未保存编辑')
})

test('已入库集仍可把生成候选保存到新草稿', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets[0].status = 'confirmed'
  await page.reload()
  await generateCandidate(page)
  await expect(page.getByLabel('新建草稿并保存候选')).toBeChecked()
  await expect(page.getByLabel('追加到当前草稿「用例集A」')).toHaveCount(0)
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(1)
})

test('上传需求文件通过 source_doc_id 生成，数量可调至 1–80', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...')).toHaveValue('')
  await page.getByLabel('上传需求文件').check()
  await page.getByLabel('选择需求文件').setInputFiles({ name: '需求.md', mimeType: 'text/markdown', buffer: Buffer.from('登录需求') })
  await expect(page.getByText('需求.md', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect.poll(() => ctx.generations.length).toBe(1)
  expect(ctx.generations[0]).toMatchObject({ source_doc_id: 'source-doc-1', source_text: '' })
  await page.getByRole('button', { name: '← 返回调整 PRD' }).click()
  const slider = page.getByRole('slider')
  await expect(slider).toHaveAttribute('aria-valuemin', '1')
  await expect(slider).toHaveAttribute('aria-valuemax', '80')
})

for (const suffix of ['docx', 'pdf']) {
  test(`需求文件选择支持 ${suffix.toUpperCase()}，生成只传文件 ID`, async ({ page }) => {
    const ctx = await setup(page)
    await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
    await page.getByLabel('上传需求文件').check()
    const input = page.getByLabel('选择需求文件')
    await expect(input).toHaveAttribute('accept', new RegExp(`\\.${suffix}`))
    await expect(page.getByText(/不支持扫描件 OCR/)).toBeVisible()
    // 正文解析由后端真实格式回归覆盖；浏览器这里只验证上传与 source_doc_id 接线。
    await input.setInputFiles({ name: `需求.${suffix}`, mimeType: 'application/octet-stream', buffer: Buffer.from('fixture-only') })
    await expect(page.getByText(`需求.${suffix}`, { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: '推导候选用例 →' })).toBeEnabled()
    await page.getByRole('button', { name: '推导候选用例 →' }).click()
    await expect.poll(() => ctx.generations.length).toBe(1)
    expect(ctx.generations[0]).toMatchObject({ source_doc_id: 'source-doc-1', source_text: '' })
  })
}

test('需求文件慢上传显示进度，且请求使用 180 秒超时', async ({ page }) => {
  const ctx = await setup(page)
  await page.evaluate(async () => {
    const { default: http } = await import('/src/api/http.ts')
    ;(window as any).__fileUploadTimeouts = []
    http.interceptors.request.use(config => {
      if (config.url === '/api/files') (window as any).__fileUploadTimeouts.push(config.timeout)
      return config
    })
  })
  ctx.holds.add('fileUpload')
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByLabel('上传需求文件').check()
  await page.getByLabel('选择需求文件').setInputFiles({ name: '需求.md', mimeType: 'text/markdown', buffer: Buffer.from('登录需求') })
  await expect.poll(() => !!ctx.held.fileUpload).toBe(true)
  await expect.poll(() => page.evaluate(() => (window as any).__fileUploadTimeouts)).toEqual([180_000])
  await expect(page.getByRole('status')).toContainText(/已上传 \d+%/)
  await expect(page.getByRole('button', { name: /上传中/ })).toBeDisabled()
  await ctx.held.fileUpload.fulfill({ json: { id: 'source-doc-1', filename: '需求.md', size: 12 } })
  await expect(page.getByText('需求.md', { exact: true })).toBeVisible()
})

test('替换需求文件上传失败时保留之前可用的来源', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByLabel('上传需求文件').check()
  await page.getByLabel('选择需求文件').setInputFiles({ name: '需求.md', mimeType: 'text/markdown', buffer: Buffer.from('原始需求') })
  await expect(page.getByText('需求.md', { exact: true })).toBeVisible()
  ctx.failUpload()
  await page.getByLabel('选择需求文件').setInputFiles({ name: '新需求.md', mimeType: 'text/markdown', buffer: Buffer.from('新需求') })
  await expect(page.getByText('需求.md', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect.poll(() => ctx.generations.length).toBe(1)
  expect(ctx.generations[0].source_doc_id).toBe('source-doc-1')
})

test('窄屏仍可操作保存、确认及候选审核抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  for (const name of ['保存用例修改', '确认入库用例集']) {
    const button = page.getByRole('button', { name })
    await button.scrollIntoViewIfNeeded()
    const box = await button.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.x + box!.width).toBeLessThanOrEqual(390)
  }
  await generateCandidate(page)
  const apply = page.getByRole('button', { name: '采纳并保存候选 (1 条)' })
  await apply.scrollIntoViewIfNeeded()
  const box = await apply.boundingBox()
  expect(box).not.toBeNull()
  expect(box!.x + box!.width).toBeLessThanOrEqual(390)
  if (process.env.CASE_REVIEW_SHOTS) await page.screenshot({ path: 'test-results/cases-candidate-mobile.png', fullPage: true })
})

test('六策略允许明确输入整数百分比，合计错误时阻止生成', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('登录功能需求')
  const positive = page.getByRole('spinbutton', { name: '正向策略百分比' })
  await expect(positive).toHaveValue('40')
  await positive.fill('100')
  await expect(page.getByRole('button', { name: '推导候选用例 →' })).toBeDisabled()
  for (const label of ['反向', '边界', '等价类', '状态迁移', '场景']) {
    await page.getByRole('spinbutton', { name: `${label}策略百分比` }).fill('0')
  }
  await expect(page.getByText('合计 100%')).toBeVisible()
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect.poll(() => ctx.generations.length).toBe(1)
  expect(ctx.generations[0].strategy_weights).toEqual({ positive: 100, negative: 0, boundary: 0, equivalence: 0, state: 0, scenario: 0 })
})

test('新草稿保存未完成时不能返回或修改候选，旧响应只完成本次采纳', async ({ page }) => {
  const ctx = await setup(page)
  await generateCandidate(page)
  ctx.holds.add('candidateCreate')
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => !!ctx.held.candidateCreate).toBe(true)
  await expect(page.getByRole('button', { name: '← 返回调整 PRD' })).toBeDisabled()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeDisabled()
  await expect(page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true })).toBeDisabled()
  const payload = ctx.candidateCreates[0]
  const created = { id: 'generated-slow', task_id: null, name: payload.name, status: 'generated',
    revision: 1, generated_count: payload.cases.length, confirmed_count: 0, checks: [], column_schema: [] }
  ctx.sets.push(created)
  ctx.rows[created.id] = payload.cases.map((item, index) => ({ ...item, id: `slow-row-${index}` }))
  await ctx.held.candidateCreate.fulfill({ status: 201, json: { ...created, cases: ctx.rows[created.id] } })
  await expect(page.locator('.main-dataset-title')).toHaveText(created.name)
})

test('推导请求进行中冻结来源和策略，不能并行采纳旧候选', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holds.add('generate')
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...').fill('来源 A')
  await page.getByRole('button', { name: '推导候选用例 →' }).click()
  await expect.poll(() => !!ctx.held.generate).toBe(true)
  await expect(page.getByPlaceholder('粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范...')).toBeDisabled()
  await expect(page.getByLabel('上传需求文件')).toBeDisabled()
  await expect(page.getByRole('spinbutton', { name: '正向策略百分比' })).toBeDisabled()
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await expect(page.getByRole('button', { name: /采纳并保存候选/ })).toHaveCount(0)
  await ctx.held.generate.fulfill({ json: { items: [row('candidate', '来源 A 候选')] } })
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('来源 A 候选')
  expect(ctx.generations[0].source_text).toBe('来源 A')
})

test('详情弹窗打开时不能切集，原行变化也不能写入别的用例', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '详细编辑用例 TC-001' }).click()
  await page.getByRole('textbox', { name: '编辑用例描述', exact: true }).fill('仅 A 的编辑')
  await page.locator('.file-node').filter({ hasText: '用例集B' }).evaluate((node: HTMLElement) => node.click())
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await page.getByRole('button', { name: '保存修改', exact: true }).last().click()
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  expect(ctx.saves[0].cases[0].name).toBe('仅 A 的编辑')
  expect(ctx.rows.b[0].name).toBe('B用例')
})

test('当前草稿拒绝保存时可改存新草稿，失败不移除旧行，成功仅移除本批行', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '旧草稿原有编辑')
  await generateCandidate(page)
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  ctx.failSave()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.saves.length).toBe(1)
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await rename(page, '本批候选的后续编辑', 1)
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  await page.getByRole('button', { name: '改存新草稿' }).click()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toHaveValue('本批候选的后续编辑')
  ctx.failCandidateCreate()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(1)
  await page.locator('.n-drawer').getByRole('button', { name: '取消', exact: true }).click()
  await expect(page.locator('.data-row')).toHaveCount(2)
  await expect(page.locator('.data-row').first()).toContainText('旧草稿原有编辑')
  await page.getByRole('button', { name: 'PRD 用例推导向导', exact: true }).click()
  ctx.recoverCandidateCreate()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await expect.poll(() => ctx.candidateCreates.length).toBe(2)
  expect(ctx.candidateCreates[1].cases[0].name).toBe('本批候选的后续编辑')
  await expect(page.locator('.data-row')).toHaveCount(1)
  await expect(page.locator('.data-row')).toContainText('旧草稿原有编辑')
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  expect(ctx.rows.a).toHaveLength(1)
})

test('旧保存请求不含本批候选时保留审核列表，重试后才清除候选', async ({ page }) => {
  const ctx = await setup(page)
  await rename(page, '旧保存快照')
  ctx.holds.add('save')
  await page.getByRole('button', { name: '保存用例修改' }).click()
  await expect.poll(() => !!ctx.held.save).toBe(true)
  await generateCandidate(page)
  await page.getByLabel('追加到当前草稿「用例集A」').check()
  await page.getByRole('button', { name: '采纳并保存候选 (1 条)' }).click()
  await ctx.held.save.fulfill({ json: { items: ctx.saves[0].cases, revision: ctx.sets[0].revision, checks: [] } })
  await expect(page.getByRole('button', { name: '重试保存候选' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: '候选 1 用例描述' })).toBeVisible()
  expect(ctx.saves).toHaveLength(1)
  ctx.holds.delete('save')
  await page.getByRole('button', { name: '重试保存候选' }).click()
  await expect.poll(() => ctx.saves.length).toBe(2)
  expect(ctx.saves[1].cases).toHaveLength(2)
  await expect(page.locator('.data-row')).toHaveCount(2)
})

test('用例表格在工作台内部滚动，长列表不会被裁掉', async ({ page }) => {
  const ctx = await setup(page)
  // 造 40 条用例：内容高度必须超过一屏，否则测不出「被裁剪」的问题。
  ctx.rows.a = Array.from({ length: 40 }, (_, index) => ({
    ...row(`row-${index}`, `用例 ${index + 1}`),
    code: `TC-${String(index + 1).padStart(3, '0')}`,
  }))
  // 模拟较慢的详情响应，确保滚动检查发生在真实用例渲染之后。
  await page.route('**/api/case-sets/a', async route => {
    await new Promise(resolve => setTimeout(resolve, 250))
    await route.fulfill({ json: { ...ctx.sets[0], cases: ctx.rows.a } })
  })
  await page.goto('/cases')
  await expect(page.locator('.table-container')).toBeVisible()
  await expect(page.locator('.pagination-total strong')).toHaveText('40')
  await expect(page.locator('.data-row')).toHaveCount(20)

  const before = await page.evaluate(() => {
    const el = document.querySelector('.table-container')
    return el ? { scrollHeight: el.scrollHeight, clientHeight: el.clientHeight, scrollTop: el.scrollTop } : null
  })
  expect(before).not.toBeNull()
  // 关键断言：容器自身可滚动（此前 grid 行被内容撑开，表格溢出到工作台外被裁掉）。
  expect(before!.scrollHeight).toBeGreaterThan(before!.clientHeight)

  await page.evaluate(() => {
    const el = document.querySelector('.table-container')
    if (el) el.scrollTop = el.scrollHeight
  })
  await page.waitForTimeout(300)
  const scrolled = await page.evaluate(() => document.querySelector('.table-container')?.scrollTop ?? 0)
  expect(scrolled).toBeGreaterThan(0)
})


test('目录首批未包含的旧集合可通过深链直接读取', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets.push({ id: 'old-501', task_id: null, name: '第501个集合', status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [] })
  ctx.rows['old-501'] = [row('old-row', '历史用例')]
  await page.route(/\/api\/case-sets(?:\?.*)?$/, route => route.fulfill({ json: {
    items: ctx.sets.slice(0, 3), total: 501, truncated: true,
  } }))
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=old-501'))
  await expect(page.locator('.main-dataset-title')).toHaveText('第501个集合')
  await expect(page.locator('.data-row')).toContainText('历史用例')
  await expect(page.getByLabel('当前选择不在本页')).toContainText('第501个集合')
})


test('任务深链可根据任务事实打开目录未包含的集合', async ({ page }) => {
  const ctx = await setup(page)
  ctx.sets.push({ id: 'old-task-set', task_id: 'task-old', name: '历史任务集合', status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [] })
  ctx.rows['old-task-set'] = [row('old-task-row', '任务历史用例')]
  await page.route(/\/api\/case-sets(?:\?.*)?$/, route => route.fulfill({ json: {
    items: ctx.sets.slice(0, 3), total: 501, truncated: true,
  } }))
  await page.route('**/api/tasks/task-old', route => route.fulfill({ json: {
    id: 'task-old', kind: 'testcase', status: 'succeeded', case_set_id: 'old-task-set',
  } }))
  await page.evaluate(() => (window as any).__casesRouter.push('/?task_id=task-old'))
  await expect(page.locator('.main-dataset-title')).toHaveText('历史任务集合')
  await expect(page.locator('.data-row')).toContainText('任务历史用例')
})

for (const sample of [
  { status: 404, title: '用例集不存在' },
  { status: 403, title: '无权查看此用例集' },
  { status: 503, title: '暂时无法读取用例集' },
]) {
  test(`集合深链 ${sample.status} 显示对应状态`, async ({ page }) => {
    await setup(page)
    await page.route('**/api/case-sets/missing-set', route => route.fulfill({ status: sample.status,
      json: { error: { code: 'NOT_FOUND', message: 'fixture error' } },
    }))
    await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=missing-set'))
    await expect(page.getByRole('heading', { name: sample.title, exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: '尚未选择或创建用例集' })).toHaveCount(0)
  })
}


test('目录通过服务端分页和名称搜索访问旧集合并保留当前稿', async ({ page }) => {
  const ctx = await setup(page)
  const requested: string[] = []
  await page.route(/\/api\/case-sets(?:\?.*)?$/, route => {
    const url = new URL(route.request().url())
    requested.push(url.search)
    const keyword = url.searchParams.get('q') || ''
    const pageNumber = Number(url.searchParams.get('page') || '1')
    const old = { id: 'old-page', task_id: null, name: '第501个集合', status: 'generated',
      revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [] }
    const items = keyword ? [old] : pageNumber === 2 ? [old] : ctx.sets.slice(0, 3)
    return route.fulfill({ json: { items, total: keyword ? 1 : 51, truncated: !keyword } })
  })
  ctx.sets.push({ id: 'old-page', task_id: null, name: '第501个集合', status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [] })
  ctx.rows['old-page'] = [row('old-row', '历史用例')]
  await page.evaluate(() => (window as any).__casesRouter.push('/?set_id=a'))
  await expect(page.getByText('共 51 个集合')).toBeVisible()
  await page.getByRole('button', { name: '下一页集合' }).click()
  await expect(page.getByText('第501个集合', { exact: true })).toBeVisible()
  await expect(page.locator('.main-dataset-title')).toHaveText('用例集A')
  await expect.poll(() => requested.some(query => query.includes('page=2') && query.includes('page_size=50'))).toBe(true)
  await page.getByRole('textbox', { name: '搜索用例集' }).fill('第501')
  await expect.poll(() => requested.some(query => decodeURIComponent(query).includes('q=第501'))).toBe(true)
  await expect(page.getByText('第501个集合', { exact: true })).toBeVisible()
})
