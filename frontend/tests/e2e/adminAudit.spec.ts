import { expect, test, type Locator, type Page } from '@playwright/test'
import type { AuditActionOption, AuditEntry, AuditPage, AuditQuery } from '../../src/api/adminConsole'

/** 真实壳层和页面消费内存快照，不能作为线上日志或生产验收证据。 */
interface AuditFixture {
  state: { autoComplete: boolean; mounted: boolean }
  calls: Array<{ kind: 'logs' | 'actions'; params: AuditQuery; signal?: AbortSignal }>
  requests: Array<{ path: string; method: string; params?: AuditQuery; hasSignal: boolean }>
  entries: AuditEntry[]
  delivered: Array<AuditPage | AuditActionOption[]>
  pageFor: (params?: AuditQuery) => AuditPage
  complete: (index: number, overrides?: Record<string, unknown>) => void
  reply: (index: number, value: unknown) => void
  fail: (index: number, status?: number) => void
  setUser: (patch: Record<string, unknown> | null) => void
  setTheme: (theme: string) => void
  navigate: (path: string) => Promise<unknown>
  rawRead: (kind: 'logs' | 'actions', params?: AuditQuery, body?: unknown) => Promise<AuditPage | AuditActionOption[] | undefined>
}
declare global { interface Window { __adminAuditFixture: AuditFixture; __auditXss?: boolean } }

test.use({ viewport: { width: 1440, height: 900 }, timezoneId: 'Asia/Shanghai' })

/** 实际业务网络全部拒绝，不能把 Vite 的 /src/api/ 模块误当 API。 */
async function setup(page: Page, query = '', authorized = true) {
  const errors: string[] = []
  const network: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^https?:\/\/[^/]+\/api\//, route => { network.push(route.request().url()); return route.abort() })
  await page.goto('/tests/admin-audit-fixture.html?auto=0&' + query)
  await expect(page.getByRole('heading', { name: '审计日志', exact: true })).toBeVisible()
  if (authorized) {
    await expect.poll(() => page.evaluate(() => window.__adminAuditFixture.calls.map(call => call.kind))).toEqual(['actions', 'logs'])
  } else {
    await expect(page.getByText('审计日志仅供管理员查看。', { exact: true })).toBeVisible()
    expect(await page.evaluate(() => window.__adminAuditFixture.calls)).toEqual([])
  }
  return { errors, network }
}

/** 等真实承诺与 Vue 绘制，避免点击返回后立即读取尚未产生的请求。 */
async function complete(page: Page, index: number, overrides: Record<string, unknown> = {}) {
  await page.evaluate(({ index, overrides }) => window.__adminAuditFixture.complete(index, overrides), { index, overrides })
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
}

async function loaded(page: Page, query = '') {
  const ctx = await setup(page, query)
  await complete(page, 0)
  await complete(page, 1)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  return ctx
}

/** 中文菜单选项仍映射真实 action，选择本身不能发起查询。 */
async function chooseAction(page: Page, label: string) {
  await page.locator('.aa-filters .n-select').click()
  await page.locator('.n-base-select-option', { hasText: label }).click()
}

/** 原始标识可手工输入，不要求目录成功，也不补造中文动作或条数。 */
async function customAction(page: Page, value: string) {
  await page.locator('.aa-filters .n-select').click()
  await page.getByRole('textbox', { name: '操作类型', exact: true }).fill(value)
  await page.locator('.n-base-select-option', { hasText: value }).click()
}

const row = (page: Page, id: number) => page.locator('.aa-table [data-audit-id="' + id + '"]')
const countCalls = (page: Page) => page.evaluate(() => window.__adminAuditFixture.calls.length)

