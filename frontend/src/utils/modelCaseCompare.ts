import type {
  CaseCompareAlignment,
  CaseCompareResult,
  CaseCompareRun,
  CompareRequirement,
  TestCaseInput,
} from '../api/types'

/** 用例工作台与对照共同使用的八业务字段顺序；六策略单独展示。 */
export const comparisonFields = [
  ['module', '模块'],
  ['submodule', '子模块'],
  ['feature_point', '测试点描述'],
  ['name', '用例描述'],
  ['precondition', '前提条件'],
  ['steps', '操作步骤'],
  ['expected', '预期结果'],
  ['priority', '用例分类'],
] as const

/** 侧别与人工判断只描述当前页面，不构成持久评审或入库证据。 */
export type ComparisonSide = 'a' | 'b'
/** 人工结论只有三种，未判断和供应商失败都保留未知。 */
export type CoverageDecision = 'unknown' | 'covered' | 'uncovered'
/** 每条已确认规则独立记录两侧的本地人工结论。 */
export type CoverageJudgments = Record<string, { a: CoverageDecision; b: CoverageDecision }>

/** 临时身份及工作流状态不进入新草稿，真正的业务扩展字段始终保留。 */
const transientKeys = new Set([
  'id',
  'case_set_id',
  'mapped',
  'pending',
  'pending_complete',
  'selected',
  'sort_order',
  'created_at',
  'updated_at',
])

/** JSON 值按类型展示，0/false/嵌套对象不能被空值兜底吃掉。 */
export function comparisonValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '未填写'
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  return String(value)
}

/** 返回业务字段副本，不修改服务器返回的原始候选和其扩展值。 */
export function draftCase(input: TestCaseInput): TestCaseInput {
  return Object.fromEntries(
    Object.entries(input).filter(([key]) => !transientKeys.has(key)),
  ) as TestCaseInput
}

