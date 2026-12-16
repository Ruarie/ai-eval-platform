import { expect, test, type Page } from '@playwright/test'

/**
 * 确认期限响应式到期回归（frontend-4）。
 *
 * 草稿打开时尚未到期，页面停留期间跨过 expires_at 后，必须立即显示“确认已超时”，
 * 关闭仍在编辑的单元格并禁用新增/保存/确认，Ctrl+S 也不能发出保存请求。
 * 夹具只使用内存 HTTP 桩，不连接真实数据库或模型。
 */

/** 真实应用所需的已登录成员夹具（仅拦截 HTTP，不连接真实后端）。 */
const USER = {
  id: 'u-1', username: '联调成员', display_name: '联调成员', email: null, role: 'admin',
  disabled: false, must_change_password: false, last_login_at: null, last_login_ip: null,
  created_at: '2026-01-01T00:00:00Z',
}

/** 单行用例夹具：字段与后端 CaseOut 同形。 */
function row() {
  return {
    id: 'row-a', code: 'TC-001', name: '原始用例', strategy: '正向', priority: 'HX',
    module: '账户', submodule: '登录', feature_point: '身份验证', precondition: '已有账号',
    steps: '1. 登录', expected: '登录成功', test_type: '回归', mapped: true, pending_complete: false,
  }
}

/** 挂载真实 Cases 页夹具，并按传入的过期时间构造草稿。 */
async function setup(page: Page, options: { expiresAt?: string } = {}) {
  const saves: Record<string, unknown>[] = []
  const confirms: string[] = []
  const set = {
    id: 'a', task_id: null, name: '用例集A', status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [],
    ...(options.expiresAt ? { expires_at: options.expiresAt } : {}),
  }
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/case-sets') return route.fulfill({ json: { items: [set] } })
    if (path === '/api/case-sets/a' && route.request().method() === 'GET') {
      return route.fulfill({ json: { ...set, cases: [row()] } })
    }
    if (path === '/api/case-sets/a/cases') {
      saves.push(route.request().postDataJSON())
      return route.fulfill({ json: { items: [row()], revision: set.revision + 1, checks: [] } })
    }
    if (path === '/api/case-sets/a/confirm') {
      confirms.push('a')
      return route.fulfill({ json: { ...set, status: 'confirmed' } })
    }
    return route.fulfill({ json: { items: [] } })
  })
  await page.goto('/tests/cases-audit-fixture.html')
  await expect(page.locator('.data-row')).toHaveCount(1)
  return { saves, confirms }
}

/** 通过真实 App/MainLayout 挂载路由守卫，验证过期草稿的离开确认。 */
async function setupApp(page: Page, expiresAt: string) {
  const saves: Record<string, unknown>[] = []
  const set = {
    id: 'a', task_id: null, name: '用例集A', status: 'generated',
    revision: 0, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [], expires_at: expiresAt,
  }
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route('**/api/**', route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') return route.fulfill({ json: USER })
    if (path === '/api/health') return route.fulfill({ json: { commit: 'fixture', build_time: '' } })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/case-sets') return route.fulfill({ json: { items: [set] } })
    if (path === '/api/case-sets/a' && request.method() === 'GET') {
      return route.fulfill({ json: { ...set, cases: [row()] } })
    }
    if (path === '/api/case-sets/a/cases') {
      saves.push(request.postDataJSON())
      return route.fulfill({ json: { items: [row()], revision: set.revision + 1, checks: [] } })
    }
    return route.fulfill({ json: { items: [] } })
  })
  await page.goto('/cases?set_id=a')
  await expect(page.locator('.main-dataset-title')).toHaveText(set.name)
  await expect(page.locator('.data-row')).toHaveCount(1)
  return { saves }
}

test('草稿在页面停留期间跨过确认期限后立即只读并关闭编辑', async ({ page }) => {
  // 固定时钟：到期时间为 60 秒后，足以断言未到期状态，再快进跨过期限。
  await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') })
  const ctx = await setup(page, { expiresAt: '2026-12-16T10:01:00Z' })
  await expect(page.locator('.main-toolbar .status-badge')).toHaveText('草稿待审')
  await expect(page.locator('.status-badge-amber')).toHaveText('剩余 1h 确认')
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeEnabled()
  await expect(page.getByRole('button', { name: '确认入库用例集' })).toBeEnabled()
  // 初始无修改时保存按钮禁用；新增一行后变为可保存并自动进入名称单元格编辑。
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeDisabled()
  await page.getByRole('button', { name: '新增测试用例' }).click()
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  await expect(page.locator('.inline-input')).toHaveCount(1)

  // 快进 61 秒跨过确认期限。
  await page.clock.runFor(61000)
  await expect(page.locator('.main-toolbar .status-badge')).toHaveText('确认已超时')
  await expect(page.locator('.readonly-hint')).toHaveText('确认已超时')
  await expect(page.locator('.status-badge-amber')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '新增测试用例' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '确认入库用例集' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeDisabled()
  // 跨界时仍打开的单元格编辑器被关闭，避免继续输入无法保存的内容。
  await expect(page.locator('.inline-input')).toHaveCount(0)
  // Ctrl+S 不再触发保存请求，也不发生确认/入库。
  await page.keyboard.press('Control+s')
  await page.waitForTimeout(100)
  expect(ctx.saves).toHaveLength(0)
  expect(ctx.confirms).toHaveLength(0)
})

test('确认超时后离开未保存草稿提供明确放弃出口', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') })
  const ctx = await setupApp(page, '2026-12-16T10:01:00Z')
  await page.getByRole('button', { name: '新增测试用例' }).click()
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()
  await page.clock.runFor(61000)
  await expect(page.locator('.main-toolbar .status-badge')).toHaveText('确认已超时')

  // 过期后“保存并离开”必然失败，应改为可直接放弃修改并离开。
  await page.locator('.nav-item').filter({ hasText: '历史数据集' }).click()
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  await expect(page.getByRole('button', { name: '保存并离开' })).toHaveCount(0)
  await page.getByRole('button', { name: '放弃修改并离开' }).click()
  await expect(page).toHaveURL(/\/datasets$/)
  expect(ctx.saves).toHaveLength(0)
})

test('在已编辑单元格内点击不会覆盖原始值，到期取消后恢复原值', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') })
  await setup(page, { expiresAt: '2026-12-16T10:01:00Z' })
  const nameCell = page.locator('td[data-case-field="name"]').first()
  await nameCell.click()
  const input = page.locator('.inline-input')
  await expect(input).toHaveCount(1)
  await input.fill('修改后的名称')
  // 点击输入框本身会冒泡到 td；不得把 original 覆盖成“修改后的名称”。
  await input.click()
  await page.clock.runFor(61000)
  await expect(page.locator('.inline-input')).toHaveCount(0)
  await expect(nameCell).toHaveText('原始用例')
})
