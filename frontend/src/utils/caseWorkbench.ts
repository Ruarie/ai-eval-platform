import type {
  CaseGenerateInput,
  TestCase,
  TestCaseInput,
} from '../api/types'
import type { CaseClassification } from './caseClassification'
import {
  normalizeCaseStrategy,
  type CaseStrategy,
  type ExtendedTestCase,
} from './caseModel.ts'

/**
 * 用例工作台的纯数据规则。
 *
 * 页面只持有响应式状态和网络副作用；草稿筛选、保存载荷、候选映射、截止时间与
 * 覆盖检查幂等指纹统一收口在这里，便于单测锁定边界，也避免 Cases.vue 与生成向导
 * 各自维护一份候选类型。
 */

/** 业务分类沿用 priority 契约键，与六策略分开。 */
export type CasePriority = CaseClassification

/** 本轮候选生成使用的冻结输入，不包含地址、密钥或可复用连接配置。 */
export type GenerationInputSnapshot = CaseGenerateInput & { source_doc_id?: string }

/** 候选审核与用例表共用八个业务字段，原始扩展数据另外保留。 */
export interface AiCaseCandidate {
  selected: boolean
  code: string
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: CaseStrategy
  priority: CasePriority
  preconditions: string
  stepsText: string
  expected_result: string
  source?: TestCase
}

/** 确认期限已过时，接口会拒绝保存、确认和废弃；页面不能继续表现成可编辑草稿。 */
export function confirmationDeadlinePassed(
  set: { status?: string; expires_at?: string | null } | undefined,
  now = Date.now(),
): boolean {
  if (!set || set.status !== 'generated' || !set.expires_at) return false
  const deadline = new Date(set.expires_at).getTime()
  return Number.isFinite(deadline) && deadline <= now
}

/** 按策略与关键词筛选草稿行；关键词覆盖八字段、步骤和扩展列，保持原始顺序。 */
export function filterCaseRows(
  rows: ExtendedTestCase[],
  query: string,
  strategy = '',
): ExtendedTestCase[] {
  const list = strategy ? rows.filter(row => row.strategy === strategy) : rows
  const keyword = query.trim().toLowerCase()
  if (!keyword) return list
  return list.filter(row =>
    row.code.toLowerCase().includes(keyword) ||
    row.name.toLowerCase().includes(keyword) ||
    row.module.toLowerCase().includes(keyword) ||
    row.submodule.toLowerCase().includes(keyword) ||
    row.feature_point.toLowerCase().includes(keyword) ||
    row.strategy.toLowerCase().includes(keyword) ||
    row.priority.toLowerCase().includes(keyword) ||
    row.preconditions.toLowerCase().includes(keyword) ||
    (row.steps || []).some(step => step.toLowerCase().includes(keyword)) ||
    row.expected_result.toLowerCase().includes(keyword) ||
    (row.extras && Object.values(row.extras).some(value => String(value).toLowerCase().includes(keyword))),
  )
}

/**
 * 固定字段使用契约名称；扩展键与未展示的固定字段完整保留。
 *
 * 临时行只存在于浏览器，提交时省略 id，避免把临时标识误写到服务端。
 */
export function casePayload(c: ExtendedTestCase): TestCaseInput {
  return {
    ...c.source,
    ...c.extras,
    id: c.id.startsWith('temp-') ? undefined : c.id,
    code: c.code,
    name: c.name,
    module: c.module,
    submodule: c.submodule,
    feature_point: c.feature_point,
    strategy: c.strategy,
    priority: c.priority,
    precondition: c.preconditions,
    steps: c.steps?.join('\n') || '',
    expected: c.expected_result,
    ...(c.target_dataset_id ? { target_dataset_id: c.target_dataset_id } : {}),
  }
}

/** 人工审核后的候选转为落库输入：去掉旧身份和未编辑的扩展键，并裁剪字段首尾空白。 */
export function candidatePayload(c: AiCaseCandidate): TestCaseInput {
  return {
    ...c.source,
    id: undefined,
    code: c.code,
    name: c.name.trim(),
    module: c.module.trim(),
    submodule: c.submodule.trim(),
    feature_point: c.feature_point.trim(),
    strategy: c.strategy,
    priority: c.priority,
    precondition: c.preconditions.trim(),
    steps: c.stepsText.trim(),
    expected: c.expected_result.trim(),
  }
}

/** 服务端用例或模型侧结果转为审核候选，保留原始行作为扩展字段来源。 */
export function casesToCandidates(items: TestCase[]): AiCaseCandidate[] {
  return items.map((item, index) => {
    const raw = item as TestCase & {
      preconditions?: string
      expected_result?: string
      reference?: string
      question?: string
    }
    return {
      selected: true,
      code: item.code || `TC-${String(index + 1).padStart(3, '0')}`,
      name: item.name || raw.question || '',
      module: item.module || '通用',
      submodule: item.submodule || '',
      feature_point: item.feature_point || '',
      strategy: normalizeCaseStrategy(item.strategy),
      priority: (item.priority as CasePriority) || 'HX',
      preconditions: raw.preconditions || item.precondition || '',
      stepsText: Array.isArray(item.steps)
        ? (item.steps as unknown as string[]).join('\n')
        : typeof item.steps === 'string' ? item.steps : '',
      expected_result: raw.expected_result || item.expected || raw.reference || '',
      source: item,
    }
  })
}

/**
 * 为已勾选且有名称的候选生成覆盖检查指纹。
 *
 * 使用 JSON 数组而不是 `|` 拼接，字段正文包含分隔符时也不会把不同选择误判为同一批。
 */
export function selectedCandidateFingerprint(candidates: readonly AiCaseCandidate[]): string {
  return JSON.stringify(
    candidates
      .filter(candidate => candidate.selected && candidate.name.trim())
      .map(candidate => [
        candidate.name.trim(),
        candidate.strategy,
        candidate.module,
        candidate.feature_point,
      ]),
  )
}
