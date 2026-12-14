import { expect, test, type Page } from '@playwright/test'
import type { CasegenMetrics } from '../../src/api/types'

/** 真实壳层与页面使用可控内存承诺，统计样例不是供应商或生产质量证据。 */
interface QualityFixture {
  state: { autoComplete: boolean; mounted: boolean }
  calls: Array<{ days: number }>
  requests: Array<{ method: string; pathname: string }>
  sample: (days: number) => CasegenMetrics
  complete: (index: number, overrides?: Partial<CasegenMetrics>) => void
  fail: (index: number, message?: string) => void
  navigate: (path: string) => Promise<unknown>
  route: () => { path: string; query: Record<string, string> }
  setTheme: (value: string) => void
}

declare global { interface Window { __casegenQualityFixture: QualityFixture } }

/** 拒绝任何实际 API 资源请求，首次响应由测试明确完成。 */
async function setup(page: Page, query = '') {
  const errors: string[] = []
  const requests: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  // 只拦真正的业务路径，不能误拦 Vite 的 /src/api/ 模块加载。
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => { requests.push(route.request().url()); return route.abort() })
  await page.goto(`/tests/case-quality-fixture.html?auto=0&${query}`)
  await expect(page.getByRole('heading', { name: '用例质量看板', exact: true })).toBeVisible()
  await expect.poll(() => page.evaluate(() => window.__casegenQualityFixture.calls.length)).toBe(1)
  return { errors, requests }
}

/** 等待承诺与 Vue 更新完成，不能在点击返回后立即读取未更新的状态。 */
async function complete(page: Page, index = 0, overrides: Partial<CasegenMetrics> = {}) {
  await page.evaluate(({ index, overrides }) => window.__casegenQualityFixture.complete(index, overrides), { index, overrides })
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
}

test('生成概览、历史参考与统计范围分层，缺模型不猜测', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.getByText('正在汇总质量数据…', { exact: true })).toBeVisible()
  await complete(page)
  await expect(page.locator('.metric-card')).toHaveCount(4)
  await expect(page.getByRole('heading', { name: '历史评审参考' })).toBeVisible()
  await expect(page.getByText('非当前版本门禁', { exact: true })).toBeVisible()
  await expect(page.locator('.scope-note')).toContainText('不含用例页直接生成、导入和手工新建')
  await expect(page.locator('.review-note')).toContainText('未核对当前修订')
  await expect(page.locator('.success-summary')).toContainText('4 成功 / 24 全部样本')
  await expect(page.locator('.model-profile').last()).toHaveText('未记录协议档')
  await expect(page.getByText(/目标上限合计/)).toHaveCount(0)
  await page.locator('.scope-details summary').click()
  await expect(page.locator('.scope-body')).toContainText('不是当天实际入库活动')
  expect(ctx.requests).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('已通过状态包含直接入库，不能作为人工评审通过数', async ({ page }) => {
  await setup(page)
  await complete(page, 0, { review_approved: 4 })
  await expect(page.locator('.human-review')).toContainText('当前状态为已通过的集合')
  await expect(page.locator('.human-review')).toContainText('4')
  await expect(page.locator('.review-note')).toContainText('含直接入库')
  await expect(page.locator('.review-note')).toContainText('不能用于推断人工评审通过数或独立复核率')
  await expect(page.getByText('人工评审通过用例集', { exact: true })).toHaveCount(0)
})

test('空时间窗引导到智能体，不展示虚构零分或保证直接生成会计入', async ({ page }) => {
  const ctx = await setup(page, 'sample=empty')
  await complete(page)
  await expect(page.getByRole('heading', { name: '当前时间范围内没有用例生成任务' })).toBeVisible()
  await expect(page.locator('.metric-card')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '前往智能体', exact: true })).toHaveAttribute('href', '/agent')
  await expect(page.getByRole('link', { name: '查看生成记录', exact: true })).toHaveAttribute('href', '/cases?view=records')
  await expect(page.getByText('用例页直接生成不会计入此看板', { exact: false })).toBeVisible()
  expect(ctx.requests).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('缺历史评分、耗时和零分母分别显示占位，真实零分保留', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.avg_ai_score = null; sample.ai_scored_runs = 0
    sample.total_generated = 0; sample.total_confirmed = 0; sample.adoption_rate = 0
    sample.recent.forEach(run => { run.ai_score = null; run.duration_ms = null; run.generated_count = 0; run.confirmed_count = 0; run.adoption_rate = 0 })
    fixture.complete(0, sample)
  })
  await expect(page.locator('.review-score-value')).toHaveText('—')
  await expect(page.locator('[data-metric="adoption"] .metric-value')).toHaveText('—')
  await expect(page.locator('[data-metric="adoption"] .metric-hint')).toHaveText('没有生成量，无法计算比值')
  await expect(page.locator('.records-table tbody tr').first().locator('td').nth(5)).toHaveText('—')
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await complete(page, 1, { avg_ai_score: 0, ai_scored_runs: 1 })
  await expect(page.locator('.review-score-value')).toHaveText('0.0 / 100')
})