test('首屏只读、中文操作摘要与真实 total，明细不挤进主表', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.locator('.aa-total')).toHaveText('数量待读取')
  await expect(page.getByRole('button', { name: /查询$/ })).toBeDisabled()
  await complete(page, 1)
  await complete(page, 0)
  await expect(page.locator('.aa-total')).toHaveText('共 120 条')
  await expect(page.locator('.aa-page-range')).toHaveText('显示第 1–50 条')
  await expect(row(page, 120).locator('.aa-action strong')).toHaveText('更新协议档')
  await expect(row(page, 120).locator('.aa-action code')).toHaveText('profile_update')
  await expect(row(page, 120)).toContainText('2026-12-04')
  await expect(row(page, 120)).not.toContainText('changed_fields')
  await expect(page.locator('.aa-results').getByRole('button', { name: /删除|编辑|导出/ })).toHaveCount(0)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[1].params)).toEqual({ offset: 0, limit: 50 })
  expect(await countCalls(page)).toBe(2)
  expect(ctx.network).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('明确三页前后切换，服务端 offset/limit 正确且不追加旧行', async ({ page }) => {
  await loaded(page)
  await page.locator('.aa-table-scroll').evaluate(element => { element.scrollTop = 500 })
  await expect.poll(() => page.locator('.aa-table-scroll').evaluate(element => element.scrollTop)).toBe(500)
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].params)).toEqual({ offset: 50, limit: 50 })
  await complete(page, 2)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  await expect(page.locator('.aa-table tbody tr').first()).toHaveAttribute('data-audit-id', '70')
  await expect(page.locator('.aa-page-range')).toHaveText('显示第 51–100 条')
  await expect.poll(() => page.locator('.aa-table-scroll').evaluate(element => element.scrollTop)).toBe(0)
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  await complete(page, 3)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(20)
  await expect(page.locator('.aa-page-range')).toHaveText('显示第 101–120 条')
  await expect(page.getByRole('button', { name: '下一页', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: '上一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(5)
  await complete(page, 4)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  await expect(page.locator('.aa-pagination')).toContainText('第 2 / 3 页')
  // 同页刷新保留阅读位置，新筛选结果才复位，不能把旧页的末段当作新页开头。
  await page.locator('.aa-table-scroll').evaluate(element => { element.scrollTop = 500 })
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(6)
  await complete(page, 5)
  await expect.poll(() => page.locator('.aa-table-scroll').evaluate(element => element.scrollTop)).toBe(500)
  await chooseAction(page, '更新协议档')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(7)
  await complete(page, 6)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(40)
  await expect.poll(() => page.locator('.aa-table-scroll').evaluate(element => element.scrollTop)).toBe(0)
})

test('动作与对象草稿统一显式查询，真实组合过滤后重置全部条件', async ({ page }) => {
  await loaded(page)
  await chooseAction(page, '更新协议档')
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0000')
  expect(await countCalls(page)).toBe(2)
  await expect(page.locator('.aa-draft-note')).toBeVisible()
  await expect(page.locator('.aa-applied')).toHaveText('当前结果：全部日期 · 全部操作')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].params)).toEqual({
    action: 'profile_update', target_id: 'sample-object-0000', offset: 0, limit: 50,
  })
  await complete(page, 2)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(1)
  await expect(page.locator('.aa-total')).toHaveText('共 1 条')
  await expect(page.locator('.aa-applied')).toContainText('更新协议档')
  await expect(page.locator('.aa-draft-note')).toHaveCount(0)
  await page.getByRole('button', { name: '重置', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[3].params)).toEqual({ offset: 0, limit: 50 })
  await complete(page, 3)
  await expect(page.getByLabel('对象 ID', { exact: true })).toHaveValue('')
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
})

test('未提交草稿不影响当前页刷新和翻页，新查询才返回第一页', async ({ page }) => {
  await loaded(page)
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0000')
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].params.target_id)).toBeUndefined()
  await complete(page, 2)
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[3].params)).toEqual({ offset: 50, limit: 50 })
  await complete(page, 3)
  await expect(page.locator('.aa-pagination')).toContainText('第 2 / 3 页')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(5)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[4].params.offset)).toBe(0)
  await complete(page, 4)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(1)
})

