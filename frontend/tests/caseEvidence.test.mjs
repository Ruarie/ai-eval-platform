import assert from 'node:assert/strict'
import test from 'node:test'

import {
  analyzeCaseEvidence,
  evidenceAutoSupplementText,
  evidenceSupplementText,
} from '../src/utils/caseEvidence.ts'

function candidate(overrides = {}) {
  return {
    selected: true,
    code: 'TC-001',
    name: '管理员邀请新成员成功',
    module: '邀请',
    submodule: '',
    feature_point: '邀请成功',
    strategy: '正向',
    priority: 'HX',
    preconditions: '管理员已登录',
    stepsText: '输入邮箱并提交',
    expected_result: '提示邀请成功并刷新成员列表',
    ...overrides,
  }
}

test('证据核对只以当前已选候选判断分支缺口，未勾选候选不会掩盖遗漏', () => {
  const requirements = [{
    id: 'FR-01',
    title: '重复邀请返回错误',
    evidence: '同一邮箱重复邀请不得创建第二条记录，应返回错误；最多允许 1 条待确认记录。',
    candidate_count: 3,
  }]
  const candidates = [
    candidate({ name: '管理员邀请新成员成功', stepsText: '1. 输入邮箱并提交' }),
    candidate({
      selected: false,
      name: '重复邮箱邀请被拒绝',
      strategy: '反向',
      preconditions: '',
      expected_result: '返回错误并提示已邀请',
    }),
    candidate({
      selected: false,
      name: '待确认记录最多一条',
      strategy: '边界',
      expected_result: '第二条进入拒绝分支',
    }),
  ]
  const report = analyzeCaseEvidence(requirements, candidates)
  assert.equal(report.summary.selectedCount, 1)
  assert.equal(report.summary.linkedSelectedCount, 1)
  assert.equal(report.summary.warningSelectedCount, 0)
  assert.ok(report.cases[1].warnings.length > 0)
  assert.equal(report.cases[1].selected, false)
  assert.deepEqual(report.gaps.map(item => item.kind).sort(), ['boundary', 'negative'])
  assert.deepEqual(
    report.requirements[0].selectedCaseIndexes,
    [0],
  )
  assert.equal(report.requirements[0].linkedCaseIndexes.length, 3)
})

test('结构、来源和重复提示只标为待人工复核，不改变候选选择', () => {
  const requirements = [{
    id: 'FR-02',
    title: '关闭退款不能提交',
    evidence: '关闭退款状态不得提交申请。',
    candidate_count: 2,
  }]
  const candidates = [
    candidate({
      name: '关闭退款',
      preconditions: '',
      stepsText: '',
      expected_result: '正常',
    }),
    candidate({
      name: '关闭退款',
      preconditions: '退款单已关闭',
      stepsText: '点击提交',
      expected_result: '按钮禁用并提示不能提交',
    }),
  ]
  const report = analyzeCaseEvidence(requirements, candidates)
  assert.ok(report.cases[0].warnings.some(item => item.includes('前提条件')))
  assert.ok(report.cases[0].warnings.some(item => item.includes('操作步骤')))
  assert.ok(report.cases[0].warnings.some(item => item.includes('笼统')))
  assert.ok(report.cases.every(item => item.warnings.some(warning => warning.includes('名称相同'))))
  assert.equal(report.summary.warningSelectedCount, 2)
  assert.deepEqual(candidates.map(item => item.selected), [true, true])
})

test('没有需求快照时只给结构提示，不伪造来源关联或覆盖结论', () => {
  const report = analyzeCaseEvidence([], [candidate({
    preconditions: '',
    expected_result: '',
  })])
  assert.equal(report.summary.requirementCount, 0)
  assert.equal(report.summary.linkedSelectedCount, 0)
  assert.equal(report.summary.unlinkedSelectedCount, 1)
  assert.equal(report.gaps.length, 0)
  assert.ok(report.cases[0].warnings.some(item => item.includes('缺少预期结果')))
  assert.equal(report.cases[0].warnings.some(item => item.includes('未命中需求')), false)
})

test('定向补生成文本保留原证据并明确需要补的分支', () => {
  const requirement = {
    id: 'FR-03',
    title: '退款超时恢复',
    evidence: '退款处理超时后允许人工重试，重试期间不得重复退款。',
  }
  const text = evidenceSupplementText(requirement, {
    label: '状态流转分支',
    detail: '当前选中的关联候选未见明确状态迁移线索。',
  })
  assert.match(text, /退款处理超时后允许人工重试/)
  assert.match(text, /补充关注：状态流转分支/)
  assert.match(text, /未见明确状态迁移线索/)
})

