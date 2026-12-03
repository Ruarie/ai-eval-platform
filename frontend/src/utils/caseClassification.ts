import type { TestCaseInput } from '../api/types'

/** 分类沿用 priority 契约键，不能与用于生成配比的六种 strategy 混用。 */
export type CaseClassification = TestCaseInput['priority']

/** 新用例只提供五种业务分类；历史中断分类仅在原行使用时保留。 */
export const CASE_CLASSIFICATIONS = ['HX', 'FHX', 'BJ', 'BL', 'YC'] as const

const CLASSIFICATION_LABELS: Record<CaseClassification, string> = {
  HX: '核心',
  FHX: '非核心',
  BJ: '边界问题',
  BL: '遍历',
  YC: '异常',
  ZD: '中断（历史分类）',
}

/** 完整名称用于下拉选项和徽标提示，存储值仍为原始分类代码。 */
export function caseClassificationLabel(value: CaseClassification): string {
  return `${value} · ${CLASSIFICATION_LABELS[value] || '历史分类'}`
}

/** 不自动重分类旧用例，也不允许新用例重新选择退役或未知历史分类。 */
export function caseClassificationOptions(current?: CaseClassification) {
  const options: { value: CaseClassification; label: string; disabled?: boolean }[] = CASE_CLASSIFICATIONS.map(value => ({
    value,
    label: caseClassificationLabel(value),
  }))
  // 运行时旧记录可能包含类型声明之前的 P0 等值，仍按原值显示并保留。
  if (current && !CASE_CLASSIFICATIONS.some(value => value === current)) {
    options.push({ value: current, label: caseClassificationLabel(current), disabled: true })
  }
  return options
}
