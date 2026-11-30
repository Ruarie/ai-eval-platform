/**
 * 格式化与显示工具函数库（对齐产品契约与开发说明书）。
 */

/**
 * 完整日期时间（本地时区，zh-CN，24 小时制）。
 * 空值或无效日期返回 fallback（默认空字符串）。
 *
 * @param value ISO 时间字符串
 * @param fallback 空值/无效日期时的占位文案
 */
export function formatDateTime(value?: string | null, fallback = ''): string {
  if (!value) return fallback
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return fallback
  return date.toLocaleString('zh-CN', { hour12: false })
}

/**
 * 列表与详情里的时间戳展示（本地时区，zh-CN，24 小时制）。
 *
 * 与 ``formatDateTime`` 的区别：无法解析的值原样展示，而不是吞掉。页面上的时间
 * 来自接口字段，原样展示能让异常数据被看见。空值返回 ``empty``（默认「—」）。
 *
 * @param value ISO 时间字符串
 * @param empty 空值时的占位文案
 */
export function formatTimestamp(value?: string | null, empty = '—'): string {
  if (!value) return empty
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

/**
 * 日期（本地时区，zh-CN，不含时分秒）。
 * 空值或无效日期返回 fallback（默认空字符串）。
 *
 * @param value ISO 时间字符串
 * @param fallback 空值/无效日期时的占位文案
 */
export function formatDate(value?: string | null, fallback = ''): string {
  if (!value) return fallback
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return fallback
  return date.toLocaleDateString('zh-CN')
}

/** 判断字符串是否为标准 UUID（用户 ID 通常以此为形态，不能直接当展示名）。 */
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/**
 * 统一「创建者」展示文案：优先接口返回的账号名，其次非 UUID 的旧字段，
 * 最后回落占位。列表与详情共用，避免把用户 UUID 暴露并撑高行高。
 *
 * @param input 含 creator_name / creator / created_by / creator_id 的任务或资产对象
 */
export function creatorDisplayName(input: {
  creator_name?: string | null
  creator?: string | null
  created_by?: string | null
  creator_id?: string | null
}): string {
  const name = (input.creator_name || '').trim()
  if (name) return name
  for (const raw of [input.creator, input.created_by, input.creator_id]) {
    const value = (raw || '').trim()
    if (value && !UUID_PATTERN.test(value)) return value
  }
  return '未知成员'
}

/**
 * 紧凑文件大小（B/KB/MB/GB，≥10 取整，否则保留一位小数）。
 *
 * @param bytes 字节数
 */
export function formatBytes(bytes: number): string {
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit++
  }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`
}