test('生产形态的合成 id 下仍识别真实规则编号，且不把 FR-010 当作 FR-01', () => {
  const requirements = [{
    id: 'REQ-001',
    title: 'FR-01 重复邀请返回错误',
    evidence: 'FR-01 同一邮箱重复邀请不得创建第二条记录，应返回错误。',
    candidate_count: 1,
  }]
  const report = analyzeCaseEvidence(requirements, [candidate({
    name: 'Duplicate invitation rejected',
    feature_point: 'FR-01 duplicate invitation',
    expected_result: '提示已邀请并返回错误',
  })])
  assert.equal(report.requirements[0].requirementNo, 'FR-01')
  assert.deepEqual(report.cases[0].requirementIds, ['REQ-001'])
  assert.deepEqual(report.cases[0].matchedTerms, ['命中编号 FR-01'])

  const nearMiss = analyzeCaseEvidence(requirements, [candidate({
    name: 'Duplicate invitation rejected',
    feature_point: 'FR-010 duplicate invitation',
    module: 'Invitation',
    submodule: '',
    preconditions: '',
    stepsText: '',
    expected_result: 'Rejected',
  })])
  assert.deepEqual(nearMiss.cases[0].requirementIds, [])
  assert.ok(nearMiss.cases[0].warnings.some(item => item.includes('未命中需求')))
})

test('普通量词不冒充边界证据，明确的阈值对比仍会消除边界缺口', () => {
  const requirements = [{
    id: 'REQ-002',
    title: '退款金额最多 100 元',
    evidence: '退款金额最多 100 元，超过上限应拒绝。',
    candidate_count: 2,
  }]
  const happy = candidate({
    name: '用户提交退款申请',
    module: '退款',
    feature_point: '退款申请提交',
    preconditions: '用户已登录并有一个待退款订单',
    stepsText: '1. 进入订单页\n2. 提交退款申请',
    expected_result: '提示退款申请已提交',
    strategy: '正向',
  })
  const report = analyzeCaseEvidence(requirements, [happy])
  assert.ok(report.cases[0].requirementIds.includes('REQ-002'))
  assert.ok(report.gaps.some(gap => gap.kind === 'boundary'), '普通量词“一个”不应消除边界缺口')
  assert.ok(report.gaps.some(gap => gap.kind === 'negative'))

  const boundary = candidate({
    name: '退款金额超过100元被拒绝',
    module: '退款',
    feature_point: '退款金额上限校验',
    preconditions: '用户已登录并有一个待退款订单',
    stepsText: '1. 输入超过 100 元的退款金额\n2. 提交退款申请',
    expected_result: '提示超过退款上限并拒绝提交',
    strategy: '正向',
  })
  const covered = analyzeCaseEvidence(requirements, [happy, boundary])
  assert.equal(covered.gaps.some(gap => gap.kind === 'boundary'), false)
})

test('带状态码或明确界面信号的短预期不被误报为笼统', () => {
  const requirements = [{
    id: 'REQ-003',
    title: 'FR-03 校验失败状态码',
    evidence: 'FR-03 校验失败时返回 403 状态码。',
    candidate_count: 1,
  }]
  const precise = candidate({
    name: '未登录访问被拒绝',
    feature_point: 'FR-03 鉴权校验',
    expected_result: '返回403',
  })
  const report = analyzeCaseEvidence(requirements, [precise])
  assert.equal(report.cases[0].warnings.some(item => item.includes('笼统')), false)

  const disabled = analyzeCaseEvidence(requirements, [{ ...precise, expected_result: '按钮禁用' }])
  assert.equal(disabled.cases[0].warnings.some(item => item.includes('笼统')), false)

  const vague = analyzeCaseEvidence(requirements, [{ ...precise, expected_result: '登录成功' }])
  assert.ok(vague.cases[0].warnings.some(item => item.includes('笼统')))
})

test('自动补漏只汇总仍有缺口的完整需求，并遵守原文上限', () => {
  const requirements = [
    {
      id: 'REQ-010',
      title: 'FR-10 重复邀请返回错误',
      evidence: 'FR-10 重复邀请应返回错误，并限制最多 1 条待确认记录。',
      candidate_count: 1,
    },
    {
      id: 'REQ-011',
      title: 'FR-11 导出格式校验',
      evidence: 'FR-11 导出时必须校验文件扩展名。',
      candidate_count: 1,
    },
  ]
  const candidates = [
    candidate({
      name: 'FR-10 邀请成员成功',
      feature_point: 'FR-10 邀请成功',
      expected_result: '提示邀请成功并刷新成员列表',
    }),
    candidate({
      name: 'FR-11 导出格式校验通过',
      module: '导出',
      feature_point: 'FR-11 扩展名校验',
      expected_result: '扩展名有效时生成导出文件',
      strategy: '正向',
    }),
  ]
  const report = analyzeCaseEvidence(requirements, candidates)
  const text = evidenceAutoSupplementText(report.requirements)
  assert.match(text, /FR-10 重复邀请应返回错误/)
  assert.match(text, /反向\/异常分支/)
  assert.match(text, /边界分支/)
  assert.equal(text.includes('FR-11 导出时必须校验文件扩展名'), false)
  assert.equal(evidenceAutoSupplementText(report.requirements, 20), '')
})
