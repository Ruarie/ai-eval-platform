/**
 * 浏览器 Web Storage 的安全读写入口。
 *
 * 沙箱 iframe、禁用 Cookie 的 WebView 或隐私模式下，访问 localStorage/
 * sessionStorage 本身就可能抛 SecurityError。业务读写失败只影响本地持久化，
 * 不能阻断登录、登出、草稿编辑或网络请求。
 */

export type StorageKind = 'local' | 'session'

/** 取得底层存储对象；访问 getter 抛错时尝试 globalThis（Node 测试替身）后返回 null。 */
function resolveStorage(kind: StorageKind): Storage | null {
  if (typeof window === 'undefined') return null
  const key = kind === 'local' ? 'localStorage' : 'sessionStorage'
  try {
    const scoped = (window as unknown as Record<string, Storage | undefined>)[key]
    if (scoped) return scoped
  } catch {
    // 浏览器禁用存储时继续尝试 globalThis 兜底，仍不可用则安全降级。
  }
  try {
    return (globalThis as unknown as Record<string, Storage | undefined>)[key] ?? null
  } catch {
    return null
  }
}

/** 读取字符串；不可用或抛错时返回 fallback。 */
export function readStorage(kind: StorageKind, key: string, fallback: string | null = null): string | null {
  try {
    return resolveStorage(kind)?.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

/** 写入字符串；返回是否真正写入，不向调用方抛错。 */
export function writeStorage(kind: StorageKind, key: string, value: string): boolean {
  try {
    const storage = resolveStorage(kind)
    if (!storage) return false
    storage.setItem(key, value)
    return true
  } catch {
    return false
  }
}

/** 删除字符串；返回是否执行成功，不向调用方抛错。 */
export function removeStorage(kind: StorageKind, key: string): boolean {
  try {
    const storage = resolveStorage(kind)
    if (!storage) return false
    storage.removeItem(key)
    return true
  } catch {
    return false
  }
}
