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
  await expect.poll(() => new URL(page.url()).pathname).toBe('/login')
  expect(new URL(page.url()).searchParams.get('returnTo')).toBe('/cases')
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


test('账号申请和密码重置入口说明真实处理方式', async ({ page }) => {
  await setupGuest(page)
  await page.goto('/login')
  await page.getByRole('button', { name: '如何申请账号' }).click()
  await expect(page.getByText('新成员请联系所在项目组负责人或平台管理员申请账号。')).toBeVisible()
  await expect(page.getByText('不开放公网自助注册')).toBeVisible()
  await page.getByRole('button', { name: '好的' }).click()
  await page.getByRole('button', { name: '忘记密码？' }).click()
  await expect(page.getByText('如您已修改过个人密码并遗忘，请联系系统管理员或通过团队内部审批流申请重置。')).toBeVisible()
})

test('知识库侧栏名称和页面标题一致', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect(page).toHaveURL(/\/agent$/)
  await page.goto('/kb')
  await expect(page.locator('.sidebar .nav-item', { hasText: '知识库' })).toBeVisible()
  await expect(page.locator('.topbar-title')).toHaveText('知识库')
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


test('登录后返回经过白名单清理的用例链接，不保留票据', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/cases?set_id=old-501&ticket=secret-ticket&share=secret-share')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/login')
  const loginUrl = new URL(page.url())
  expect(loginUrl.searchParams.get('returnTo')).toBe('/cases?set_id=old-501')
  expect(loginUrl.href).not.toContain('secret-ticket')
  expect(loginUrl.href).not.toContain('secret-share')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect.poll(() => new URL(page.url()).pathname).toBe('/cases')
  expect(new URL(page.url()).searchParams.get('set_id')).toBe('old-501')
})

test('登录回跳拒绝外部地址', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.goto('/login?returnTo=https%3A%2F%2Fevil.example%2F')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect(page).toHaveURL(/\/agent$/)
})


test('返回用例页时保留目录搜索和分页', async ({ page }) => {
  await setupGuest(page, 'success')
  await page.route(/\/api\/case-sets(?:\?.*)?$/, route => {
    const url = new URL(route.request().url())
    const pageNumber = Number(url.searchParams.get('page') || '1')
    const set = { id: `set-${pageNumber}`, name: `历史集合${pageNumber}`, status: 'generated',
      revision: 0, generated_count: 0, confirmed_count: 0, checks: [], cases: [] }
    return route.fulfill({ json: { items: [set], total: 51 } })
  })
  await page.route(/\/api\/case-sets\/set-\d+$/, route => {
    const id = new URL(route.request().url()).pathname.split('/').at(-1)
    return route.fulfill({ json: { id, name: '历史集合', status: 'generated', revision: 0,
      generated_count: 0, confirmed_count: 0, checks: [], cases: [] } })
  })
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill('someone')
  await page.getByPlaceholder('请输入密码').fill('right-password')
  await page.locator('.login-submit-btn').click()
  await expect(page).toHaveURL(/\/agent$/)
  await page.goto('/cases')
  const search = page.getByRole('textbox', { name: '搜索用例集' })
  await search.fill('历史')
  await expect(page.getByText('共 51 个集合')).toBeVisible()
  await page.getByRole('button', { name: '下一页集合' }).click()
  await expect(page.getByText('2 / 2', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '用例质量' }).click()
  await expect(page).toHaveURL(/\/case-quality$/)
  await page.goBack()
  await expect(page.getByRole('textbox', { name: '搜索用例集' })).toHaveValue('历史')
  await expect(page.getByText('2 / 2', { exact: true })).toBeVisible()
})

test('短屏登录时服务异常有文字反馈，可用键盘查看密码并滚动到提交按钮', async ({ page }) => {
  await setupGuest(page)
  await page.route('**/api/health', route => route.fulfill({ status: 503, json: {} }))
  await page.setViewportSize({ width: 320, height: 480 })
  await page.goto('/login')
  const status = page.locator('.login-status-floating')
  await expect(status).toContainText('后端服务异常（HTTP 503）')
  await expect(status).toHaveClass(/offline/)
  await expect(status).toBeInViewport()
  const password = page.locator('#login-password')
  await password.focus()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: '显示密码' })).toBeFocused()
  await page.keyboard.press('Space')
  await expect(password).toHaveAttribute('type', 'text')
  const submit = page.locator('.login-submit-btn')
  await submit.scrollIntoViewIfNeeded()
  await expect(submit).toBeInViewport({ ratio: 1 })
  const overflow = await page.locator('.login-wrapper').evaluate(el => el.scrollWidth - el.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})
