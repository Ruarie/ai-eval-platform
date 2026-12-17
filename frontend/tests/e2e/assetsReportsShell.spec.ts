import { expect, test, type Page } from '@playwright/test'

/** 真实路由和主布局使用隔离 HTTP 夹具，不连接生产或本机业务服务。 */
async function mockShell(page: Page, guest = false) {
  const asset = {
    id: 'asset-1', source_case_set_id: 'set-1', source_set_name: '登录用例集', source_case_item_id: 'case-1',
    name: '密码错误时显示提示', module: '登录', submodule: '密码登录', feature_point: '错误密码',
    strategy: '反向', priority: 'YC', precondition: '账号已注册', steps: '输入错误密码并提交', expected: '显示错误提示',
    tags: ['登录'], source_version: 1, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
  }
  const report = { id: 'report-1', task_id: 'task-1', kind: 'benchmark', title: '登录历史报告',
    created_at: '2026-12-01T00:00:00Z', scores: [], sample_items: [] }
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => {
    const url = new URL(route.request().url())
    if (url.pathname === '/api/auth/me') return guest
      ? route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '未登录' } })
      : route.fulfill({ json: { id: 'member-1', username: '测试成员', display_name: '测试成员', role: 'member', role_enforcement_mode: 'audit', disabled: false } })
    if (url.pathname === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (url.pathname === '/api/case-assets/stats') return route.fulfill({ json: { total: 1, source_sets: 1, modules: [{ module: '登录', count: 1 }], tags: [{ tag: '登录', count: 1 }] } })
    if (url.pathname === '/api/case-assets') return route.fulfill({ json: { items: [asset], total: 1, offset: 0, limit: 20 } })
    if (url.pathname === '/api/reports') return route.fulfill({ json: { items: [report], total: 1 } })
    if (url.pathname === '/api/reports/report-1') {
      if (guest && url.searchParams.get('share') !== 'fixture-token') return route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED' } })
      if (url.searchParams.get('fmt') === 'md') return route.fulfill({ contentType: 'text/markdown', body: '# 登录历史报告' })
      return route.fulfill({ json: report })
    }
    return route.abort()
  })
}