test('快捷日期只改草稿，本地整日查询采用排除的下一日零点并保留最后毫秒记录', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-04T08:00:00Z'))
  await loaded(page)
  await page.getByRole('button', { name: '今天', exact: true }).click()
  expect(await countCalls(page)).toBe(2)
  await expect(page.getByPlaceholder('开始日期')).toHaveValue('2026-12-04')
  await expect(page.getByPlaceholder('结束日期')).toHaveValue('2026-12-04')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].params)).toEqual({
    from: '2026-12-03T16:00:00.000Z', to: '2026-12-04T16:00:00.000Z', offset: 0, limit: 50,
  })
  await complete(page, 2)
  await expect(page.locator('.aa-total')).toHaveText('共 119 条')
  await expect(row(page, 120)).toContainText('23:59:59')
  await expect(page.locator('.aa-applied')).toContainText('2026-12-04 至 2026-12-04')
})

test('动作目录失败仍可输入真实标识精确查询，空结果与重置可用', async ({ page }) => {
  await setup(page)
  await complete(page, 1)
  await page.evaluate(() => window.__adminAuditFixture.fail(0))
  await expect(page.locator('.aa-actions-error')).toContainText('操作目录读取失败')
  await customAction(page, 'future_raw_action')
  expect(await countCalls(page)).toBe(2)
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].params.action)).toBe('future_raw_action')
  await complete(page, 2)
  await expect(page.getByRole('heading', { name: '没有匹配的操作记录', exact: true })).toBeVisible()
  await expect(page.locator('.aa-total')).toHaveText('共 0 条')
  await expect(page.locator('.aa-applied')).toContainText('future_raw_action')
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  await complete(page, 3)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
})

test('目录重试独立单飞，异常目录不冒充正常空，未知操作不漏项', async ({ page }) => {
  await setup(page)
  await complete(page, 1)
  await page.evaluate(() => window.__adminAuditFixture.reply(0, undefined))
  await expect(page.locator('.aa-actions-error')).toContainText('操作目录格式异常')
  await page.getByRole('button', { name: '重试操作目录', exact: true }).evaluate((button: HTMLButtonElement) => {
    button.click(); button.click(); button.click()
  })
  await expect.poll(() => countCalls(page)).toBe(3)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].kind)).toBe('actions')
  await complete(page, 2)
  await expect(page.locator('.aa-actions-error')).toHaveCount(0)
  await chooseAction(page, 'constructor')
  expect(await countCalls(page)).toBe(3)
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  await complete(page, 3)
  await expect(page.locator('.aa-total')).toHaveText('共 1 条')
  await expect(row(page, 119).locator('.aa-action')).toHaveText('constructor')
})

test('初次读取失败数量仍未知，重试才显示真实日志，不回显错误原文', async ({ page }) => {
  await setup(page)
  await complete(page, 0)
  await page.evaluate(() => window.__adminAuditFixture.fail(1))
  await expect(page.locator('.aa-error')).toContainText('日志读取失败')
  await expect(page.locator('.aa-total')).toHaveText('数量待读取')
  await expect(page.getByRole('heading', { name: '没有匹配的操作记录' })).toHaveCount(0)
  await expect(page.locator('body')).not.toContainText('隔离错误原文')
  await page.getByRole('button', { name: '重试本次查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await complete(page, 2)
  await expect(page.locator('.aa-total')).toHaveText('共 120 条')
})

test('失败保留成功条件与页码，重试固定失败查询而非新草稿', async ({ page }) => {
  await loaded(page)
  await page.getByLabel('对象 ID', { exact: true }).fill('failure-target')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await page.evaluate(() => window.__adminAuditFixture.fail(2))
  await expect(page.locator('.aa-error')).toContainText('保留上次成功结果')
  await expect(page.locator('.aa-error')).toContainText('failure-target')
  await expect(page.locator('.aa-applied')).toHaveText('当前结果：全部日期 · 全部操作')
  await expect(page.locator('.aa-total')).toHaveText('共 120 条')
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  await page.getByLabel('对象 ID', { exact: true }).fill('unsubmitted-other-target')
  await page.getByRole('button', { name: '重试本次查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[3].params.target_id)).toBe('failure-target')
  await complete(page, 3)
  await expect(page.locator('.aa-total')).toHaveText('共 0 条')
  await expect(page.locator('.aa-applied')).toContainText('failure-target')
  await expect(page.locator('.aa-draft-note')).toBeVisible()
})

test('旧成功/旧失败与旧 finally 不覆盖新查询，取消信号及请求代数同时生效', async ({ page }) => {
  const ctx = await loaded(page)
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0000')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0003')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].signal?.aborted)).toBe(true)
  await complete(page, 2)
  await expect(page.getByRole('button', { name: /查询$/ })).toBeDisabled()
  await expect(page.locator('.aa-total')).toHaveText('共 120 条')
  await complete(page, 3)
  await expect(row(page, 117)).toBeVisible()
  await expect(row(page, 120)).toHaveCount(0)
  await page.getByLabel('对象 ID', { exact: true }).fill('will-fail')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(5)
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0000')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(6)
  await complete(page, 5)
  await page.evaluate(() => window.__adminAuditFixture.fail(4))
  await expect(row(page, 120)).toBeVisible()
  await expect(page.locator('.aa-error')).toHaveCount(0)
  expect(ctx.errors).toEqual([])
})

