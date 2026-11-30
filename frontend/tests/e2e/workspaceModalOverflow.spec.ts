import { expect, test, type Page } from '@playwright/test'

/**
 * 工作区弹窗在短屏下必须可达底部操作区。
 * 回归：7235333 收紧布局后，1280×720 下「新建工作区 → 远程 SSH」表单高于视口，
 * 「立即创建」被挤出屏幕且弹窗不能滚动，核心流程无法提交。
 */

const USER = {
  id: 'u-1', username: '联调成员', display_name: '联调成员', email: null, role: 'member',
  disabled: false, must_change_password: false, last_login_at: null, last_login_ip: null,
  created_at: '2026-01-01T00:00:00Z',
}

async function openSshCreate(page: Page): Promise<void> {
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') return route.fulfill({ json: USER })
    if (path === '/api/workspaces') return route.fulfill({ json: { items: [], total: 0, quota_bytes: 0 } })
    return route.fulfill({ json: {} })
  })
  await page.goto('/workspaces')
  await page.getByRole('button', { name: /新建工作区/ }).first().click()
  await page.locator('.modal-card select').first().selectOption('ssh')
}

test('1280×720 下 SSH 新建表单可以滚动到「立即创建」', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await openSshCreate(page)

  const card = page.locator('.modal-card').first()
  const box = await card.boundingBox()
  expect(box).not.toBeNull()
  // 卡片本身不超出视口：多出的内容在卡片内部滚动。
  expect(box!.y).toBeGreaterThanOrEqual(0)
  expect(box!.y + box!.height).toBeLessThanOrEqual(720)

  const submit = page.getByRole('button', { name: '立即创建' })
  await submit.scrollIntoViewIfNeeded()
  await expect(submit).toBeInViewport()
  // 同一操作行的「取消」可以真正点到（「立即创建」在未填名称时禁用），不被背板拦截。
  await page.locator('.modal-actions').getByRole('button', { name: '取消' }).first().click()
  await expect(page.locator('.modal-card')).toHaveCount(0)
})

test('360 宽度下弹窗不横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 })
  await openSshCreate(page)
  const box = await page.locator('.modal-card').first().boundingBox()
  expect(box).not.toBeNull()
  expect(box!.x).toBeGreaterThanOrEqual(0)
  expect(box!.x + box!.width).toBeLessThanOrEqual(360)
})
