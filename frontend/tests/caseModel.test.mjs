import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CASE_STRATEGIES,
  editableCase,
  hasClarificationMarker,
  normalizeCaseStrategy,
  parseCoverageResult,
} from '../src/utils/caseModel.ts'

/**
 * 用例页纯数据转换的契约。
 *
 * 这些函数此前内联在 views/Cases.vue 中，无法单独测试。待澄清识别一旦放宽就会把
 * 「验证待确认状态」这类正常业务描述算进待补全，误导用户去补不存在的缺口；
 * 扩展字段一旦漏收，页面保存时会把后端新增字段悄悄丢掉。
 */

test('待澄清：完整占位词识别，大小写不敏感', () => {
  for (const value of ['待澄清', '待确认', '待补全', '待定', 'TBD', 'todo', '  待澄清  ']) {
    assert.equal(hasClarificationMarker(value), true, value)
  }
})

test('待澄清：带序号或冒号的显式标记识别', () => {
  for (const value of ['待澄清：缺少前提', '1. 待确认：金额口径', '2) 待补全：步骤', 'TBD: 待补充']) {
    assert.equal(hasClarificationMarker(value), true, value)
  }
})

test('待澄清：正常业务描述不误判为占位', () => {
  // 「验证待确认状态」是真实测试步骤，不是占位；误判会让该用例被算进待补全。
  for (const value of ['验证待确认状态的订单列表', '检查待澄清提示是否展示', '确认待定金额', '订单已确认']) {
    assert.equal(hasClarificationMarker(value), false, value)
  }
})

test('策略：旧别名只在读取边界兼容', () => {
  assert.equal(normalizeCaseStrategy('等价'), '等价类')
  assert.equal(normalizeCaseStrategy('状态'), '状态迁移')
  // 规范名称原样返回。
  for (const strategy of CASE_STRATEGIES) {
    assert.equal(normalizeCaseStrategy(strategy), strategy)
  }
})

test('策略：缺失时回落到正向', () => {
  assert.equal(normalizeCaseStrategy(undefined), '正向')
  assert.equal(normalizeCaseStrategy(''), '正向')
})

test('转换：缺省字段补齐，编号按序号补零', () => {
  const row = editableCase({ id: '', name: '', module: '', code: '' }, 'set-1', 4)
  assert.equal(row.set_id, 'set-1')
  assert.equal(row.code, 'TC-005')
  assert.equal(row.module, '通用')
  assert.equal(row.strategy, '正向')
  assert.equal(row.priority, 'HX')
  assert.deepEqual(row.steps, [])
})

test('转换：服务端行字段映射到页面模型', () => {
  const row = editableCase({
    id: 'c-1', code: 'TC-001', name: '余额充足时支付', module: '收银台', submodule: '订单支付',
    feature_point: '正常支付', strategy: '边界', priority: 'BJ',
    precondition: '已登录且余额充足', steps: ['提交订单', '余额支付'], expected: '支付成功',
  }, 'set-1', 0)
  assert.equal(row.id, 'c-1')
  assert.equal(row.feature_point, '正常支付')
  assert.equal(row.strategy, '边界')
  assert.equal(row.priority, 'BJ')
  assert.equal(row.preconditions, '已登录且余额充足')
  assert.equal(row.expected_result, '支付成功')
  assert.deepEqual(row.steps, ['提交订单', '余额支付'])
})

test('转换：步骤为字符串时按行拆分，非字符串项被丢弃', () => {
  assert.deepEqual(editableCase({ steps: '第一步\n第二步' }, 'set-1', 0).steps, ['第一步', '第二步'])
  assert.deepEqual(editableCase({ steps: ['有效', 123, null] }, 'set-1', 0).steps, ['有效'])
})

test('转换：固定字段之外的未知字段收进 extras，保存时可原样带回', () => {
  const row = editableCase({
    id: 'c-1', name: '用例', module: '模块',
    owner: '张三', custom_score: 88, test_type: '回归',
  }, 'set-1', 0)
  // owner / custom_score 不在固定字段集合内，必须保留而不是被页面丢弃。
  assert.equal(row.extras.owner, '张三')
  assert.equal(row.extras.custom_score, 88)
  // test_type 属于固定字段，不应重复出现在扩展列里。
  assert.equal('test_type' in row.extras, false)
  // 原始行完整保留，供保存时回填页面未展示的字段。
  assert.equal(row.source.test_type, '回归')
})

test('转换：target_dataset_id 非字符串时不写入', () => {
  assert.equal(editableCase({ target_dataset_id: 'ds-1' }, 'set-1', 0).target_dataset_id, 'ds-1')
  assert.equal(editableCase({ target_dataset_id: 42 }, 'set-1', 0).target_dataset_id, undefined)
})

test('覆盖检查响应：完整结构按契约映射', () => {
  assert.deepEqual(parseCoverageResult({
    uncovered: [{ requirement: '退款到账', reason: '缺少到账时限' }],
    notes: '仅检查显式需求',
    source_truncated: true,
    case_count: 3,
  }), {
    uncovered: [{ requirement: '退款到账', reason: '缺少到账时限' }],
    notes: '仅检查显式需求',
    sourceTruncated: true,
    caseCount: 3,
  })
  assert.deepEqual(parseCoverageResult({
    uncovered: [], notes: '', source_truncated: false, case_count: 0,
  }), { uncovered: [], notes: '', sourceTruncated: false, caseCount: 0 })
})

test('覆盖检查响应：畸形 200 返回 null，不能补成空清单成功', () => {
  const invalid = [
    null, undefined, [], 'ok', {},
    { uncovered: null, notes: '', source_truncated: false, case_count: 1 },
    { uncovered: ['退款'], notes: '', source_truncated: false, case_count: 1 },
    { uncovered: [{ requirement: '退款', reason: 1 }], notes: '', source_truncated: false, case_count: 1 },
    { uncovered: [], notes: 1, source_truncated: false, case_count: 1 },
    { uncovered: [], notes: '', source_truncated: 'false', case_count: 1 },
    { uncovered: [], notes: '', source_truncated: false, case_count: -1 },
    { uncovered: [], notes: '', source_truncated: false, case_count: 1.5 },
  ]
  for (const payload of invalid) {
    assert.equal(parseCoverageResult(payload), null, JSON.stringify(payload))
  }
})
