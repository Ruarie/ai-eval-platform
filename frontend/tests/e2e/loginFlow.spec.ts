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

test('登录等待只反映真实请求，不展示尚未发生的步骤', async ({ page }) => {
  let releaseLogin: (() => void) | undefined
  const gate = new Promise<void>(resolve => { releaseLogin = resolve })
  await setupGuest(page, 'success')
  await page.route('**/api/auth/login', async route => {
    await gate
    await route.fallback()
  })
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect(page.locator('.login-submit-btn')).toContainText('正在登录')
  await expect(page.locator('.login-submit-btn')).not.toContainText('正在连接 Agent')
  await expect(page.locator('.login-submit-btn')).not.toContainText('正在加载工作空间')
  releaseLogin?.()
  await expect(page).toHaveURL(/\/agent$/)
})

test('回车只发起一次登录请求', async ({ page }) => {
  let loginCalls = 0
  await setupGuest(page, 'unauthorized')
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/api/auth/login')) loginCalls += 1
  })
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('wrong-password')
  await page.getByPlaceholder('请输入密码').press('Enter')

  await expect(page.locator('.login-error-banner')).toBeVisible()
  expect(loginCalls).toBe(1)
})

test('取消记住我时请求体为 remember=false，失败不清除已记住的用户名', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('aieval_remembered_username', 'qa-user'))
  let body: { remember?: boolean } | null = null
  await setupGuest(page, 'unauthorized')
  await page.route('**/api/auth/login', async route => {
    body = route.request().postDataJSON()
    await route.fallback()
  })
  await page.goto('/login')
  await expect(page.getByPlaceholder('请输入用户名')).toHaveValue('qa-user')
  await expect(page.getByPlaceholder('请输入密码')).toHaveValue('')
  await page.locator('.remember-label').click()
  await expect(page.locator('.remember-label input')).not.toBeChecked()
  await page.getByPlaceholder('请输入密码').fill('wrong-password')
  await page.locator('.login-submit-btn').click()
  await expect(page.locator('.login-error-banner')).toBeVisible()
  expect(body?.remember).toBe(false)
  expect(await page.evaluate(() => localStorage.getItem('aieval_remembered_username'))).toBe('qa-user')
})

test('登录成功且记住我时只保存用户名', async ({ page }) => {
  let body: { remember?: boolean; password?: string } | null = null
  await setupGuest(page, 'success')
  await page.route('**/api/auth/login', async route => {
    body = route.request().postDataJSON()
    await route.fallback()
  })
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect(page).toHaveURL(/\/agent$/)
  expect(body?.remember).toBe(true)
  const stored = await page.evaluate(() => JSON.stringify(localStorage))
  expect(stored).toContain('someone')
  expect(stored).not.toContain('right-password')
})

test('登录页不请求外网字体', async ({ page }) => {
  const fontRequests: string[] = []
  page.on('request', request => {
    const url = request.url()
    if (url.includes('fonts.googleapis.com') || url.includes('fonts.gstatic.com')) fontRequests.push(url)
  })
  await setupGuest(page)
  await page.goto('/login')
  await expect(page.locator('.login-submit-btn')).toBeVisible()
  expect(fontRequests).toEqual([])
})

test('能力中心入口已下线，旧地址落到 404', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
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