test('重复表单提交、刷新与翻页均单飞，变更条件可接替在途分页', async ({ page }) => {
  await setup(page)
  await page.locator('.aa-filters').evaluate(form => {
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
  })
  expect(await countCalls(page)).toBe(2)
  await complete(page, 0)
  await complete(page, 1)
  await page.getByRole('button', { name: '刷新当前页', exact: true }).evaluate((button: HTMLButtonElement) => {
    button.click(); button.click(); button.click()
  })
  await expect.poll(() => countCalls(page)).toBe(3)
  await complete(page, 2)
  await page.getByRole('button', { name: '下一页', exact: true }).evaluate((button: HTMLButtonElement) => {
    button.click(); button.click(); button.click()
  })
  await expect.poll(() => countCalls(page)).toBe(4)
  await page.getByLabel('对象 ID', { exact: true }).fill('sample-object-0000')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(5)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[3].signal?.aborted)).toBe(true)
  await complete(page, 4)
  await complete(page, 3)
  await expect(page.locator('.aa-total')).toHaveText('共 1 条')
  await expect(page.locator('.aa-pagination')).toContainText('第 1 / 1 页')
})

test('畸形/重复/缺 total 返回保留旧页，不静默丢行或转换成零结果', async ({ page }) => {
  await loaded(page)
  const badPages = [
    { items: [], total: '0' },
    { items: [{ id: 2, action: 'x' }, { id: 2, action: 'x' }], total: 2 },
    { items: [{ id: 2, action: 'x', detail: [] }], total: 1 },
    { items: [] },
  ]
  for (let index = 0; index < badPages.length; index++) {
    await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
    await expect.poll(() => countCalls(page)).toBe(index + 3)
    await page.evaluate(({ index, value }) => window.__adminAuditFixture.reply(index + 2, value), { index, value: badPages[index] })
    await expect(page.locator('.aa-error')).toContainText('日志返回格式异常')
    await expect(page.locator('.aa-total')).toHaveText('共 120 条')
    await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  }
})

