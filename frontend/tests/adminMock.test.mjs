import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 管理后台 mock 行为契约（抽离 mock 层前的保护网）。
 *
 * 背景：`api/http.ts` 的 admin 命名空间有 12 处 mock 分支，其中 getSettings 的 catch 块
 * 内另有一处回退，且技能与专家提示词的方法之间存在 this 互调。抽离到独立模块时需逐条
 * 改写，这里锁定三类最容易改坏的语义：错误码与状态码、修订指纹校验、this 互调顺序。
 *
 * 模块只加载一次：`getDataMode()` 每次调用都重读 window.location.search 与
 * localStorage，因此改写全局即可切换模式；带查询串的动态导入在 CI 的 Node 20 上会
 * 报 ERR_UNKNOWN_FILE_EXTENSION（已在 #425 的 CI 上实测）。
 */

/** 最小 Storage 替身：只实现数据模式判定与 vault 清理用到的接口。 */
function fakeStorage(entries = {}) {
  const map = new Map(Object.entries(entries))
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: key => map.delete(key),
    clear: () => map.clear(),
  }
}

const sharedApi = await (async () => {
  globalThis.__MOCK_ENABLED__ = true
  globalThis.sessionStorage = fakeStorage()
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock' })
  globalThis.window = { location: { search: '' } }
  globalThis.document = { documentElement: { setAttribute() {} } }
  const { api } = await import('../src/api/http.ts')
  return api
})()

/**
 * 每个用例开始前把模式锁回 mock。
 *
 * 本文件与 httpDataMode.test.mjs 在同一进程内运行，后者会改写 globalThis.localStorage
 * 与 window 来验证模式判定；若不锁回，本文件的用例会落到实时模式而发起真实请求。
 */
async function loadMockApi() {
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock' })
  globalThis.window = { location: { search: '' } }
  return sharedApi
}

/** 断言抛出带指定错误码与状态码的 ApiError。 */
async function expectApiError(run, code, status) {
  try {
    await run()
    assert.fail(`应当抛出 ${code}，实际未抛出`)
  } catch (error) {
    assert.equal(error.code, code, `错误码应为 ${code}`)
    assert.equal(error.status, status, `状态码应为 ${status}`)
  }
}

// ─── 平台设置 ───

test('getSettings 返回本地设置', async () => {
  const api = await loadMockApi()
  const settings = await api.admin.getSettings()
  assert.ok(settings)
  assert.equal(typeof settings, 'object')
})

test('updateSettings 合并字段并返回新设置', async () => {
  const api = await loadMockApi()
  const before = await api.admin.getSettings()
  const updated = await api.admin.updateSettings({ agent_profile_id: 'p-mock-1' })
  assert.equal(updated.agent_profile_id, 'p-mock-1')
  // 未传入的字段保持不变。
  for (const key of Object.keys(before)) {
    if (key !== 'agent_profile_id') assert.deepEqual(updated[key], before[key], key)
  }
})

test('listAuditLogs 在 mock 下返回空页', async () => {
  // 账号页时间线只取最近一页，不在浏览器补造示例事件。
  const api = await loadMockApi()
  assert.deepEqual(await api.admin.listAuditLogs(), { items: [], total: 0 })
})

// ─── 技能文件 ───

test('listAgentSkills 返回示例技能目录', async () => {
  const api = await loadMockApi()
  const skills = await api.admin.listAgentSkills()
  assert.equal(skills.length, 5)
  assert.deepEqual(skills.map(item => item.id), ['skill-testcase', 'skill-7vb8ftm4', 'skill-lv7tfcwu', 'skill-6w14lym8', 'skill-9gcyehoj'])
  assert.deepEqual(skills.map(item => item.kind), ['testcase', 'review', 'test_plan', 'case_convert', 'case_compliance'])
  assert.equal(skills[0].enabled, true)
})

test('getAgentSkill 返回技能正文与修订指纹', async () => {
  // 抽离时必须保持 this 互调：getAgentSkill 依赖 listAgentSkills 的目录。
  const api = await loadMockApi()
  const doc = await api.admin.getAgentSkill('skill-testcase')
  assert.equal(doc.id, 'skill-testcase')
  assert.equal(doc.revision.length, 16)
  assert.equal(doc.metadata.id, 'skill-testcase')
  assert.match(doc.content, /name: 用例生成/)
})

