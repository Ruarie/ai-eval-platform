import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * 深色轨迹回归（e8671b6e 视觉重构后续修复）。
 *
 * base.css 重写后轨迹主题覆盖漏掉了时间轴选区内行、轮次标记与 JsonTree 的深色配色；
 * 本用例锁定这些文字与其实际合成背景达到 WCAG AA（≥4.5:1），且选区行不再用浅色底。
 */

async function contrastOf(page: Page, locator: Locator): Promise<number> {
  return locator.evaluate((el) => {
    const parse = (value: string) => {
      const match = value.match(/rgba?\(([^)]+)\)/)
      if (!match) return null
      const parts = match[1].split(/[,\s/]+/).filter(Boolean).map(Number)
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 }
    }
    const over = (front: { r: number; g: number; b: number; a: number }, back: { r: number; g: number; b: number }) => ({
      r: front.r * front.a + back.r * (1 - front.a),
      g: front.g * front.a + back.g * (1 - front.a),
      b: front.b * front.a + back.b * (1 - front.a),
    })
    const luminance = (color: { r: number; g: number; b: number }) => {
      const channel = (value: number) => {
        const v = value / 255
        return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * channel(color.r) + 0.7152 * channel(color.g) + 0.0722 * channel(color.b)
    }
    const fg = parse(getComputedStyle(el).color)!
    // 深色页面基底兜底为 --bg-canvas（#131210），再自内向外合成半透明层。
    let background = { r: 19, g: 18, b: 16 }
    const layers: Array<{ r: number; g: number; b: number; a: number }> = []
    for (let node: Element | null = el; node; node = node.parentElement) {
      const value = parse(getComputedStyle(node).backgroundColor)
      if (value && value.a > 0.001) {
        layers.push(value)
        if (value.a >= 0.99) break
      }
    }
    for (const layer of layers.reverse()) {
      const merged = over(layer, background)
      background = { r: merged.r, g: merged.g, b: merged.b }
    }
    const foreground = over(fg, background)
    const l1 = luminance(foreground)
    const l2 = luminance(background)
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
  })
}

test('深色下轨迹选区行、轮次标记与 JSON Schema 文本满足 AA 对比度', async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.goto('/tests/agent-loop-style-preview.html')
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect(page.locator('.trace-row').first()).toBeVisible()

  // 拖动事件顺序轴形成时间轴选区，区间内非当前行应使用深色底而非旧 #fafbff。
  const axis = page.locator('.trace-axis')
  const box = (await axis.boundingBox())!
  await page.mouse.move(box.x + 3, box.y + 44)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width - 3, box.y + 44)
  await page.mouse.up()
  await expect(page.locator('.trace-range')).toBeVisible()
  // 行背景有 .13s 过渡，等待过渡完成后再测实际合成对比度。
  await page.waitForTimeout(250)
  const inside = page.locator('.trace-row.timeline-inside:not(.selected)').first()
  await expect(inside).toBeVisible()
  const insideBg = await inside.evaluate(el => getComputedStyle(el).backgroundColor)
  expect(insideBg).not.toBe('rgb(250, 251, 255)')
  expect(await contrastOf(page, inside.locator('.trace-row-title'))).toBeGreaterThanOrEqual(4.5)
  expect(await contrastOf(page, inside.locator('.trace-row-preview'))).toBeGreaterThanOrEqual(4.5)

  const marker = page.locator('.trace-turn-marker').first()
  await expect(marker).toBeVisible()
  expect(await contrastOf(page, marker)).toBeGreaterThanOrEqual(4.5)

  // JsonTree 的颜色覆盖来自 TraceWorkspace 的 :deep 规则；打开工具 Schema 页签验证。
  await page.getByRole('textbox', { name: '搜索轨迹' }).fill('tool.call')
  await page.locator('.trace-row').first().click()
  const schemaTab = page.getByRole('button', { name: 'Schema', exact: true })
  await expect(schemaTab).toBeVisible()
  await schemaTab.click()
  const jsonKey = page.locator('.trace-json-tree .json-key').first()
  await expect(jsonKey).toBeVisible()
  expect(await contrastOf(page, jsonKey)).toBeGreaterThanOrEqual(4.5)
  expect(await contrastOf(page, page.locator('.trace-json-tree .json-punctuation').first())).toBeGreaterThanOrEqual(4.5)
})
