import assert from 'node:assert/strict'
import test from 'node:test'
import { CASEGEN_STATUS_OPTIONS, casegenStatusLabel, casegenStatusTone, casegenTrendMaximum,
  filterCasegenRuns, formatMetricDuration, formatMetricPercent, formatMetricScore, metricBarHeight } from '../src/utils/casegenMetrics.ts'

test('质量比率：零分母显示未知，不把无样本伪装成 0% 表现', () => {
  assert.equal(formatMetricPercent(0, 0), '—')
  assert.equal(formatMetricPercent(1, 0), '—')
  assert.equal(formatMetricPercent(null, 12), '—')
  assert.equal(formatMetricPercent(Number.NaN, 12), '—')
  assert.equal(formatMetricPercent(0, Number.NaN), '—')
  assert.equal(formatMetricPercent(0, 12), '0.0%')
})

test('质量比率：人工增补后的超过 100% 比值不裁剪，不另推算成功率分母', () => {
  assert.equal(formatMetricPercent(1.5, 10), '150.0%')
  assert.equal(formatMetricPercent(0.1667, 24), '16.7%')
})

test('历史评分：缺失与真实零分分开，显示精度统一', () => {
  assert.equal(formatMetricScore(null), '—')
  assert.equal(formatMetricScore(undefined), '—')
  assert.equal(formatMetricScore(Number.NaN), '—')
  assert.equal(formatMetricScore(0), '0.0')
  assert.equal(formatMetricScore(86.25), '86.3')
})

test('运行耗时：缺失不推算，零耗时仍保留', () => {
  assert.equal(formatMetricDuration(null), '—')
  assert.equal(formatMetricDuration(undefined), '—')
  assert.equal(formatMetricDuration(0), '0ms')
  assert.equal(formatMetricDuration(1500), '2s')
  assert.equal(formatMetricDuration(61000), '1m1s')
})

test('趋势：生成与确认共用两者最大值，零值不画最小活动柱', () => {
  const series = [{ day: '2026-12-04', runs: 1, generated: 10, confirmed: 30, adoption_rate: 3 }]
  assert.equal(casegenTrendMaximum(series), 30)
  assert.equal(metricBarHeight(30, 30), '100%')
  assert.ok(Math.abs(parseFloat(metricBarHeight(10, 30)) - 100 / 3) < 0.0001)
  assert.equal(metricBarHeight(0, 30), '0%')
  assert.equal(metricBarHeight(1, 1000), '0.1%')
  assert.equal(casegenTrendMaximum([]), 1)
})

test('趋势：完整 90 天参与尺度计算，不截断早期高值或修改原序列', () => {
  const series = Array.from({ length: 90 }, (_, index) => ({
    day: `day-${index}`, runs: 1, generated: index === 0 ? 100 : 1, confirmed: 0, adoption_rate: 0,
  }))
  const original = structuredClone(series)
  assert.equal(casegenTrendMaximum(series), 100)
  assert.deepEqual(series, original)
})

test('最近记录：关键词和状态仅过滤传入快照，保留原顺序与数据', () => {
  const runs = [
    { task_id: 'TASK-A', case_set_id: 'SET-A', name: '订单支付', status: 'succeeded', model_name: 'Model-A', profile_id: 'profile-a', profile_name: '内置模型' },
    { task_id: 'TASK-B', case_set_id: null, name: '', status: 'failed', model_name: '', profile_id: '', profile_name: '' },
    { task_id: 'TASK-C', case_set_id: 'SET-C', name: '订单退款', status: 'awaiting_case_confirm', model_name: 'Model-A', profile_id: 'profile-a', profile_name: '内置模型' },
  ]
  const original = structuredClone(runs)
  assert.deepEqual(filterCasegenRuns(runs, ' model-a ', '').map(run => run.task_id), ['TASK-A', 'TASK-C'])
  assert.deepEqual(filterCasegenRuns(runs, 'task-b', 'failed').map(run => run.task_id), ['TASK-B'])
  assert.deepEqual(filterCasegenRuns(runs, '内置模型', 'succeeded').map(run => run.task_id), ['TASK-A'])
  assert.deepEqual(filterCasegenRuns(runs, '不存在', ''), [])
  assert.deepEqual(filterCasegenRuns(runs, '', ''), original)
  assert.deepEqual(runs, original)
})

test('运行状态：词汇与生成记录一致，未知状态不归为成功或失败', () => {
  assert.equal(CASEGEN_STATUS_OPTIONS.length, 6)
  assert.equal(casegenStatusLabel('succeeded'), '处理完成')
  assert.equal(casegenStatusLabel('awaiting_case_confirm'), '待审核入库')
  assert.equal(casegenStatusLabel('legacy_status'), 'legacy_status')
  assert.equal(casegenStatusTone('legacy_status'), 'tone-muted')
})
