import { expect, test, type Page } from '@playwright/test'

/** 管理端运行时治理页真实壳层回归：只使用浏览器替身 API，不读写真实设置。 */
const ADMIN = {
  id: 'admin-user', username: 'admin-user', display_name: '管理测试成员', role: 'admin',
  disabled: false, must_change_password: false, created_at: '2026-12-02T00:00:00Z',
}

interface SettingsWrite {
  method: string
  pathname: string
  body: Record<string, unknown>
}

/** 注册管理端登录与设置替身接口；记录 GET 次数和 PUT 写入体。 */
async function setup(page: Page, initialSettings: Record<string, unknown>) {
  let current: Record<string, unknown> = { ...initialSettings }
  const writes: SettingsWrite[] = []
  let settingsReads = 0
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route('**/api/**', route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    // 只接管后端接口：/src/api/*.ts 等模块请求必须放行，否则页面白屏。
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') return route.fulfill({ json: ADMIN })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/admin/settings') {
      if (req.method() === 'PUT') {
        const body = (req.postDataJSON() || {}) as Record<string, unknown>
        writes.push({ method: 'PUT', pathname: path, body })
        current = { ...current, ...body }
        return route.fulfill({ json: current })
      }
      settingsReads++
      return route.fulfill({ json: current })
    }
    return route.fulfill({ json: {} })
  })
  return { writes, settingsReads: () => settingsReads }
}

test('运行时治理页仅展示全局默认权限等级，旧心跳/超时/严格占槽控件与压测文案消失', async ({ page }) => {
  const state = await setup(page, {
    agent_profile_id: 'profile-a',
    permission_tier_default: 'tier2',
    runtime: { ws_ping_s: 15, ws_timeout_s: 45, strict_session_slot: true },
  })
  await page.goto('/admin/profiles?tab=runtime')
  const panel = page.locator('.runtime-governance-panel')
  await expect(panel).toBeVisible({ timeout: 15000 })
  // 后端旧 runtime 字段仍随 GET 返回，但页面不再回填、展示或提交它们。
  await expect(page.locator('.runtime-tier-select-wrap')).toContainText('帮我批准')
  await expect(panel.getByText('全局默认权限等级', { exact: true })).toBeVisible()
  await expect(panel.getByText('WebSocket 会话与连接参数')).toHaveCount(0)
  await expect(panel.getByText('会话占槽与并发互斥规则')).toHaveCount(0)
  await expect(panel.getByText('心跳 Ping 间隔', { exact: false })).toHaveCount(0)
  await expect(panel.getByText('连接超时断开', { exact: false })).toHaveCount(0)
  await expect(panel.getByText('WS Ticket 授权 TTL', { exact: false })).toHaveCount(0)
  await expect(panel.getByText('严格会话占槽互斥', { exact: false })).toHaveCount(0)
  await expect(panel.getByText('压测子任务', { exact: false })).toHaveCount(0)
  await expect(panel.locator('.n-input-number')).toHaveCount(0)
  await expect(panel.locator('.n-switch')).toHaveCount(0)
  await expect(panel.getByText('此页仅配置全局默认权限等级', { exact: false })).toBeVisible()
  // 改为档3 后保存，PUT 只携带 permission_tier_default，不再回写旧 runtime 字段。
  await panel.locator('.runtime-tier-select-wrap .n-base-selection').click()
  await page.locator('.n-base-select-option').filter({ hasText: '档3 完全访问' }).click()
  await expect(page.locator('.runtime-tier-select-wrap')).toContainText('完全访问')
  await panel.getByRole('button', { name: '保存运行时治理参数' }).click()
  await expect.poll(() => state.writes.length).toBe(1)
  expect(state.writes[0]).toMatchObject({
    method: 'PUT', pathname: '/api/admin/settings', body: { permission_tier_default: 'tier3' },
  })
  expect(Object.keys(state.writes[0].body)).toEqual(['permission_tier_default'])
  await expect(page.getByText('全局默认权限等级已更新', { exact: true })).toBeVisible()
})

test('旧设置缺省权限档时回退档1，仅含兼容 runtime 字段也不影响加载与保存', async ({ page }) => {
  const state = await setup(page, {
    runtime: { ws_ping_s: 30, ws_timeout_s: 90, strict_session_slot: false },
  })
  await page.goto('/admin/profiles?tab=runtime')
  const panel = page.locator('.runtime-governance-panel')
  await expect(panel).toBeVisible({ timeout: 15000 })
  await expect(page.locator('.runtime-tier-select-wrap')).toContainText('请求批准')
  await panel.getByRole('button', { name: '保存运行时治理参数' }).click()
  await expect.poll(() => state.writes.length).toBe(1)
  expect(state.writes[0].body).toEqual({ permission_tier_default: 'tier1' })
  expect(state.settingsReads()).toBe(1)
  await expect(panel.getByText('压测子任务', { exact: false })).toHaveCount(0)
})
