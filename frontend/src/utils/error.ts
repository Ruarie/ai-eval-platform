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

/**
 * 判断异常是否为请求等待超时（用于把英文 axios 超时提示换成中文）。
 *
 * axios 的超时与 AbortController 主动取消共用 `ECONNABORTED`，必须结合
 * `timeout of Nms exceeded` 文案区分：用户取消、路由中止（ERR_CANCELED）
 * 或普通网络异常返回 false，避免把主动取消误报为超时。
 */
export function isRequestTimeoutError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false
  const { code, message } = error as { code?: unknown; message?: unknown }
  if (code === 'ETIMEDOUT') return true
  return code === 'ECONNABORTED'
    && typeof message === 'string'
    && /timeout of \d+ms exceeded/i.test(message)
}
