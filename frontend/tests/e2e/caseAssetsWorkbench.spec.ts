import { expect, test, type Page, type Route } from '@playwright/test'

/** 通过真实 HTTP 客户端使用隔离内存响应，不连接生产、不执行真实回填。 */
function makeAsset(index: number) {
  return { id: `asset-${index}`, source_case_set_id: index === 1 ? 'set/?one' : null,
    source_set_name: index === 1 ? '登录用例集' : '', source_case_item_id: `case-${index}`,
    name: `登录用例 ${index}`, module: '登录', submodule: '密码登录', feature_point: '错误密码提示',
    strategy: '等价类', priority: index === 1 ? 'HX' : 'P1', precondition: '账号已注册',
    steps: '输入错误密码\n点击登录', expected: '显示错误提示', tags: ['登录'], source_version: 2,
    created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-02T00:00:00Z' }
}

async function setup(page: Page) {
  const rows = Array.from({ length: 22 }, (_, index) => makeAsset(index + 1))
  const requests: Array<{ method: string; url: URL; data?: unknown }> = []
  let statsFail = false
  let listHeld = false
  let heldList: Route | null = null
  let similarHeld = false
  let heldSimilar: Route | null = null
  let tagHeld = false
  let heldTag: Route | null = null
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, async route => {
    const request = route.request(), url = new URL(request.url())
    requests.push({ method: request.method(), url, data: request.postDataJSON() })
    if (url.pathname === '/api/case-assets/stats') {
      return statsFail ? route.fulfill({ status: 502, json: { message: '统计暂不可用' } }) : route.fulfill({ json: {
        total: rows.length, source_sets: 1, modules: [{ module: '登录', count: 22 }], tags: [{ tag: '登录', count: 22 }],
      } })
    }
    if (url.pathname === '/api/case-assets' && request.method() === 'GET') {
      if (listHeld) { heldList = route; return }
      const filtered = rows.filter(row => (!url.searchParams.get('q') || row.name.includes(url.searchParams.get('q')!))
        && (!url.searchParams.get('priority') || row.priority === url.searchParams.get('priority')))
      const offset = Number(url.searchParams.get('offset') || 0)
      return route.fulfill({ json: { items: filtered.slice(offset, offset + 20), total: filtered.length, offset, limit: 20 } })
    }
    if (url.pathname === '/api/case-assets/similar') {
      if (similarHeld) { heldSimilar = route; return }
      return route.fulfill({ json: { items: [] } })
    }
    if (url.pathname === '/api/case-assets/asset-1/tags') {
      if (tagHeld) { heldTag = route; return }
      const tags = (request.postDataJSON() as { tags: string[] }).tags
      rows[0].tags = tags
      return route.fulfill({ json: rows[0] })
    }
    if (url.pathname === '/api/case-assets/backfill') return route.fulfill({ json: { scanned_sets: 2, created_assets: 1 } })
    return route.abort()
  })
  await page.goto('/tests/case-assets-fixture.html')
  await expect(page.getByRole('heading', { name: '用例资产库' })).toBeVisible()
  await expect(page.locator('.asset-table tbody tr')).toHaveCount(20)
  return { requests, rows, failStats: () => { statsFail = true }, holdList: () => { listHeld = true },
    heldList: () => heldList, resumeList: async (status = 200) => {
      listHeld = false
      if (heldList) await heldList.fulfill(status === 200 ? { json: { items: [rows[1]], total: 1, offset: 0, limit: 20 } } : { status, json: { message: '无权访问' } })
    },
    holdSimilar: () => { similarHeld = true }, heldSimilar: () => heldSimilar,
    resumeSimilar: async () => { similarHeld = false; if (heldSimilar) await heldSimilar.fulfill({ json: { items: [{ id: 'old', name: '旧候选', score: 1 }] } }) },
    holdTag: () => { tagHeld = true }, heldTag: () => heldTag,
    resumeTag: async () => { tagHeld = false; rows[0].tags = ['登录', '新标签']; if (heldTag) await heldTag.fulfill({ json: rows[0] }) },
  }
}

