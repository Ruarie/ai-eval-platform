import assert from 'node:assert/strict'
import test from 'node:test'
import { SKILL_LABELS, SKILL_SUMMARIES, SKILL_KIND_LABELS, skillLabel, skillSummary } from '../src/agent/skillLabels.ts'

test('技能标签、摘要和类型目录只保留用例生成', () => {
  assert.deepEqual(Object.keys(SKILL_LABELS), ['skill-testcase'])
  assert.deepEqual(Object.keys(SKILL_SUMMARIES), ['skill-testcase'])
  assert.deepEqual(Object.keys(SKILL_KIND_LABELS), ['testcase'])
  assert.equal(skillLabel('skill-testcase'), '技能 · 用例生成')
  assert.equal(skillSummary('skill-testcase'), '核实需求来源与测试分支，生成可执行、可审核的用例草稿')
})

test('已移除或未知技能不显示为可用能力', () => {
  for (const id of ['skill-benchmark', 'skill-rag', 'skill-stress', 'unknown', '', null, undefined]) {
    assert.equal(skillLabel(id), '')
    assert.equal(skillSummary(id), '')
  }
})
