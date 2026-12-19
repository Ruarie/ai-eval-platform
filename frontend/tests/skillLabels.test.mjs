import assert from 'node:assert/strict'
import test from 'node:test'
import { SKILL_LABELS, SKILL_SUMMARIES, SKILL_KIND_LABELS, skillLabel, skillSummary, skillKindLabel } from '../src/agent/skillLabels.ts'

test('技能标签、摘要和类型目录与后端已登记技能一致', () => {
  assert.deepEqual(Object.keys(SKILL_LABELS), ['skill-testcase', 'skill-7vb8ftm4', 'skill-lv7tfcwu', 'skill-6w14lym8', 'skill-9gcyehoj'])
  assert.deepEqual(Object.keys(SKILL_SUMMARIES), ['skill-testcase', 'skill-7vb8ftm4', 'skill-lv7tfcwu', 'skill-6w14lym8', 'skill-9gcyehoj'])
  assert.deepEqual(Object.keys(SKILL_KIND_LABELS), ['testcase', 'review', 'test_plan', 'case_convert', 'case_compliance'])
  assert.equal(skillLabel('skill-testcase'), '技能 · 用例生成')
  assert.equal(skillSummary('skill-testcase'), '核实需求来源与测试分支，生成可执行、可审核的用例草稿')
  assert.equal(skillLabel('skill-7vb8ftm4'), '技能 · PRD 差异审查')
  assert.equal(skillKindLabel('review'), '需求审查')
  assert.equal(skillLabel('skill-lv7tfcwu'), '技能 · 变更回归方案')
  assert.equal(skillKindLabel('test_plan'), '回归方案')
  assert.equal(skillLabel('skill-6w14lym8'), '技能 · XMind 用例转换')
  assert.equal(skillKindLabel('case_convert'), '脑图转换')
  assert.equal(skillLabel('skill-9gcyehoj'), '技能 · 用例合规检查')
  assert.equal(skillKindLabel('case_compliance'), '合规检查')
})

test('已移除或未知技能不显示为可用能力', () => {
  for (const id of ['skill-benchmark', 'skill-rag', 'skill-stress', 'unknown', '', null, undefined]) {
    assert.equal(skillLabel(id), '')
    assert.equal(skillSummary(id), '')
  }
})
