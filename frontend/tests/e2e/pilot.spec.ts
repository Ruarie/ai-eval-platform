import { expect, test } from '@playwright/test'

/** 仅测试夹具：mock 默认用户为成员，通过运行中的 Pinia 状态切换为 Owner/Admin 路径。 */
async function promoteMockUserToAdmin(page: import('@playwright/test').Page) {
  await page.evaluate(() => {
    const container = document.querySelector('#app') as (HTMLElement & {
      __vue_app__?: {
        config: { globalProperties: { $pinia?: { state: { value: Record<string, any> } } } }
      }
    }) | null
    const auth = container?.__vue_app__?.config.globalProperties.$pinia?.state.value.auth
    if (!auth?.user) throw new Error('未找到运行中的 auth store')
    auth.user.role = 'admin'
  })
  await expect(page.locator('.user-role')).toContainText('管理员')
}

test('受控试点完成证据审核、保存、改版影响与反馈记录', async ({ page }) => {
  await page.goto('/pilot?data=mock')
  await promoteMockUserToAdmin(page)
  await expect(page.getByRole('heading', { name: '把一份需求变成可核对、可导出的测试用例' })).toBeVisible()

  await page.getByRole('button', { name: '解析并继续' }).click()
  await expect(page.getByText(/已解析 4 条带编号需求/)).toBeVisible()

  await page.getByRole('button', { name: '开始生成' }).click()
  await expect(page.getByRole('heading', { name: '2. 核对证据与分支线索' })).toBeVisible()
  await expect(page.locator('.pilot-review-summary')).toContainText('条命中来源线索')

  const firstCase = page.getByRole('checkbox', { name: /选择候选/ }).first()
  await firstCase.uncheck()
  await expect(page.getByText('已选择 3 / 4 条')).toBeVisible()

  await page.getByRole('button', { name: '保存为草稿' }).click()
  await expect(page.getByText('草稿已保存')).toBeVisible()
  await expect(page.getByText(/版本监测已启用/)).toBeVisible()

  await page.getByRole('button', { name: '分析下一次改版' }).click()
  await page.locator('.pilot-change-source textarea').fill(`# 成员邀请需求改版

FR-01 管理员可以输入已注册邮箱邀请成员，邀请记录进入待确认状态。
FR-03 邀请 48 小时后过期；过期后状态变为 expired，再次邀请应生成新记录。
NFR-01 邀请接口仅管理员可调用，普通成员调用时应收到 403。
FR-04 被邀请成员注册成功后，邀请记录自动变为 accepted。`)
  await page.getByRole('button', { name: '创建改版并分析影响' }).click()
  await expect(page.getByRole('heading', { name: '受影响的已关联用例' })).toBeVisible()
  await expect(page.locator('.pilot-impact-summary')).toContainText('条旧用例需重审')

  await page.getByRole('radio', { name: '5 分' }).click()
  await page.getByLabel('完成耗时（分钟）').fill('18')
  await page.getByLabel('最有价值环节').selectOption('review')
  await page.getByLabel('无需开发人员帮助即可完成').check()
  await page.getByLabel('愿意推荐给同类团队').check()
  await page.getByLabel('最大阻力或最想保留的能力').fill('希望下一步支持批量编辑预期结果。')
  await page.getByLabel('允许后续回访').check()
  await page.getByRole('button', { name: '提交反馈' }).click()
  await expect(page.getByRole('button', { name: '更新我的反馈' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '试点反馈汇总' })).toBeVisible()
  await expect(page.getByText('1 份', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '本地运行报告' })).toBeVisible()
  await expect(page.locator('.pilot-history-list article')).toHaveCount(1)

  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '下载报告' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toMatch(/^pilot-\d{4}-\d{2}-\d{2}-.+\.md$/)
})

test('普通成员只保存本人草稿与导出，不显示可执行的基线确认入口', async ({ page }) => {
  await page.goto('/pilot?data=mock')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await expect(page.getByRole('heading', { name: '2. 核对证据与分支线索' })).toBeVisible()
  await expect(page.getByText(/需求基线确认与改版派生由团队负责人或管理员执行/)).toBeVisible()
  await expect(page.getByRole('checkbox', { name: /启用需求版本监测/ })).toBeDisabled()
  await page.getByRole('button', { name: '保存为草稿' }).click()
  await expect(page.getByText('草稿已保存')).toBeVisible()
  await expect(page.getByRole('button', { name: '启用版本监测' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '导出 Excel' })).toBeVisible()
})

test('粘贴需求可填写名称并贯穿草稿与导出文件名', async ({ page }) => {
  await page.goto('/pilot?data=mock')
  await page.getByRole('tab', { name: '粘贴或文件' }).click()
  await page.getByLabel('需求名称').fill('文件上传需求')
  await page.getByLabel('粘贴需求正文').fill('# 文件上传需求\n\nFR-01 单个文件不得超过 10MB。')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await page.getByRole('button', { name: '保存为草稿' }).click()
  await expect(page.getByRole('heading', { name: '文件上传需求 · 试点草稿' })).toBeVisible()
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 Excel' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('文件上传需求 · 试点草稿.xlsx')
})