test('超过上限的样本和最多 50 条局部记录都有明确说明', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.recent = Array.from({ length: 50 }, (_, index) => ({ ...sample.recent[index % sample.recent.length], task_id: `sample-task-${index}` }))
    fixture.complete(0, { ...sample, truncated: true, matched_runs: 1200, sample_limit: 1000, total_runs: 1000 })
  })
  await expect(page.locator('.notice-warning')).toContainText('1,200 次运行')
  await expect(page.locator('.notice-warning')).toContainText('最近 1,000 次')
  await expect(page.locator('.notice-warning')).toContainText('比例分母不是全量')
  await expect(page.locator('.records-table tbody tr')).toHaveCount(50)
  await expect(page.locator('.filter-scope')).toContainText('最近 50 条（最多 50 条），不影响上方汇总')
  await page.getByRole('searchbox', { name: '搜索最近运行' }).fill('sample-task-49')
  await expect(page.locator('.records-table tbody tr')).toHaveCount(1)
  await expect(page.locator('[data-metric="runs"] .metric-value')).toHaveText('1,000')
})

test('配对趋势不把确认裁到生成量，零值没有假活动柱', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.series.forEach(point => { point.generated = 0; point.confirmed = 0; point.runs = 0 })
    Object.assign(sample.series[29], { generated: 10, confirmed: 30, runs: 1 })
    fixture.complete(0, { ...sample, total_generated: 10, total_confirmed: 30, adoption_rate: 3 })
  })
  await expect(page.locator('[data-metric="adoption"] .metric-value')).toHaveText('300.0%')
  const heights = await page.locator('.trend-day').last().evaluate(element => ({
    generated: element.querySelector('.bar-generated')!.getBoundingClientRect().height,
    confirmed: element.querySelector('.bar-confirmed')!.getBoundingClientRect().height,
  }))
  expect(heights.confirmed).toBeGreaterThan(170)
  expect(heights.confirmed / heights.generated).toBeCloseTo(3, 1)
  expect(await page.locator('.trend-day').first().locator('.trend-bar').evaluateAll(elements => elements.every(element => element.getBoundingClientRect().height === 0))).toBe(true)
  await expect(page.locator('.trend-selection')).toContainText('确认 30 条')
})

test('90 天完整保留，单 Tab 入口可用方向键/Home/End 查看零点', async ({ page }) => {
  const ctx = await setup(page)
  await complete(page)
  await page.getByRole('button', { name: '90 天', exact: true }).click()
  await complete(page, 1)
  await expect(page.locator('.trend-day')).toHaveCount(90)
  await expect(page.locator('.trend-day[tabindex="0"]')).toHaveCount(1)
  await page.locator('.trend-day').last().focus()
  await page.keyboard.press('Home')
  const first = await page.locator('.trend-day').first().getAttribute('data-trend-day')
  await expect(page.locator('.trend-selection strong')).toHaveText(first!)
  await expect(page.locator('.trend-selection')).toContainText('生成 0 条')
  await page.keyboard.press('End')
  await expect(page.locator('.trend-day').last()).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await expect(page.locator('.trend-day').nth(88)).toBeFocused()
  const selected = await page.locator('.trend-selection strong').innerText()
  await page.getByRole('searchbox', { name: '搜索最近运行' }).fill('支付')
  await page.keyboard.press('Home')
  await expect(page.locator('.trend-selection strong')).toHaveText(selected)
  expect(ctx.requests).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('只有零数量的运行仍保留完整日期和运行事实', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.series.forEach(point => { point.generated = 0; point.confirmed = 0 })
    fixture.complete(0, { ...sample, total_generated: 0, total_confirmed: 0, adoption_rate: 0 })
  })
  await expect(page.getByText('尚无生成或确认数量', { exact: false })).toBeVisible()
  await expect(page.locator('.trend-day')).toHaveCount(30)
  await expect(page.locator('.trend-selection')).toContainText('2 次运行')
})

