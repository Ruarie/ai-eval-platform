/**
 * 仅保留已登记技能徽标与摘要，对齐后端 SKILL_CATALOG / SkillHint。
 * 历史卡中的未知/已移除技能 ID 不再显示为可用技能，不新增事件。
 */

export const SKILL_LABELS: Record<string, string> = {
  'skill-testcase': '技能 · 用例生成',
  'skill-7vb8ftm4': '技能 · PRD 差异审查',
  'skill-lv7tfcwu': '技能 · 变更回归方案',
  'skill-6w14lym8': '技能 · XMind 用例转换',
  'skill-9gcyehoj': '技能 · 用例合规检查',
}

/** 与后端 `harness/skills/registry.py` SKILL_CATALOG 一句话描述对齐 */
export const SKILL_SUMMARIES: Record<string, string> = {
  'skill-testcase': '核实需求来源与测试分支，生成可执行、可审核的用例草稿',
  'skill-7vb8ftm4': '对照 PRD 与交互稿建立应有/实有清单，双向识别缺失、不一致与 PRD 未覆盖项，输出带依据和建议的结构化差异报告',
  'skill-lv7tfcwu': '从提交、diff、文件行号或模块出发，结合可读源码梳理改动影响链，输出回归测试方案、测试点与待确认项',
  'skill-6w14lym8': '解析 XMind 8/2020+ 脑图并输出标准 8 列测试用例 Excel，支持层级推断、备注、图片与可配置表头',
  'skill-9gcyehoj': '校验测试用例 Excel 的命名、八列表头顺序与分类取值，输出 Markdown/Excel 报告，并可生成列顺序修复与空值补齐副本',
}

export function skillLabel(skillId?: string | null): string {
  if (!skillId) return ''
  return SKILL_LABELS[skillId] || ''
}

export function skillSummary(skillId?: string | null): string {
  if (!skillId) return ''
  return SKILL_SUMMARIES[skillId] || ''
}

/** 技能 kind 的展示名，与目录接口返回的 kind 对齐。 */
export const SKILL_KIND_LABELS: Record<string, string> = {
  testcase: '用例生成',
  review: '需求审查',
  test_plan: '回归方案',
  case_convert: '脑图转换',
  case_compliance: '合规检查',
}

export function skillKindLabel(kind?: string | null): string {
  if (!kind) return '未分类'
  return SKILL_KIND_LABELS[kind] || kind
}