test('总数变化造成空页时如实提示，返回第一页而不是假装全库没有日志', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await complete(page, 2, { items: [], total: 5 })
  await expect(page.getByRole('heading', { name: '当前页没有记录', exact: true })).toBeVisible()
  await expect(page.locator('.aa-total')).toHaveText('共 5 条')
  await expect(page.locator('.aa-pagination')).toContainText('第 2 页已超出当前结果')
  await expect(page.getByRole('heading', { name: '没有匹配的操作记录' })).toHaveCount(0)
  await page.getByRole('button', { name: '返回第一页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(4)
  await complete(page, 3)
  await expect(page.locator('.aa-page-range')).toHaveText('显示第 1–50 条')
})

test('详情完整 ID/原始时间/嵌套零值与 JSON 保留，明确凭据隐藏且关闭恢复焦点', async ({ page }) => {
  const ctx = await loaded(page)
  const button = row(page, 120).getByRole('button', { name: '查看日志 #120 详情', exact: true })
  await button.click()
  const drawer = page.locator('.aa-detail-body')
  await expect(drawer).toContainText('sample-object-0000-12345678-90ab-cdef-1234-567890abcdef')
  await expect(drawer).toContainText('2026-12-04T15:59:59.999Z')
  await drawer.locator('summary').click()
  const text = await drawer.getByLabel('完整日志 JSON', { exact: true }).textContent()
  const value = JSON.parse(text!)
  expect(value.detail.nested.items).toEqual([0, false, null, '', { note: '保留未知扩展字段' }])
  expect(value.detail.revision).toBe(0)
  expect(value.detail.enabled).toBe(false)
  expect(value.detail.extra).toBeNull()
  expect(value.detail.empty).toBe('')
  expect(value.detail.apiKey).toBe('［凭据已隐藏］')
  expect(value.detail.headers.Authorization).toBe('［凭据已隐藏］')
  expect(value.detail.has_api_key).toBe(true)
  await expect(drawer).not.toContainText('fixture-key-never-display')
  await expect(drawer).not.toContainText('fixture-token-never-display')
  expect(await page.evaluate(() => window.__adminAuditFixture.entries[0].detail?.apiKey)).toBe('fixture-key-never-display')
  expect(await countCalls(page)).toBe(2)
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await expect(button).toBeFocused()
  expect(ctx.errors).toEqual([])
  expect(ctx.network).toEqual([])
})

test('详情展示为深复制快照，同一毫秒刷新和原响应变动不污染打开记录', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-04T08:00:00Z'))
  await loaded(page)
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await row(page, 120).getByRole('button').click()
  const drawer = page.locator('.aa-detail-body')
  await expect(drawer).toContainText('列表查询尚未成功')
  await page.evaluate(() => {
    const f = window.__adminAuditFixture
    const delivered = f.delivered[1] as AuditPage
    delivered.items[0].detail!.new_field = '刷新后的明细'
    delivered.items[0].actor_name = '刷新后的操作人'
    f.complete(2)
  })
  await expect(drawer).toContainText('列表已更新')
  await expect(drawer).not.toContainText('刷新后的明细')
  await expect(drawer).toContainText('林晓')
  await page.keyboard.press('Escape')
  await row(page, 120).getByRole('button').click()
  await expect(drawer).toContainText('刷新后的明细')
  await expect(drawer).toContainText('刷新后的操作人')
})

test('未知操作/非法时间/缺人和空明细不伪造，旧对象字段保留完整详情', async ({ page }) => {
  const ctx = await loaded(page)
  await expect(row(page, 119)).toContainText('constructor')
  await expect(row(page, 119)).toContainText('未记录操作人')
  await expect(row(page, 119)).toContainText('legacy-unknown-time')
  await expect(row(page, 119)).toContainText('future_entity')
  await expect(row(page, 119)).not.toContainText('系统')
  await row(page, 119).getByRole('button').click()
  await expect(page.locator('.aa-detail-body')).toContainText('明细为 null')
  await page.keyboard.press('Escape')
  await row(page, 118).getByRole('button').click()
  await expect(page.locator('.aa-detail-body')).toContainText('legacy-set-complete-id-1234567890')
  await expect(page.locator('.aa-detail-body')).toContainText('2026-12-04T13:59:59.000Z')
  await page.keyboard.press('Escape')
  await page.evaluate(() => {
    const entries = window.__adminAuditFixture.entries
    entries[3].detail = {}
    entries[4].detail = undefined
  })
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await complete(page, 2)
  await row(page, 117).getByRole('button').click()
  await expect(page.locator('.aa-detail-body')).toContainText('明细为空对象（{}）')
  await expect(page.locator('.aa-detail-body')).not.toContainText('未提供明细字段')
  await page.keyboard.press('Escape')
  await row(page, 116).getByRole('button').click()
  await expect(page.locator('.aa-detail-body')).toContainText('未提供明细字段')
  expect(ctx.errors).toEqual([])
})