test('搜索和状态筛选只影响最近记录，无匹配可清除', async ({ page }) => {
  await setup(page)
  await complete(page)
  const original = await page.locator('.kpi-grid').textContent()
  await page.getByRole('searchbox', { name: '搜索最近运行' }).fill('DEMO-CUSTOM-MODEL')
  await page.getByRole('combobox', { name: '最近运行状态' }).selectOption('awaiting_case_confirm')
  await expect(page.locator('.records-table tbody tr')).toHaveCount(4)
  await expect(page.locator('.kpi-grid')).toHaveText(original!)
  expect(await page.evaluate(() => window.__casegenQualityFixture.calls.length)).toBe(1)
  await page.getByRole('searchbox', { name: '搜索最近运行' }).fill('不存在的记录')
  await expect(page.getByText('没有匹配的最近运行', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '清除筛选条件', exact: true }).click()
  await expect(page.locator('.records-table tbody tr')).toHaveCount(24)
})

test('失败且无集合的运行可直达记录，ID 查询由路由编码而不是拼接', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.recent = [{ ...sample.recent.find(run => run.status === 'failed')!, task_id: 'task/测试&query=?' }]
    fixture.complete(0, sample)
  })
  await page.locator('.run-link').click()
  await expect.poll(() => page.evaluate(() => window.__casegenQualityFixture.route())).toEqual({ path: '/cases', query: { view: 'records', record_task_id: 'task/测试&query=?' } })
})

test('用例集和全部记录使用独立入口，不误触发任务集合定位', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => {
    const fixture = window.__casegenQualityFixture
    const sample = fixture.sample(30)
    sample.recent = [{ ...sample.recent[0], case_set_id: 'set/测试&query=?' }]
    fixture.complete(0, sample)
  })
  await page.getByRole('link', { name: '查看用例', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__casegenQualityFixture.route())).toEqual({ path: '/cases', query: { set_id: 'set/测试&query=?' } })
  await page.evaluate(() => window.__casegenQualityFixture.navigate('/case-quality'))
  await complete(page, 1)
  await page.getByRole('link', { name: '全部生成记录', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__casegenQualityFixture.route())).toEqual({ path: '/cases', query: { view: 'records' } })
})

for (const stale of ['success', 'failure']) {
  test(`连续切换范围只接纳最后响应，旧${stale}不能覆盖新快照`, async ({ page }) => {
    const ctx = await setup(page)
    await page.getByRole('button', { name: '7 天', exact: true }).click()
    await page.getByRole('button', { name: '90 天', exact: true }).click()
    expect(await page.evaluate(() => window.__casegenQualityFixture.calls.map(call => call.days))).toEqual([30, 7, 90])
    await complete(page, 2, { total_generated: 900 })
    if (stale === 'success') await complete(page, 0, { total_generated: 300 })
    else await page.evaluate(() => window.__casegenQualityFixture.fail(0, '旧范围错误'))
    await complete(page, 1, { total_generated: 70 })
    await expect(page.locator('.snapshot-meta')).toContainText('最近 90 天')
    await expect(page.locator('[data-metric="generated"] .metric-value')).toHaveText('900')
    await expect(page.locator('.notice-error')).toHaveCount(0)
    await expect(page.getByRole('button', { name: '刷新', exact: true })).toBeEnabled()
    expect(ctx.errors).toEqual([])
  })
}

test('新区间加载和失败保留明确标记的旧快照，重试成功后更新', async ({ page }) => {
  await setup(page)
  await complete(page)
  await page.getByRole('button', { name: '7 天', exact: true }).click()
  await page.getByRole('button', { name: '90 天', exact: true }).click()
  await complete(page, 1, { total_generated: 70 })
  await expect(page.locator('.notice-loading')).toContainText('加载最近 90 天')
  await expect(page.locator('.snapshot-meta')).toContainText('最近 30 天')
  await expect(page.getByRole('button', { name: '刷新中…', exact: true })).toBeDisabled()
  await page.evaluate(() => window.__casegenQualityFixture.fail(2, '当前范围聚合失败'))
  await expect(page.locator('.notice-error')).toContainText('下方保留最近 30 天的旧快照')
  await expect(page.locator('.metric-card')).toHaveCount(4)
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await complete(page, 3)
  await expect(page.locator('.snapshot-meta')).toContainText('最近 90 天')
  await expect(page.locator('.notice-error')).toHaveCount(0)
})

test('首次失败显示错误而不是无数据，可重试', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => window.__casegenQualityFixture.fail(0, '聚合服务不可用'))
  await expect(page.locator('.notice-error')).toContainText('聚合服务不可用')
  await expect(page.getByRole('heading', { name: '当前时间范围内没有用例生成任务' })).toHaveCount(0)
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await complete(page, 1)
  await expect(page.locator('.metric-card')).toHaveCount(4)
})

