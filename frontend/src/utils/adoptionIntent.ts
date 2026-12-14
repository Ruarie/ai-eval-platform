/** 刷新恢复只存随机意图标识，不存需求、用例或凭据。 */
export type PendingAdoption = { id: string; operation: 'create' | 'append' }
type StorageLike = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
const KEY = 'case-adoption-pending-v1'

export function readPendingAdoption(store: StorageLike = sessionStorage): PendingAdoption | null {
  let raw: string | null
  try { raw = store.getItem(KEY) } catch { throw new Error('浏览器存储不可用，无法核对上次保存') }
  if (!raw) return null
  try {
    const value = JSON.parse(raw)
    if (typeof value.id === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(value.id)
      && (value.operation === 'create' || value.operation === 'append')) {
      return { id: value.id, operation: value.operation }
    }
  } catch { /* 损坏记录不能当作没有待核对的请求。 */ }
  throw new Error('浏览器保存标识损坏，请先核对生成记录')
}

export function rememberAdoption(value: PendingAdoption, store: StorageLike = sessionStorage): void {
  const previous = readPendingAdoption(store)
  if (previous && previous.id !== value.id) throw new Error('请先核对上次保存结果')
  try { store.setItem(KEY, JSON.stringify({ id: value.id, operation: value.operation })) }
  catch { throw new Error('浏览器存储不可用，无法安全记录保存意图') }
}

export function forgetAdoption(id: string, store: StorageLike = sessionStorage): void {
  if (readPendingAdoption(store)?.id === id) {
    try { store.removeItem(KEY) } catch { throw new Error('浏览器存储不可用，无法清除保存标识') }
  }
}

/** 仅在用户明确放弃跟踪后清除本浏览器的标识。 */
export function discardPendingAdoption(store: StorageLike = sessionStorage): void {
  try { store.removeItem(KEY) } catch { throw new Error('浏览器存储不可用，无法清除保存标识') }
}
