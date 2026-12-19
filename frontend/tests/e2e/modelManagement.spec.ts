import { expect, test, type Page } from '@playwright/test'
import type { Profile, ProtocolType } from '../../src/api/types'

/** 模型管理只使用浏览器替身 API，不触碰真实用户、服务器环境文件或上游模型。 */
const USER = {
  id: 'model-user', username: 'model-user', display_name: '模型测试成员', role: 'member',
  disabled: false, must_change_password: false, created_at: '2026-12-02T00:00:00Z',
}

const BUILTIN: Profile = {
  id: 'platform-builtin', name: '平台内置模型', model: 'builtin-chat', protocol: 'openai_chat',
  base_url: 'https://builtin.unit.invalid/v1', usages: ['agent'], has_api_key: true,
  visibility: 'platform', can_manage: false, is_builtin: true, created_at: '2026-12-02T00:00:00Z',
}

const PERSONAL: Profile = {
  id: 'personal-model', name: '我的原模型', model: 'personal-chat', protocol: 'openai_chat',
  base_url: 'https://personal.unit.invalid/v1', usages: ['agent'], has_api_key: true,
  visibility: 'personal', owner_id: USER.id, owner_username: USER.username,
  can_manage: true, is_builtin: false, created_at: '2026-12-02T00:00:00Z',
}

const TEMPLATE = {
  id: 'newapi-chat-effort-v1', name: '网关思考模板', provider: 'newapi', protocol: 'openai_chat',
  mode: 'effort', allowed_efforts: ['off', 'high'], default_effort: 'high', version: 1,
  description: '选择后发送真实请求验证。',
}

async function setup(page: Page, options: {
  admin?: boolean
  profiles?: Profile[]
  fetchedModels?: Array<{ id: string; name: string; owned_by?: string }>
  quotaResult?: Record<string, unknown>
} = {}) {
  const rows = (options.profiles || [BUILTIN, PERSONAL]).map(p => ({ ...p }))
  const writes: Array<{ path: string; method: string; body: Record<string, unknown> }> = []
  const fetchRequests: Array<Record<string, unknown>> = []
  let templateCalls = 0
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route('**/api/**', async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/me') return route.fulfill({ json: { ...USER, role: options.admin ? 'admin' : 'member' } })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/admin/settings') return route.fulfill({ json: { agent_profile_id: rows.find(p => p.visibility === 'platform')?.id || null } })
    if (path === '/api/profiles/reasoning-templates') {
      templateCalls++
      return route.fulfill({ json: { items: [TEMPLATE] } })
    }
    if (path === '/api/profiles' && req.method() === 'GET') return route.fulfill({ json: { items: rows, total: rows.length } })
    if (path === '/api/profiles/fetch-models' && req.method() === 'POST') {
      fetchRequests.push((req.postDataJSON() || {}) as Record<string, unknown>)
      const models = options.fetchedModels || []
      return route.fulfill({ json: { ok: true, models, total: models.length } })
    }
    if (path === '/api/profiles/model-metadata' && req.method() === 'POST') {
      return route.fulfill({ json: { items: {}, pricing_available: false, synced_at: null } })
    }
    if (path.endsWith('/quota') && req.method() === 'POST') {
      return route.fulfill({
        json: options.quotaResult || { supported: false, ok: false, message: '暂不支持额度查询', console_url: null },
      })
    }
    if (path.startsWith('/api/profiles') && ['POST', 'PUT', 'DELETE'].includes(req.method())) {
      const body = (req.postDataJSON() || {}) as Record<string, unknown>
      writes.push({ path, method: req.method(), body })
      const existing = rows.find(p => path.includes(`/${p.id}`))
      if (existing?.is_builtin) return route.fulfill({ status: 403, json: { code: 'DENIED', message: '内置模型只读' } })
      const profile: Profile = {
        ...(existing || PERSONAL),
        id: existing?.id || `new-model-${writes.length}`,
        name: String(body.name || body.model || existing?.name),
        model: String(body.model || existing?.model),
        base_url: String(body.base_url || existing?.base_url),
        protocol: (body.protocol || existing?.protocol || 'openai_chat') as ProtocolType,
        visibility: (body.visibility || existing?.visibility || 'personal') as 'personal' | 'platform',
        reasoning_template_id: body.reasoning_template_id as string | null | undefined,
      }
      if (existing) Object.assign(existing, profile)
      else rows.push(profile)
      if (path.includes('probe-')) {
        return route.fulfill({ json: {
          ok: true, profile, message: '模板已验证',
          probe: { status: 'passed', template_id: body.reasoning_template_id, template_version: 1,
            supported_efforts: ['off', 'high'], attempts: [], tested_at: '2026-12-02T00:00:00Z' },
        } })
      }
      return route.fulfill({ status: req.method() === 'POST' ? 201 : 200, json: profile })
    }
    return route.fulfill({ json: {} })
  })
  return { writes, fetchRequests, templateCalls: () => templateCalls }
}

