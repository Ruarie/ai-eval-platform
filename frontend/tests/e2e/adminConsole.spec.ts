import { expect, test, type Page } from '@playwright/test'

/**
 * 管理后台 UI 契约：概览 / 审计。
 *
 * 后端聚合口径由 backend/api/tests/test_admin_overview.py 覆盖；这里锁定前端：
 * 1. 概览把五组数字与任务分布渲染出来，不出现「—」占位（数据齐的情况）；
 * 2. 审计支持明确分页和服务端动作筛选，草稿未提交不改变结果。
 */

const USER = {
  id: 'u-1', username: 'admin', display_name: '管理员', email: null, role: 'admin',
  disabled: false, must_change_password: false, last_login_at: null, last_login_ip: null,
  created_at: '2026-01-01T00:00:00Z',
}

const OVERVIEW = {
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
    { id: 3, action: 'profile_create', target_type: 'profile', target_id: 'p-abc12345', user_name: 'Alice', ip: '10.0.0.1', ts: '2026-11-19T02:00:00+00:00' },
    { id: 2, action: 'profile_delete', target_type: 'profile', target_id: 'p-def67890', user_name: 'Bob', ip: '10.0.0.2', ts: '2026-11-19T01:30:00+00:00' },
  ],
  generated_at: '2026-11-19T02:10:00+00:00',
}

const AUDIT = {
  total: 60,
  items: Array.from({ length: 60 }, (_, i) => ({
    id: 60 - i,
    at: '2026-11-19T01:00:00+00:00',
    actor_id: 'u-1',
    actor_name: '管理员',
    action: i % 3 === 0 ? 'profile_delete' : 'profile_create',
    target: { type: 'profile', id: `p-${String(i).padStart(8, '0')}` },
    detail: {},
    ip: '10.0.0.1',
  })),
}

async function mockAdmin(page: Page) {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path === '/api/auth/me') return route.fulfill({ json: USER })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/admin/overview') return route.fulfill({ json: OVERVIEW })
    if (path === '/api/admin/role-enforcement') {
      return route.fulfill({
        json: {
          mode: 'audit',
          generated_at: '2026-12-17T02:10:00+00:00',
          audit: {
            action: 'role_guard_would_deny',
            total: 2,
            truncated: false,
            scanned: 2,
            by_route: [{
              method: 'POST',
              route_template: '/api/dispatch/config',
              actor_role: 'member',
              required_role: 'admin',
              count: 2,
            }],
            recent: [],
          },
          enforce: { total: 0, truncated: false, counters: [] },
        },
      })
    }
    if (path === '/api/admin/audit-actions') {
      return route.fulfill({
        json: {
          items: [
            { action: 'profile_create', count: 40 },
            { action: 'profile_delete', count: 20 },
          ],
        },
      })
    }
    if (path === '/api/admin/audit-logs') {
      const url = new URL(req.url())
      const action = url.searchParams.get('action')
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 50)
      const matched = action ? AUDIT.items.filter(item => item.action === action) : AUDIT.items
      return route.fulfill({
        json: { items: matched.slice(offset, offset + limit), total: matched.length },
      })
    }
    return route.fulfill({ json: {} })
  })
}

test('平台概览：五组指标与任务分布渲染', async ({ page }) => {
  await mockAdmin(page)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/admin')

  await expect(page.getByRole('heading', { name: '平台概览' })).toBeVisible()
  const cards = page.locator('.ao-card')
  await expect(cards).toHaveCount(5)
  await expect(cards.nth(0)).toContainText('12')
  await expect(cards.nth(1)).toContainText('48')
  await expect(cards.nth(3)).toContainText('5.0 MB')

  // 任务状态：成功 / 执行中 / 失败 / 排队中 四条
  await expect(page.locator('.ao-panel').first()).toContainText('任务状态')
  await expect(page.locator('.ao-panel').first().locator('.ao-bar')).toHaveCount(4)
  const rolePanel = page.locator('.ao-panel').nth(2)
  await expect(rolePanel).toContainText('角色分布')
  await expect(rolePanel).toContainText('管理员')
  await expect(rolePanel).toContainText('启用 3 · 停用 1')
  // 最近操作表：两条，操作人已解析
  await expect(page.locator('.ao-table tbody tr')).toHaveCount(2)
  await expect(page.locator('.ao-table')).toContainText('Alice')
  // 不再出现未解析的占位
  await expect(page.locator('.ao-table')).not.toContainText('成员 u-1')
})

test('审计日志：默认分页、下一页与显式动作查询', async ({ page }) => {
  await mockAdmin(page)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/admin/audit')

  await expect(page.getByRole('heading', { name: '审计日志' })).toBeVisible()
  await expect(page.locator('.aa-enforcement')).toContainText('灰度观察（audit）')
  await expect(page.locator('.aa-enforcement')).toContainText('audit would-deny 2')
  await expect(page.locator('.aa-total')).toContainText('共 60 条')
  await expect(page.locator('.aa-table tbody tr').first()).toContainText('管理员')
  // 默认一页 50 行
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)

  const next = page.waitForRequest(request => {
    const url = new URL(request.url())
    return url.pathname === '/api/admin/audit-logs' && url.searchParams.get('offset') === '50'
  })
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await next
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(10)
  await expect(page.locator('.aa-pagination')).toContainText('显示第 51–60 条')
  await expect(page.getByRole('button', { name: '下一页', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: '上一页', exact: true }).click()
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)

  // 按动作过滤：profile_delete 每 3 条一个 → 20 行
  await page.locator('.aa-filters .n-select').click()
  await page.locator('.n-base-select-option', { hasText: '删除协议档' }).click()
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(50)
  await expect(page.locator('.aa-draft-note')).toBeVisible()
  const filtered = page.waitForRequest(request => {
    const url = new URL(request.url())
    return url.pathname === '/api/admin/audit-logs' && url.searchParams.get('action') === 'profile_delete'
      && url.searchParams.get('offset') === '0' && url.searchParams.get('limit') === '50'
  })
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await filtered
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(20)
  await expect(page.locator('.aa-total')).toHaveText('共 20 条')
  await expect(page.locator('.aa-applied')).toContainText('删除协议档')
})

test('手机概览仅表格内部可横滚，零任务状态没有虚假色条', async ({ page }) => {
  await mockAdmin(page)
  await page.route('**/api/admin/overview', route => route.fulfill({ json: {
    ...OVERVIEW, tasks: { total_7d: 5, by_status: { succeeded: 5, failed: 0 } },
  } }))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/admin')
  const bars = page.locator('.ao-bars .ao-bar-fill')
  await expect(bars).toHaveCount(2)
  await expect(bars.last()).toHaveCSS('width', '0px')
  expect(await bars.first().evaluate(el => el.clientWidth)).toBeGreaterThan(0)
  const overflow = await page.locator('.ao-page, .ao-cards, .ao-grid, .content').evaluateAll(
    nodes => nodes.map(el => el.scrollWidth - el.clientWidth),
  )
  expect(overflow).toHaveLength(4)
  expect(Math.max(...overflow)).toBeLessThanOrEqual(1)
  const table = page.getByRole('region', { name: '最近操作明细' })
  expect(await table.evaluate(el => el.scrollWidth > el.clientWidth && getComputedStyle(el).overflowX === 'auto')).toBe(true)
})
