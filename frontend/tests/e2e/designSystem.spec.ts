import { expect, test, type Page } from '@playwright/test'

/**
 * 光学测试台设计契约。
 * 锁定 V3.3 落地的四件事：环境光学层、42/58 登录舞台、深钛黑令牌和非对称 Bento；
 * 所有接口均由本文件内存夹具响应，不访问真实服务、模型或生产数据。
 */

const ADMIN = {
  id: 'design-admin',
  username: '设计验收管理员',
  display_name: '设计验收管理员',
  email: null,
  role: 'admin',
  disabled: false,
  must_change_password: false,
  last_login_at: null,
  last_login_ip: null,
  created_at: '2026-12-19T00:00:00Z',
}

const OWNER = { ...ADMIN, id: 'design-owner', username: '设计验收负责人', role: 'owner' }

const ADMIN_OVERVIEW = {
  users: {
    total: 12,
    new_7d: 2,
    active_7d: 7,
    disabled: 1,
    by_role: {
      admin: { enabled: 2, disabled: 0 },
      owner: { enabled: 3, disabled: 1 },
      member: { enabled: 7, disabled: 0 },
      unknown: { enabled: 0, disabled: 0 },
    },
  },
  sessions: { total: 48, new_7d: 9, shared: 5 },
  tasks: { total_7d: 21, by_status: { succeeded: 15, running: 2, failed: 3, queued: 1 } },
  storage: { files: 25, bytes: 5 * 1024 * 1024, kb_count: 2, kb_docs: 13 },
  audit_24h: 18,
  top_actions: { profile_create: 6, profile_update: 5, profile_delete: 2 },
  recent_audit: [
    { id: 3, action: 'profile_create', target_type: 'profile', target_id: 'p-abc12345', user_name: 'Alice', ip: '10.0.0.1', ts: '2026-12-19T02:00:00+00:00' },
    { id: 2, action: 'profile_delete', target_type: 'profile', target_id: 'p-def67890', user_name: 'Bob', ip: '10.0.0.2', ts: '2026-12-19T01:30:00+00:00' },
  ],
  generated_at: '2026-12-19T02:10:00+00:00',
}

const OWNER_OVERVIEW = {
  generated_at: '2026-12-19T02:10:00+00:00',
  pending_case_sets: 6,
  expired_case_sets: 1,
  pending_reviews: 4,
  unassigned_reviews: 2,
  outstanding_reviews: 1,
  casegen: {
    '7d': { generated: 128, confirmed: 74, confirmed_ratio: 0.5781, truncated: false },
    '30d': { generated: 640, confirmed: 391, confirmed_ratio: 0.6109, truncated: false },
  },
  usage: {
    '7d': { calls: 186, prompt_tokens: 820000, completion_tokens: 164000, total_tokens: 984000, truncated: false },
    '30d': { calls: 742, prompt_tokens: 3260000, completion_tokens: 672000, total_tokens: 3932000, truncated: false },
  },
  members: { active: 11, disabled: 1, total: 12 },
  truncated: false,
}

const AGENT_UI = {
  version: 1,
  enabled: true,
  profile: {
    id: 'design-model',
    name: '设计验收模型',
    version: 'v1',
    model: 'design-chat',
    protocol: 'openai_chat',
    visibility: 'platform',
    is_builtin: true,
    owner_id: null,
    base_url: 'https://models.example.test/v1',
    has_api_key: true,
    usages: ['agent'],
    context_window: 128000,
    max_output_tokens: 8192,
    allowed_efforts: ['off', 'high'],
    default_effort: 'high',
  },
  profiles: [{
    id: 'design-model',
    name: '设计验收模型',
    version: 'v1',
    model: 'design-chat',
    protocol: 'openai_chat',
    allowed_efforts: ['off', 'high'],
    default_effort: 'high',
  }],
  agent: 'general',
  agents: [{ id: 'general', name: '通用助手', badge: '通用', description: '设计验收专家', default: true }],
  allowed_efforts: ['off', 'high'],
  default_effort: 'high',
  permissions: { write: true, trace: true, reasoning: true, interactions: true, settings: true },
  controller: { active: false, owned_by_actor: false },
  attachments: {
    upload_suffixes: ['.txt', '.docx', '.pdf'],
    inline_suffixes: ['.txt'],
    image_suffixes: [],
    max_bytes: 20971520,
    max_image_bytes: 4194304,
    content_required: true,
  },
}

/** 统一屏蔽外网字体并减少动画，保证截图和布局判断稳定。 */
async function stabilize(page: Page) {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.emulateMedia({ reducedMotion: 'reduce' })
}

/** 只拦截 API；页面模块与 Vite 资源保持正常加载。 */
async function routeApi(
  page: Page,
  user: Record<string, unknown> | null,
  responses: Record<string, unknown> = {},
) {
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') {
      return user
        ? route.fulfill({ json: user })
        : route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '未登录' } })
    }
    if (path === '/api/health') return route.fulfill({ json: { ok: true } })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path in responses) return route.fulfill({ json: responses[path] })
    return route.fulfill({ json: {} })
  })
}

