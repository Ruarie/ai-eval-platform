import { expect, test, type Page } from '@playwright/test'

/**
 * 退出登录放行未保存守卫回归（frontend-5）。
 *
 * 用户在用例页存在未保存编辑时点击退出：普通站内导航仍弹出未保存确认，
 * 确认退出后必须回到登录页，不能被守卫“留在本页”拦截，也不能触发保存请求。
 * 使用真实 App/MainLayout 与内存 HTTP 桩，不连接真实后端。
 */

const USER = {
  id: 'u-1',
  username: '联调成员',
  display_name: '联调成员',
  email: null,
  role: 'admin',
  disabled: false,
  must_change_password: false,
  last_login_at: null,
  last_login_ip: null,
  created_at: '2026-01-01T00:00:00Z',
}

const generatedSet = {
  id: 'gen-1', task_id: null, name: '支付链路草稿用例集', status: 'generated',
  revision: 1, generated_count: 1, confirmed_count: 0, checks: [], column_schema: [],
}

/** 单行用例夹具：字段与后端 CaseOut 同形。 */
function row() {
  return {
    id: 'row-1', code: 'TC-001', name: '余额充足场景下完成支付', strategy: '正向', priority: 'HX',
    module: '收银台', submodule: '支付', feature_point: '正常支付',
    precondition: '已登录且余额充足', steps: '1. 提交订单；2. 余额支付', expected: '支付成功',
    test_type: '回归', mapped: true, pending_complete: false,
  }
}

/** 打开真实用例工作台并拦截鉴权、用例集与登出接口。 */
async function setup(page: Page) {
  const saves: Record<string, unknown>[] = []
  let logoutCalls = 0
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route('**/api/**', route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') return route.fulfill({ json: USER })
    if (path === '/api/auth/logout') {
      logoutCalls += 1
      return route.fulfill({ json: { ok: true } })
    }
    if (path === '/api/health') return route.fulfill({ json: { commit: 'fixture', build_time: '' } })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/case-sets') return route.fulfill({ json: { items: [generatedSet] } })
    if (path === '/api/case-sets/gen-1' && request.method() === 'GET') {
      return route.fulfill({ json: { ...generatedSet, cases: [row()] } })
    }
    if (path === '/api/case-sets/gen-1/cases') {
      saves.push(request.postDataJSON())
      return route.fulfill({ json: { items: [row()], revision: generatedSet.revision + 1, checks: [] } })
    }
    return route.fulfill({ json: {} })
  })
  await page.goto('/cases?set_id=gen-1')
  await expect(page.locator('.main-dataset-title')).toHaveText(generatedSet.name)
  await expect(page.locator('.data-row')).toHaveCount(1)
  return { saves, get logoutCalls() { return logoutCalls } }
}

/** 编辑用例描述并失焦，使页面进入未保存状态。 */
async function renameCase(page: Page, text: string) {
  const cell = page.locator('.data-row').first().locator('[data-case-field="name"]')
  await cell.click()
  await cell.click()
  await cell.getByRole('textbox').fill(text)
  await cell.getByRole('textbox').press('Tab')
}

test('存在未保存修改时退出登录直接离开，不被守卫留在原页', async ({ page }) => {
  const ctx = await setup(page)
  const editedName = '退出前的未保存修改'
  await renameCase(page, editedName)
  await expect(page.getByRole('button', { name: '保存用例修改' })).toBeEnabled()

  // 对照：普通站内导航仍弹出未保存确认，选择“留在本页”后仍停留并保留编辑。
  await page.locator('.nav-item').filter({ hasText: '历史数据集' }).click()
  await expect(page.getByText('存在未保存的用例修改')).toBeVisible()
  await page.getByRole('button', { name: '留在本页', exact: true }).click()
  await expect(page.getByText('存在未保存的用例修改')).toHaveCount(0)
  await expect(page.locator('.data-row')).toContainText(editedName)

  // 点击退出并确认：已清空登录状态，不应再被守卫拦截或保留敏感内容。
  await page.locator('.logout-btn').click()
  await page.getByRole('button', { name: '确认退出' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByText('存在未保存的用例修改')).toHaveCount(0)
  await expect(page.getByText(editedName)).toHaveCount(0)
  await expect(page.locator('.login-submit-btn')).toBeVisible()
  expect(ctx.logoutCalls).toBe(1)
  // 退出过程不能顺手保存未提交编辑。
  expect(ctx.saves).toHaveLength(0)
})
