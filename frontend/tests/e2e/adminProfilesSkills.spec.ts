import { expect, test, type Page } from '@playwright/test'
import type { AgentExpertPromptMetadata, AgentSkillMetadata, Profile } from '../../src/api/types'

/**
 * 管理端 Agent 技能页真实壳层回归：只使用浏览器替身 API，
 * 不触碰真实管理员账号、服务器文件或上游模型。
 */
const USER = {
  id: 'admin-user', username: 'admin-user', display_name: '管理测试成员', role: 'admin',
  disabled: false, must_change_password: false, created_at: '2026-12-02T00:00:00Z',
}

const PROFILE_A: Profile = {
  id: 'profile-a', name: '甲档模型', model: 'model-a', protocol: 'openai_chat',
  base_url: 'https://a.unit.invalid/v1', usages: ['agent'], visibility: 'platform',
  has_api_key: true, can_manage: true, is_builtin: false, created_at: '2026-12-02T00:00:00Z',
}
const PROFILE_B: Profile = {
  ...PROFILE_A, id: 'profile-b', name: '乙档模型', model: 'model-b',
}
const PERSONAL_PROFILE: Profile = {
  ...PROFILE_A, id: 'profile-personal', name: '个人档模型', model: 'model-personal',
  visibility: 'personal', owner_id: USER.id, owner_username: USER.username,
}
const JUDGE_PROFILE: Profile = {
  ...PROFILE_A, id: 'profile-judge', name: '裁判档模型', model: 'model-judge', usages: ['judge'],
}

const SKILLS: AgentSkillMetadata[] = [
  { id: 'skill-testcase', name: '用例生成', kind: 'testcase', version: '2.0', enabled: true, summary: '根据已确认需求生成可审核的测试用例草稿' },
]
const EXPERTS: AgentExpertPromptMetadata[] = [
  { id: 'general', name: '通用助手', description: '默认对话专家', badge: '默认', prompt_available: false, overridden: false },
]

interface SetupOptions {
  /** 协议档列表；默认甲档与乙档。 */
  profiles?: Profile[]
  /** 管理员设置；默认指定甲档为默认 Agent 模型。 */
  settings?: Record<string, unknown>
  /** 模拟协议档或设置读取失败（500）。 */
  failProfiles?: boolean
  failSettings?: boolean
  /** 按调用序号（从 1 开始）返回响应，可返回 Promise 延迟响应。 */
  onProfiles?: (index: number) => Promise<unknown> | unknown
  onSettings?: (index: number) => Promise<unknown> | unknown
}

/** 注册浏览器内的只读/延迟替身接口，记录真实发出的请求供断言。 */
async function setup(page: Page, options: SetupOptions = {}) {
  const profiles = options.profiles || [PROFILE_A, PROFILE_B]
  const settings = options.settings || { agent_profile_id: 'profile-a', permission_tier_default: 'tier1' }
  const requests: Array<{ method: string; pathname: string }> = []
  let profileCalls = 0
  let settingsCalls = 0
  let completedProfileCalls = 0
  let completedSettingsCalls = 0
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route('**/api/**', async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    // 只接管后端接口：/src/api/*.ts 等模块请求必须放行，否则页面白屏。
    if (!path.startsWith('/api/')) return route.continue()
    requests.push({ method: req.method(), pathname: path })
    if (path === '/api/auth/me') return route.fulfill({ json: { ...USER, role: 'admin' } })
    if (path === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    if (path === '/api/profiles' && req.method() === 'GET') {
      const index = ++profileCalls
      try {
        if (options.failProfiles) {
          return await route.fulfill({ status: 500, json: { code: 'INTERNAL', message: '协议档读取失败' } })
        }
        const value = options.onProfiles ? await options.onProfiles(index) : { items: profiles, total: profiles.length }
        return await route.fulfill({ json: value })
      } finally {
        completedProfileCalls++
      }
    }
    if (path === '/api/admin/settings' && req.method() === 'GET') {
      const index = ++settingsCalls
      try {
        if (options.failSettings) {
          return await route.fulfill({ status: 500, json: { code: 'INTERNAL', message: '设置读取失败' } })
        }
        const value = options.onSettings ? await options.onSettings(index) : settings
        return await route.fulfill({ json: value })
      } finally {
        completedSettingsCalls++
      }
    }
    if (path === '/api/admin/skills' && req.method() === 'GET') return route.fulfill({ json: { items: SKILLS } })
    if (path === '/api/admin/experts' && req.method() === 'GET') return route.fulfill({ json: { items: EXPERTS } })
    if (path.startsWith('/api/admin/agent-prompts/') && req.method() === 'GET') {
      const profileId = decodeURIComponent(path.slice('/api/admin/agent-prompts/'.length))
      return route.fulfill({ json: { profile_id: profileId, base_prompt: '核心系统提示词（测试替身）', overlay: '' } })
    }
    // MCP Tab 在夹具中明确未提供，返回 404 让面板走既有失败分支，不制造假成功数据。
    if (path.startsWith('/api/mcp/')) {
      return route.fulfill({ status: 404, json: { code: 'NOT_FOUND', message: '测试替身未提供 MCP 接口' } })
    }
    return route.fulfill({ json: {} })
  })
  return {
    requests,
    profileCalls: () => profileCalls,
    settingsCalls: () => settingsCalls,
    completed: () => ({ profiles: completedProfileCalls, settings: completedSettingsCalls }),
  }
}

