import type { Data, LoopRecord, ToolRun } from '../../api/agentLoopTypes.ts'

/** 三层工具名与后端 task_contract.py 同步；未知名称绝不推断为 Task 工具。 */
export const taskToolAliases: Record<string, string> = {
  'task.create': 'task.create',
  'task.status': 'task.status',
  'task.cancel': 'task.cancel',
  platform_task_create: 'task.create',
  platform_task_status: 'task.status',
  platform_task_cancel: 'task.cancel',
  'platform.tasks.task.create': 'task.create',
  'platform.tasks.task.status': 'task.status',
  'platform.tasks.task.cancel': 'task.cancel',
}
const registeredTaskToolNames = new Set(['task.create', 'task.status', 'task.cancel'])

/** 将后端显式登记的别名归一为页面展示名。 */
export function canonicalTaskToolName(name: string): string {
  return taskToolAliases[name] || name
}

/** 仅已登记的三种 Task 工具使用专属卡片，普通工具继续走通用工具卡。 */
export function isTaskTool(name: string): boolean {
  return registeredTaskToolNames.has(canonicalTaskToolName(name))
}

/** 工具操作文案来自短名，避免把模型 wire 名或 MCP 全名泄露进主要界面。 */
export const taskActionLabels: Record<string, string> = {
  'task.create': '创建用例生成任务',
  'task.status': '查询任务状态',
  'task.cancel': '取消评测任务',
}

/** Task 状态文案与 Worker 持久事件保持同源，不以进度百分比合成终态。 */
export const taskStatusLabels: Record<string, string> = {
  awaiting_case_confirm: '等待用例确认',
  queued: '排队中',
  running: '执行中',
  succeeded: '已完成',
  failed: '执行失败',
  cancelled: '已取消',
}

/** 卡片仅消费已脱敏的展示预览；解析失败时仍可使用参数与 Worker 事实。 */
function parsePreview(value: unknown): Data {
  if (typeof value !== 'string' || !value.trim()) return {}
  try {
    const parsed = JSON.parse(value)
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed as Data : {}
  } catch {
    return {}
  }
}

/** 空串、对象或数组都不是可信任务 ID，避免把展示文本错误关联到另一张任务卡。 */
function taskIdFrom(value: Data): string | null {
  return typeof value.task_id === 'string' && value.task_id.trim() ? value.task_id : null
}

/** 生成完成时冻结的进度句。确认入库后任务状态会变成已完成，但这句不会自己改。 */
const AWAITING_CONFIRM_MESSAGE = '用例已生成，等待确认入库'

/**
 * 只改写这句等待入库说明。
 * 草稿和执行中的任务保持原文；已完成对应确认入库，已取消对应废弃。
 * 其它进度句（排队、执行、超时取消）不因任务终态被改成已入库。
 */
export function presentCaseProgress(status: string | null, message: string | null): string | null {
  if (message !== AWAITING_CONFIRM_MESSAGE) return message
  if (status === 'succeeded') return '用例已确认入库'
  if (status === 'cancelled') return '用例已废弃'
  return message
}

/** Worker 任务事实可以比工具结果更晚到达；合并时以实时事实覆盖陈旧快照。 */
export interface TaskCardSnapshot {
  action: string
  taskId: string | null
  kind: string | null
  status: string | null
  progress: Data | null
  reportId: string | null
  message: string | null
}

/** 组合调用安全预览与关联 task.* 事实，供专属卡片显示真实状态。 */
export function taskCardSnapshot(tool: ToolRun, task: LoopRecord | null | undefined): TaskCardSnapshot {
  const argumentsPreview = parsePreview(tool.display.arguments_preview)
  const resultPreview = parsePreview(tool.display.result_preview)
  const taskData = task && typeof task === 'object' ? task as Data : {}
  const progress = taskData.progress && typeof taskData.progress === 'object' && !Array.isArray(taskData.progress)
    ? taskData.progress as Data
    : resultPreview.progress && typeof resultPreview.progress === 'object' && !Array.isArray(resultPreview.progress)
      ? resultPreview.progress as Data
      : null
  const status = typeof taskData.status === 'string' ? taskData.status : typeof resultPreview.status === 'string' ? resultPreview.status : null
  const rawMessage = typeof progress?.message === 'string'
    ? progress.message
    : typeof resultPreview.message === 'string'
      ? resultPreview.message
      : typeof taskData.message === 'string'
        ? taskData.message
        : null
  return {
    action: canonicalTaskToolName(tool.name),
    taskId: taskIdFrom(taskData) || taskIdFrom(resultPreview) || taskIdFrom(argumentsPreview),
    kind: typeof taskData.kind === 'string' ? taskData.kind : typeof resultPreview.kind === 'string' ? resultPreview.kind : null,
    status,
    progress,
    reportId: typeof taskData.report_id === 'string' ? taskData.report_id : typeof resultPreview.report_id === 'string' ? resultPreview.report_id : null,
    message: presentCaseProgress(status, rawMessage),
  }
}

/** 跳转只使用成功工具回执或与其同任务的持久事件，绝不信任模型参数。 */
export function taskNavigation(tool: ToolRun, task: LoopRecord | null | undefined): { path: string; query: Record<string, string> } | null {
  if (tool.event !== 'tool.result' || tool.status !== 'succeeded') return null
  const result = parsePreview(tool.display.result_preview)
  const taskId = taskIdFrom(result)
  if (!taskId || result.kind !== 'testcase') return null
  const relatedTask = task?.correlation?.task_id === taskId ? task : null
  const caseSetId = typeof relatedTask?.case_set_id === 'string' ? relatedTask.case_set_id.trim()
    : canonicalTaskToolName(tool.name) === 'task.status' && typeof result.case_set_id === 'string' ? result.case_set_id.trim() : ''
  if (caseSetId) return { path: '/cases', query: { set_id: caseSetId } }
  // 已进入待确认说明集合已持久化；用既有任务深链由用例页再次解析并核验。
  if (relatedTask?.status === 'awaiting_case_confirm') return { path: '/cases', query: { task_id: taskId } }
  return { path: '/cases', query: { view: 'records', record_task_id: taskId } }
}

/** 冻结规格中的原文不放进确认卡参数详情；处理范围以 Worker 实际结果为准。 */
export function taskConfirmationSummary(display: Data): { source: string; range: string; details: string } {
  const spec = display.spec && typeof display.spec === 'object' && !Array.isArray(display.spec) ? display.spec : {}
  const caseSource = spec.case_source && typeof spec.case_source === 'object' && !Array.isArray(spec.case_source) ? spec.case_source : {}
  const source = typeof caseSource.file_id === 'string' && caseSource.file_id.trim() ? '已上传需求文件'
    : typeof caseSource.text === 'string' && caseSource.text.trim() ? '需求文本' : '未知'
  const safeSource = { ...caseSource }
  if ('text' in safeSource) safeSource.text = '（原文已省略）'
  const safeSpec = { ...spec, ...('case_source' in spec ? { case_source: safeSource } : {}) }
  return { source, range: '实际处理范围待生成后确认', details: JSON.stringify({ ...display, spec: safeSpec }, null, 2) }
}

/** 非法、缺失和越界进度均不渲染为完成，防止视觉状态先于 Worker 终态。 */
export function taskProgressPercent(progress: Data | null): number | null {
  const value = progress?.percent
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  return Math.min(100, Math.max(0, value))
}
