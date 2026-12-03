import { expect, test } from '@playwright/test'

/** 壳层、主题与用例页全部使用真实组件；数据和账号只在夹具内存中。 */
for (const theme of ['light', 'dark']) {
  for (const width of [1440, 1280, 390]) {
    test(`${theme} ${width}px：八字段长文本可读，编号固定且表格不撑宽页面`, async ({ page }) => {
      const escapedRequests: string[] = []
      const errors: string[] = []
      page.on('pageerror', error => errors.push(error.message))
      await page.route(/^https?:\/\/[^/]+\/api\//, route => {
        escapedRequests.push(route.request().url())
        return route.abort()
      })
      await page.setViewportSize({ width, height: width < 600 ? 844 : 900 })
      await page.goto(`/tests/typography-fixture.html?view=cases&case_layout=1&theme=${theme}`)
      await expect(page.locator('.data-row')).toHaveCount(6)
      const headers = await page.locator('th[data-case-field]').allTextContents()
      expect(headers.map(text => text.replace(/\s*\*\s*/g, '').trim())).toEqual([
        '模块', '子模块', '测试点描述', '用例描述', '前提条件', '操作步骤', '预期结果', '用例分类',
      ])
      await expect(page.locator('.data-row [data-case-field="steps"] .cell-content').first()).toHaveCSS('font-size', '16px')
      await expect(page.getByRole('columnheader', { name: '模块', exact: true })).toHaveCSS('font-size', '15px')
      await page.getByRole('button', { name: '收起用例集资源', exact: true }).click()
      await expect(page.locator('.nordic-sidebar')).toBeHidden()
      const table = page.locator('.table-container')
      const dimensions = await table.evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth, height: el.clientHeight }))
      expect(dimensions.width).toBeGreaterThan(100)
      expect(dimensions.height).toBeGreaterThan(100)
      expect(dimensions.scroll).toBeGreaterThan(dimensions.width)
      const code = page.getByRole('button', { name: '查看用例 TC-001 详情', exact: true })
      const before = (await code.boundingBox())!.x
      await table.evaluate(el => { el.scrollLeft = el.scrollWidth })
      await expect.poll(async () => (await code.boundingBox())!.x).toBeCloseTo(before, 0)
      const size = await page.evaluate(() => ({ width: document.documentElement.clientWidth, content: document.documentElement.scrollWidth }))
      expect(size.content - size.width).toBeLessThanOrEqual(1)
      await page.getByRole('button', { name: '展开长文本', exact: true }).click()
      await expect(page.locator('.data-row [data-case-field="expected"] .cell-content').first()).toContainText('不会再次显示待支付操作')
      await expect(page.locator('.data-row [data-case-field="expected"] .cell-content').first()).toHaveCSS('white-space', 'pre-wrap')
      if (process.env.CASE_LAYOUT_SHOTS) await page.screenshot({ path: `test-results/cases-fields-${theme}-${width}.png`, fullPage: true })
      expect(escapedRequests).toEqual([])
      expect(errors).toEqual([])
    })
  }
}