test('分类、策略与来源按原值展示，分页使用已提交条件', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.locator('.summary-card').first()).toContainText('22')
  await expect(page.getByRole('columnheader', { name: '用例分类' })).toBeVisible()
  await expect(page.locator('.asset-table tbody tr').first()).toContainText('HX')
  await expect(page.locator('.asset-table tbody tr').first()).toContainText('等价类')
  const href = await page.getByRole('link', { name: '登录用例集' }).getAttribute('href')
  expect(new URL(href!, 'http://fixture').searchParams.get('set_id')).toBe('set/?one')
  await page.getByRole('combobox', { name: '用例分类' }).fill('P1')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(page.getByText('共 21 条 · 每页 20 条')).toBeVisible()
  await page.getByRole('combobox', { name: '用例分类' }).fill('HX')
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.locator('.asset-table tbody tr')).toHaveCount(1)
  const list = ctx.requests.filter(item => item.url.pathname === '/api/case-assets')
  expect(list.at(-1)?.url.searchParams.get('priority')).toBe('P1')
  expect(list.at(-1)?.url.searchParams.get('offset')).toBe('20')
})

test('概览失败不伪装为零，查重成功空态和失败态分离', async ({ page }) => {
  const ctx = await setup(page)
  ctx.failStats()
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.getByText('显示上一次统计。', { exact: false })).toBeVisible()
  await expect(page.locator('.summary-card').first()).toContainText('22')
  await page.getByRole('button', { name: '文本查重' }).click()
  await page.getByRole('textbox', { name: '用例描述（必填）' }).fill('登录')
  await page.getByRole('button', { name: '查找相似用例' }).click()
  await expect(page.getByText('没有找到相似候选。')).toBeVisible()
})

test('关闭并重开查重抽屉后，迟到候选不覆盖新会话', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holdSimilar()
  await page.getByRole('button', { name: '文本查重' }).click()
  await page.getByRole('textbox', { name: '用例描述（必填）' }).fill('旧查询')
  await page.getByRole('button', { name: '查找相似用例' }).click()
  await expect.poll(() => !!ctx.heldSimilar()).toBe(true)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '文本查重' }).click()
  await ctx.resumeSimilar()
  await expect(page.getByText('输入用例描述后开始查找。')).toBeVisible()
  await expect(page.getByText('旧候选')).toHaveCount(0)
})

test('标签未保存需确认，保存进行中不允许关闭抽屉', async ({ page }) => {
  const ctx = await setup(page)
  await page.getByRole('button', { name: '查看资产详情：登录用例 1', exact: true }).click()
  await expect(page.getByText('确认时快照')).toBeVisible()
  await page.getByRole('button', { name: '添加标签' }).click()
  const input = page.getByPlaceholder('输入标签（回车添加）')
  await input.fill('新标签')
  await input.press('Enter')
  await expect(page.getByText('有未保存的标签')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByText('放弃未保存的标签？')).toBeVisible()
  await page.getByRole('button', { name: '继续编辑' }).click()
  ctx.holdTag()
  await page.getByRole('button', { name: '保存标签' }).click()
  await expect.poll(() => !!ctx.heldTag()).toBe(true)
  await page.keyboard.press('Escape')
  await expect(page.getByText('标签正在保存，请等待结果。')).toBeVisible()
  await ctx.resumeTag()
  await expect(page.getByText('标签已保存')).toBeVisible()
  expect(ctx.requests.find(item => item.url.pathname === '/api/case-assets/asset-1/tags')?.data).toEqual({ tags: ['登录', '新标签'] })
  await expect(page.locator('.asset-table tbody tr').first()).toContainText('新标签')
})

test('403 清空列表与概览，过期响应不能恢复旧资产', async ({ page }) => {
  const ctx = await setup(page)
  ctx.holdList()
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect.poll(() => !!ctx.heldList()).toBe(true)
  await ctx.resumeList(403)
  await expect(page.getByText('当前账号无权读取资产，请重新登录或检查权限。')).toBeVisible()
  await expect(page.locator('.asset-table tbody tr')).toHaveCount(0)
  await expect(page.locator('.summary-card').first()).toContainText('—')
})

test('窄屏使用内部横向滚动且正文字号不小于 16px', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await expect(page.locator('.asset-table tbody td').first()).toHaveCSS('font-size', '16px')
  const overflow = await page.evaluate(() => ({ width: window.innerWidth, scroll: document.documentElement.scrollWidth,
    elements: [...document.querySelectorAll('body *')].map(element => ({ name: element.tagName + '.' + String(element.className), right: element.getBoundingClientRect().right }))
      .filter(element => element.right > window.innerWidth + 1).slice(0, 12) }))
  expect(overflow, JSON.stringify(overflow)).toMatchObject({ width: 390, scroll: 390 })
  expect(await page.locator('.table-wrap').evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
  const action = await page.getByRole('button', { name: '查看资产详情：登录用例 1', exact: true }).boundingBox()
  expect(action!.x).toBeGreaterThanOrEqual(0)
  expect(action!.x + action!.width).toBeLessThanOrEqual(390)
})
