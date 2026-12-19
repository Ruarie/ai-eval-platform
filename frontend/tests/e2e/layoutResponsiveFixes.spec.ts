import { expect, test, type Page } from '@playwright/test'

/**
 * 窄屏与主题回归契约（2026-11-18 UI 全量测试缺陷批次）。
 *
 * 背景：部署版本（d75bc840）在 1440×900 与 780×700 下存在三处布局缺陷：
 * 1. 深色模式下对话/轨迹标签栏沿用浅色底 rgba(255,255,255,.68)，选中标签
 *    （浅紫 #a5b4fc）落在浅底上对比度接近 1:1，文字不可读；
 * 2. 数据集详情顶栏在 ≤1440px 被 flex 压缩，标题断成窄列、状态徽标逐字竖排；
 * 3. 聊天壳写死 min-width:520px，780px 视口下比容器宽 100px，内部出现横向滚动条。
 * 另外移动端 390px 输入区控件被压成「思/考/高/强/度」竖排。
 *
 * 本文件锁定四条不变量：标签栏跟随主题、标题单行且徽标横排、聊天壳不溢出、
 * 输入区控件的思考强度文案保持横向可读。
 */

const USER = { id: 'u-1', username: '联调成员', display_name: '联调成员', email: null, role: 'admin', disabled: false, must_change_password: false, last_login_at: null, last_login_ip: null, created_at: '2026-01-01T00:00:00Z' }

const dataset = {
  id: 'ds-1', name: 'smoke-20 冒烟数据集', version: 3, row_count: 1, pending_complete_count: 1,
  metric: 'contain', owner: 'qa', column_schema: [], created_at: '2026-09-28T00:00:00Z',
}

const agentUi = {
  version: 1, enabled: true,
  profile: { id: 'p1', name: 'DeepSeek 协议档', version: 'v1', model: 'deepseek-chat', protocol: 'openai_chat', allowed_efforts: ['off', 'high'], default_effort: 'high' },
  profiles: [{ id: 'p1', name: 'DeepSeek 协议档', version: 'v1', model: 'deepseek-chat', protocol: 'openai_chat', allowed_efforts: ['off', 'high'], default_effort: 'high' }],
  agent: 'general',
  agents: [{ id: 'general', name: '通用助手', description: '平台默认助手', badge: '通用', default: true }],
  allowed_efforts: ['off', 'high'], default_effort: 'high',
  permissions: { write: true, trace: true, reasoning: true, interactions: true, settings: true },
  controller: { active: false, owned_by_actor: false },
  attachments: { upload_suffixes: ['.txt'], inline_suffixes: ['.txt'], image_suffixes: [], max_bytes: 20971520, max_image_bytes: 4194304, content_required: true },
}

/** 页面与 WS 都使用契约夹具：只验证布局，不把夹具当供应商闭环。 */
async function mockApis(page: Page, datasetRows = 1) {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => {
    const url = new URL(route.request().url())
    const path = url.pathname
    let body: unknown = {}
    if (path === '/api/auth/me') body = USER
    else if (path === '/api/auth/ws-ticket') body = { ticket: 'ticket', expires_in: 300 }
    else if (path === '/api/sessions') body = [{ id: 's1', title: '联调会话', owner_id: 'u-1', visibility: 'private', can_manage: true, can_delete: true, engine_version: 'agent_loop_v2', workspace_id: 'ws-1', workspace_name: '默认工作区', created_at: '2026-09-09T00:00:00Z' }]
    else if (path.endsWith('/agent-ui')) body = agentUi
    else if (path === '/api/notifications/unread-count') body = { unread: 0 }
    else if (path === '/api/datasets') body = { items: [{ ...dataset, row_count: datasetRows }] }
    else if (path === '/api/datasets/ds-1') body = { ...dataset, row_count: datasetRows }
    else if (path === '/api/datasets/ds-1/rows') body = {
      version: dataset.version,
      items: Array.from({ length: datasetRows }, (_, i) => ({ row_no: i + 1, question: `如何修改登录密码？${i + 1}`, reference: '在右上角修改。', context: null })),
    }
    else if (path === '/api/profiles') body = []
    else if (path === '/api/workspaces') body = []
    else if (path === '/api/kb') body = { items: [] }
    return route.fulfill({ json: body })
  })
  await page.routeWebSocket(/\/ws\//, () => { /* 静默握手：布局断言不依赖帧 */ })
}