test('明细与操作人恶意 HTML 只作文字，不插入标签、不执行脚本', async ({ page }) => {
  const ctx = await setup(page)
  await page.evaluate(() => {
    const f = window.__adminAuditFixture
    f.entries[0].detail!.description = '<img src=x onerror="window.__auditXss=true">'
    f.entries[0].actor_name = '<script>window.__auditXss=true</script>'
  })
  await complete(page, 0)
  await complete(page, 1)
  await row(page, 120).getByRole('button').click()
  const drawer = page.locator('.aa-detail-body')
  await expect(drawer).toContainText('<img src=x onerror="window.__auditXss=true">')
  await expect(drawer.locator('img, script')).toHaveCount(0)
  expect(await page.evaluate(() => window.__auditXss)).toBeUndefined()
  expect(ctx.errors).toEqual([])
  expect(ctx.network).toEqual([])
})

for (const scenario of [
  { label: '更换管理员', patch: { id: 'other-admin' }, allowed: true },
  { label: '变为普通成员', patch: { role: 'member' }, allowed: false },
  { label: '账号停用', patch: { disabled: true }, allowed: false },
  { label: '登出', patch: null, allowed: false },
]) {
  test(scenario.label + '同步清理日志和详情，在途旧读取不能回写', async ({ page }) => {
    const ctx = await loaded(page)
    await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
    await expect.poll(() => countCalls(page)).toBe(3)
    await row(page, 120).getByRole('button').click()
    await page.evaluate(patch => window.__adminAuditFixture.setUser(patch), scenario.patch)
    await expect(page.locator('.aa-detail-body')).toHaveCount(0)
    await expect(page.locator('.aa-table tbody tr')).toHaveCount(0)
    expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].signal?.aborted)).toBe(true)
    await complete(page, 2)
    await expect(page.locator('.aa-table tbody tr')).toHaveCount(0)
    if (scenario.allowed) {
      await expect.poll(() => countCalls(page)).toBe(5)
      await complete(page, 3)
      await complete(page, 4)
      await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
    } else {
      expect(await countCalls(page)).toBe(3)
      await expect(page.getByText('审计日志仅供管理员查看。', { exact: true })).toBeVisible()
    }
    expect(ctx.errors).toEqual([])
  })
}

test('同身份资料刷新不重读日志，不丢草稿条件或已打开快照', async ({ page }) => {
  await loaded(page)
  await page.getByLabel('对象 ID', { exact: true }).fill('draft-id')
  await row(page, 120).getByRole('button').click()
  await page.evaluate(() => window.__adminAuditFixture.setUser({ display_name: '更新资料但身份不变' }))
  expect(await countCalls(page)).toBe(2)
  await expect(page.locator('.aa-detail-body')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByLabel('对象 ID', { exact: true })).toHaveValue('draft-id')
})

test('服务端目录 403 即使身份未变也清除记录并取消在途日志，迟到不恢复', async ({ page }) => {
  const ctx = await setup(page)
  await complete(page, 1)
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await row(page, 120).getByRole('button').click()
  await page.evaluate(() => window.__adminAuditFixture.fail(0, 403))
  await expect(page.locator('.aa-error')).toContainText('无权读取审计日志')
  await expect(page.locator('.aa-detail-body')).toHaveCount(0)
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(0)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].signal?.aborted)).toBe(true)
  await complete(page, 2)
  await expect(page.locator('.aa-total')).toHaveText('数量待读取')
  expect(ctx.errors).toEqual([])
})

