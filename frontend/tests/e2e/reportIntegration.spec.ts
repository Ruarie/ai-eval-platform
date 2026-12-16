import { expect, test, type Page, type Route } from '@playwright/test'
import { readFile } from 'node:fs/promises'

/** 使用真实页面和 HTTP 层验证列表导航及迟到详情响应。 */
async function setup(page: Page) {
  const reports = Array.from({ length: 21 }, (_, i) => ({
    id: `report-${i + 1}`, title: `报告 ${i + 1}`, task_id: `task-${i + 1}`,
    kind: 'benchmark', created_at: new Date(Date.UTC(2026, 8, 28, 0, 0, 21 - i)).toISOString(),
  }))
  const listRequests: number[] = []
  let holdFirstDetail = false
  let heldDetail: Route | null = null
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\/reports(?:\/|\?|$)/, async route => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/reports') {
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 20)
      listRequests.push(offset)
      const filtered = reports.filter(item => (!url.searchParams.get('kind') || item.kind === url.searchParams.get('kind'))
        && (!url.searchParams.get('task_id') || item.task_id === url.searchParams.get('task_id')))
      return route.fulfill({ json: { items: filtered.slice(offset, offset + limit), total: filtered.length } })
    }
    const id = url.pathname.split('/')[3]
    if (holdFirstDetail && id === 'report-1') {
      heldDetail = route
      return
    }
    return route.fulfill({ json: { ...reports.find(item => item.id === id), scores: [], sample_items: [] } })
  })
  await page.goto('/tests/report-integration-fixture.html')
  await expect(page.getByText('共 21 份报告')).toBeVisible()
  return { listRequests, holdFirstDetail: () => { holdFirstDetail = true }, heldDetail: () => heldDetail,
    releaseDetail: async () => {
      if (heldDetail) await heldDetail.fulfill({ json: { ...reports[0], scores: [], sample_items: [] } })
    },
  }
}

/** 读取真实图表实例配置，检查画布字号、主题和缺失值而非只看容器。 */
async function chartOptions(page: Page, selector: string) {
  return page.evaluate(async (target) => {
    const modulePath = '/src/components/charts/echarts.ts'
    const { echarts } = await import(/* @vite-ignore */ modulePath)
    const element = document.querySelector(target) as HTMLElement
    const option = echarts.getInstanceByDom(element).getOption()
    return { legend: option.legend?.[0]?.textStyle, radar: option.radar?.[0], xAxis: option.xAxis?.[0],
      errorData: option.series?.[2]?.data, errorMax: option.yAxis?.[2]?.max ?? null }
  }, selector)
}

test('历史报告列表读取真实分页接口并可进入详情', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.locator('.report-list-item')).toHaveCount(20)
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.locator('.report-list-item')).toHaveCount(1)
  expect(ctx.listRequests).toEqual([0, 20])
  await page.getByRole('link', { name: /报告 21/ }).click()
  await expect(page.getByText('报告 ID: report-21', { exact: false })).toBeVisible()
})

test('报告 ID 编码后拼入路径，不能穿越到其他 API', async ({ page }) => {
  await setup(page)
  const requested: string[] = []
  page.on('request', request => {
    const pathname = new URL(request.url()).pathname
    if (pathname.startsWith('/api/')) requested.push(pathname)
  })
  await page.evaluate(async () => {
    const { api } = await import('/src/api/http.ts')
    await api.reports.get('../admin')
  })
  expect(requested.some(pathname => pathname.startsWith('/api/admin'))).toBe(false)
  expect(requested.some(pathname => pathname.startsWith('/api/reports/'))).toBe(true)
})

test('报告筛选按服务端实际类型与任务 ID 查询，历史只读与详情返回入口清晰', async ({ page }) => {
  await setup(page)
  await page.getByLabel('报告类型').selectOption('benchmark')
  await page.getByLabel('任务 ID').fill('task-2')
  const response = page.waitForResponse(response => new URL(response.url()).pathname === '/api/reports'
    && new URL(response.url()).searchParams.get('task_id') === 'task-2')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  const params = new URL((await response).url()).searchParams
  expect(params.get('kind')).toBe('benchmark')
  expect(params.get('offset')).toBe('0')
  await expect(page.getByText('共 1 份报告 · 每页 20 份')).toBeVisible()
  await expect(page.getByText('历史只读')).toHaveCount(1)
  await page.getByRole('link', { name: /报告 2/ }).click()
  await expect(page.getByRole('link', { name: '← 返回报告列表' })).toBeVisible()
  await expect(page.getByText('报告 ID: report-2', { exact: false })).toBeVisible()
  await expect(page.getByText('部分指标缺失')).toHaveCount(0) // 没有分数时不伪造雷达图。
  await page.getByRole('link', { name: '← 返回报告列表' }).click()
  await expect(page.getByText('共 1 份报告 · 每页 20 份')).toBeVisible()
  await expect(page.getByLabel('任务 ID')).toHaveValue('task-2')
})

