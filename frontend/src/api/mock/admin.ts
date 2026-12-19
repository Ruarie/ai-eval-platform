/**
 * 管理后台（api.admin）的 mock 实现。
 *
 * 背景：`api/http.ts` 的 admin 命名空间有 12 处 `if (getDataMode() === 'mock')` 分支，
 * 与真实请求路径交错。这里把 mock 实现单独成文件，让 live 路径只剩真实请求。
 *
 * 专家提示词的 Map 与修订计数原先是 http.ts 的模块级状态，现随实现一起移入本模块：
 * 它们只服务于 mock 分支，留在 http.ts 会让生产模块携带演示状态。
 *
 * 依赖通过工厂参数传入（mockStore 与 ApiError）而非直接 import，避免循环依赖。
 *
 * 契约由 tests/adminMock.test.mjs 的 18 项测试锁定：错误码与状态码、修订指纹校验、
 * 以及 getAgentSkill / updateAgentSkill / updateAgentPrompt 的 this 互调顺序。
 */

import type {
  AdminSettings,
  AgentExpertPromptDocument,
  AgentExpertPromptMetadata,
  AgentPromptConfig,
  AgentSkillDocument,
  AgentSkillMetadata,
  AuditLogPage,
} from '../types.ts'
import { ErrorCode } from '../types.ts'

/** mock 分支用到的共享状态；由 http.ts 传入，本模块不持有平台设置。 */
export interface AdminMockStore {
  settings: AdminSettings
}

/** 与 http.ts 的 ApiError 同构；通过参数传入以避免循环依赖。 */
export interface ApiErrorLike {
  new (message: string, code?: ErrorCode, status?: number): Error
}

export interface AdminMockDeps {
  store: AdminMockStore
  ApiError: ApiErrorLike
}