async function fillThreeFields(page: Page) {
  await page.getByPlaceholder('https://api.example.com/v1').fill('https://custom.unit.invalid/v1')
  await page.getByPlaceholder('请输入 API Key', { exact: true }).fill('unit-only-fake-key')
  await page.getByPlaceholder('请输入模型 ID，例如 gpt-4.1').fill('custom-chat')
}

for (const admin of [false, true]) {
  test(`${admin ? '管理员' : '成员'}三字段添加个人模型，不要求供应商或模板`, async ({ page }) => {
    const state = await setup(page, { admin })
    await page.goto(admin ? '/admin/profiles' : '/my-models')
    await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
    const modal = page.locator('.n-modal')
    await expect(modal).toBeVisible()
    await expect(modal.locator('input:visible')).toHaveCount(3)
    await expect(modal.getByText('供应商快速填充')).toHaveCount(0)
    await expect(modal.locator('.n-select:visible')).toHaveCount(0)
    await fillThreeFields(page)
    await modal.getByRole('button', { name: '添加模型', exact: true }).click()
    await expect(modal).toHaveCount(0)
    expect(state.writes).toHaveLength(1)
    expect(state.writes[0].path).toBe('/api/profiles')
    expect(state.writes[0].body).toMatchObject({
      base_url: 'https://custom.unit.invalid/v1', api_key: 'unit-only-fake-key', model: 'custom-chat',
      name: 'custom-chat', protocol: 'openai_chat', visibility: 'personal', usages: ['agent'],
    })
    expect(state.writes[0].body).not.toHaveProperty('reasoning_template_id')
    expect(state.templateCalls()).toBe(0)
    await expect(page.getByText('custom-chat', { exact: true }).first()).toBeVisible()
  })
}

test('编辑个人模型的 Key 默认空白，直接保存保持旧配置', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/my-models')
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(page.getByPlaceholder('留空保留原 Key；地址跨源变更须重新填写')).toHaveValue('')
  await page.getByPlaceholder('请输入模型 ID，例如 gpt-4.1').fill('personal-chat-v2')
  await modal.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(modal).toHaveCount(0)
  expect(state.writes[0]).toMatchObject({ path: '/api/profiles/personal-model', method: 'PUT' })
  expect(state.writes[0].body).toMatchObject({ api_key: '', model: 'personal-chat-v2', name: PERSONAL.name })
  expect(state.writes[0].body).not.toHaveProperty('visibility')
})

test('打开高级设置不会自动选择思考模板或改用探测添加', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/my-models')
  await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
  await fillThreeFields(page)
  await page.getByRole('button', { name: '高级设置（可选）', exact: true }).click()
  await expect.poll(state.templateCalls).toBeGreaterThan(0)
  await expect(page.getByText('不选模板，直接添加', { exact: true })).toBeVisible()
  await page.locator('.n-modal').getByRole('button', { name: '添加模型', exact: true }).click()
  await expect(page.locator('.n-modal')).toHaveCount(0)
  expect(state.writes[0].path).toBe('/api/profiles')
})

