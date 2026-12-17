import { expect, test, type Page } from '@playwright/test'

const baseUser = {
  id: 'u-role-fixture',
  username: '角色联调',
  display_name: '角色联调',
  email: null,
  disabled: false,
  must_change_password: false,
  created_at: '2026-01-01T00:00:00Z',
}

async function mockApi(page: Page, current: () => Record<string, unknown> | null, hits: string[]) {
  await page.route('**/api/**', route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    hits.push(`${route.request().method()} ${url.pathname}`)
    if (url.pathname === '/api/auth/me') {
      const user = current()
      return user
        ? route.fulfill({ json: user })
        : route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '未登录' } })
    }
    return route.fulfill({ json: {} })
  })
}

test('三端登录落地页与未知角色进入 /forbidden', async ({ page }) => {
  let user: Record<string, unknown> | null = null
  const hits: string[] = []
  await mockApi(page, () => user, hits)

  await page.goto('/')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/login')

  user = { ...baseUser, role: 'member', role_enforcement_mode: 'enforce' }
  await page.goto('/login')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/agent')
  await expect(page.locator('.sidebar .nav-item', { hasText: '调度中心' })).toHaveCount(0)

  user = { ...baseUser, role: 'owner', role_enforcement_mode: 'enforce' }
  await page.goto('/')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/owner')
  await expect(page.locator('.owner-title')).toHaveText('团队概览')
  await expect(page.locator('.sidebar .nav-item', { hasText: '团队概览' })).toBeVisible()
  await expect(page.locator('.sidebar .nav-item', { hasText: '平台概览' })).toHaveCount(0)

  user = { ...baseUser, role: 'admin', role_enforcement_mode: 'enforce' }
  await page.goto('/login')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/admin')
  await expect(page.locator('.sidebar .nav-item', { hasText: '平台概览' })).toBeVisible()

  user = { ...baseUser, role: 'engineer', role_enforcement_mode: 'enforce' }
  await page.goto('/')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/forbidden')
  await expect(page.getByRole('heading', { name: '无权访问' })).toBeVisible()
  await expect(page.locator('.sidebar')).toHaveCount(0)
})

test('无权限深链回到角色工作台且不请求受限业务接口', async ({ page }) => {
  let user: Record<string, unknown> | null = { ...baseUser, role: 'member', role_enforcement_mode: 'enforce' }
  const hits: string[] = []
  await mockApi(page, () => user, hits)
  await page.goto('/owner')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/agent')
  expect(hits.some(line => line.includes('/api/owner'))).toBe(false)

  user = { ...baseUser, role: 'owner', role_enforcement_mode: 'enforce' }
  await page.goto('/admin/users')
  await expect.poll(() => new URL(page.url()).pathname).toBe('/owner')
  expect(hits.some(line => line.includes('/api/users'))).toBe(false)
})

test('enforce 模式下成员只读导航且看不到管理写入口', async ({ page }) => {
  const user = { ...baseUser, role: 'member', role_enforcement_mode: 'enforce' }
  await mockApi(page, () => user, [])
  await page.goto('/agent')
  const sidebar = page.locator('.sidebar')
  await expect(sidebar.getByRole('link', { name: '知识库' })).toBeVisible()
  await expect(sidebar.getByRole('link', { name: '团队管理' })).toHaveCount(0)
  await expect(sidebar.getByRole('link', { name: '调度中心' })).toHaveCount(0)
  await expect(sidebar.getByRole('link', { name: '账号' })).toHaveCount(0)
})

test('enforce 模式下成员在知识库只读，Owner 可见写入口', async ({ page }) => {
  let user: Record<string, unknown> = { ...baseUser, role: 'member', role_enforcement_mode: 'enforce' }
  await mockApi(page, () => user, [])
  const kb = { id: 'kb-role', name: '角色库', kind: 'lightrag', is_core: false, doc_count: 1, owner: '角色联调' }
  await page.route('**/api/kb', route => route.fulfill({ json: { items: [kb], total: 1 } }))
  await page.route('**/api/kb/kb-role/documents', route => route.fulfill({ json: { items: [], total: 0 } }))
  await page.goto('/kb')
  await expect(page.locator('.kb-bar')).toBeVisible()
  await expect(page.getByText('角色库').first()).toBeVisible()
  await expect(page.getByRole('button', { name: /上传文档/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /新建知识库/ })).toHaveCount(0)

  user = { ...baseUser, role: 'owner', role_enforcement_mode: 'enforce' }
  await page.goto('/kb')
  await expect(page.getByRole('button', { name: /上传文档/ }).first()).toBeVisible()
  await expect(page.getByRole('button', { name: /新建知识库/ })).toBeVisible()
})
