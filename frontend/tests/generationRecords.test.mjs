import assert from 'node:assert/strict'
import test from 'node:test'
import { generationProgress, generationStatusLabels, legacyTasksLocation, taskRecordLocation } from '../src/utils/generationRecords.ts'

test('生成记录：处理完成与入库状态分开，不虚构未知进度', () => {
  assert.equal(generationStatusLabels.succeeded, '处理完成')
  assert.equal(generationStatusLabels.awaiting_case_confirm, '待审核入库')
  for (const progress of [null, {}, { message: '处理中' }, { percent: NaN }, { percent: true }, { percent: 101 }, { done: 3, total: 0 }, { done: 4, total: 3 }]) {
    assert.equal(generationProgress({ progress }), null)
  }
  assert.equal(generationProgress({ progress: { percent: 0 } }), 0)
  assert.equal(generationProgress({ progress: { done: 1, total: 3 } }), 33)
  assert.equal(generationProgress({ progress: { percent: 25, done: 1, total: 3 } }), 25)
})

test('生成记录：旧 id/task_id 深链只打开记录，保留无冲突参数和锚点', () => {
  for (const query of [{ id: 'task-60' }, { task_id: 'task-60' }]) {
    assert.deepEqual(legacyTasksLocation(query), { path: '/cases', query: { view: 'records', record_task_id: 'task-60' }, hash: '' })
  }
  assert.deepEqual(legacyTasksLocation({ id: '优先', task_id: '后备', set_id: 'draft', view: 'old', q: '订单' }, '#history'), {
    path: '/cases', query: { set_id: 'draft', q: '订单', view: 'records', record_task_id: '优先' }, hash: '#history',
  })
  assert.deepEqual(legacyTasksLocation({ id: ['非法多值'] }).query, { view: 'records' })
  assert.deepEqual(taskRecordLocation(), { path: '/cases', query: { view: 'records' } })
})