test('卸载撤销在途读取与详情，重新挂载只接收新实例响应', async ({ page }) => {
  const ctx = await loaded(page)
  await page.getByRole('button', { name: '刷新当前页', exact: true }).click()
  await expect.poll(() => countCalls(page)).toBe(3)
  await row(page, 120).getByRole('button').click()
  await page.evaluate(() => { window.__adminAuditFixture.state.mounted = false })
  await expect(page.getByText('审计组件已卸载', { exact: true })).toBeVisible()
  await expect(page.locator('.aa-detail-body')).toHaveCount(0)
  expect(await page.evaluate(() => window.__adminAuditFixture.calls[2].signal?.aborted)).toBe(true)
  await page.evaluate(() => { window.__adminAuditFixture.state.mounted = true })
  await expect.poll(() => countCalls(page)).toBe(5)
  await complete(page, 2, { items: [], total: 0 })
  await expect(page.locator('.aa-total')).toHaveText('数量待读取')
  await complete(page, 3)
  await complete(page, 4)
  await expect(page.locator('.aa-total')).toHaveText('共 120 条')
  expect(ctx.errors).toEqual([])
})

for (const query of ['role=member', 'disabled=1']) {
  test('无管理权限首次打开不读取任何日志或目录：' + query, async ({ page }) => {
    const ctx = await setup(page, query, false)
    expect(ctx.errors).toEqual([])
    expect(ctx.network).toEqual([])
  })
}

test('真实 HTTP 客户端仅 GET 既有端点，传递全部参数与取消信号，缺 items 不补空', async ({ page }) => {
  await loaded(page)
  await page.evaluate(() => { window.__adminAuditFixture.requests.length = 0 })
  const params = { from: '2026-12-03T00:00:00Z', to: '2026-12-05T00:00:00Z', action: 'profile_update',
    target_id: 'sample-object', offset: 50, limit: 50 }
  const result = await page.evaluate(params => window.__adminAuditFixture.rawRead('logs', params), params)
  expect(result).toMatchObject({ items: [], total: 40 })
  const actions = await page.evaluate(() => window.__adminAuditFixture.rawRead('actions'))
  expect(actions).toEqual(expect.arrayContaining([expect.objectContaining({ action: 'constructor', count: 1 })]))
  expect(await page.evaluate(() => window.__adminAuditFixture.requests)).toEqual([
    { path: '/api/admin/audit-logs', method: 'get', params, hasSignal: true },
    { path: '/api/admin/audit-actions', method: 'get', hasSignal: true },
  ])
  expect(await page.evaluate(() => window.__adminAuditFixture.rawRead('actions', {}, {}))).toBeUndefined()
})

