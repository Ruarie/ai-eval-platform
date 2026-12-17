import test from 'node:test'
import assert from 'node:assert/strict'
import {
  candidatePayload,
  casePayload,
  casesToCandidates,
  confirmationDeadlinePassed,
  filterCaseRows,
  selectedCandidateFingerprint,
} from '../src/utils/caseWorkbench.ts'

/**
 * 用例工作台纯规则契约。
 *
 * 这些规则此前埋在 2,900 行的 Cases.vue 中：保存载荷一旦漏掉扩展列会丢业务字段，
 * 覆盖指纹一旦靠分隔符拼接会把不同候选误判为同一批，截止判定则直接影响能否继续编辑。
 */

/** 构造完整草稿行，避免测试只覆盖理想形状。 */
function draft(overrides = {}) {
  return {
    id: 'c-1',
    set_id: 'set-1',
    code: 'TC-001',
    name: '余额充足时支付',
    module: '收银台',
    submodule: '订单支付',
    feature_point: '正常支付',
    strategy: '正向',
    priority: 'HX',
    preconditions: '用户已登录',
    steps: ['提交订单', '选择余额支付'],
    expected_result: '支付成功',
    extras: {},
    ...overrides,
  }
}

/** 构造审核候选，默认处于勾选且可检查状态。 */
function candidate(overrides = {}) {
  return {
    selected: true,
    code: 'TC-001',
    name: '余额支付',
    module: '收银台',
    submodule: '订单支付',
    feature_point: '正常支付',
    strategy: '正向',
    priority: 'HX',
    preconditions: '余额充足',
    stepsText: '1. 提交订单\n2. 确认支付',
    expected_result: '支付成功',
    ...overrides,
  }
}

test('确认期限：只约束 generated 草稿，截止时刻即失效', () => {
  const deadline = '2026-12-20T12:00:00.000Z'
  const at = Date.parse(deadline)
  assert.equal(confirmationDeadlinePassed(undefined, at), false)
  assert.equal(confirmationDeadlinePassed({ status: 'confirmed', expires_at: deadline }, at), false)
  assert.equal(confirmationDeadlinePassed({ status: 'generated', expires_at: null }, at), false)
  assert.equal(confirmationDeadlinePassed({ status: 'generated', expires_at: '非法时间' }, at), false)
  assert.equal(confirmationDeadlinePassed({ status: 'generated', expires_at: deadline }, at - 1), false)
  assert.equal(confirmationDeadlinePassed({ status: 'generated', expires_at: deadline }, at), true)
  assert.equal(confirmationDeadlinePassed({ status: 'generated', expires_at: deadline }, at + 1), true)
})

test('筛选：无策略与关键词时保持原列表，关键词大小写和首尾空白归一', () => {
  const rows = [
    draft(),
    draft({ id: 'c-2', code: 'TC-002', name: '库存不足时拦截', strategy: '反向', extras: { owner: '风控组' } }),
  ]
  assert.equal(filterCaseRows(rows, '', ''), rows)
  assert.deepEqual(filterCaseRows(rows, '  tc-002  ').map(row => row.id), ['c-2'])
  assert.deepEqual(filterCaseRows(rows, '风控组').map(row => row.id), ['c-2'])
  assert.deepEqual(filterCaseRows(rows, '', '正向').map(row => row.id), ['c-1'])
})

test('筛选：步骤、预期与扩展列均参与关键词匹配，且不修改原行', () => {
  const rows = [
    draft({ steps: ['输入优惠券', '核对抵扣金额'] }),
    draft({ id: 'c-2', expected_result: '展示库存不足提示' }),
    draft({ id: 'c-3', extras: { source_note: '来自退款流程' } }),
  ]
  assert.deepEqual(filterCaseRows(rows, '抵扣').map(row => row.id), ['c-1'])
  assert.deepEqual(filterCaseRows(rows, '库存不足').map(row => row.id), ['c-2'])
  assert.deepEqual(filterCaseRows(rows, '退款流程').map(row => row.id), ['c-3'])
  assert.equal(rows[1].name, '余额充足时支付')
})

