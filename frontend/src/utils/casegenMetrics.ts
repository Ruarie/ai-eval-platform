import type { CasegenRun, CasegenSeries, TaskStatus } from '../api/types'
import { generationStatusLabels } from './generationRecords.ts'

/** 状态沿用生成记录的词汇，不把处理完成表述成质量通过。 */
export const CASEGEN_STATUS_OPTIONS = Object.entries(generationStatusLabels).map(([value, label]) => ({ value, label }))

/** 历史未知状态保留原文，不能擅自归入失败或成功。 */
export function casegenStatusLabel(status: string): string {
  return generationStatusLabels[status as TaskStatus] || status || '未记录'
}

/** 语义类只表达运行状态，不按成功占比或 AI 分数给模型评级。 */
export function casegenStatusTone(status: string): string {
  if (status === 'succeeded') return 'tone-success'
  if (status === 'failed') return 'tone-error'
  if (status === 'awaiting_case_confirm') return 'tone-warning'
  if (status === 'running' || status === 'queued') return 'tone-info'
  return 'tone-muted'
}

/** 零分母不是零表现；允许人工增补后出现大于 100% 的入库/生成比。 */
export function formatMetricPercent(value: number | null | undefined, denominator: number): string {
  if (denominator <= 0 || !Number.isFinite(denominator) || value == null || !Number.isFinite(value)) return '—'
  return `${(value * 100).toFixed(1)}%`
}

/** 缺评分不能用零代替；真实的零分仍如实显示。 */
export function formatMetricScore(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? '—' : value.toFixed(1)
}

/** 耗时只使用接口事实，缺失时不从创建时间推算。 */
export function formatMetricDuration(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  if (value < 1000) return `${value}ms`
  const seconds = Math.round(value / 1000)
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m${seconds % 60}s`
}

/** 两种数量使用同一坐标尺度，确认量可以大于生成量，不能堆叠或裁掉。 */
export function casegenTrendMaximum(series: readonly CasegenSeries[]): number {
  return Math.max(1, ...series.flatMap(point => [point.generated, point.confirmed]))
}

/** 零值严格为零高度，小数量按真实比例显示，不制造最小活动柱。 */
export function metricBarHeight(value: number, maximum: number): string {
  return `${maximum > 0 ? Math.max(0, value) / maximum * 100 : 0}%`
}

/** 搜索仅过滤接口已返回的最近记录，不扩展为服务端或全平台搜索。 */
export function filterCasegenRuns(runs: readonly CasegenRun[], query: string, status: string): CasegenRun[] {
  const needle = query.trim().toLocaleLowerCase()
  return runs.filter(run => (!status || run.status === status) && (!needle || [
    run.name, run.task_id, run.case_set_id, run.model_name, run.profile_id, run.profile_name,
  ].filter(Boolean).join(' ').toLocaleLowerCase().includes(needle)))
}
