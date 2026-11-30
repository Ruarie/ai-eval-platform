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