test('登录页：四色光学层、42/58 玻璃舞台与深钛黑令牌', async ({ page }) => {
  await stabilize(page)
  await routeApi(page, null)
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/login')

  await expect(page.locator('.login-wrapper')).toBeVisible()
  await expect(page.locator('.ambient-mesh')).toHaveCount(1)
  await expect(page.locator('.login-main-card')).toHaveClass(/glass-specular/)

  const light = await page.evaluate(() => {
    const card = document.querySelector('.login-main-card') as HTMLElement
    const left = document.querySelector('.login-left-pane') as HTMLElement
    const mesh = document.querySelector('.ambient-mesh') as HTMLElement
    const styles = getComputedStyle(document.documentElement)
    return {
      cardWidth: card.getBoundingClientRect().width,
      leftWidth: left.getBoundingClientRect().width,
      bg: styles.getPropertyValue('--bg-canvas').trim().toLowerCase(),
      meshPosition: getComputedStyle(mesh).position,
      meshPointer: getComputedStyle(mesh).pointerEvents,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }
  })
  expect(light.bg).toBe('#dce3ec')
  expect(light.leftWidth / light.cardWidth).toBeGreaterThan(0.40)
  expect(light.leftWidth / light.cardWidth).toBeLessThan(0.45)
  expect(light.meshPosition).toBe('fixed')
  expect(light.meshPointer).toBe('none')
  expect(light.overflow).toBeLessThanOrEqual(1)

  await page.screenshot({ path: 'test-results/visual/design-login-light-desktop.png', animations: 'disabled', caret: 'hide' })
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  const dark = await page.evaluate(() => {
    const styles = getComputedStyle(document.documentElement)
    return {
      bg: styles.getPropertyValue('--bg-canvas').trim().toLowerCase(),
      accent: styles.getPropertyValue('--accent-ai').trim().toLowerCase(),
    }
  })
  expect(dark.bg).toBe('#050608')
  expect(dark.accent).toBe('#e2d4b7')
  await page.screenshot({ path: 'test-results/visual/design-login-dark-desktop.png', animations: 'disabled', caret: 'hide' })
})

test('平台概览：非对称 Bento、单页唯一宝石色场与零横向溢出', async ({ page }) => {
  await stabilize(page)
  await routeApi(page, ADMIN, { '/api/admin/overview': ADMIN_OVERVIEW })
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/admin')

  const cards = page.locator('.ao-card')
  await expect(cards).toHaveCount(5)
  await expect(cards.first()).toHaveClass(/gem-field--emerald/)
  const sizes = await cards.evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().width))
  expect(sizes[0]).toBeGreaterThan(sizes[2] + 40)
  expect(sizes[4]).toBeGreaterThan(sizes[3] + 80)
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)

  const sidebar = page.locator('.sidebar')
  await expect(sidebar).toHaveClass(/glass-specular/)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  const sidebarBox = (await sidebar.boundingBox())!
  await page.mouse.move(sidebarBox.x + sidebarBox.width / 2, sidebarBox.y + sidebarBox.height / 3)
  await expect.poll(() => sidebar.evaluate(el => el.style.getPropertyValue('--gx'))).not.toBe('')
  await expect.poll(async () => parseFloat(await sidebar.evaluate(el => getComputedStyle(el, '::after').opacity))).toBeGreaterThan(0.9)

  await page.screenshot({ path: 'test-results/visual/design-admin-light-desktop.png', animations: 'disabled', caret: 'hide' })
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  await page.screenshot({ path: 'test-results/visual/design-admin-dark-desktop.png', animations: 'disabled', caret: 'hide' })
})

test('团队概览：角色驾驶舱 Bento 在桌面与手机均保持完整', async ({ page }) => {
  await stabilize(page)
  await routeApi(page, OWNER, {
    '/api/owner/overview': OWNER_OVERVIEW,
    '/api/owner/pending-case-sets': { items: [], total: 0, offset: 0, limit: 20, truncated: false },
    '/api/owner/review-requests': { items: [], total: 0, offset: 0, limit: 10, truncated: false },
  })
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/owner')

  await expect(page.locator('.owner-title')).toHaveText('团队概览')
  const cards = page.locator('.owner-kpi')
  await expect(cards).toHaveCount(4)
  await expect(cards.first()).toHaveClass(/gem-field--emerald/)
  const sizes = await cards.evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().width))
  expect(sizes[0]).toBeGreaterThan(sizes[1] + 60)
  expect(sizes[3]).toBeGreaterThan(sizes[0] + 250)
  await page.screenshot({ path: 'test-results/visual/design-owner-light-desktop.png', animations: 'disabled', caret: 'hide' })

  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload()
  await expect(page.locator('.owner-page')).toBeVisible()
  const mobileOverflow = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    owner: (() => {
      const node = document.querySelector('.owner-page') as HTMLElement
      return node.scrollWidth - node.clientWidth
    })(),
  }))
  expect(mobileOverflow.page).toBeLessThanOrEqual(1)
  expect(mobileOverflow.owner).toBeLessThanOrEqual(1)
})

