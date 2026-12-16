import type { CaseCoverageResult, TestCase } from '../api/types'
import type { CaseClassification } from './caseClassification'

/**
 * 用例页的纯数据转换：从服务端行到页面可编辑模型。
 *
 * 背景：这些转换此前内联在 views/Cases.vue 的 2100 行脚本里，与 26 个 ref、32 个
 * computed 混在一起，既无法单独测试，也让「改一处字段映射」要读整个页面。这里只
 * 收敛不依赖 Vue 响应式的纯函数，页面仍持有全部状态与副作用。
 */

/** 六策略仅用于测试设计与质量检查，业务分类沿用 priority 存储键。 */
export type CaseStrategy = '正向' | '反向' | '边界' | '状态迁移' | '场景' | '等价类'

export const CASE_STRATEGIES: CaseStrategy[] = ['正向', '反向', '边界', '等价类', '状态迁移', '场景']

/** 页面编辑字段与服务端原始行并存，保存时保留未直接展示的固定字段。 */
export interface ExtendedTestCase {
  id: string
  set_id?: string
  code: string
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: CaseStrategy
  priority: CaseClassification
  preconditions: string
  expected_result: string
  steps?: string[]
  target_dataset_id?: string
  checked?: boolean
  extras?: Record<string, unknown>
  source?: TestCase
}

/**
 * 识别显式待澄清占位，用于「待补全」计数。
 *
 * 只匹配完整占位词或带冒号的显式标记，避免把「验证待确认状态」这类正常业务描述
 * 误判为占位——那会让真实用例被算进待补全，误导用户去补不存在的缺口。
 */
export function hasClarificationMarker(value: string): boolean {
  return /^(待澄清|待确认|待补全|待定|tbd|todo)$/i.test(value.trim())
    || /^\s*(?:\d+[.)、]\s*)?(?:待澄清|待确认|待补全|待定|tbd|todo)\s*[:：]/im.test(value)
}

/** 旧别名只在读取边界兼容；页面筛选与保存统一使用规范名称。 */
export function normalizeCaseStrategy(strategy: TestCase['strategy']): CaseStrategy {
  if (strategy === '等价') return '等价类'
  if (strategy === '状态') return '状态迁移'
  return strategy || '正向'
}

/** 固定字段使用契约名称；扩展键与未展示的固定字段完整保留，不丢弃未知数据。 */
const FIXED_CASE_KEYS = new Set(['id', 'code', 'name', 'module', 'strategy', 'priority', 'precondition',
  'steps', 'expected', 'submodule', 'feature_point', 'test_type', 'mapped', 'pending_complete'])

/**
 * 服务端行转页面可编辑模型。
 *
 * 扩展字段由服务端平铺返回，这里把固定字段之外的值收进 extras，保存时原样带回，
 * 避免页面只展示八字段就把后端新增的字段悄悄丢掉。
 */
export function editableCase(c: TestCase, setId: string, index: number): ExtendedTestCase {
  return {
    id: c.id || `temp-${Date.now()}-${index}`,
    set_id: setId,
    code: c.code || `TC-${String(index + 1).padStart(3, '0')}`,
    name: c.name || '',
    module: c.module || '通用',
    submodule: c.submodule || '',
    feature_point: c.feature_point || '',
    strategy: normalizeCaseStrategy(c.strategy),
    priority: c.priority || 'HX',
    preconditions: c.precondition || '',
    expected_result: c.expected || '',
    steps: Array.isArray(c.steps)
      ? c.steps.filter((step): step is string => typeof step === 'string')
      : typeof c.steps === 'string' ? c.steps.split('\n') : [],
    target_dataset_id: typeof c.target_dataset_id === 'string' ? c.target_dataset_id : undefined,
    extras: Object.fromEntries(Object.entries(c).filter(([key]) => !FIXED_CASE_KEYS.has(key))),
    source: { ...c },
  }
}

/**
 * 严格解析覆盖检查响应；字段缺失或类型错误返回 null，由调用方按上游异常处理。
 *
 * 不能把畸形 200 补成空 uncovered 列表，否则页面会展示「没有未覆盖需求」的假结论。
 */
export function parseCoverageResult(payload: unknown): CaseCoverageResult | null {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null
  const data = payload as Record<string, unknown>
  if (!Array.isArray(data.uncovered)) return null
  const uncovered: CaseCoverageResult['uncovered'] = []
  for (const item of data.uncovered) {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return null
    const row = item as Record<string, unknown>
    if (typeof row.requirement !== 'string' || typeof row.reason !== 'string') return null
    uncovered.push({ requirement: row.requirement, reason: row.reason })
  }
  if (typeof data.notes !== 'string' || typeof data.source_truncated !== 'boolean') return null
  if (typeof data.case_count !== 'number' || !Number.isInteger(data.case_count) || data.case_count < 0) return null
  return {
    uncovered,
    notes: data.notes,
    sourceTruncated: data.source_truncated,
    caseCount: data.case_count,
  }
}