test('草稿载荷：固定字段覆盖旧值，扩展字段与未知源字段完整保留', () => {
  const payload = casePayload(draft({
    id: 'temp-1710000000-abcd',
    name: '修改后的名称',
    target_dataset_id: 'ds-1',
    source: { id: 'server-old', name: '旧名称', owner: '原创建人', test_type: '回归' },
    extras: { owner: '新扩展值', custom_score: 88 },
  }))
  assert.equal(payload.id, undefined)
  assert.equal(payload.name, '修改后的名称')
  assert.equal(payload.owner, '新扩展值')
  assert.equal(payload.custom_score, 88)
  assert.equal(payload.test_type, '回归')
  assert.equal(payload.steps, '提交订单\n选择余额支付')
  assert.equal(payload.target_dataset_id, 'ds-1')
})

test('草稿载荷：持久化 ID 原样提交，未绑定数据集时不写空目标字段', () => {
  const payload = casePayload(draft({ target_dataset_id: '' }))
  assert.equal(payload.id, 'c-1')
  assert.equal('target_dataset_id' in payload, false)
})

test('候选映射：旧策略别名归一，缺省字段按契约回填并保留原始行', () => {
  const raw = {
    id: 'server-1',
    strategy: '等价',
    priority: '',
    module: '',
    submodule: '',
    feature_point: '',
    name: '',
    question: '模型补充的问题',
    preconditions: '补充前提',
    steps: ['第一步', '第二步'],
    reference: '参考预期',
    expected: '',
    custom_flag: true,
  }
  const [mapped] = casesToCandidates([raw])
  assert.equal(mapped.selected, true)
  assert.equal(mapped.code, 'TC-001')
  assert.equal(mapped.name, '模型补充的问题')
  assert.equal(mapped.module, '通用')
  assert.equal(mapped.strategy, '等价类')
  assert.equal(mapped.priority, 'HX')
  assert.equal(mapped.preconditions, '补充前提')
  assert.equal(mapped.stepsText, '第一步\n第二步')
  assert.equal(mapped.expected_result, '参考预期')
  assert.equal(mapped.source, raw)
})

test('候选载荷：裁剪人工编辑字段，去掉旧身份并保留未展示的扩展字段', () => {
  const payload = candidatePayload(candidate({
    name: ' 余额支付 ',
    module: ' 收银台 ',
    submodule: ' 订单支付 ',
    feature_point: ' 正常支付 ',
    preconditions: ' 余额充足 ',
    stepsText: ' 1. 提交订单\n2. 确认支付 ',
    expected_result: ' 支付成功 ',
    source: { id: 'old-id', test_type: '回归', custom_flag: true },
  }))
  assert.equal(payload.id, undefined)
  assert.equal(payload.name, '余额支付')
  assert.equal(payload.module, '收银台')
  assert.equal(payload.submodule, '订单支付')
  assert.equal(payload.feature_point, '正常支付')
  assert.equal(payload.precondition, '余额充足')
  assert.equal(payload.steps, '1. 提交订单\n2. 确认支付')
  assert.equal(payload.expected, '支付成功')
  assert.equal(payload.test_type, '回归')
  assert.equal(payload.custom_flag, true)
})

test('覆盖指纹：只包含已勾选且有名称的候选，名称首尾空白不改变结果', () => {
  const selected = candidate({ code: 'A' })
  const ignored = candidate({ selected: false, name: '未勾选' })
  const blank = candidate({ name: '   ' })
  const first = selectedCandidateFingerprint([selected, ignored, blank])
  const second = selectedCandidateFingerprint([candidate({ code: 'B', name: ' 余额支付 ' }), blank])
  assert.equal(first, second)
  assert.notEqual(first, selectedCandidateFingerprint([candidate({ feature_point: '边界结果' })]))
})

test('覆盖指纹：JSON 结构避免字段正文中的分隔符造成碰撞', () => {
  const first = candidate({ name: '支付|正向', module: '收银', feature_point: '正常' })
  const second = candidate({ name: '支付', module: '正向|收银', feature_point: '正常' })
  // 旧实现按 `|` 拼接时两边都得到相同字符串；结构化数组必须区分字段边界。
  assert.notEqual(selectedCandidateFingerprint([first]), selectedCandidateFingerprint([second]))
})