/** 真实 alpha 背景合成，对正文/说明/错误/按钮逐项设 4.5:1 门禁。 */
async function expectContrast(locator: Locator) {
  const values = await locator.evaluateAll(elements => {
    const canvas = document.createElement('canvas')
    canvas.width = 1; canvas.height = 1
    const context = canvas.getContext('2d')!
    const color = (value: string) => { context.clearRect(0, 0, 1, 1); context.fillStyle = value; context.fillRect(0, 0, 1, 1); return [...context.getImageData(0, 0, 1, 1).data] }
    const blend = (front: number[], back: number[]) => back.map((value, index) => front[index] * front[3] / 255 + value * (1 - front[3] / 255))
    const luminance = (values: number[]) => values.slice(0, 3).map(value => {
      const channel = value / 255
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
    }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
    return elements.filter(element => element.getClientRects().length > 0 && !element.closest('button:disabled')).map(element => {
      const layers: number[][] = []
      for (let parent: Element | null = element; parent; parent = parent.parentElement) layers.push(color(getComputedStyle(parent).backgroundColor))
      let background = [255, 255, 255]
      layers.reverse().forEach(layer => { background = blend(layer, background) })
      const front = luminance(blend(color(getComputedStyle(element).color), background))
      const back = luminance(background)
      return { text: element.textContent?.slice(0, 30), ratio: (Math.max(front, back) + 0.05) / (Math.min(front, back) + 0.05) }
    })
  })
  expect(values.length).toBeGreaterThan(0)
  expect(values.filter(value => value.ratio < 4.5)).toEqual([])
}

for (const theme of ['light', 'dark']) for (const width of [1440, 1280, 390]) {
  test('审计日志 ' + theme + ' ' + width + 'px 正文 16px、主题对比度、手机卡片与内部滚动', async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 })
    const ctx = await loaded(page, 'theme=' + theme + '&long=1')
    await page.getByLabel('对象 ID', { exact: true }).fill('layout-failed-query')
    await page.getByRole('button', { name: '查询', exact: true }).click()
    await expect.poll(() => countCalls(page)).toBe(3)
    await page.evaluate(() => window.__adminAuditFixture.fail(2))
    for (const selector of ['.aa-head p', '.aa-field input', '.aa-page .n-button', '.aa-applied', '.aa-error p']) {
      expect(await page.locator(selector).first().evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    }
    await expectContrast(page.locator('.aa-head p, .aa-readonly, .aa-section-head > span, .aa-applied, .aa-result-meta span, .aa-secondary, .aa-error strong, .aa-error p, .aa-query-button, .aa-detail-button'))
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
    expect(await page.locator('.aa-page').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    let button: Locator
    if (width === 390) {
      await expect(page.locator('.aa-table-scroll')).toBeHidden()
      await expect(page.locator('.aa-log-cards > li')).toHaveCount(50)
      const card = page.locator('.aa-log-cards > li').first()
      for (const text of ['时间', '操作人', '对象', '来源 IP']) await expect(card).toContainText(text)
      expect(await page.locator('.aa-card-scroll').evaluate(element => {
        element.scrollTop = 300
        return element.scrollHeight > element.clientHeight && element.scrollTop > 0
      })).toBe(true)
      button = card.getByRole('button')
    } else {
      await expect(row(page, 120)).toBeVisible()
      for (const selector of ['.aa-table th', '.aa-table td', '.aa-ip code']) {
        expect(await page.locator(selector).first().evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
      }
      expect(await page.locator('.aa-table-scroll').evaluate(element => {
        element.scrollTop = 300
        const top = element.getBoundingClientRect().top
        const headerTop = element.querySelector('th')!.getBoundingClientRect().top
        return element.scrollHeight > element.clientHeight && element.scrollTop > 0 && Math.abs(headerTop - top) < 3
      })).toBe(true)
      if (width === 1280) {
        expect(await page.locator('.aa-table-scroll').evaluate(element => {
          element.scrollLeft = 300
          return element.scrollWidth > element.clientWidth && element.scrollLeft > 0
        })).toBe(true)
      }
      button = row(page, 120).getByRole('button')
    }
    await button.click()
    const drawer = page.locator('.aa-detail-body')
    await expect(drawer).toBeVisible()
    await drawer.locator('summary').click()
    const pre = drawer.getByLabel('完整日志 JSON', { exact: true })
    expect(await pre.evaluate(element => {
      element.scrollLeft = 300; element.scrollTop = 100
      return element.scrollWidth > element.clientWidth && element.scrollLeft > 0 && element.scrollTop > 0
    })).toBe(true)
    expect(await pre.evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    expect(await drawer.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    expect(await page.locator('.n-drawer').evaluate(element => element.getBoundingClientRect().width <= innerWidth + 1)).toBe(true)
    await expectContrast(drawer.locator('p, dt, dd, pre, code, summary'))
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
    await page.keyboard.press('Escape')
    await expect(drawer).toHaveCount(0)
    // 换页后的桌面/手机记录区都回到顶部；未提交失败草稿不混入分页条件。
    const scroll = page.locator(width === 390 ? '.aa-card-scroll' : '.aa-table-scroll')
    await scroll.evaluate(element => { element.scrollTop = 300 })
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    await expect.poll(() => countCalls(page)).toBe(4)
    await complete(page, 3)
    await expect(page.locator('.aa-table tbody tr').first()).toHaveAttribute('data-audit-id', '70')
    await expect.poll(() => scroll.evaluate(element => element.scrollTop)).toBe(0)
    expect(ctx.errors).toEqual([])
    expect(ctx.network).toEqual([])
  })
}