test('高级设置可从 cc-switch 供应商预设填充 URL、协议和默认模型', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/my-models')
  await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
  await page.getByRole('button', { name: '高级设置（可选）', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(modal.getByText('已收录 176 个 cc-switch 供应商/套餐预设', { exact: false })).toBeVisible()
  const presetInput = modal.getByLabel('供应商预设').locator('input')
  await presetInput.click()
  await presetInput.fill('OpenRouter')
  await page.locator('.n-base-select-option').filter({ hasText: 'OpenRouter' }).first().click()
  await expect(modal.getByPlaceholder('https://api.example.com/v1')).toHaveValue('https://openrouter.ai/api/v1')
  await expect(modal.getByPlaceholder('请输入模型 ID，例如 gpt-4.1')).toHaveValue('anthropic/claude-opus-5.5')
  await modal.getByPlaceholder('请输入 API Key', { exact: true }).fill('unit-only-fake-key')
  await modal.getByRole('button', { name: '添加模型', exact: true }).click()
  await expect(modal).toHaveCount(0)
  expect(state.writes[0].body).toMatchObject({
    name: 'OpenRouter',
    base_url: 'https://openrouter.ai/api/v1',
    model: 'anthropic/claude-opus-5.5',
    protocol: 'openai_chat',
  })
})

test('旧模板编辑保留模板并走探测更新，目录推荐不覆盖原配置', async ({ page }) => {
  const legacy = { ...PERSONAL, reasoning_template_id: TEMPLATE.id, reasoning_template_name: TEMPLATE.name, reasoning_probe_status: 'passed' as const }
  const state = await setup(page, { profiles: [BUILTIN, legacy] })
  await page.goto('/my-models')
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await expect(page.getByRole('button', { name: '收起高级设置', exact: true })).toBeVisible()
  await expect(page.locator('.n-modal').getByText(TEMPLATE.name, { exact: true })).toBeVisible()
  await page.locator('.n-modal').getByRole('button', { name: '测试并更新', exact: true }).click()
  await expect(page.locator('.n-modal')).toHaveCount(0)
  expect(state.writes[0].path).toBe('/api/profiles/personal-model/probe-update')
  expect(state.writes[0].body.reasoning_template_id).toBe(TEMPLATE.id)
})

test('管理员卡片和表格均不能编辑或删除内置模型', async ({ page }) => {
  const state = await setup(page, { admin: true, profiles: [BUILTIN] })
  await page.goto('/admin/profiles')
  const card = page.locator('.model-chip-card').filter({ hasText: '平台内置模型' })
  await expect(card.getByText('内置 · 服务器配置')).toBeVisible()
  await expect(card.getByRole('button', { name: '编辑', exact: true })).toHaveCount(0)
  await expect(card.getByRole('button', { name: '删除', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '配置模型', exact: true })).toHaveCount(0)
  await expect(page.locator('.agent-select-input')).toHaveCount(0)
  await page.getByRole('button', { name: '表格', exact: true }).click()
  const row = page.locator('tbody tr').filter({ hasText: '平台内置模型' })
  await expect(row.getByText('服务器配置 · 只读')).toBeVisible()
  await expect(row.getByRole('button', { name: '编辑', exact: true })).toHaveCount(0)
  await expect(row.getByRole('button', { name: '删除', exact: true })).toHaveCount(0)
  expect(state.writes).toHaveLength(0)
})

test('没有新的内置环境配置时说明保留的可用平台模型', async ({ page }) => {
  await setup(page, { admin: true, profiles: [{ ...BUILTIN, id: 'legacy-platform', name: '旧平台模型', is_builtin: false }] })
  await page.goto('/my-models')
  await expect(page.getByText('旧平台模型', { exact: true })).toBeVisible()
  await expect(page.getByText('当前未配置新的服务器内置模型；已保留 1 个可用的平台公共模型', { exact: false })).toBeVisible()
  await expect(page.getByText('还没有个人模型', { exact: true })).toBeVisible()

  await page.goto('/admin/profiles')
  await expect(page.getByText('已保留 1 个可用的平台公共模型', { exact: false })).toBeVisible()
})

test('只有个人模型时列表照常展示，不依赖平台模型是否存在', async ({ page }) => {
  await setup(page, { profiles: [PERSONAL] })
  await page.goto('/my-models')
  await expect(page.getByText('我的原模型', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '编辑', exact: true })).toBeVisible()
  await expect(page.getByText('还没有个人模型', { exact: true })).toHaveCount(0)
})

