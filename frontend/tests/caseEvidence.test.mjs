import assert from 'node:assert/strict'
import test from 'node:test'

import {
  analyzeCaseEvidence,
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
    expected_result: '返回明确成功结果',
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
