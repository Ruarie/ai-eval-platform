import { expect, test, type Page } from '@playwright/test'

/** 夹具只暴露浏览器内存状态和可控承诺，不在测试中回填业务接口。 */
interface CaseReviewFixture {
  state: { show: boolean; setId: string; setRevision: number; caseCount: number;
    hasUnsavedChanges: boolean; busy: boolean; mounted: boolean; autoComplete: boolean }
  calls: Array<{ id: string; revision: number; caseCount: number; sourceBaselineId?: string }>
  complete: (index: number, overrides?: Record<string, unknown>) => void
  fail: (index: number, message?: string) => void
}

declare global {
  interface Window { __caseReviewFixture: CaseReviewFixture }
}

/** 只挂真实组件，所有异步结果来自浏览器内存，不访问生产或真实模型。 */
async function setup(page: Page) {
  const errors: string[] = []
  const requests: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => { requests.push(route.request().url()); return route.abort() })
  await page.goto('/tests/case-review-fixture.html')
  await expect(page.getByRole('button', { name: '打开用例集 A 评审' })).toBeVisible()
  await page.evaluate(() => { window.__caseReviewFixture.state.autoComplete = false })
  return { errors, requests }
}

async function open(page: Page, id = 'a', count = 1) {
  await page.getByRole('button', { name: `打开用例集 ${id.toUpperCase()} 评审` }).click()
  await page.getByRole('button', { name: '开始评审', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(count)
}

test('打开不调用模型，可先选择本人可读的已确认需求基线', async ({ page }) => {
  await setup(page)
  await page.route('**/api/requirement-baselines', route => route.fulfill({ json: [
    { id: 'baseline', name: '登录需求', status: 'confirmed', revision: 2, requirement_count: 3 },
    { id: 'draft', name: '未校对草稿', status: 'draft', revision: 1, requirement_count: 1 },
  ] }))
  await page.getByRole('button', { name: '打开用例集 A 评审' }).click()
  await page.getByRole('button', { name: '查找已确认基线' }).click()
  const source = page.getByLabel('评审来源')
  await expect(source.locator('option[value="baseline"]')).toHaveText('登录需求 · v2')
  await expect(source.locator('option[value="draft"]')).toHaveCount(0)
  expect(await page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(0)
  await source.selectOption('baseline')
  await page.getByRole('button', { name: '开始评审', exact: true }).click()
  expect(await page.evaluate(() => window.__caseReviewFixture.calls[0]?.sourceBaselineId)).toBe('baseline')
  await complete(page, 0, { source_kind: 'baseline' })
  await expect(page.getByText('本次使用已确认需求基线')).toBeVisible()
})

async function complete(page: Page, index = 0, overrides: Record<string, unknown> = {}) {
  await page.evaluate(({ index, overrides }) => { window.__caseReviewFixture.complete(index, overrides) }, { index, overrides })
  // 给承诺回调和 Vue 渲染各自推进一帧，避免立即断言误读未更新的 DOM。
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
}

async function close(page: Page) {
  await page.locator('.n-drawer').getByRole('button', { name: 'close', exact: true }).click()
  await expect(page.locator('.n-drawer')).toBeHidden()
}

test('展示当前评审的修订、条数和证据边界', async ({ page }) => {
  const ctx = await setup(page)
  await open(page)
  await complete(page)
  await expect(page.getByText('评审修订 r3 · 当前 r3', { exact: true })).toBeVisible()
  await expect(page.getByText('评审 2 条用例', { exact: false })).toBeVisible()
  await expect(page.getByText('AI 评分不代表用例已执行或业务正确', { exact: false })).toBeVisible()
  expect(ctx.requests).toEqual([])
  expect(ctx.errors).toEqual([])
})

for (const outcome of ['success', 'failure']) {
  test(`切换用例集后，A 的迟到${outcome}不能覆盖 B`, async ({ page }) => {
    const ctx = await setup(page)
    await open(page)
    await close(page)
    await open(page, 'b', 2)
    await complete(page, 1, { summary: 'B 的当前结果' })
    await expect(page.getByText('B 的当前结果', { exact: true })).toBeVisible()
    if (outcome === 'success') await complete(page, 0, { summary: 'A 的迟到结果' })
    else {
      await page.evaluate(() => { window.__caseReviewFixture.fail(0, 'A 的迟到错误') })
      await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
    }
    await expect(page.getByText('B 的当前结果', { exact: true })).toBeVisible()
    await expect(page.getByText(/A 的迟到/)).toHaveCount(0)
    expect(ctx.errors).toEqual([])
  })
}

test('同一用例集关闭重开，旧响应和 finally 不干扰当前等待', async ({ page }) => {
  await setup(page)
  await open(page)
  await close(page)
  await open(page, 'a', 2)
  await complete(page, 0, { summary: '旧打开的结果' })
  await expect(page.getByText(/正在评审/)).toBeVisible()
  await expect(page.getByText('旧打开的结果', { exact: true })).toHaveCount(0)
  await complete(page, 1, { summary: '新打开的结果' })
  await expect(page.getByText('新打开的结果', { exact: true })).toBeVisible()
})

test('快速连点重新评审只发起一次调用', async ({ page }) => {
  await setup(page)
  await open(page)
  await complete(page)
  await page.getByRole('button', { name: '重新评审', exact: true }).evaluate((button: HTMLButtonElement) => {
    button.click(); button.click(); button.click()
  })
  await expect(page.getByText(/正在评审/)).toBeVisible()
  expect(await page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(2)
})

for (const reason of ['hasUnsavedChanges', 'busy'] as const) {
  test(`${reason} 时不评审服务器旧稿，解除后等待人工开始`, async ({ page }) => {
    await setup(page)
    await page.evaluate(reason => { window.__caseReviewFixture.state[reason] = true }, reason)
    await page.getByRole('button', { name: '打开用例集 A 评审' }).click()
    await expect(page.getByText(reason === 'busy' ? '正在加载、保存或确认用例，请完成后再评审。' : '有未保存的修改，请先保存后再评审。', { exact: true })).toBeVisible()
    expect(await page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(0)
    await page.evaluate(reason => { window.__caseReviewFixture.state[reason] = false }, reason)
    await expect(page.getByRole('button', { name: '开始评审', exact: true })).toBeEnabled()
    expect(await page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(0)
    await page.getByRole('button', { name: '开始评审', exact: true }).click()
    await expect.poll(() => page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(1)
  })
}

test('评审完成后修订变化，只显示历史结论且不自动重评', async ({ page }) => {
  await setup(page)
  await open(page)
  await complete(page)
  await page.evaluate(() => { window.__caseReviewFixture.state.setRevision = 4 })
  await expect(page.getByText('评审已过期，请对当前修订重新评审。', { exact: true })).toBeVisible()
  await expect(page.getByText('历史结论：通过', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.__caseReviewFixture.calls.length)).toBe(1)
})

test('条数不一致或未知修订不冒充当前通过', async ({ page }) => {
  await setup(page)
  await open(page)
  await complete(page, 0, { case_count: 1 })
  await expect(page.getByText('评审未覆盖当前全部用例（评审 1 条，当前 2 条），请重新评审。', { exact: true })).toBeVisible()
  await expect(page.getByText('历史结论：通过', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '重新评审', exact: true }).click()
  await complete(page, 1, { revision: undefined })
  await expect(page.getByText('评审缺少有效修订信息，请重新评审。', { exact: true })).toBeVisible()
})

test('在途编辑的结果保留为已保存版本，不批准未保存修改', async ({ page }) => {
  await setup(page)
  await open(page)
  await page.evaluate(() => { window.__caseReviewFixture.state.hasUnsavedChanges = true })
  await complete(page)
  await expect(page.getByText('有未保存的修改，请先保存后再评审。', { exact: true })).toBeVisible()
  await expect(page.getByText('历史结论：通过', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '重新评审', exact: true })).toBeDisabled()
})

test('组件卸载使在途响应失效，新实例不显示旧结果', async ({ page }) => {
  const ctx = await setup(page)
  await open(page)
  await page.evaluate(() => { window.__caseReviewFixture.state.mounted = false })
  await expect(page.locator('.n-drawer')).toBeHidden()
  await complete(page, 0, { summary: '已卸载实例的结果' })
  await page.evaluate(() => { const state = window.__caseReviewFixture.state; state.show = false; state.mounted = true })
  await open(page, 'b', 2)
  await complete(page, 1, { summary: '新实例的结果' })
  await expect(page.getByText('新实例的结果', { exact: true })).toBeVisible()
  await expect(page.getByText('已卸载实例的结果', { exact: true })).toHaveCount(0)
  expect(ctx.errors).toEqual([])
})

test('失败文案按统一结构显示，缺维度不显示虚构零分', async ({ page }) => {
  await setup(page)
  await open(page)
  await page.evaluate(() => { window.__caseReviewFixture.fail(0, '当前评审超时') })
  await expect(page.getByText('当前评审超时', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await complete(page, 1, { dimensions: {} })
  await expect(page.locator('[data-dimension="coverage"] .dim-score')).toHaveText('—')
  await expect(page.locator('[data-dimension="coverage"] .dim-bar')).toHaveCount(0)
})

for (const dark of [false, true]) for (const width of [1440, 390]) {
  test(`评审抽屉 ${dark ? '深色' : '浅色'} ${width}px 可读且无横向溢出`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await setup(page)
    if (dark) await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
    await open(page)
    await complete(page, 0, { summary: '超长业务字段'.repeat(60), revision: 2 })
    await expect(page.getByText('历史结论：通过', { exact: true })).toBeVisible()
    expect(await page.locator('.review-summary').evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    const contrast = await page.locator('.issue-fix').evaluate(element => {
      // 按实际渲染文字与最近不透明背景计算 WCAG 对比度，不只检查颜色令牌名。
      const rgb = (value: string) => (value.match(/[\d.]+/g) || []).slice(0, 3).map(Number)
      const luminance = (values: number[]) => values.map(value => {
        const channel = value / 255
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
      }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
      let background = 'rgb(255, 255, 255)'
      for (let parent: Element | null = element; parent; parent = parent.parentElement) {
        const color = getComputedStyle(parent).backgroundColor
        if (color !== 'transparent' && !color.endsWith(', 0)')) { background = color; break }
      }
      const foreground = luminance(rgb(getComputedStyle(element).color))
      const back = luminance(rgb(background))
      return (Math.max(foreground, back) + 0.05) / (Math.min(foreground, back) + 0.05)
    })
    expect(contrast).toBeGreaterThanOrEqual(4.5)
    expect(await page.locator('.n-drawer-body-content-wrapper').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  })
}