test.describe('窄屏与主题布局契约', () => {
  test('深色模式下对话标签栏不保留浅色底，选中标签可读', async ({ page }) => {
    await mockApis(page)
    await page.addInitScript(() => localStorage.setItem('data-theme', 'dark'))
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/agent')
    const bar = page.locator('.loop-tabs')
    await expect(bar).toBeVisible()
    const style = await bar.evaluate((el) => {
      const cs = getComputedStyle(el)
      const active = el.querySelector('.workspace-tab.active')
      return { bg: cs.backgroundColor, color: active ? getComputedStyle(active).color : '' }
    })
    // 浅色态的 rgba(255,255,255,.68) 在深色下会形成浅色带；深色必须是透明或深色底。
    expect(style.bg === 'rgba(0, 0, 0, 0)' || style.bg.startsWith('rgba(15') || style.bg.startsWith('rgb(1')).toBe(true)
    expect(style.color).not.toBe('rgb(97, 119, 106)')
  })

  test('1440px 数据集顶栏标题单行、徽标横排', async ({ page }) => {
    await mockApis(page)
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/datasets')
    const title = page.locator('.main-dataset-title')
    await expect(title).toBeVisible()
    const box = await title.boundingBox()
    expect(box!.height).toBeLessThan(32)               // 竖排时会断成 4 行、高度 > 60
    const badges = page.locator('.title-row > *:not(.main-dataset-title)')
    const count = await badges.count()
    expect(count).toBeGreaterThanOrEqual(2)
    for (let i = 0; i < count; i++) {
      const b = await badges.nth(i).boundingBox()
      expect(b!.height).toBeLessThan(26)               // 逐字竖排会拉高到 100px 以上
      expect(b!.width).toBeGreaterThan(24)
    }
  })

  test('780px 聊天区不产生内部横向溢出', async ({ page }) => {
    await mockApis(page)
    await page.setViewportSize({ width: 780, height: 700 })
    await page.goto('/agent')
    await expect(page.locator('.agent-layout')).toBeVisible()
    const sizes = await page.evaluate(() => {
      const layout = document.querySelector('.agent-layout') as HTMLElement
      const shell = document.querySelector('.loop-chat-shell') as HTMLElement
      return { layoutOver: layout.scrollWidth - layout.clientWidth, shellOver: shell ? shell.scrollWidth - shell.clientWidth : 0 }
    })
    expect(sizes.layoutOver).toBeLessThanOrEqual(1)
    expect(sizes.shellOver).toBeLessThanOrEqual(16)    // 仅允许缩放手柄（绝对定位）外溢
  })

  test('390px 输入区思考强度文案保持横向可读', async ({ page }) => {
    await mockApis(page)
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/agent')
    const copy = page.locator('.thinking-copy')
    await expect(copy).toBeVisible()
    const box = await copy.boundingBox()
    expect(box!.width).toBeGreaterThan(24)             // 被压缩时宽度只有 11px
    expect(box!.height).toBeLessThan(40)               // 竖排时高度 55px
    const model = page.locator('.composer-bottom .model-trigger').filter({ hasText: 'deepseek' })
    const modelBox = await model.boundingBox()
    expect(modelBox!.width).toBeGreaterThan(60)        // 被截成「de…」时只有 60px 出头
  })
})

test('390px 数据集页面在 flush 布局内可纵向滚动到底部', async ({ page }) => {
  await mockApis(page, 24)
  await page.setViewportSize({ width: 390, height: 700 })
  await page.goto('/datasets')
  await expect(page.locator('.main-dataset-title')).toBeVisible()
  await expect(page.locator('.table-pagination-bar')).toContainText('24')
  const workbench = page.locator('.datasets-workbench')
  await expect(workbench).toBeVisible()
  const metrics = await workbench.evaluate(el => ({
    overflowY: getComputedStyle(el).overflowY,
    scrollHeight: el.scrollHeight,
    clientHeight: el.clientHeight,
  }))
  expect(['auto', 'scroll']).toContain(metrics.overflowY)
  expect(metrics.scrollHeight).toBeGreaterThan(metrics.clientHeight)
  await workbench.evaluate(el => { el.scrollTop = el.scrollHeight })
  expect(await workbench.evaluate(el => el.scrollTop)).toBeGreaterThan(0)
  // 外层 flush 容器不应承担滚动或把可用高度撑出页面。
  const overflow = await page.locator('.content').evaluate(el => el.scrollHeight - el.clientHeight)
  expect(overflow).toBeLessThanOrEqual(1)
})

