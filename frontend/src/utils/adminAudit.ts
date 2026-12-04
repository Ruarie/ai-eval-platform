import type { AuditActionOption, AuditEntry, AuditPage, AuditQuery, AuditTarget } from '../api/adminConsole'
import { auditActionLabel } from './auditActions.ts'

/** 筛选草稿与已提交条件共用结构；日期以浏览器本地日历解释。 */
export interface AuditFilters {
  range: [number, number] | null
  action: string | null
  targetId: string
}

export const AUDIT_PAGE_SIZE = 50

/** 默认不限制日期，保持旧页查询范围，不私自改变统计口径。 */
export function emptyAuditFilters(): AuditFilters {
  return { range: null, action: null, targetId: '' }
}

/** 使用日历零点而非固定毫秒天数，避免夏令时及结束日最后一毫秒漏查。 */
export function auditDateBounds(range: [number, number] | null): Pick<AuditQuery, 'from' | 'to'> {
  if (!range) return {}
  const start = new Date(range[0])
  const end = new Date(range[1])
  if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime())) throw new Error('请选择有效日期。')
  start.setHours(0, 0, 0, 0)
  end.setHours(0, 0, 0, 0)
  if (start > end) throw new Error('开始日期不能晚于结束日期。')
  end.setDate(end.getDate() + 1)
  if (!Number.isFinite(end.getTime())) throw new Error('请选择有效日期。')
  return { from: start.toISOString(), to: end.toISOString() }
}

/** 提交前校验真实接口的 64 字符限制，不能只靠控件 maxlength。 */
export function normalizeAuditFilters(filters: AuditFilters): AuditFilters {
  const action = filters.action?.trim() || null
  const targetId = filters.targetId.trim()
  if (action && [...action].length > 64) throw new Error('操作标识不能超过 64 个字符。')
  if ([...targetId].length > 64) throw new Error('对象 ID 不能超过 64 个字符。')
  auditDateBounds(filters.range)
  const range = filters.range ? filters.range.map(value => {
    const date = new Date(value)
    date.setHours(0, 0, 0, 0)
    return date.getTime()
  }) as [number, number] : null
  return { range, action, targetId }
}

/** 仅投影后端已支持的字段，不新增操作人、IP 或类型的假全量过滤。 */
export function auditQuery(filters: AuditFilters, page: number): AuditQuery {
  if (!Number.isSafeInteger(page) || page < 1 || !Number.isSafeInteger((page - 1) * AUDIT_PAGE_SIZE)) {
    throw new Error('页码无效。')
  }
  return { ...auditDateBounds(filters.range), action: filters.action || undefined,
    target_id: filters.targetId || undefined, offset: (page - 1) * AUDIT_PAGE_SIZE, limit: AUDIT_PAGE_SIZE }
}

/** 日历快捷项只更新草稿，仍需用户明确点击查询。 */
export function auditQuickRange(days: number, now = new Date()): [number, number] {
  const end = new Date(now)
  end.setHours(0, 0, 0, 0)
  const start = new Date(end)
  start.setDate(start.getDate() - days + 1)
  return [start.getTime(), end.getTime()]
}

/** 原始时间缺失保持占位；非法字符串保留原文，不用当前时间兜底。 */
export function auditTime(value?: string | null): { date: string; time: string; full: string } {
  if (!value) return { date: '未记录时间', time: '', full: '未记录时间' }
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return { date: value, time: '', full: value }
  const pad = (part: number, size = 2) => String(part).padStart(size, '0')
  const day = [pad(date.getFullYear(), 4), pad(date.getMonth() + 1), pad(date.getDate())].join('-')
  const time = [pad(date.getHours()), pad(date.getMinutes()), pad(date.getSeconds())].join(':')
  return { date: day, time, full: day + ' ' + time + '.' + pad(date.getMilliseconds(), 3) }
}

/** 界面始终标出成功快照的真实条件，失败或草稿变化不能冒充已生效。 */
export function auditFilterText(filters: AuditFilters): string {
  const parts = [filters.range
    ? auditTime(new Date(filters.range[0]).toISOString()).date + ' 至 ' + auditTime(new Date(filters.range[1]).toISOString()).date
    : '全部日期', filters.action ? auditActionLabel(filters.action) : '全部操作']
  if (filters.targetId) parts.push('对象 ID 包含“' + filters.targetId + '”')
  return parts.join(' · ')
}

/** 不用缺失 actor_id 推断“系统”；服务端展示名优先，完整 ID 留在详情。 */
export function auditActor(row: AuditEntry): string {
  return row.actor_name || (row.actor_id ? '成员 ' + auditShortId(row.actor_id) : '未记录操作人')
}

