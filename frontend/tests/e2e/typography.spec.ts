import { expect, test, type Locator, type Page } from '@playwright/test'

type Theme = 'light' | 'dark'
type FixtureView = 'gallery' | 'agent' | 'cases' | 'datasets' | 'models'

/** 挂载真实页面/组件与纯内存响应，不需要生产账号、服务或模型。 */
async function openFixture(page: Page, view: FixtureView, theme: Theme = 'light', width = 1440) {
  await page.setViewportSize({ width, height: 900 })
  await page.goto(`/tests/typography-fixture.html?view=${view}&theme=${theme}`)
  await expect(page.locator('.app')).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
}

/** 同时检查实际字号和非零布局，避免 CSS 变量失效却只验到源代码字符串。 */
async function expectFont(locator: Locator, pixels: number) {
  await expect(locator).toBeVisible()
  await expect(locator).toHaveCSS('font-size', `${pixels}px`)
}

/** 工作台允许表格内部横向滚动，但不能把整个页面撑宽或把输入栏裁出视口。 */
async function expectPageWidth(page: Page) {
  const size = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
  }))
  expect(size.content - size.viewport).toBeLessThanOrEqual(1)
}

test.describe('统一可读字阶', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`${theme}：正文、导航与组件库共用字号`, async ({ page }) => {
      await openFixture(page, 'gallery', theme)
      await expectFont(page.getByTestId('body-copy'), 16)
      await expectFont(page.locator('.nav-item').first(), 16)
      await expectFont(page.locator('.nav-group').first(), 14)
      await expectFont(page.locator('.field-hint').first(), 14)
      await expectFont(page.locator('.session-time').first(), 13)
      await expectFont(page.locator('#native-input'), 16)
      await expectFont(page.locator('.n-input__input-el').first(), 16)
      await expectFont(page.getByRole('button', { name: '微型操作', exact: true }), 14)
      await expectFont(page.getByRole('button', { name: '小号操作', exact: true }), 15)
      await expectFont(page.getByRole('button', { name: '默认操作', exact: true }), 16)
      await expectFont(page.locator('.n-data-table-td').first(), 16)
      await expectFont(page.locator('.markdown-view .md-p').first(), 17)
      await expectPageWidth(page)
    })

    for (const width of [1440, 390]) {
      test(`${theme}：${width}px 对话正文不降字号，输入与轨迹保持可读`, async ({ page }) => {
        await openFixture(page, 'agent', theme, width)
        await expectFont(page.locator('.loop-message.user p'), 17)
        await expectFont(page.locator('.markdown-view .md-p').first(), 17)
        await expectFont(page.getByRole('textbox', { name: '消息', exact: true }), 16)
        await expectFont(page.locator('.assistant-identity time').first(), 13)
        await expectFont(page.locator('.thinking-copy span'), 14)
        await expectFont(page.locator('.composer-bottom .model-trigger').first(), 14)
        const send = await page.getByRole('button', { name: '发送', exact: true }).boundingBox()
        expect(send).not.toBeNull()
        expect(send!.x).toBeGreaterThanOrEqual(0)
        expect(send!.x + send!.width).toBeLessThanOrEqual(width)
        await expectPageWidth(page)

        await page.locator('.workspace-tab').filter({ hasText: '轨迹' }).click()
        await expectFont(page.locator('.trace-filter').first(), 14)
        await expectFont(page.getByRole('textbox', { name: '搜索轨迹', exact: true }), 16)
        await expectFont(page.locator('.trace-row-title').first(), 15)
        await expectFont(page.locator('.trace-row-seq').first(), 13)
        await expectFont(page.locator('.trace-row-preview').first(), 14)
        await expectPageWidth(page)
      })
    }
  }

  for (const view of ['cases', 'datasets'] as const) {
    test(`${view}：表头与单元格正文清晰，长表在工作台内滚动`, async ({ page }) => {
      await openFixture(page, view)
      const text = view === 'cases' ? '余额充足时完成订单支付' : '如何修改登录密码？'
      await expectFont(page.locator('.cell-content').filter({ hasText: text }).first(), 16)
      await expectFont(view === 'cases' ? page.getByRole('columnheader', { name: '模块', exact: true }) : page.locator('.nordic-table th').nth(1), 15)
      await expectFont(page.locator('.table-search-input'), 16)
      await expectPageWidth(page)
      const table = page.locator('.table-container')
      const scrollable = await table.evaluate(el => el.scrollWidth > el.clientWidth)
      expect(scrollable).toBe(true)
    })
  }

  test('手机模型弹窗的说明与输入框放大后仍可完整操作', async ({ page }) => {
    const escapedRequests: string[] = []
    await page.route(/^https?:\/\/[^/]+\/api\//, route => {
      escapedRequests.push(route.request().url())
      return route.abort()
    })
    await openFixture(page, 'models', 'light', 390)
    await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
    const modal = page.locator('.n-modal')
    await expect(modal).toBeVisible()
    const box = await modal.boundingBox()
    expect(box!.width).toBeLessThanOrEqual(390)
    expect(box!.x).toBeGreaterThanOrEqual(0)
    await expectFont(modal.locator('.field-hint').first(), 14)
    for (const name of ['服务 URL', 'API Key', 'Model ID']) {
      await expectFont(modal.getByLabel(name, { exact: true }).locator('input'), 16)
    }
    await modal.getByRole('button', { name: '取消', exact: true }).click()
    await expect(modal).not.toBeVisible()
    expect(escapedRequests).toEqual([])
    await expectPageWidth(page)
  })

  test('低高度桌面导航保持完整行高，超出部分可滚动', async ({ page }) => {
    await openFixture(page, 'gallery')
    await page.setViewportSize({ width: 1440, height: 620 })
    const nav = page.locator('.nav')
    const sizes = await nav.evaluate(el => ({
      client: el.clientHeight, scroll: el.scrollHeight,
      rows: [...el.querySelectorAll('.nav-item')].map(item => item.getBoundingClientRect().height),
    }))
    expect(sizes.scroll).toBeGreaterThan(sizes.client)
    expect(sizes.rows.every(height => height >= 44)).toBe(true)
    await nav.evaluate(el => { el.scrollTop = el.scrollHeight })
    const last = await nav.locator('.nav-item').last().boundingBox()
    const bounds = await nav.boundingBox()
    expect(last!.y).toBeGreaterThanOrEqual(bounds!.y - 1)
    expect(last!.y + last!.height).toBeLessThanOrEqual(bounds!.y + bounds!.height + 1)
  })

  test('浏览器默认字体放大 125% 时原生与组件库一起放大且不撑宽手机页', async ({ page }) => {
    await openFixture(page, 'gallery', 'light', 390)
    await page.evaluate(() => { document.documentElement.style.fontSize = '20px' })
    await expectFont(page.getByTestId('body-copy'), 20)
    await expectFont(page.locator('#native-input'), 20)
    await expectFont(page.locator('.n-input__input-el').first(), 20)
    await expectFont(page.locator('.markdown-view .md-p').first(), 21.25)
    await expectFont(page.getByRole('button', { name: '小号操作', exact: true }), 18.75)
    await expectPageWidth(page)
  })
})