/** 等待一次渲染帧，确保 Vue 已处理完刚到达的异步响应。 */
async function nextFrame(page: Page) {
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
}

test('直达技能页也会解析默认 Agent 档，提示词弹窗只读取该档配置', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/admin/profiles?tab=skills')
  const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
  await expect(promptButton).toBeEnabled({ timeout: 15000 })
  await expect(promptButton).toHaveAttribute('title', '查看或编辑 甲档模型 的补充提示词')
  // 技能目录与专家目录正常展示，不因直链解析默认档而缺失。
  await expect(page.locator('.skill-card-name').filter({ hasText: '用例生成' })).toBeVisible()
  await expect(page.getByText('通用助手', { exact: true })).toBeVisible()
  await promptButton.click()
  const modal = page.locator('.n-modal')
  await expect(modal).toBeVisible()
  await expect(modal).toContainText('Agent 提示词 · 甲档模型')
  await expect(modal).toContainText('核心系统提示词（测试替身）')
  const promptCalls = state.requests.filter(entry => entry.pathname.startsWith('/api/admin/agent-prompts/'))
  expect(promptCalls).toEqual([{ method: 'GET', pathname: '/api/admin/agent-prompts/profile-a' }])
  // 深链只读取一次协议档与设置，不依赖协议档面板挂载。
  expect(state.profileCalls()).toBe(1)
  expect(state.settingsCalls()).toBe(1)
})

test('从其它 Tab 切入技能页时加载默认 Agent 档，切换前不请求协议档', async ({ page }) => {
  const state = await setup(page)
  await page.goto('/admin/profiles?tab=mcp')
  await expect(page.getByRole('button', { name: 'MCP 与工具', exact: true })).toBeVisible({ timeout: 15000 })
  await nextFrame(page)
  // 未进入技能页前不解析默认档，避免所有管理端 Tab 都多发协议档读取。
  expect(state.profileCalls()).toBe(0)
  expect(state.settingsCalls()).toBe(0)
  await page.getByRole('button', { name: 'Agent 技能', exact: true }).click()
  const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
  await expect(promptButton).toBeEnabled({ timeout: 15000 })
  await expect(promptButton).toHaveAttribute('title', '查看或编辑 甲档模型 的补充提示词')
  expect(state.profileCalls()).toBe(1)
  expect(state.settingsCalls()).toBe(1)
})

