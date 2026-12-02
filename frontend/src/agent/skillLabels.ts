/**
 * 仅保留已登记的用例生成技能徽标与摘要，对齐后端 SKILL_CATALOG / SkillHint。
 * 历史卡中的未知/已移除技能 ID 不再显示为可用技能，不新增事件。
 */

export const SKILL_LABELS: Record<string, string> = {
  'skill-testcase': '技能 · 用例生成',
}

/** 与后端 `harness/skills/registry.py` SKILL_CATALOG 一句话描述对齐 */
export const SKILL_SUMMARIES: Record<string, string> = {
  'skill-testcase': '核实需求来源与测试分支，生成可执行、可审核的用例草稿',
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
}

export function skillKindLabel(kind?: string | null): string {
  if (!kind) return '未分类'
  return SKILL_KIND_LABELS[kind] || kind
}