test('getAgentSkill 对不存在的技能抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.admin.getAgentSkill('skill-missing'), 'NOT_FOUND', 404)
})

test('updateAgentSkill 写入新正文并换新修订指纹', async () => {
  // 抽离时必须保持 this 互调：updateAgentSkill 依赖 getAgentSkill 的既有文档。
  const api = await loadMockApi()
  const before = await api.admin.getAgentSkill('skill-testcase')
  const updated = await api.admin.updateAgentSkill('skill-testcase', {
    content: '新的技能正文',
    expected_revision: before.revision,
  })
  assert.equal(updated.content, '新的技能正文')
  assert.notEqual(updated.revision, before.revision)
  assert.equal(updated.metadata.id, 'skill-testcase')
})

// ─── 专家提示词 ───

test('listAgentExpertPrompts 返回专家目录且不含提示词正文', async () => {
  const api = await loadMockApi()
  const experts = await api.admin.listAgentExpertPrompts()
  assert.equal(experts.length, 6)
  assert.equal(experts[0].id, 'general')
  assert.equal(experts[0].prompt_available, false)
  assert.equal(experts[1].id, 'testcase-agent')
  assert.equal(experts[1].prompt_available, true)
  assert.equal(experts[2].id, 'code-impact-analyst')
  assert.equal(experts[3].id, 'prd-gap-reviewer')
  assert.equal(experts[4].id, 'xmind-to-testcase')
  assert.equal(experts[5].id, 'testcase-compliance-checker')
  assert.equal(experts[2].prompt_available, true)
  assert.equal(experts[3].prompt_available, true)
  assert.equal(experts[4].prompt_available, true)
  assert.equal(experts[5].prompt_available, true)
})

test('getAgentExpertPrompt 返回未覆盖的内置提示词', async () => {
  const api = await loadMockApi()
  const doc = await api.admin.getAgentExpertPrompt('testcase-agent')
  assert.equal(doc.expert_id, 'testcase-agent')
  assert.equal(doc.overridden, false)
  assert.equal(doc.content, doc.builtin_content)
  assert.equal(doc.revision, '0000000000000000')
})

test('getAgentExpertPrompt 支持新增的 iWarden 专家', async () => {
  const api = await loadMockApi()
  const analyst = await api.admin.getAgentExpertPrompt('code-impact-analyst')
  assert.equal(analyst.name, '代码影响面评估')
  assert.equal(analyst.content, analyst.builtin_content)
  assert.equal(analyst.overridden, false)
  const reviewer = await api.admin.getAgentExpertPrompt('prd-gap-reviewer')
  assert.equal(reviewer.name, 'PRD 与交互稿差异审查')
  assert.equal(reviewer.content, reviewer.builtin_content)
  const converter = await api.admin.getAgentExpertPrompt('xmind-to-testcase')
  assert.equal(converter.name, 'XMind 用例转换')
  assert.equal(converter.content, converter.builtin_content)
  const compliance = await api.admin.getAgentExpertPrompt('testcase-compliance-checker')
  assert.equal(compliance.name, '用例合规检查')
  assert.equal(compliance.content, compliance.builtin_content)
})

test('getAgentExpertPrompt 对通用助手抛 VALIDATION 400', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.admin.getAgentExpertPrompt('general'), 'VALIDATION', 400)
})

test('getAgentExpertPrompt 对未知专家抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.admin.getAgentExpertPrompt('unknown'), 'NOT_FOUND', 404)
})

test('updateAgentExpertPrompt 修订指纹不一致时抛 CONCURRENCY 409', async () => {
  const api = await loadMockApi()
  await expectApiError(
    () => api.admin.updateAgentExpertPrompt('testcase-agent', { content: '正文', expected_revision: 'ffffffffffffffff' }),
    'CONCURRENCY', 409,
  )
})