test('技能页延迟的旧默认档响应不会覆盖协议档页新选定的默认档', async ({ page }) => {
  let releaseFirst: () => void = () => undefined
  const firstGate = new Promise<void>(resolve => { releaseFirst = resolve })
  const state = await setup(page, {
    // 首次（技能页直链解析）返回甲档但延迟放行；后续（协议档面板）立即返回乙档。
    onProfiles: index => index === 1
      ? firstGate.then(() => ({ items: [PROFILE_A, PROFILE_B], total: 2 }))
      : { items: [PROFILE_A, PROFILE_B], total: 2 },
    onSettings: index => index === 1
      ? firstGate.then(() => ({ agent_profile_id: 'profile-a', permission_tier_default: 'tier1' }))
      : { agent_profile_id: 'profile-b', permission_tier_default: 'tier1' },
  })
  await page.goto('/admin/profiles?tab=skills')
  await expect.poll(() => state.profileCalls(), { timeout: 15000 }).toBe(1)
  await expect.poll(() => state.settingsCalls(), { timeout: 15000 }).toBe(1)
  // 切到协议档页并选定乙档；随后才放行技能页那一对迟到的甲档响应。
  await page.getByRole('button', { name: '模型协议档', exact: true }).click()
  await expect(page.locator('.agent-default-name')).toHaveText('乙档模型', { timeout: 15000 })
  await expect.poll(() => state.profileCalls()).toBe(2)
  releaseFirst()
  await expect.poll(() => state.completed(), { timeout: 15000 }).toEqual({ profiles: 2, settings: 2 })
  await nextFrame(page)
  await nextFrame(page)
  // 切回技能页仍沿用乙档，迟到的甲档响应被请求代数丢弃。
  await page.getByRole('button', { name: 'Agent 技能', exact: true }).click()
  const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
  await expect(promptButton).toBeEnabled({ timeout: 15000 })
  await expect(promptButton).toHaveAttribute('title', '查看或编辑 乙档模型 的补充提示词')
  await promptButton.click()
  await expect(page.locator('.n-modal')).toContainText('Agent 提示词 · 乙档模型')
  await expect(page.locator('.n-modal')).toContainText('核心系统提示词（测试替身）')
  const promptCalls = state.requests.filter(entry => entry.pathname.startsWith('/api/admin/agent-prompts/'))
  expect(promptCalls).toEqual([{ method: 'GET', pathname: '/api/admin/agent-prompts/profile-b' }])
  expect(promptCalls.some(entry => entry.pathname.includes('profile-a'))).toBe(false)
})

for (const scenario of [
  { name: '设置未指定默认模型', profiles: [PROFILE_A, PROFILE_B], settings: { agent_profile_id: '', permission_tier_default: 'tier1' } },
  { name: '默认档已被删除', profiles: [PROFILE_A], settings: { agent_profile_id: 'missing-profile', permission_tier_default: 'tier1' } },
  { name: '默认档是个人模型', profiles: [PERSONAL_PROFILE], settings: { agent_profile_id: 'profile-personal', permission_tier_default: 'tier1' } },
  { name: '默认档不支持 agent 用途', profiles: [JUDGE_PROFILE], settings: { agent_profile_id: 'profile-judge', permission_tier_default: 'tier1' } },
]) {
  test(`默认 Agent 档不可用（${scenario.name}）时按钮禁用且技能目录仍显示`, async ({ page }) => {
    const state = await setup(page, { profiles: scenario.profiles, settings: scenario.settings })
    await page.goto('/admin/profiles?tab=skills')
    await expect.poll(() => state.completed(), { timeout: 15000 }).toEqual({ profiles: 1, settings: 1 })
    await nextFrame(page)
    const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
    await expect(promptButton).toBeDisabled()
    await expect(page.locator('.skill-card-name').filter({ hasText: '用例生成' })).toBeVisible()
    await expect(page.getByText('通用助手', { exact: true })).toBeVisible()
    expect(state.requests.filter(entry => entry.pathname.startsWith('/api/admin/agent-prompts/'))).toHaveLength(0)
  })
}

test('读取默认 Agent 档失败时静默禁用按钮，不阻断技能目录', async ({ page }) => {
  const state = await setup(page, { failProfiles: true })
  await page.goto('/admin/profiles?tab=skills')
  await expect.poll(() => state.completed(), { timeout: 15000 }).toEqual({ profiles: 1, settings: 1 })
  await nextFrame(page)
  const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
  await expect(promptButton).toBeDisabled()
  await expect(page.locator('.skill-card-name').filter({ hasText: '用例生成' })).toBeVisible()
  expect(state.requests.filter(entry => entry.pathname.startsWith('/api/admin/agent-prompts/'))).toHaveLength(0)
})

test('协议档页回传不可用默认档后切到技能页仍禁用 Agent 提示词', async ({ page }) => {
  const state = await setup(page, {
    profiles: [PERSONAL_PROFILE, JUDGE_PROFILE],
    settings: { agent_profile_id: 'profile-personal', permission_tier_default: 'tier1' },
  })
  await page.goto('/admin/profiles?tab=profiles')
  await expect(page.locator('.agent-default-name')).toHaveText('个人档模型', { timeout: 15000 })
  await nextFrame(page)
  await page.getByRole('button', { name: 'Agent 技能', exact: true }).click()
  const promptButton = page.getByRole('button', { name: 'Agent 提示词', exact: true })
  await expect(promptButton).toBeDisabled()
  expect(state.requests.filter(entry => entry.pathname.startsWith('/api/admin/agent-prompts/'))).toHaveLength(0)
})