test('中屏导航可临时展开并用 Esc 收起，退出入口与桌面偏好始终保留', async ({ page }) => {
  await mockApis(page)
  await page.setViewportSize({ width: 1024, height: 720 })
  await page.goto('/agent')
  const toggle = page.locator('.sidebar-fold')
  const sidebar = page.locator('#app-sidebar')
  const content = page.locator('.main')
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await expect(sidebar.getByRole('button', { name: '退出登录' })).toBeInViewport()
  const width = await content.evaluate(el => el.clientWidth)
  const mainShell = await content.evaluate(el => {
    const box = el.getBoundingClientRect()
    return {
      top: box.top,
      rightGap: innerWidth - box.right,
      bottomGap: innerHeight - box.bottom,
      radius: getComputedStyle(el).borderRadius,
    }
  })
  expect(Math.abs(mainShell.top - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(mainShell.rightGap - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(mainShell.bottomGap - 8)).toBeLessThanOrEqual(0.5)
  expect(mainShell.radius).toBe('22px')
  await toggle.press('Enter')
  await expect(sidebar.locator('.nav-item.active .nav-label')).toBeVisible()
  await expect(content).toHaveAttribute('inert', '')
  expect(await content.evaluate(el => el.clientWidth)).toBe(width)
  const drawer = await sidebar.evaluate(el => {
    const box = el.getBoundingClientRect()
    return {
      left: box.left,
      top: box.top,
      bottomGap: innerHeight - box.bottom,
      radius: getComputedStyle(el).borderRadius,
    }
  })
  expect(Math.abs(drawer.left - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(drawer.top - 8)).toBeLessThanOrEqual(0.5)
  expect(Math.abs(drawer.bottomGap - 8)).toBeLessThanOrEqual(0.5)
  expect(drawer.radius).toBe('22px')
  await page.keyboard.press('Escape')
  await expect(toggle).toBeFocused()
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await expect(content).not.toHaveAttribute('inert')
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await toggle.click()
  await page.reload()
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await expect(sidebar.getByRole('link', { name: '用例', exact: true })).toBeVisible()
  await expect(sidebar.getByRole('button', { name: '退出登录' })).toBeInViewport()
})

test('手机菜单收起后移出键盘顺序，关闭恢复焦点，换页不遮挡正文', async ({ page }) => {
  await mockApis(page)
  await page.setViewportSize({ width: 390, height: 720 })
  await page.goto('/agent')
  const trigger = page.getByRole('button', { name: '打开导航菜单' })
  const sidebar = page.locator('#app-sidebar')
  await expect(sidebar).toBeHidden()
  await trigger.click()
  await expect(sidebar.locator('.sidebar-fold')).toBeFocused()
  await expect(sidebar.getByRole('button', { name: '修改密码' })).toBeInViewport()
  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
  await expect(sidebar).toHaveAttribute('inert', '')
  await trigger.click()
  await sidebar.locator('a[href="/datasets"]').click()
  await expect(page.locator('.main-dataset-title')).toBeVisible()
  await expect(sidebar).toBeHidden()
  await expect(page.locator('.mobile-nav-backdrop')).toHaveCount(0)
  await expect(page.locator('.main')).not.toHaveAttribute('inert')
})

test('手机数据集工具栏和分页适应可用宽度，聚焦搜索不导致控件跳动', async ({ page }) => {
  await mockApis(page, 24)
  await page.setViewportSize({ width: 390, height: 700 })
  await page.goto('/datasets')
  const input = page.locator('.table-search-input')
  await expect(input).toBeVisible()
  const before = await input.evaluate(el => el.clientWidth)
  await input.focus()
  expect(await input.evaluate(el => el.clientWidth)).toBe(before)
  for (const selector of ['.main-toolbar', '.toolbar-tools', '.table-pagination-bar', '.datasets-workbench']) {
    const region = page.locator(selector)
    await expect(region).toBeVisible()
    expect(await region.evaluate(el => el.scrollWidth - el.clientWidth), selector).toBeLessThanOrEqual(1)
  }
  await page.locator('.table-pagination-bar').scrollIntoViewIfNeeded()
  await expect(page.locator('.table-pagination-bar')).toBeInViewport()
  // 回到表头仍能直接点中合成按钮，不能被相邻的待补全标签遮挡。
  await page.getByRole('button', { name: '自动合成新数据集' }).click()
  await expect(page.locator('.n-drawer')).toBeInViewport()
})

test('数据集全选框可用键盘切换，局部选中有单独的可访问状态', async ({ page }) => {
  await mockApis(page, 3)
  await page.addInitScript(() => localStorage.setItem('data-theme', 'dark'))
  await page.goto('/datasets')
  const all = page.getByRole('checkbox', { name: '全选当前页所有行' })
  const rows = page.locator('tbody .data-row [role="checkbox"]')
  await expect(rows).toHaveCount(3)
  await expect(all).toBeVisible()
  await expect(all).toHaveCSS('border-top-color', 'rgb(134, 155, 181)')
  await rows.first().press('Space')
  await expect(all).toHaveAttribute('aria-checked', 'mixed')
  await all.press('Space')
  await expect(all).toBeChecked()
  await expect(page.locator('tbody .data-row .clean-chk-box.checked')).toHaveCount(3)
  await all.press('Enter')
  await expect(all).not.toBeChecked()
  await expect(page.locator('.floating-batch-dock')).toHaveCount(0)
})

test('智能体示例保留输入的需求，连点不重复追加或向后台发送', async ({ page }) => {
  await mockApis(page)
  const writes: string[] = []
  page.on('request', req => {
    if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/sessions') writes.push(req.url())
  })
  await page.goto('/agent')
  const composer = page.getByRole('textbox', { name: '消息', exact: true })
  const start = '仅测试会员订单，金额上限 500 元。'
  await composer.fill(start)
  const prompt = page.getByRole('button', { name: /生成测试用例/ })
  await prompt.click()
  await prompt.click()
  await expect(composer).toHaveValue(start + '\n根据需求文档生成测试用例草稿')
  await expect(composer).toBeFocused()
  expect(writes).toEqual([])
})

test('手机会话抽屉支持 Esc 和新建后收起，会话复选框不误开会话', async ({ page }) => {
  await mockApis(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/agent')
  const trigger = page.getByRole('button', { name: '折叠/展开会话列表' })
  await trigger.click()
  const close = page.getByRole('button', { name: '关闭会话列表' })
  await expect(close).toBeFocused()
  await expect(page.locator('.chat-main')).toHaveAttribute('inert', '')
  const checkbox = page.getByRole('checkbox', { name: '选择会话：联调会话' })
  await checkbox.press('Space')
  await expect(checkbox).toBeChecked()
  await expect(page.locator('.chat-head-title')).toHaveText('新会话')
  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
  await trigger.click()
  await page.getByRole('button', { name: '+ 新建会话' }).click()
  await expect(trigger).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByRole('textbox', { name: '消息', exact: true })).toBeVisible()
})

test('数据集合成抽屉跟随窗口宽度，深色下三种模式可区分且输入框边界可见', async ({ page }) => {
  await mockApis(page)
  await page.addInitScript(() => localStorage.setItem('data-theme', 'dark'))
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto('/datasets')
  await page.getByRole('button', { name: '自动合成新数据集' }).click()
  const drawer = page.locator('.n-drawer')
  await expect(drawer).toHaveCSS('width', '640px')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(drawer).toHaveCSS('width', '390px')
  await expect(drawer.locator('.drawer-step-bar [aria-current="step"]')).toContainText('合成配置')
  const tabs = drawer.getByRole('group', { name: '合成模式' })
  await expect(tabs).toHaveCSS('display', 'grid')
  await expect(tabs.getByRole('button', { name: '场景合成' })).toHaveAttribute('aria-pressed', 'true')
  await expect(drawer.locator('.n-base-selection__border').first()).toHaveCSS('border-top-color', 'rgb(82, 105, 129)')
  await tabs.getByRole('button', { name: '文档提取' }).click()
  await expect(tabs.locator('[aria-pressed="true"]')).toHaveText('文档提取')
  await expect(drawer.locator('.mode-fields:visible .n-input__border')).toHaveCSS('border-top-color', 'rgb(82, 105, 129)')
  await expect(drawer.getByRole('button', { name: '生成候选样本 →' })).toBeInViewport({ ratio: 1 })
  expect(await drawer.locator('.n-drawer-body-content-wrapper').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
})

test('手机全局搜索可直接关闭并归还焦点', async ({ page }) => {
  await mockApis(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/agent')
  const search = page.getByRole('button', { name: '全局搜索', exact: true })
  await search.click()
  await expect(page.getByRole('textbox', { name: '全局搜索关键词' })).toBeFocused()
  await page.getByRole('button', { name: '关闭全局搜索' }).click()
  await expect(page.getByRole('dialog', { name: '全局搜索' })).toHaveCount(0)
  await expect(search).toBeFocused()

  // 部分触屏浏览器点击按钮时不会先把焦点交给它。
  const composer = page.getByRole('textbox', { name: '消息', exact: true })
  await composer.focus()
  await search.dispatchEvent('click')
  await expect(page.getByRole('textbox', { name: '全局搜索关键词' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(search).toBeFocused()

  await composer.focus()
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('textbox', { name: '全局搜索关键词' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(composer).toBeFocused()
})