test('刷新快速连点仅发一次请求，相同时间范围不重复加载', async ({ page }) => {
  await setup(page)
  await complete(page)
  await page.getByRole('button', { name: '30 天', exact: true }).click()
  expect(await page.evaluate(() => window.__casegenQualityFixture.calls.length)).toBe(1)
  await page.getByRole('button', { name: '刷新', exact: true }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); button.click() })
  expect(await page.evaluate(() => window.__casegenQualityFixture.calls.length)).toBe(2)
  await complete(page, 1)
})

for (const outcome of ['success', 'failure']) {
  test(`卸载后旧${outcome}和收尾失效，新实例不出现旧结果`, async ({ page }) => {
    const ctx = await setup(page)
    await page.evaluate(() => { window.__casegenQualityFixture.state.mounted = false })
    await expect(page.getByText('质量组件已卸载', { exact: true })).toBeVisible()
    if (outcome === 'success') await complete(page, 0, { total_generated: 999 })
    else await page.evaluate(() => window.__casegenQualityFixture.fail(0, '卸载实例的错误'))
    await page.evaluate(() => { window.__casegenQualityFixture.state.mounted = true })
    await expect(page.getByText('正在汇总质量数据…', { exact: true })).toBeVisible()
    await complete(page, 1)
    await expect(page.locator('[data-metric="generated"] .metric-value')).toHaveText('276')
    await expect(page.getByText('卸载实例的错误', { exact: true })).toHaveCount(0)
    expect(ctx.errors).toEqual([])
  })
}

for (const theme of ['light', 'dark']) for (const width of [1440, 1280, 390]) {
  test(`质量看板 ${theme} ${width}px 保持正文与控件字号、对比度和内部滚动`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 })
    const ctx = await setup(page, `theme=${theme}`)
    await page.evaluate(() => {
      const fixture = window.__casegenQualityFixture
      const sample = fixture.sample(30)
      sample.by_model[0].model_name = '长模型名称/'.repeat(30)
      sample.by_model[0].profile_id = 'protocol-profile-'.repeat(15)
      sample.recent[0].name = '支付流程与权限测试/'.repeat(25)
      sample.modules = Array.from({ length: 20 }, (_, index) => ({ module: `模块 ${index + 1}：支付、退款、权限分支`, case_count: 20 - index }))
      fixture.complete(0, sample)
    })
    await expect(page.locator('.metric-card')).toHaveCount(4)
    for (const selector of ['.page-sub', '.review-note', '.run-link', '.model-name', '.module-name', '.record-filters input', '.record-filters select', '.records-table td']) {
      expect(await page.locator(selector).first().evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    }
    // CSS 的半透明语义底色按真实祖先背景逐层合成，避免只检令牌名或忽略 alpha。
    const contrasts = await page.locator('.review-note, .run-link, .status-pill').evaluateAll(elements => {
      const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1
      const context = canvas.getContext('2d')!
      const color = (value: string) => { context.clearRect(0, 0, 1, 1); context.fillStyle = value; context.fillRect(0, 0, 1, 1); return [...context.getImageData(0, 0, 1, 1).data] }
      const luminance = (values: number[]) => values.slice(0, 3).map(value => { const channel = value / 255; return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4 }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
      return elements.map(element => {
        const layers: number[][] = []
        for (let parent: Element | null = element; parent; parent = parent.parentElement) layers.push(color(getComputedStyle(parent).backgroundColor))
        let background = [255, 255, 255]
        layers.reverse().forEach(layer => { const alpha = layer[3] / 255; background = background.map((value, index) => layer[index] * alpha + value * (1 - alpha)) })
        const front = luminance(color(getComputedStyle(element).color)); const back = luminance(background)
        return (Math.max(front, back) + 0.05) / (Math.min(front, back) + 0.05)
      })
    })
    expect(Math.min(...contrasts)).toBeGreaterThanOrEqual(4.5)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(await page.locator('.quality-page').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    await expect(page.locator('.trend-day')).toHaveCount(30)
    expect(await page.locator('.trend-date.date-visible').last().evaluate(element => getComputedStyle(element).visibility)).toBe('visible')
    expect(await page.locator('.records-scroll').evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
    expect(await page.locator('.module-list').evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true)
    expect(ctx.requests).toEqual([])
    expect(ctx.errors).toEqual([])
  })
}