for (const theme of ['light', 'dark'] as const) for (const width of [1440, 390]) {
  test(`真实主布局 ${theme} ${width}px：资产与报告保持可读且页面不横向溢出`, async ({ page }) => {
    await mockShell(page)
    await page.addInitScript(value => localStorage.setItem('data-theme', value), theme)
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/case-assets')
    await expect(page.getByRole('heading', { name: '用例资产库' })).toBeVisible()
    await expect(page.locator('.asset-table tbody td').first()).toHaveCSS('font-size', '16px')
    await expect(page.locator('.asset-table tbody')).toContainText('密码错误时显示提示')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    if (width === 390) expect(await page.locator('.table-wrap').evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true)
    await page.getByRole('button', { name: '查看资产详情：密码错误时显示提示' }).click()
    await expect(page.locator('.asset-kv dd').first()).toHaveCSS('font-size', '16px')
    await expect(page.locator('.tag-editor .n-tag').first()).toHaveCSS('font-size', '16px')
    await page.keyboard.press('Escape')
    await expect(page.locator('.asset-kv')).toBeHidden()

    await page.goto('/reports')
    await expect(page.getByRole('heading', { name: '历史报告' })).toBeVisible()
    await expect(page.locator('.report-list-meta')).toHaveCSS('font-size', '16px')
    await page.getByRole('link', { name: /登录历史报告/ }).click()
    await expect(page.getByText('报告 ID: report-1', { exact: false })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  })
}

test('真实主布局返回报告列表时保留已提交筛选与页码', async ({ page }) => {
  await mockShell(page)
  const reports = Array.from({ length: 21 }, (_, index) => ({
    id: `report-${index + 1}`, task_id: 'task-1', kind: 'benchmark', title: `历史报告 ${index + 1}`,
    created_at: '2026-12-01T00:00:00Z', scores: [], sample_items: [],
  }))
  const requests: URL[] = []
  await page.route(url => url.pathname === '/api/reports', route => {
    const url = new URL(route.request().url())
    requests.push(url)
    const matches = reports.filter(item => (!url.searchParams.get('kind') || item.kind === url.searchParams.get('kind'))
      && (!url.searchParams.get('task_id') || item.task_id === url.searchParams.get('task_id')))
    const offset = Number(url.searchParams.get('offset') || 0)
    return route.fulfill({ json: { items: matches.slice(offset, offset + 20), total: matches.length } })
  })
  await page.route(url => url.pathname === '/api/reports/report-21', route => route.fulfill({ json: reports[20] }))

  await page.goto('/reports')
  await expect(page.getByText('共 21 份报告 · 每页 20 份')).toBeVisible()
  await page.getByLabel('报告类型').selectOption('benchmark')
  await page.getByLabel('任务 ID').fill('task-1')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => requests.at(-1)?.searchParams.get('kind')).toBe('benchmark')
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.getByText('第 2 / 2 页 · 共 21 份')).toBeVisible()
  await page.getByRole('link', { name: /历史报告 21/ }).click()
  await expect(page.getByText('报告 ID: report-21', { exact: false })).toBeVisible()

  // 主布局按 route.path 重建页面，浏览器返回和详情返回链接都必须恢复实际查询。
  await page.goBack()
  await expect(page.getByLabel('报告类型')).toHaveValue('benchmark')
  await expect(page.getByLabel('任务 ID')).toHaveValue('task-1')
  await expect(page.getByText('第 2 / 2 页 · 共 21 份')).toBeVisible()
  expect(requests.at(-1)?.searchParams.get('offset')).toBe('20')
  await page.getByRole('link', { name: /历史报告 21/ }).click()
  await expect(page.getByText('报告 ID: report-21', { exact: false })).toBeVisible()
  await page.getByRole('link', { name: '← 返回报告列表' }).click()
  await expect(page.getByLabel('报告类型')).toHaveValue('benchmark')
  await expect(page.getByLabel('任务 ID')).toHaveValue('task-1')
  await expect(page.getByText('第 2 / 2 页 · 共 21 份')).toBeVisible()
  expect(requests.at(-1)?.searchParams.get('task_id')).toBe('task-1')
  expect(requests.at(-1)?.searchParams.get('offset')).toBe('20')

  // 收藏的旧页码超过最新总数时回到真实末页，不陷入无翻页按钮的空态。
  await page.goto('/reports?kind=benchmark&task_id=task-1&page=99')
  await expect(page.getByText('第 2 / 2 页 · 共 21 份')).toBeVisible()
  expect(requests.some(url => url.searchParams.get('offset') === '1960')).toBe(true)
  expect(requests.at(-1)?.searchParams.get('offset')).toBe('20')
  await expect(page).toHaveURL(/page=2(?:&|$)/)
})

test('真实路由可免登录打开分享报告并携带令牌导出', async ({ page }) => {
  await mockShell(page, true)
  const detail = page.waitForRequest(request => new URL(request.url()).pathname === '/api/reports/report-1')
  await page.goto('/reports/report-1?share=fixture-token')
  expect(new URL((await detail).url()).searchParams.get('share')).toBe('fixture-token')
  await expect(page.getByText('报告 ID: report-1', { exact: false })).toBeVisible()
  await expect(page.getByRole('link', { name: '← 返回报告列表' })).toHaveCount(0)
  const exported = page.waitForRequest(request => new URL(request.url()).searchParams.get('fmt') === 'md')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Markdown' }).click()
  expect(new URL((await exported).url()).searchParams.get('share')).toBe('fixture-token')
  expect((await download).suggestedFilename()).toBe('Report-report-1.md')
})