export function createAdminMock({ store, ApiError }: AdminMockDeps) {
  // Mock 配置在当前页面生命周期内保持一致；刷新目录或重开编辑器不应丢失刚保存的内容。
  const mockExpertPrompts = new Map<string, AgentExpertPromptDocument>()
  let mockExpertPromptRevision = 0

  const MOCK_EXPERT_PROMPTS: Record<string, { name: string; content: string }> = {
    'testcase-agent': {
      name: '测试用例设计专家',
      content: '# 测试用例设计专家\n\n优先覆盖关键路径、隐藏风险与模块耦合。',
    },
    'code-impact-analyst': {
      name: '代码影响面评估',
      content: '# 代码影响面评估\n\n按变更回归测试方案梳理影响链、风险与测试点。',
    },
    'prd-gap-reviewer': {
      name: 'PRD 与交互稿差异审查',
      content: '# PRD 与交互稿差异审查\n\n按六维度建立应有/实有清单并输出差异报告。',
    },
    'xmind-to-testcase': {
      name: 'XMind 用例转换',
      content: '# XMind 用例转换\n\n确认工作区 .xmind 后运行同步脚本，输出标准 8 列测试用例 Excel。',
    },
    'testcase-compliance-checker': {
      name: '用例合规检查',
      content: '# 用例合规检查\n\n校验工作区 Excel 的命名、八列表头与分类取值，输出报告或修复副本。',
    },
  }

  /** Mock 与真实接口一样严格寻址，返回副本避免草稿直接修改已保存对象。 */
  function readMockExpertPrompt(expertId: string): AgentExpertPromptDocument {
    const definition = MOCK_EXPERT_PROMPTS[expertId]
    if (!definition) {
      throw new ApiError(expertId === 'general' ? '该专家没有专属提示词，无需配置' : '专家不存在',
        expertId === 'general' ? ErrorCode.VALIDATION : ErrorCode.NOT_FOUND, expertId === 'general' ? 400 : 404)
    }
    const saved = mockExpertPrompts.get(expertId)
    if (saved) return { ...saved }
    const content = definition.content
    return { expert_id: expertId, name: definition.name, content, builtin_content: content, revision: '0000000000000000', overridden: false }
  }

  const mock = {
    getSettings(): AdminSettings {
      return store.settings
    },

    updateSettings(payload: Partial<AdminSettings>): AdminSettings {
      store.settings = { ...store.settings, ...payload }
      return store.settings
    },

    listAuditLogs(_params: { from?: string; to?: string; offset?: number; limit?: number } = {}): AuditLogPage {
      return { items: [], total: 0 }
    },

    listAgentSkills(): AgentSkillMetadata[] {
      return [
        { id: 'skill-testcase', name: '用例生成', kind: 'testcase', version: '2.0', enabled: true, summary: '核实需求来源与测试分支，生成可执行、可审核的用例草稿' },
        { id: 'skill-7vb8ftm4', name: 'PRD 与交互稿差异审查', kind: 'review', version: '1.0.0', enabled: true, summary: '对照 PRD 与交互稿建立应有/实有清单，双向识别缺失、不一致与 PRD 未覆盖项，输出带依据和建议的结构化差异报告' },
        { id: 'skill-lv7tfcwu', name: '变更回归测试方案', kind: 'test_plan', version: '1.0.0', enabled: true, summary: '从提交、diff、文件行号或模块出发，结合可读源码梳理改动影响链，输出回归测试方案、测试点与待确认项' },
        { id: 'skill-6w14lym8', name: 'XMind 转测试用例', kind: 'case_convert', version: '1.0.0', enabled: true, summary: '解析 XMind 8/2020+ 脑图并输出标准 8 列测试用例 Excel，支持层级推断、备注、图片与可配置表头' },
        { id: 'skill-9gcyehoj', name: '测试用例合规性检查', kind: 'case_compliance', version: '1.1.0', enabled: true, summary: '校验测试用例 Excel 的命名、八列表头顺序与分类取值，输出 Markdown/Excel 报告，并可生成列顺序修复与空值补齐副本' },
      ]
    },

    /** 依赖 this.listAgentSkills 的目录；调用方必须以 mock.method() 形式使用。 */
    async getAgentSkill(skillId: string): Promise<AgentSkillDocument> {
      const metadata = (await this.listAgentSkills()).find((item) => item.id === skillId)
      if (!metadata) throw new ApiError('技能文件不存在', ErrorCode.NOT_FOUND, 404)
      return {
        id: skillId,
        revision: `mock-${skillId}`.slice(0, 16),
        metadata,
        content: `---\nid: ${metadata.id}\nname: ${metadata.name}\nkind: ${metadata.kind}\nversion: ${metadata.version}\nenabled: ${metadata.enabled}\nsummary: ${metadata.summary}\n---\n## 工作流\n1. 此为本地预览模式的技能工作流示例。\n`,
      }
    },

    /** 依赖 this.getAgentSkill 的既有文档。 */
    async updateAgentSkill(skillId: string, payload: { content: string; expected_revision: string }): Promise<AgentSkillDocument> {
      const document = await this.getAgentSkill(skillId)
      return { ...document, content: payload.content, revision: `mock-${Date.now()}`.slice(0, 16) }
    },

    listAgentExpertPrompts(): AgentExpertPromptMetadata[] {
      return [
        { id: 'general', name: '通用助手', description: '平台默认助手：对话、工作区文件、用例生成任务入队与查询。', badge: '通用', prompt_available: false, overridden: false },
        { id: 'testcase-agent', name: '测试用例设计专家', description: '根据需求发起测试用例生成任务，在「用例」页审核生成的草稿。', badge: '用例设计', prompt_available: true, overridden: readMockExpertPrompt('testcase-agent').overridden },
        { id: 'code-impact-analyst', name: '代码影响面评估', description: '根据提交、diff 或模块梳理改动影响链、风险等级与回归测试方案。', badge: '影响评估', prompt_available: true, overridden: readMockExpertPrompt('code-impact-analyst').overridden },
        { id: 'prd-gap-reviewer', name: 'PRD 与交互稿差异审查', description: '对照 PRD 与交互稿识别缺失、不一致与 PRD 未覆盖项，输出结构化差异报告。', badge: '需求走查', prompt_available: true, overridden: readMockExpertPrompt('prd-gap-reviewer').overridden },
        { id: 'xmind-to-testcase', name: 'XMind 用例转换', description: '将 XMind 脑图转换为标准 8 列测试用例 Excel，支持层级推断、备注、图片与表头配置。', badge: '脑图转换', prompt_available: true, overridden: readMockExpertPrompt('xmind-to-testcase').overridden },
        { id: 'testcase-compliance-checker', name: '用例合规检查', description: '检查测试用例 Excel 的命名、八列表头与分类取值，输出合规报告或生成修复副本。', badge: '合规检查', prompt_available: true, overridden: readMockExpertPrompt('testcase-compliance-checker').overridden },
      ]
    },

    getAgentExpertPrompt(expertId: string): AgentExpertPromptDocument {
      return readMockExpertPrompt(expertId)
    },

    updateAgentExpertPrompt(expertId: string, payload: { content: string; expected_revision: string }): AgentExpertPromptDocument {
      const document = readMockExpertPrompt(expertId)
      if (payload.expected_revision !== document.revision) throw new ApiError('专家提示词已更新，请刷新后再保存', ErrorCode.CONCURRENCY, 409)
      const content = payload.content.replace(/\r\n/g, '\n').trim()
      if (!content || content.length > 30000) throw new ApiError('专家提示词需为 1–30000 个字符', ErrorCode.VALIDATION, 400)
      const result = { ...document, content, revision: (++mockExpertPromptRevision).toString(16).padStart(16, '0'), overridden: content !== document.builtin_content }
      mockExpertPrompts.set(expertId, result)
      return { ...result }
    },

    getAgentPrompt(profileId: string): AgentPromptConfig {
      return {
        profile_id: profileId,
        base_prompt: '你是 AI 测试与评估平台的评测助手。\n\n【安全边界】\n- 核心规则由平台固定生成。',
        overlay: '',
      }
    },

    /** 依赖 this.getAgentPrompt 的既有配置。 */
    async updateAgentPrompt(profileId: string, payload: { overlay: string }): Promise<AgentPromptConfig> {
      const config = await this.getAgentPrompt(profileId)
      return { ...config, overlay: payload.overlay }
    },
  }
  return mock
}
