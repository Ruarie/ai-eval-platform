import assert from 'node:assert/strict'
import test from 'node:test'
import {
  comparisonFields, comparisonValue, draftCase, identicalCases, comparisonRows,
  selectedDraftCases, originalEvidence, validRequirement, coverageCounts, comparisonTokens,
} from '../src/utils/modelCaseCompare.ts'

/** 全部数据只在内存，用于守住同名不同分支、原文证据与采纳边界。 */
const item = overrides => ({ name: '审批订单', module: '订单', submodule: '审批', feature_point: 'REQ-001 审批权限',
  precondition: '订单属主', steps: '1. 打开订单\n2. 审批', expected: '状态变为已审批', priority: 'HX', strategy: '正向', ...overrides })
const result = (a, b, rows) => ({ runs: [{ ok: true, items: a }, { ok: true, items: b }],
  comparison: { alignment_rows: rows } })

test('模型对比：八业务字段保持用户约定顺序，策略独立', () => {
  assert.deepEqual(comparisonFields.map(row => row[0]), ['module', 'submodule', 'feature_point', 'name', 'precondition', 'steps', 'expected', 'priority'])
  assert.equal(comparisonFields.length, 8)
})

test('模型对比：0、false、对象与待补全原值不被空值兜底吃掉', () => {
  assert.equal(comparisonValue(0), '0')
  assert.equal(comparisonValue(false), 'false')
  assert.equal(comparisonValue(''), '未填写')
  assert.equal(comparisonValue(null), '未填写')
  assert.deepEqual(JSON.parse(comparisonValue({ 输入: 0, 启用: false })), { 输入: 0, 启用: false })
})

test('模型对比：只剔除身份和工作流状态，不修改业务扩展和源对象', () => {
  const raw = item({ id: 'old', case_set_id: 'old-set', pending_complete: true, mapped: true, selected: true,
    extras: { 角色: '属主', 启用: false }, 输入值: 0 })
  const copy = structuredClone(raw)
  const draft = draftCase(raw)
  assert.equal(draft.id, undefined)
  assert.equal(draft.pending_complete, undefined)
  assert.equal(draft.输入值, 0)
  assert.deepEqual(draft.extras, { 角色: '属主', 启用: false })
  assert.deepEqual(raw, copy)
})

test('模型对比：相同内容不抹掉名称、大小写、内部空白、类型或扩展差异', () => {
  assert.equal(identicalCases(item(), item({ id: 'server-id' })), true)
  for (const override of [{ name: '审批其它订单' }, { 输入: 'A  B' }, { 输入: 'a' },
    { extras: { 金额: 0 } }, { expected: '状态保持待审批' }]) {
    assert.equal(identicalCases(item(), item(override)), false)
  }
  assert.equal(identicalCases(item({ 输入: 0 }), item({ 输入: '0' })), false)
  assert.equal(identicalCases(item({ 输入: 'A  B' }), item({ 输入: 'A B' })), false)
})

test('模型对比：坏索引、重复建议及遗漏候选不会吞掉或重复展示条目', () => {
  const raw = result([item(), item({ name: '不同名称' }), item()], [item(), item()], [
    { a_index: 0, b_index: 0 }, { a_index: 0, b_index: 1 }, { a_index: -1, b_index: 1 },
    { a_index: 1, b_index: 99 }, { a_index: null, b_index: null }, { a_index: true, b_index: 1 },
  ])
  const rows = comparisonRows(raw)
  assert.deepEqual(rows.filter(row => row.a_index != null).map(row => row.a_index).sort(), [0, 1, 2])
  assert.deepEqual(rows.filter(row => row.b_index != null).map(row => row.b_index).sort(), [0, 1])
  assert.equal(rows[0].kind, 'exact')
})

test('模型对比：前提、步骤、策略、分类与扩展不同不接受错误强配', () => {
  for (const overrides of [{ precondition: '非属主' }, { steps: '1. 撤回订单' }, { strategy: '反向' },
    { priority: 'BJ' }, { extras: { 角色: '管理员' } }]) {
    const rows = comparisonRows(result([item()], [item(overrides)], [{ a_index: 0, b_index: 0 }]))
    assert.deepEqual(rows.map(row => [row.a_index, row.b_index]), [[0, null], [null, 0]])
  }
  const rows = comparisonRows(result([item()], [item({ expected: '订单保持待审批' })], [{ a_index: 0, b_index: 0 }]))
  assert.equal(rows[0].kind, 'possible')
  assert.equal(rows[0].expected_diff, true)
})

test('模型对比：两侧同名分支按选择索引保存，不自动去重，不采纳失败侧', () => {
  const raw = result([item(), item({ precondition: '不同属主' })], [item()], [])
  const selected = new Set(['a:0', 'a:1', 'b:0', 'a:99'])
  assert.equal(selectedDraftCases(raw, selected).length, 3)
  raw.runs[1].ok = false
  assert.equal(selectedDraftCases(raw, selected).length, 2)
  assert.equal(selected.size, 4)
})

test('模型对比：旧记录不补造对应和覆盖，失败侧不会有虚构候选', () => {
  const raw = result([item()], [item()], undefined)
  assert.equal(comparisonRows(raw).length, 2)
  raw.runs[1].ok = false
  assert.equal(comparisonRows(raw).length, 1)
  assert.deepEqual(coverageCounts([], {}), { total: 0, a: 0, b: 0, bothUncovered: 0, fullyJudged: 0 })
})

test('模型对比：人工原文摘录使用码点偏移，emoji与真实边界一致', () => {
  const source = '需求😀\n订单必须审批'
  const row = originalEvidence(source, '订单必须审批', 'MANUAL-1')
  assert.equal(row.start, 4)
  assert.equal(row.end, [...source].length)
  assert.equal(validRequirement(source, row), true)
  assert.equal(originalEvidence(source, '凭空规则', 'MANUAL-2'), null)
  for (const override of [{ end: row.end + 1 }, { start: true }, { id: 'bad id' }, { evidence: '改写原文' }, { title: ' ' }]) {
    assert.equal(validRequirement(source, { ...row, ...override }), false)
  }
})

test('模型对比：人工覆盖只数显式判断，没有关联建议驱动的双方漏测', () => {
  const rules = ['R1', 'R2', 'R3'].map(id => ({ id }))
  assert.deepEqual(coverageCounts(rules, {}), { total: 3, a: 0, b: 0, bothUncovered: 0, fullyJudged: 0 })
  assert.deepEqual(coverageCounts(rules, { R1: { a: 'covered', b: 'unknown' }, R2: { a: 'uncovered', b: 'uncovered' } }),
    { total: 3, a: 1, b: 0, bothUncovered: 1, fullyJudged: 1 })
})

test('模型对比：缺供应商实测标志时显示未知，真实零值仍保留', () => {
  const run = { ok: true, usage: { total_tokens: 0 } }
  assert.equal(comparisonTokens(run), '未提供')
  assert.equal(comparisonTokens({ ...run, usage_available: true }), '0')
  for (const total_tokens of [true, -1, NaN, Infinity, '300']) {
    assert.equal(comparisonTokens({ ...run, usage_available: true, usage: { total_tokens } }), '未提供')
  }
})
