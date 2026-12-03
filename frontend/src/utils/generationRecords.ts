import type { LocationQuery } from 'vue-router'
import type { GenerationRecord, TaskStatus } from '../api/types'

/** 作业完成与用例入库使用不同文案，不能把成功处理当成质量通过。 */
export const generationStatusLabels: Record<TaskStatus, string> = {
  queued: '排队中', running: '处理中', awaiting_case_confirm: '待审核入库',
  succeeded: '处理完成', failed: '处理失败', cancelled: '已取消',
}

/** 仅从真实进度计算百分比，没有细分数值时保留未知状态。 */
export function generationProgress(record: Pick<GenerationRecord, 'progress'>): number | null {
  const progress = record.progress
  if (!progress) return null
  if (typeof progress.percent === 'number' && Number.isFinite(progress.percent)
    && progress.percent >= 0 && progress.percent <= 100) return progress.percent
  if (typeof progress.done === 'number' && typeof progress.total === 'number'
    && Number.isFinite(progress.done) && Number.isFinite(progress.total)
    && progress.done >= 0 && progress.total > 0 && progress.done <= progress.total) {
    return Math.round(progress.done / progress.total * 100)
  }
  return null
}

/** 旧任务深链只打开记录，不误触发用例页 task_id 集合选择。 */
export function taskRecordLocation(taskId?: string) {
  return { path: '/cases', query: { view: 'records', ...(taskId ? { record_task_id: taskId } : {}) } }
}

/** 兼容旧通知的 id/task_id 两种写法，保留无冲突参数与锚点。 */
export function legacyTasksLocation(query: LocationQuery, hash = '') {
  const { id, task_id: taskId, ...rest } = query
  const target = typeof id === 'string' && id ? id : typeof taskId === 'string' ? taskId : undefined
  return { ...taskRecordLocation(target), query: { ...rest, ...taskRecordLocation(target).query }, hash }
}
