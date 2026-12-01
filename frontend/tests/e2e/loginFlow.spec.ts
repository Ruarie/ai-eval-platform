import { expect, test, type Page } from '@playwright/test'

const USER = {
  id: 'u-1',
  username: '联调成员',
  display_name: '联调成员',
  email: null,
  role: 'member',
  disabled: false,
  must_change_password: false,
  last_login_at: null,
  last_login_ip: null,
  created_at: '2026-01-01T00:00:00Z',
}

/** 未登录态：/api/auth/me 返回 401，登录接口由用例决定。 */
async function setupGuest(page: Page, loginStatus: 'success' | 'unauthorized' = 'unauthorized') {
  let loggedIn = false
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    // 只接管后端接口：/src/api/*.ts 等模块请求必须放行，否则页面白屏。
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') {
      return loggedIn
        ? route.fulfill({ json: USER })
        : route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '未登录' } })
    }
    if (path === '/api/auth/login') {
      if (loginStatus === 'unauthorized') {
        return route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '用户名或密码错误' } })
      }
      loggedIn = true
      return route.fulfill({ json: USER })
    }
    if (path === '/api/auth/logout') {
      loggedIn = false
      return route.fulfill({ json: { ok: true } })
    }
    return route.fulfill({ json: {} })
  })
}

test('未登录访问受保护页面跳转登录页', async ({ page }) => {
  await setupGuest(page)
  await page.goto('/cases')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.locator('.login-submit-btn')).toBeVisible()
})

test('空表单提交给出字段级提示且不发登录请求', async ({ page }) => {
  let loginCalls = 0
  await setupGuest(page)
  page.on('request', request => {
    if (request.url().includes('/api/auth/login')) loginCalls += 1
  })
  await page.goto('/login')
  // dev server 会预填 admin/admin123（仅开发态），先清空再验证空表单校验。
  await page.getByPlaceholder('请输入用户名').fill('')
  await page.getByPlaceholder('请输入密码').fill('')
  await page.locator('.login-submit-btn').click()

  await expect(page.getByText('请输入用户名')).toBeVisible()
  await expect(page.getByText('请输入密码')).toBeVisible()
  await expect(page.getByLabel('用户名')).toBeFocused()
  await expect(page.getByLabel('用户名')).toHaveAccessibleDescription('请输入用户名')
  expect(loginCalls).toBe(0)
})

test('凭证错误时展示全局错误横幅并停留登录页', async ({ page }) => {
  await setupGuest(page, 'unauthorized')
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('wrong-password')
  await page.locator('.login-submit-btn').click()

  await expect(page.locator('.login-error-banner')).toBeVisible()
  await expect(page.locator('.login-error-banner')).toContainText('用户名或密码错误')
  await expect(page).toHaveURL(/\/login$/)
})

test('登录成功后进入主工作区，已登录再访问登录页会跳回智能体', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()

  await expect(page).toHaveURL(/\/agent$/)
  await expect(page.locator('.sidebar .nav-item')).not.toHaveCount(0)

  await page.goto('/login')
  await expect(page).toHaveURL(/\/agent$/)
})

test('手机导航接管焦点，关闭后还给入口，平板折叠态保留链接与退出', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.setViewportSize({ width: 320, height: 580 })
  await page.goto('/login')
  await page.getByLabel('用户名').fill('联调成员')
  const password = page.getByLabel('密码', { exact: true })
  await password.fill('right-password')
  await password.press('Tab')
  const showPassword = page.getByRole('button', { name: '显示密码' })
  await expect(showPassword).toBeFocused()
  await showPassword.press('Space')
  await expect(password).toHaveAttribute('type', 'text')
  await password.press('Enter')
  await expect(page).toHaveURL(/\/agent$/)

  const open = page.getByRole('button', { name: '打开导航菜单' })
  const sidebar = page.locator('#platform-nav')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(sidebar).toHaveJSProperty('inert', true)
  await expect(sidebar).not.toBeInViewport()
  await open.press('Enter')
  await expect(page.getByRole('button', { name: '关闭导航菜单' })).toBeFocused()
  await expect(sidebar).toHaveJSProperty('inert', false)
  await expect(nav.getByRole('link', { name: '任务中心' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(sidebar).toHaveJSProperty('inert', true)
  await expect(sidebar).not.toBeInViewport()
  await expect(open).toBeFocused()

  await page.setViewportSize({ width: 900, height: 700 })
  await expect(sidebar).toHaveJSProperty('inert', false)
  await expect(nav.getByRole('link', { name: '任务中心' })).toBeVisible()
  await expect(page.getByRole('button', { name: '退出登录' })).toBeVisible()
  await expect(page.getByRole('button', { name: '收起导航' })).toBeHidden()
})

test('能力中心入口已下线，旧地址落到 404', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/login')
  await page.getByLabel('用户名').fill('someone')
  const password = page.getByLabel('密码', { exact: true })
  await password.fill('right-password')
  await password.press('Enter')
  await expect(page).toHaveURL(/\/agent$/)
  await expect(page.locator('.sidebar .nav-item').first()).toBeVisible()

  const sidebar = page.locator('.sidebar')
  await expect(sidebar).not.toContainText('能力')
  await expect(sidebar).not.toContainText('资源广场')
  await expect(sidebar).not.toContainText('Agent 中心')
  await expect(sidebar).not.toContainText('Skills')
  await expect(sidebar).not.toContainText('Scripts')
  await expect(sidebar).not.toContainText('Rules')
  await expect(sidebar).not.toContainText('MCP 中心')

  await page.goto('/plaza')
  await expect(page.getByRole('heading', { name: '页面不存在' })).toBeVisible()
})