test('GitHub 连接器只通过固定公开 API 读取 Issue', async ({ page }) => {
  await page.route('https://api.github.com/repos/acme/demo/issues/42', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        title: '优惠券核销异常',
        body: 'FR-01 每单最多使用 1 张优惠券；重复核销应返回冲突。',
        html_url: 'https://github.com/acme/demo/issues/42',
        user: { login: 'alice' },
        labels: [{ name: 'requirement' }],
      }),
    })
  })
  await page.goto('/pilot?data=mock')
  await page.getByRole('tab', { name: 'GitHub Issue' }).click()
  await page.getByLabel('公开 GitHub Issue 地址').fill('https://github.com/acme/demo/issues/42')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await expect(page.getByText('GitHub acme/demo#42')).toBeVisible()
  await expect(page.getByText(/已解析 1 条带编号需求/)).toBeVisible()
})

test('390 像素手机宽度下试点工作台不产生页面级横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/pilot?data=mock')
  await expect(page.getByRole('heading', { name: '把一份需求变成可核对、可导出的测试用例' })).toBeVisible()
  const overflow = await page.locator('.content').evaluate((element) => element.scrollWidth - element.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await expect(page.getByRole('heading', { name: '2. 核对证据与分支线索' })).toBeVisible()
  const reviewOverflow = await page.locator('.content').evaluate((element) => element.scrollWidth - element.clientWidth)
  expect(reviewOverflow).toBeLessThanOrEqual(1)
})

test('桌面端双玻璃面板圆角悬浮且来源页签切换有进退场动画', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/pilot?data=mock')
  await expect(page.getByRole('heading', { name: '把一份需求变成可核对、可导出的测试用例' })).toBeVisible()

  const shell = await page.evaluate(() => {
    const main = document.querySelector('.main') as HTMLElement
    const sidebar = document.querySelector('.sidebar') as HTMLElement
    const mainBox = main.getBoundingClientRect()
    const sidebarBox = sidebar.getBoundingClientRect()
    const style = getComputedStyle(main)
    const sidebarStyle = getComputedStyle(sidebar)
    return {
      leftGap: mainBox.left - sidebarBox.right,
      topGap: mainBox.top,
      rightGap: innerWidth - mainBox.right,
      bottomGap: innerHeight - mainBox.bottom,
      radius: style.borderRadius,
      sidebarLeft: sidebarBox.left,
      sidebarTop: sidebarBox.top,
      sidebarBottomGap: innerHeight - sidebarBox.bottom,
      sidebarWidth: sidebarBox.width,
      sidebarRadius: sidebarStyle.borderRadius,
    }
  })
  expect(Math.abs(shell.leftGap - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.topGap - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.rightGap - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.bottomGap - 8)).toBeLessThanOrEqual(0.5)
  expect(shell.radius).toBe('22px')
  expect(Math.abs(shell.sidebarLeft - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.sidebarTop - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.sidebarBottomGap - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(shell.sidebarWidth - 224)).toBeLessThanOrEqual(0.5)
  expect(shell.sidebarRadius).toBe('22px')

  const geometry = await page.evaluate(() => {
    const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect()
    const radius = (selector: string) => getComputedStyle(document.querySelector(selector)!).borderRadius
    return {
      titleLeft: box('.pilot-page-head h1').left,
      sectionLeft: box('.pilot-section h2').left,
      tabLeft: box('.pilot-segmented').left,
      sourceLeft: box('.pilot-source-body').left,
      previewLeft: box('.pilot-source-preview').left,
      actionLeft: box('.pilot-actions .btn').left,
      cardWidths: [...document.querySelectorAll<HTMLElement>('.pilot-sample-option')].map(item => item.getBoundingClientRect().width),
      radii: {
        head: radius('.pilot-page-head'),
        progress: radius('.pilot-progress'),
        section: radius('.pilot-section'),
        segmented: radius('.pilot-segmented'),
        sample: radius('.pilot-sample-option'),
        preview: radius('.pilot-source-preview'),
        button: radius('.pilot-actions .btn'),
      },
    }
  })
  const contentEdge = geometry.titleLeft
  for (const value of [geometry.sectionLeft, geometry.tabLeft, geometry.sourceLeft, geometry.previewLeft, geometry.actionLeft]) {
    expect(Math.abs(value - contentEdge)).toBeLessThanOrEqual(0.5)
  }
  expect(Math.max(...geometry.cardWidths) - Math.min(...geometry.cardWidths)).toBeLessThanOrEqual(0.5)
  expect(geometry.radii).toEqual({
    head: '24px',
    progress: '20px',
    section: '22px',
    segmented: '999px',
    sample: '16px',
    preview: '16px',
    button: '999px',
  })

  await page.getByRole('tab', { name: '粘贴或文件' }).click()
  const activeTabSwap = page.locator('.tab-swap-leave-active, .tab-swap-enter-active').first()
  expect(await activeTabSwap.count()).toBeGreaterThan(0)
  expect(await activeTabSwap.evaluate(node => getComputedStyle(node).transitionProperty)).toContain('filter')
  await expect(page.getByLabel('需求名称')).toBeVisible()

  await page.getByRole('tab', { name: 'GitHub Issue' }).click()
  expect(await page.locator('.tab-swap-leave-active, .tab-swap-enter-active').count()).toBeGreaterThan(0)
  await expect(page.getByLabel('公开 GitHub Issue 地址')).toBeVisible()

  await page.locator('.nav-item[href="/cases"]').click()
  await expect(page).toHaveURL(/\/cases/)
  expect(await page.locator('.page-motion').evaluate(node => getComputedStyle(node).animationName)).toContain('optical-page-enter')
})