test('窄屏报告列表与详情正文保持可读', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await expect(page.locator('.report-list-title').first()).toHaveCSS('font-size', '17px')
  await expect(page.locator('.report-list-meta').first()).toHaveCSS('font-size', '16px')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})

test('旧详情迟到时不能覆盖新路由的报告', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holdFirstDetail()
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect.poll(() => !!ctx.heldDetail()).toBe(true)
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-2'))
  await expect(page.getByText('报告 ID: report-2', { exact: false })).toBeVisible()
  const oldResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/api/reports/report-1')
  await ctx.releaseDetail()
  await oldResponse
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  await expect(page.getByText('报告 ID: report-2', { exact: false })).toBeVisible()
  await expect(page.getByText('报告 ID: report-1', { exact: false })).toHaveCount(0)
})

test('分享深链携带令牌读取详情和导出，访客不显示返回列表', async ({ page }) => {
  await setup(page)
  await page.route(url => url.pathname === '/api/reports/report-1' && url.searchParams.get('fmt') === 'md', route =>
    route.fulfill({ body: '# 分享报告', contentType: 'text/markdown' }))
  await page.evaluate(() => window.history.replaceState({}, '', '/reports/report-1?share=fixture-token'))
  const detailRequest = page.waitForRequest(request => new URL(request.url()).pathname === '/api/reports/report-1')
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1?share=fixture-token'))
  expect(new URL((await detailRequest).url()).searchParams.get('share')).toBe('fixture-token')
  await expect(page.getByText('报告 ID: report-1', { exact: false })).toBeVisible()
  await expect(page.getByRole('link', { name: '← 返回报告列表' })).toHaveCount(0)
  const exportRequest = page.waitForRequest(request => new URL(request.url()).searchParams.get('fmt') === 'md')
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  expect(new URL((await exportRequest).url()).searchParams.get('share')).toBe('fixture-token')
  expect(await readFile(await (await downloadPromise).path(), 'utf8')).toBe('# 分享报告')
})

test('缺失指标不显示成零值或绘制雷达图，实际样本得分原值展示', async ({ page }) => {
  await setup(page)
  await page.route(url => url.pathname === '/api/reports/report-1', route => route.fulfill({ json: {
    id: 'report-1', task_id: 'task-1', kind: 'benchmark', title: '不完整报告', created_at: '2026-12-01T00:00:00Z', metric: 'BLEU',
    scores: [{ profile: '模型 A', score: 0, exact: null, fail_rate: 0, latency_ms_avg: 800, judge: null }],
    sample_items: [{ row: 1, question: '样本', status: 'diff_score', p1: { pred: '输出', score: 0.7 } }],
  } }))
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.getByText('部分指标缺失', { exact: false })).toBeVisible()
  await expect(page.locator('.radar-metrics-chart')).toHaveCount(0)
  await expect(page.getByText('得分 0.70')).toBeVisible()
  await expect(page.getByText('null 分')).toHaveCount(0)
  await expect(page.locator('.ds-table tbody tr').first()).toContainText('0.00')
  await expect(page.locator('.ds-table tbody tr').first()).toContainText('主指标 (BLEU)')
  await expect(page.locator('.ds-table tbody tr').nth(1)).toContainText('—')
})

test('RAG 报告缺少 K 与部分指标时不补造默认值，手机详情不横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await page.route(url => url.pathname === '/api/reports/report-1', route => route.fulfill({ json: {
    id: 'report-1', task_id: 'task-1', kind: 'rag', title: 'RAG 历史报告', created_at: '2026-12-01T00:00:00Z',
    rag_scores: { hybrid: { hit: null, mrr: 0.5, recall: 0.7, contain: 0.8 } }, degraded: true,
  } }))
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.getByText('K=未知', { exact: false }).first()).toBeVisible()
  await expect(page.getByText('报告标记存在退化，但未记录具体模式和幅度。', { exact: false })).toBeVisible()
  await expect(page.getByText('NaN', { exact: false })).toHaveCount(0)
  await expect(page.getByText('Naive (传统分块)')).toHaveCount(0)
  // RAG 检索模式对比柱状条样式必须存在（base.css 重构曾误删 .rc-bar-* 规则）；
  // 首项指标可能为 null（宽度 0），断言所有柱条中至少一条真实可见。
  const ragBars = page.locator('.rc-bar-track > i')
  await expect(ragBars.first()).toHaveCSS('display', 'block')
  await expect(ragBars.first()).toHaveCSS('height', '8px')
  await expect.poll(async () => Math.max(...await ragBars.evaluateAll(els => els.map(el => Math.round(el.getBoundingClientRect().width))))).toBeGreaterThan(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  expect(await page.locator('.panel:has(.ds-table)').evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
})

