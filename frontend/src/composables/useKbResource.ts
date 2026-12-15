import { ref, shallowRef } from 'vue'
import { getErrorMessage } from '../utils/error.ts'

/** 独立读资源：单飞、取消与代数同时使用，后者覆盖传输忽略取消/ABA 切换。 */
export function useKbResource<T>(available: () => boolean, onFailure: (error: unknown) => void) {
  const data = shallowRef<T | null>(null)
  const loading = ref(false)
  const error = ref('')
  const readAt = ref('')
  let epoch = 0
  let currentKey = ''
  let controller: AbortController | undefined

  /** 撤销当前读请求但保留成功快照，供写操作使写入前的读取失效。 */
  function cancel() {
    epoch += 1
    controller?.abort()
    controller = undefined
    loading.value = false
  }

  /** 切库/身份/卸载同时清空快照，不在新目标下沿用旧数据。 */
  function reset() {
    cancel()
    currentKey = ''
    data.value = null
    error.value = ''
    readAt.value = ''
  }

  /** 同目标读取单飞，失败保持旧成功快照；目标不同则先清空。 */
  async function load(key: string, read: (signal: AbortSignal) => Promise<T>, fallback: string) {
    if (!available() || (loading.value && currentKey === key)) return
    if (currentKey !== key) { data.value = null; readAt.value = '' }
    controller?.abort()
    const request = ++epoch
    const abort = new AbortController()
    controller = abort
    currentKey = key
    loading.value = true
    error.value = ''
    try {
      const result = await read(abort.signal)
      if (!available() || request !== epoch) return
      data.value = result
      readAt.value = new Date().toISOString()
    } catch (reason: unknown) {
      if (!available() || request !== epoch) return
      error.value = getErrorMessage(reason, fallback)
      onFailure(reason)
    } finally {
      if (request === epoch) {
        loading.value = false
        controller = undefined
      }
    }
  }
  return { data, loading, error, readAt, load, reset, cancel }
}
