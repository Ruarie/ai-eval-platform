/**
 * 从任意异常里取出可以给用户看的错误文案。
 *
 * 组件里大量写 `catch (err: any) { err?.message || '...' }`，既绕过类型检查，
 * 也会在抛出字符串或普通对象时拿到 undefined。这里统一按结构判断，
 * 不依赖 `instanceof ApiError`，避免工具层反向引用 API 层。
 */
export function getErrorMessage(error: unknown, fallback = '请求失败，请稍后重试'): string {
  if (typeof error === 'string') return error.trim() || fallback
  if (error && typeof error === 'object') {
    const message = (error as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) return message
  }
  return fallback
}

/** 取 HTTP 状态码（ApiError.status）；不是接口错误时返回 undefined。 */
export function getErrorStatus(error: unknown): number | undefined {
  const status = (error as { status?: unknown } | null)?.status
  return typeof status === 'number' ? status : undefined
}

/** 取字段级校验错误（ApiError.fields）；没有或形状不对时返回 undefined。 */
export function getErrorFields(error: unknown): Record<string, string> | undefined {
  const fields = (error as { fields?: unknown } | null)?.fields
  return fields && typeof fields === 'object' ? (fields as Record<string, string>) : undefined
}
