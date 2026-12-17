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
 *
 * 用例任务写成 succeeded 的唯一生产路径是确认入库，同一事务把用例集标为 confirmed。
 * 这句等待文案只在进入 awaiting_case_confirm 时写入；此后取消、废弃、删除草稿和超时
 * 都会同时取消仍为 generated 的用例集。因此用终态改写这句不会把未入库说成已入库。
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
  // 待确认、确认入库和废弃都说明用例集已经落库，或取消页可以解释还没有集合。
  // 失败没有可打开的集合，仍去生成记录查看错误原因。
  if (relatedTask && ['awaiting_case_confirm', 'succeeded', 'cancelled'].includes(String(relatedTask.status || ''))) {
    return { path: '/cases', query: { task_id: taskId } }
  }
  return { path: '/cases', query: { view: 'records', record_task_id: taskId } }
}

const BATCH_STATUSES = new Set(['completed', 'partial', 'failed', 'not_run'])

/** 生成已经结束、不应再写「待生成后确认」的任务状态。 */
const GENERATION_FINISHED = new Set(['awaiting_case_confirm', 'succeeded', 'failed', 'cancelled'])

/** 只接受裁剪标记和实际批次。标题、正文和其它字段不能进入范围摘要。 */
export function generationScopeFromTask(task: Data | null | undefined): { source_truncated: boolean; batches: { status: string; candidate_count: number }[] } | null {
  const display = task?.display
  if (!display || typeof display !== 'object' || Array.isArray(display)) return null
  const scope = (display as Data).generation_scope
  if (!scope || typeof scope !== 'object' || Array.isArray(scope)) return null
  const raw = scope as Data
  if (typeof raw.source_truncated !== 'boolean') return null
  if (!Array.isArray(raw.batches) || raw.batches.length < 1 || raw.batches.length > 80) return null
  const batches = []
  for (const row of raw.batches) {
    if (!row || typeof row !== 'object' || Array.isArray(row)) return null
    const item = row as Data
    const status = item.status
    const count = item.candidate_count
    if (typeof status !== 'string' || !BATCH_STATUSES.has(status)) return null
    if (typeof count !== 'number' || !Number.isInteger(count) || count < 0) return null
    batches.push({ status, candidate_count: count })
  }
  return { source_truncated: raw.source_truncated, batches }
}

/** 用已有批次计数说明范围。不补造未出现的段落或标题。 */
export function generationScopeText(scope: { source_truncated: boolean; batches: { status: string; candidate_count: number }[] }): string {
  const total = scope.batches.length
  const completed = scope.batches.filter(batch => batch.status === 'completed').length
  const parts = [`${completed}/${total} 批完整返回`]
  const partial = scope.batches.filter(batch => batch.status === 'partial').length
  const failed = scope.batches.filter(batch => batch.status === 'failed').length
  const notRun = scope.batches.filter(batch => batch.status === 'not_run').length
  if (partial) parts.push(`部分返回 ${partial} 批`)
  if (failed) parts.push(`失败 ${failed} 批`)
  if (notRun) parts.push(`未执行 ${notRun} 批`)
  if (scope.source_truncated) parts.push('来源仅前 20000 字符参与生成')
  return parts.join(' · ')
}

/**
 * 确认卡在生成前只能说范围待确认。
 * 生成结束后若任务事实里有裁剪或批次，展示这些事实；没有则说明没有明细。
 */
export function taskConfirmationRange(task: Data | null | undefined): string {
  const scope = generationScopeFromTask(task)
  if (scope) return generationScopeText(scope)
  const status = typeof task?.status === 'string' ? task.status : ''
  if (GENERATION_FINISHED.has(status)) return '没有生成范围明细'
  return '实际处理范围待生成后确认'
}

/** 冻结规格中的原文不放进确认卡参数详情；处理范围以 Worker 实际结果为准。 */
export function taskConfirmationSummary(display: Data, task?: Data | null) {
  const spec = display.spec && typeof display.spec === 'object' && !Array.isArray(display.spec) ? display.spec : {}
  const caseSource = spec.case_source && typeof spec.case_source === 'object' && !Array.isArray(spec.case_source) ? spec.case_source : {}
  const file = typeof caseSource.file_id === 'string' && caseSource.file_id.trim()
  // 旧确认卡含正文，按码点计数以与 Worker 一致。文件未解析时不能预报裁剪。
  const chars = typeof caseSource.text === 'string' ? Array.from(caseSource.text.trim()).length : caseSource.text_chars
  const textChars = !file && Number.isSafeInteger(chars) && chars > 0 ? chars as number : null
  const source = file ? '已上传需求文件' : textChars ? '需求文本' : '未知'
  const model = typeof display.generation_model === 'string' ? display.generation_model.trim() : ''
  const safeSource = { ...caseSource }
  if ('text' in safeSource) safeSource.text = '（原文已省略）'
  const safeSpec = { ...spec, ...('case_source' in spec ? { case_source: safeSource } : {}) }
  return {
    source, model, textChars, willTruncate: textChars !== null && textChars > 20_000,
    range: taskConfirmationRange(task), details: JSON.stringify({ ...display, spec: safeSpec }, null, 2),
  }
}

/** 非法、缺失和越界进度均不渲染为完成，防止视觉状态先于 Worker 终态。 */
export function taskProgressPercent(progress: Data | null): number | null {
  const value = progress?.percent
  if (typeof value !== 'number' || !Number.isFinite(value)) return null
  return Math.min(100, Math.max(0, value))
}