test('updateAgentExpertPrompt 拒绝空正文与超长正文', async () => {
  const api = await loadMockApi()
  const doc = await api.admin.getAgentExpertPrompt('testcase-agent')
  await expectApiError(
    () => api.admin.updateAgentExpertPrompt('testcase-agent', { content: '   ', expected_revision: doc.revision }),
    'VALIDATION', 400,
  )
  await expectApiError(
    () => api.admin.updateAgentExpertPrompt('testcase-agent', { content: 'x'.repeat(30001), expected_revision: doc.revision }),
    'VALIDATION', 400,
  )
})

test('updateAgentExpertPrompt 保存后覆盖标记随内容变化', async () => {
  const api = await loadMockApi()
  const before = await api.admin.getAgentExpertPrompt('testcase-agent')
  const updated = await api.admin.updateAgentExpertPrompt('testcase-agent', {
    content: '自定义的专家提示词',
    expected_revision: before.revision,
  })
  assert.equal(updated.content, '自定义的专家提示词')
  assert.equal(updated.overridden, true)
  assert.notEqual(updated.revision, before.revision)
  // 保存后读取应返回同一份内容。
  const reread = await api.admin.getAgentExpertPrompt('testcase-agent')
  assert.equal(reread.content, '自定义的专家提示词')
  assert.equal(reread.overridden, true)
})

test('updateAgentExpertPrompt 还原内置内容时覆盖标记回落到 false', async () => {
  const api = await loadMockApi()
  const doc = await api.admin.getAgentExpertPrompt('testcase-agent')
  const updated = await api.admin.updateAgentExpertPrompt('testcase-agent', {
    content: doc.builtin_content,
    expected_revision: doc.revision,
  })
  assert.equal(updated.overridden, false)
})

test('updateAgentExpertPrompt 归一化换行并去除首尾空白', async () => {
  const api = await loadMockApi()
  const doc = await api.admin.getAgentExpertPrompt('testcase-agent')
  const updated = await api.admin.updateAgentExpertPrompt('testcase-agent', {
    content: '\r\n  正文  \r\n',
    expected_revision: doc.revision,
  })
  assert.equal(updated.content, '正文')
})

// ─── Agent 协议档提示词 ───

test('getAgentPrompt 返回固定核心提示词与空补充层', async () => {
  const api = await loadMockApi()
  const config = await api.admin.getAgentPrompt('p-1')
  assert.equal(config.profile_id, 'p-1')
  assert.equal(config.overlay, '')
  assert.match(config.base_prompt, /安全边界/)
})

test('updateAgentPrompt 写入补充层', async () => {
  // 抽离时必须保持 this 互调：updateAgentPrompt 依赖 getAgentPrompt 的既有配置。
  const api = await loadMockApi()
  const updated = await api.admin.updateAgentPrompt('p-1', { overlay: '补充规则' })
  assert.equal(updated.overlay, '补充规则')
  assert.equal(updated.profile_id, 'p-1')
  assert.match(updated.base_prompt, /安全边界/)
})

// ─── 目录标记回读（必须放在最后）───

test('listAgentExpertPrompts 的 overridden 跟随已保存的提示词', async () => {
  // 目录里的 overridden 必须回读 mockExpertPrompts 中保存的状态，而不是恒为 false。
  // 这处状态原先在 http.ts 模块级，现随实现移入 mock/admin.ts 的工厂闭包。
  //
  // 本用例会写入专家提示词；mock 状态是模块级共享且无法经接口清空，因此必须排在
  // 依赖「未覆盖初始态」的用例之后。
  const api = await loadMockApi()
  const doc = await api.admin.getAgentExpertPrompt('testcase-agent')
  await api.admin.updateAgentExpertPrompt('testcase-agent', {
    content: '目录应据此标记为已覆盖',
    expected_revision: doc.revision,
  })

  const covered = await api.admin.listAgentExpertPrompts()
  assert.equal(covered.find(item => item.id === 'testcase-agent').overridden, true)

  // 还原成内置内容后，目录标记应随之回落。
  const saved = await api.admin.getAgentExpertPrompt('testcase-agent')
  await api.admin.updateAgentExpertPrompt('testcase-agent', {
    content: saved.builtin_content,
    expected_revision: saved.revision,
  })
  const restored = await api.admin.listAgentExpertPrompts()
  assert.equal(restored.find(item => item.id === 'testcase-agent').overridden, false)
})
