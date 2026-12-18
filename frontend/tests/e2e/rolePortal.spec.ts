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

test('Owner 审计页读取独立子集端点且不显示来源 IP 列', async ({ page }) => {
  const user = { ...baseUser, role: 'owner', role_enforcement_mode: 'enforce' }
  const hits: string[] = []
  await mockApi(page, () => user, hits)
  await page.route('**/api/owner/audit-logs**', route => route.fulfill({
    json: {
      items: [{
        id: 7,
        at: '2026-12-17T10:00:00Z',
        actor_id: 'u-owner',
        actor_name: '角色联调',
        actor_role: 'owner',
        action: 'case_set_confirm',
        target: { type: 'case_set', id: 'set-1' },
        detail: { ok: true, actor_role: 'owner' },
      }],
      total: 1,
    },
  }))
  await page.route('**/api/owner/audit-actions**', route => route.fulfill({
    json: { items: [{ action: 'case_set_confirm', count: 1 }] },
  }))

  await page.goto('/owner/audit')
  await expect(page.locator('.aa-eyebrow')).toHaveText('团队管理')
  await expect(page.locator('.topbar-title')).toHaveText('团队审计')
  await expect(page.locator('.aa-table tbody tr')).toHaveCount(1)
  await expect(page.locator('.aa-table thead')).not.toContainText('来源 IP')
  await expect(page.locator('.aa-action')).toContainText('确认用例入库')
  expect(hits.some(line => line.includes('/api/admin/'))).toBe(false)
})

test('导入因账号失效而失败时说明如何重新提交，不提供原地重试', async ({ page }) => {
  const user = { ...baseUser, role: 'owner', role_enforcement_mode: 'audit' }
  await mockApi(page, () => user, [])
  await page.route('**/api/dataset-catalog**', route => route.fulfill({ json: { items: [], total: 0 } }))
  await page.route('**/api/dataset-imports/imp-old', route => route.fulfill({ json: {
    id: 'imp-old', dataset_id: 'ds-1', status: 'failed', stage: 'failed',
    attempt: 1, max_attempts: 3, manifest_hash: 'b'.repeat(64), staging_revision: null,
    summary: {}, error: { code: 'DENIED', message: '导入发起账号权限不足' },
    creator_id: 'u-old', reviewer_id: null,
  } }))
  await page.goto('/datasets/catalog')
  await page.getByRole('button', { name: '导入作业', exact: true }).click()
  await page.getByPlaceholder('粘贴导入作业 ID 查询进度、重试或发布').fill('imp-old')
  await page.getByRole('button', { name: '查询作业', exact: true }).click()
  await expect(page.getByText('原作业无法重试。', { exact: false })).toContainText('按原条件重新提交')
  await expect(page.getByRole('button', { name: '重试导入' })).toHaveCount(0)
})

test('数据集目录按角色展示提报与审核入口', async ({ page }) => {
  let releaseStatus: 'reviewing' | 'approved' = 'reviewing'
  let user: Record<string, unknown> = {
    ...baseUser, id: 'u-member', username: 'member', role: 'member', role_enforcement_mode: 'enforce',
  }
  await mockApi(page, () => user, [])
  await page.route('**/api/dataset-catalog**', route => route.fulfill({
    json: {
      view: 'manage',
      total: 1,
      items: [{
        id: 'entry-1',
        name: '公开回归集',
        upstream_owner: '评测团队',
        official_project_url: 'https://example.com/dataset',
        allowed_domains: ['example.com'],
        purpose: 'internal_evaluation_only',
        status: 'active',
        submitter_id: 'u-member',
        releases: [{
          id: 'rel-1',
          catalog_entry_id: 'entry-1',
          display_version: 'v1.0.0',
          source_revision: 'abc123',
          manifest_hash: 'a'.repeat(64),
          allowed_splits: ['test'],
          parser_id: 'jsonl-qa-v1',
          parser_version: '1',
          task_family: 'generation',
          support_status: 'supported',
          license_status: 'allowed',
          risk_labels: [],
          status: releaseStatus,
          submitter_id: 'u-member',
        }],
      }],
    },
  }))

  await page.goto('/datasets/catalog')
  await expect(page.getByRole('heading', { name: '数据集目录' })).toBeVisible()
  await expect(page.getByText('公开回归集')).toBeVisible()
  await expect(page.getByRole('button', { name: '登记来源' })).toBeVisible()
  await expect(page.getByRole('button', { name: '批准' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '紧急封禁' })).toBeVisible()

  user = { ...baseUser, id: 'u-owner', username: 'owner', role: 'owner', role_enforcement_mode: 'enforce' }
  await page.goto('/datasets/catalog')
  await expect(page.getByRole('button', { name: '批准' })).toBeVisible()
  await expect(page.getByRole('button', { name: '处理封禁' })).toHaveCount(0)

  // 已批准 release 才有创建导入入口；创建后可查看 Worker 人工复核阶段。
  releaseStatus = 'approved'
  await page.route('**/api/dataset-imports**', route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === '/api/dataset-imports' && request.method() === 'POST') {
      return route.fulfill({
        status: 202,
        json: {
          id: 'imp-1',
          dataset_id: 'ds-1',
          status: 'queued',
          stage: 'queued',
          attempt: 0,
          manifest_hash: 'b'.repeat(64),
          reused: false,
          created_at: '2026-12-17T03:00:00Z',
        },
      })
    }
    if (path === '/api/dataset-imports/imp-1') {
      return route.fulfill({
        json: {
          id: 'imp-1',
          dataset_id: 'ds-1',
          status: 'review_ready',
          stage: 'review_ready',
          attempt: 1,
          max_attempts: 3,
          manifest_hash: 'b'.repeat(64),
          staging_revision: 1,
          summary: { source_rows: 12, warning_rows: 1, artifact_count: 1 },
          error: null,
          creator_id: 'u-member',
          reviewer_id: null,
        },
      })
    }
    return route.fulfill({ status: 404, json: { code: 'NOT_FOUND', message: '导入作业不存在' } })
  })
  await page.reload()
  await expect(page.getByRole('button', { name: '创建导入' })).toBeVisible()
  await page.getByRole('button', { name: '创建导入' }).click()
  await expect(page.getByText('已批准发布：')).toContainText('公开回归集 · v1.0.0')
  await page.getByRole('button', { name: '创建导入作业' }).click()
  await expect(page.locator('.import-summary')).toContainText('待独立复核')
  await expect(page.getByRole('button', { name: '加载待发布行' })).toBeVisible()
})