test('手机深色报告详情的样本筛选保持可读且不溢出', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await page.route(url => url.pathname === '/api/reports/report-1', route => route.fulfill({ json: {
    id: 'report-1', task_id: 'task-1', kind: 'benchmark', title: '手机报告', created_at: '2026-12-01T00:00:00Z',
    scores: [], sample_items: [{ row: 1, question: '样本'.repeat(20), status: 'failed', p1: { pred: '输出'.repeat(20), score: null } }],
  } }))
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.getByText('得分未知')).toBeVisible()
  await expect(page.locator('.sample-filter-tab button.active')).toHaveCSS('font-size', '16px')
  const contrast = await page.locator('.sample-filter-tab button.active').evaluate(element => {
    const color = (value: string) => value.match(/\d+/g)!.slice(0, 3).map(Number)
    const luminance = (rgb: number[]) => rgb.map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
      .reduce((sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i], 0)
    const style = getComputedStyle(element), fg = luminance(color(style.color)), bg = luminance(color(style.backgroundColor))
    return (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)
  })
  expect(contrast).toBeGreaterThanOrEqual(4.5)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('完整雷达图使用主指标名称、16px 标签并随主题更新', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await page.route(url => url.pathname === '/api/reports/report-1', route => route.fulfill({ json: {
    id: 'report-1', task_id: 'task-1', kind: 'benchmark', title: '完整报告', created_at: '2026-12-01T00:00:00Z', metric: 'BLEU',
    scores: [{ profile: '模型 A', score: 0.8, fail_rate: 0.1, latency_ms_avg: 800, judge: 4 }], sample_items: [],
  } }))
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.locator('.radar-metrics-chart canvas').first()).toBeVisible()
  const light = await chartOptions(page, '.radar-metrics-chart')
  expect(light.radar.indicator[0].name).toBe('主指标得分')
  expect(light.radar.axisName.fontSize).toBe(16)
  expect(light.radar.radius).toBe('50%')
  expect(light.radar.indicator[3].name).toBe('裁判得分')
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect.poll(async () => (await chartOptions(page, '.radar-metrics-chart')).radar.radius).toBe('62%')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(async () => (await chartOptions(page, '.radar-metrics-chart')).radar.radius).toBe('50%')
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect.poll(async () => (await chartOptions(page, '.radar-metrics-chart')).radar.axisName.color).toBe('#b5afa6')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('压测曲线不把缺失错误率当作零，超过 2% 的数据不被固定轴截断', async ({ page }) => {
  await setup(page)
  await page.route(url => url.pathname === '/api/reports/report-1', route => route.fulfill({ json: {
    id: 'report-1', task_id: 'task-1', kind: 'stress', title: '压测报告', created_at: '2026-12-01T00:00:00Z',
    series: [{ ts: '10:00', qps: 10, rt_ms: 100, error_rate: null }, { ts: '10:01', qps: 20, rt_ms: 120, error_rate: 0.12 }],
  } }))
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.locator('.stress-series-chart canvas').first()).toBeVisible()
  const light = await chartOptions(page, '.stress-series-chart')
  expect(light.errorData).toEqual([null, 12])
  expect(light.errorMax).toBeNull()
  expect(light.legend.fontSize).toBe(16)
  expect(light.xAxis.axisLabel.fontSize).toBe(16)
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect.poll(async () => (await chartOptions(page, '.stress-series-chart')).legend.color).toBe('#b5afa6')
})

test('切换报告后取消旧 Markdown 导出，当前报告下载名与内容一致', async ({ page }) => {
  await setup(page)
  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-1'))
  await expect(page.getByText('报告 ID: report-1', { exact: false })).toBeVisible()

  let heldMarkdown: Route | null = null
  await page.route(url => url.pathname === '/api/reports/report-1' && url.searchParams.get('fmt') === 'md', route => {
    heldMarkdown = route
  })
  const downloads: string[] = []
  page.on('download', download => downloads.push(download.suggestedFilename()))
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  await expect.poll(() => heldMarkdown !== null).toBe(true)

  await page.evaluate(() => (window as any).__reportRouter.push('/reports/report-2'))
  await expect(page.getByText('报告 ID: report-2', { exact: false })).toBeVisible()
  const oldResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/api/reports/report-1' && new URL(response.url()).searchParams.get('fmt') === 'md')
  await heldMarkdown!.fulfill({ body: '# 报告 A', contentType: 'text/markdown' })
  await oldResponse
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  expect(downloads).toEqual([])

  await page.route(url => url.pathname === '/api/reports/report-2' && url.searchParams.get('fmt') === 'md', route =>
    route.fulfill({ body: '# 报告 B', contentType: 'text/markdown' }))
  const currentDownload = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  const download = await currentDownload
  expect(download.suggestedFilename()).toBe('Report-report-2.md')
  expect(await readFile(await download.path(), 'utf8')).toBe('# 报告 B')
})