test('新增缺少 Key 时不保存或调用上游', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/my-models')
  await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
  await page.getByPlaceholder('https://api.example.com/v1').fill('https://custom.unit.invalid/v1')
  await page.getByPlaceholder('请输入模型 ID，例如 gpt-4.1').fill('custom-chat')
  await page.locator('.n-modal').getByRole('button', { name: '添加模型', exact: true }).click()
  await expect(page.getByText('请填写 API Key', { exact: true })).toBeVisible()
  expect(state.writes).toHaveLength(0)
})

test('模型目录展示预设元数据，禁用非对话模型并自动补全窗口', async ({ page }) => {
  const state = await setup(page, {
    fetchedModels: [
      { id: 'qwen3.8-max', name: 'qwen3.8-max', owned_by: 'system' },
      { id: 'wan3.0-video', name: 'wan3.0-video', owned_by: 'system' },
    ],
  })
  await page.goto('/my-models')
  await page.getByRole('button', { name: '添加我的模型', exact: true }).first().click()
  const modal = page.locator('.n-modal')
  await modal.getByPlaceholder('https://api.example.com/v1').fill('https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1')
  await modal.getByPlaceholder('请输入 API Key', { exact: true }).fill('unit-only-fake-key')
  await modal.getByRole('button', { name: '获取模型', exact: true }).click()

  const picker = page.locator('.n-modal').filter({ hasText: '从端点获取的模型列表' })
  const chatRow = picker.locator('.model-item-row').filter({ hasText: 'qwen3.8-max' })
  const videoRow = picker.locator('.model-item-row').filter({ hasText: 'wan3.0-video' })
  await expect(chatRow).toContainText('984K 上下文')
  await expect(chatRow).toContainText('思考 low/medium/xhigh')
  await expect(videoRow).toContainText('视频模型')
  await expect(videoRow.getByRole('button', { name: '非对话模型', exact: true })).toBeDisabled()
  await chatRow.getByRole('button', { name: '选用此模型', exact: true }).click()

  await expect(modal.getByPlaceholder('请输入模型 ID，例如 gpt-4.1')).toHaveValue('qwen3.8-max')
  await expect(modal.getByText('预设：984K 上下文 · 思考 low/medium/xhigh', { exact: false })).toBeVisible()
  await modal.getByRole('button', { name: '添加模型', exact: true }).click()
  await expect(modal).toHaveCount(0)
  expect(state.fetchRequests[0]).toMatchObject({
    base_url: 'https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1',
    protocol: 'openai_chat',
  })
  expect(state.writes[0].body).toMatchObject({
    model: 'qwen3.8-max',
    context_window: 983616,
  })
})

test('编辑旧模型可查看已配置请求头名称、替换请求头并查询额度', async ({ page }) => {
  const state = await setup(page, {
    profiles: [
      BUILTIN,
      { ...PERSONAL, can_check: true, custom_header_names: ['X-Tenant-Id'] },
    ],
    quotaResult: {
      supported: true,
      ok: true,
      provider: 'deepseek',
      kind: 'balance',
      balances: [{ currency: 'CNY', total: 12.34 }],
      is_available: true,
      message: '余额查询成功',
    },
  })
  await page.goto('/my-models')
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await page.getByRole('button', { name: '高级设置（可选）', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(modal.getByText('已配置：X-Tenant-Id', { exact: false })).toBeVisible()
  await modal.getByRole('button', { name: '查询额度', exact: true }).click()
  await expect(modal.getByText('余额 CNY 12.34', { exact: true })).toBeVisible()
  await modal.getByPlaceholder('每行一个，格式 Name: Value，例如 X-Tenant-Id: team-a').fill('X-Tenant-Id: team-b')
  await modal.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(modal).toHaveCount(0)
  expect(state.writes).toHaveLength(1)
  expect(state.writes[0].body.custom_headers).toEqual({ 'X-Tenant-Id': 'team-b' })
})