test('智能体空态：唯一 ThinkingOrb 活体与液态玻璃输入区', async ({ page }) => {
  await stabilize(page)
  await routeApi(page, ADMIN, {
    '/api/sessions': [],
    '/api/sessions/agent-ui': AGENT_UI,
    '/api/workspaces': [],
    '/api/profiles/reasoning-templates': [],
  })
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/agent')

  await expect(page.locator('.loop-empty-hero')).toBeVisible()
  const orb = page.locator('.loop-empty-hero .thinking-orb')
  await expect(orb).toHaveCount(1)
  const evidence = await orb.evaluate(canvas => {
    const element = canvas as HTMLCanvasElement
    const context = element.getContext('2d')
    if (!context) return { pixels: 0, width: 0, height: 0 }
    const pixels = context.getImageData(0, 0, element.width, element.height).data
    let nonzero = 0
    for (let index = 3; index < pixels.length; index += 4) {
      if (pixels[index] > 0) nonzero++
    }
    const box = element.getBoundingClientRect()
    return { pixels: nonzero, width: box.width, height: box.height }
  })
  expect(evidence.width).toBeGreaterThan(100)
  expect(evidence.height).toBeGreaterThan(100)
  expect(evidence.pixels).toBeGreaterThan(80)

  const composerStyle = await page.locator('.loop-composer').evaluate(node => {
    const styles = getComputedStyle(node)
    return { backdrop: styles.backdropFilter || styles.webkitBackdropFilter, radius: styles.borderRadius }
  })
  expect(composerStyle.backdrop).toContain('blur')
  expect(parseFloat(composerStyle.radius)).toBeGreaterThanOrEqual(20)

  await page.screenshot({ path: 'test-results/visual/design-agent-empty-light-desktop.png', animations: 'disabled', caret: 'hide' })
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'))
  await page.waitForTimeout(80)
  await page.screenshot({ path: 'test-results/visual/design-agent-empty-dark-desktop.png', animations: 'disabled', caret: 'hide' })
})

test('光学增强：登录舞台与环境光持续流动，减弱动态效果时全部停帧', async ({ page }) => {
  await routeApi(page, null)
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/login')
  await expect(page.locator('.login-main-card')).toBeVisible()

  const readMotion = () => page.evaluate(() => {
    const animation = (selector: string, pseudo?: string) => {
      const node = document.querySelector(selector)
      return node ? getComputedStyle(node, pseudo ?? null).animationName : ''
    }
    return {
      ambient: animation('.ambient-mesh'),
      ambientRibbon: animation('.ambient-mesh', '::before'),
      stageRim: animation('.login-main-card', '::before'),
      illustration: animation('.login-illustration'),
    }
  })

  const active = await readMotion()
  expect(active.ambient).toContain('optical-mesh-drift')
  expect(active.ambientRibbon).toContain('optical-ribbon-orbit')
  expect(active.stageRim).toContain('login-rim-orbit')
  expect(active.illustration).toContain('lens-focus')
  expect(active.illustration).toContain('login-art-float')

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.waitForTimeout(100)
  const reduced = await readMotion()
  expect(Object.values(reduced).every(name => name === 'none')).toBe(true)
})

test('光学增强：玻璃扫光、宝石轨道光与概览数据入场可观察且可停帧', async ({ page }) => {
  await routeApi(page, ADMIN, { '/api/admin/overview': ADMIN_OVERVIEW })
  await page.addInitScript(() => localStorage.setItem('data-theme', 'light'))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/admin')
  await expect(page.locator('.ao-card').first()).toBeVisible()
  await expect(page.locator('.ao-bar-fill').first()).toBeVisible()

  const readMotion = () => page.evaluate(() => {
    const animation = (selector: string, pseudo?: string) => {
      const node = document.querySelector(selector)
      return node ? getComputedStyle(node, pseudo ?? null).animationName : ''
    }
    return {
      glassSweep: animation('.ao-card:nth-child(2)', '::before'),
      gemOrbit: animation('.ao-card.gem-field', '::after'),
      gemLight: animation('.ao-card.gem-field', '::before'),
      marker: animation('.ao-card:nth-child(2) .ao-card-top', '::before'),
      barReveal: animation('.ao-bar-fill'),
    }
  })

  const active = await readMotion()
  expect(active.glassSweep).toContain('glass-sheen-sweep')
  expect(active.gemOrbit).toContain('gem-orbit')
  expect(active.gemLight).toContain('gem-field-shift')
  expect(active.marker).toContain('ao-marker-pulse')
  expect(active.barReveal).toContain('ao-bar-reveal')

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.waitForTimeout(100)
  const reduced = await readMotion()
  expect(Object.values(reduced).every(name => name === 'none')).toBe(true)
})