/** 对照键只用完整业务内容；不归一内部空白、大小写、数值类型或用例名。 */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
  if (value && typeof value === 'object')
    return `{${Object.entries(value)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`)
      .join(',')}}`
  return JSON.stringify(value) ?? 'undefined'
}

/** 完整业务字段的相同内容只用于展示，不删除候选或证明业务正确。 */
export function identicalCases(left: TestCaseInput, right: TestCaseInput): boolean {
  return canonical(draftCase(left)) === canonical(draftCase(right))
}

/** 未知扩展也可能承载角色/输入，只允许名称、测试点和预期文案不同。 */
function sameBranch(left: TestCaseInput, right: TestCaseInput): boolean {
  const branch = (item: TestCaseInput) =>
    Object.fromEntries(Object.entries(draftCase(item)).filter(
      ([key]) => !['name', 'feature_point', 'expected'].includes(key),
    ))
  return canonical(branch(left)) === canonical(branch(right))
}

/** 服务端建议索引必须合法且不重复，旧记录或坏索引也不能吞掉未展示的候选。 */
export function comparisonRows(result: CaseCompareResult): CaseCompareAlignment[] {
  const left = result.runs[0]?.ok ? result.runs[0].items : []
  const right = result.runs[1]?.ok ? result.runs[1].items : []
  const usedA = new Set<number>(),
    usedB = new Set<number>()
  const rows: CaseCompareAlignment[] = []
  const valid = (index: unknown, count: number) =>
    Number.isInteger(index) && typeof index === 'number' && index >= 0 && index < count
  for (const row of result.comparison.alignment_rows || []) {
    const a = row.a_index,
      b = row.b_index
    if (a === null && b === null) continue
    if (
      (a !== null && (!valid(a, left.length) || usedA.has(a))) ||
      (b !== null && (!valid(b, right.length) || usedB.has(b)))
    )
      continue
    if (a !== null && b !== null && !sameBranch(left[a], right[b])) continue
    if (a !== null) usedA.add(a)
    if (b !== null) usedB.add(b)
    rows.push({
      ...row,
      kind:
        a === null
          ? 'b_unmatched'
          : b === null
            ? 'a_unmatched'
            : identicalCases(left[a], right[b])
              ? 'exact'
              : 'possible',
      expected_diff: a !== null && b !== null && left[a].expected !== right[b].expected,
    })
  }
  left.forEach((_item, i) => {
    if (!usedA.has(i))
      rows.push({
        a_index: i,
        b_index: null,
        kind: 'a_unmatched',
        expected_diff: false,
        reason: '未提供可核对的对应关系；不等于另一侧没有覆盖',
      })
  })
  right.forEach((_item, i) => {
    if (!usedB.has(i))
      rows.push({
        a_index: null,
        b_index: i,
        kind: 'b_unmatched',
        expected_diff: false,
        reason: '未提供可核对的对应关系；不等于另一侧没有覆盖',
      })
  })
  return rows
}

/** 两侧条目只按索引选择，绝不因同名或相似测试点自动删除分支。 */
export function selectedDraftCases(
  result: CaseCompareResult,
  selected: Set<string>,
): TestCaseInput[] {
  const items: TestCaseInput[] = []
  result.runs.slice(0, 2).forEach((run, side) => {
    if (!run.ok) return
    run.items.forEach((item, index) => {
      if (selected.has(`${side === 0 ? 'a' : 'b'}:${index}`)) items.push(draftCase(item))
    })
  })
  return items
}

/** 码点索引与 Python 正文偏移一致，emoji 不会导致人工引用错位。 */
export function originalEvidence(
  source: string,
  evidence: string,
  id: string,
): CompareRequirement | null {
  const utf16Start = source.indexOf(evidence)
  if (!evidence.trim() || utf16Start < 0 || [...evidence].length > 2000) return null
  const start = [...source.slice(0, utf16Start)].length
  return {
    id,
    title: [...evidence].slice(0, 300).join(''),
    evidence,
    start,
    end: start + [...evidence].length,
  }
}

/** 验证原始证据及严格码点边界，浏览器切片的自动夹紧不能掩盖越界偏移。 */
export function validRequirement(source: string, row: CompareRequirement): boolean {
  if (!row || typeof row.id !== 'string' || typeof row.title !== 'string' || typeof row.evidence !== 'string') return false
  const points = [...source]
  return (
    /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,39}$/.test(row.id) &&
    Boolean(row.title.trim()) &&
    [...row.title].length <= 300 &&
    Number.isInteger(row.start) &&
    Number.isInteger(row.end) &&
    row.start >= 0 &&
    row.end > row.start &&
    row.end <= points.length &&
    [...row.evidence].length <= 2000 &&
    Boolean(row.evidence.trim()) &&
    points.slice(row.start, row.end).join('') === row.evidence
  )
}

/** 只统计用户显式判断；匹配线索、供应商失败和未判断都不等价于未覆盖。 */
export function coverageCounts(requirements: CompareRequirement[], judgments: CoverageJudgments) {
  let a = 0,
    b = 0,
    bothUncovered = 0,
    fullyJudged = 0
  for (const row of requirements) {
    const judgment = judgments[row.id]
    if (judgment?.a === 'covered') a++
    if (judgment?.b === 'covered') b++
    if (judgment?.a === 'uncovered' && judgment?.b === 'uncovered') bothUncovered++
    if (
      judgment &&
      ['covered', 'uncovered'].includes(judgment.a) &&
      ['covered', 'uncovered'].includes(judgment.b)
    )
      fullyJudged++
  }
  return { total: requirements.length, a, b, bothUncovered, fullyJudged }
}

/** 缺失用量标志或非法计数时显示未知，包括旧记录中适配器补的零。 */
export function comparisonTokens(run: CaseCompareRun): string {
  const value = run.usage?.total_tokens
  return run.ok &&
    run.usage_available === true &&
    typeof value === 'number' &&
    Number.isInteger(value) &&
    value >= 0
    ? value.toLocaleString()
    : '未提供'
}