/** 新旧响应字段兼容，仅消费已返回的对象信息，不按动作猜测对象。 */
export function auditTarget(row: AuditEntry): AuditTarget {
  return row.target ?? { type: row.target_type ?? null, id: row.target_id ?? null }
}

/** 中文类型只映射已存在的实体，未知类型保留服务端原标识。 */
export function auditTargetLabel(type: string | null): string {
  const labels: Record<string, string> = { profile: '模型配置', user: '账号', case_set: '用例集',
    case_folder: '用例目录', case_asset: '用例资产', dataset: '数据集', dataset_folder: '数据集目录',
    workspace: '工作区', session: '会话', task: '任务', knowledge_base: '知识库', kb_document: '知识库文档',
    requirement_baseline: '需求基线', settings: '平台设置', agent_skill: '智能体技能',
    agent_prompt: '智能体提示词', agent_expert_prompt: '专家提示词', rag_models: 'RAG 模型' }
  return type && Object.prototype.hasOwnProperty.call(labels, type) ? labels[type] : type || '未记录类型'
}

/** 短预览显式带省略号；完整 ID 不丢失，详情/提示仍使用完整值。 */
export function auditShortId(value: string): string {
  return value.length > 18 ? value.slice(0, 10) + '…' + value.slice(-6) : value
}

/** 只掩码明确的凭据字段；prompt_tokens / token_count 等用量不受影响。 */
function credentialKey(key: string, value: unknown): boolean {
  const normalized = key.replace(/([A-Z]+)([A-Z][a-z])/g, '$1_$2')
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2').toLowerCase().replace(/[^a-z0-9]+/g, '_')
  // has_api_key 等真实布尔配置事实不是密钥；非布尔同名值仍按凭据保护。
  if (typeof value === 'boolean' && normalized.startsWith('has_')) return false
  return /(^|_)(password|passwd|pwd|api_key|api_secret|access_token|refresh_token|id_token|token|secret|secret_key|client_secret|jwt_secret|private_key|authorization|cookie|cookies|set_cookie|credentials?)$/.test(normalized)
}

/** 深复制展示副本并递归脱敏；Object.fromEntries 保留 __proto__ 等真实 JSON 键。 */
export function auditEntrySnapshot(row: AuditEntry): AuditEntry {
  const copy = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(copy)
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [
        key, credentialKey(key, item) ? '［凭据已隐藏］' : copy(item),
      ]))
    }
    return value
  }
  return copy(row) as AuditEntry
}

/** 明细不丢弃零、false、null、空字符串或嵌套字段；只作纯文本展示。 */
export function auditValue(value: unknown): string {
  if (typeof value === 'string') return value === '' ? '""' : value
  return JSON.stringify(value, null, 2) ?? '未返回'
}

/** 将未知 JSON 结构用于校验而非直接交给模板，避免畸形结果伪装正常空页。 */
function object(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined
}

/** 可选文本允许 null，但不允许对象/数组伪装成操作人、ID 或时间。 */
function optionalText(row: Record<string, unknown>, fields: string[]): boolean {
  return fields.every(field => row[field] == null || typeof row[field] === 'string')
}

/** 校验整页且拒绝重复 ID，不静默丢弃坏行或把未知 total 补为零。 */
export function auditPageValid(value: unknown): value is AuditPage {
  const page = object(value)
  if (!page || !Array.isArray(page.items) || page.items.length > AUDIT_PAGE_SIZE
    || !Number.isSafeInteger(page.total) || (page.total as number) < page.items.length) return false
  const ids = new Set<number>()
  return page.items.every(raw => {
    const row = object(raw)
    if (!row || !Number.isSafeInteger(row.id) || (row.id as number) < 0 || ids.has(row.id as number)
      || typeof row.action !== 'string' || !row.action.trim()) return false
    ids.add(row.id as number)
    const target = row.target == null ? undefined : object(row.target)
    return optionalText(row, ['at', 'ts', 'actor_id', 'actor_name', 'target_type', 'target_id', 'ip'])
      && (row.target == null || !!target && optionalText(target, ['type', 'id']))
      && (row.detail == null || !!object(row.detail))
  })
}

/** 动作目录来自全库事实，但次数不当成当前筛选数量，也不静默裁剪异常项。 */
export function auditActionsValid(value: unknown): value is AuditActionOption[] {
  if (!Array.isArray(value)) return false
  const actions = new Set<string>()
  return value.every(raw => {
    const item = object(raw)
    if (!item || typeof item.action !== 'string' || !item.action.trim() || [...item.action].length > 64
      || actions.has(item.action) || !Number.isSafeInteger(item.count) || (item.count as number) < 0) return false
    actions.add(item.action)
    return true
  })
}
