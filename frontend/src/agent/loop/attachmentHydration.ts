import type { AttachmentReference } from '../../api/types.ts'

/** 一条历史消息行及其附件文件 ID（按展示顺序）。 */
export interface AttachmentRowRefs {
  key: string
  fileIds: string[]
}

export interface AttachmentHydrationOptions {
  /** 经授权接口读取单个文件元数据；signal 用于切换会话或卸载时中止旧请求。 */
  load: (fileId: string, signal: AbortSignal) => Promise<AttachmentReference>
  /** 时钟注入便于单测退避时间；默认使用系统时间。 */
  now?: () => number
  /** 单个文件完成后回调其所在行当前已成功解析的附件列表，成功项先展示。 */
  onRow: (rowKey: string, refs: AttachmentReference[]) => void
}

interface FileState {
  /** 成功读取后的元数据缓存。 */
  value: AttachmentReference | null
  /** 404 等永久失败：当前作用域内不再自动请求。 */
  permanent: boolean
  /** 连续瞬时失败次数，用于指数退避。 */
  attempts: number
  /** 下次允许重试的时间戳；0 表示立即可试。 */
  nextRetryAt: number
  /** 当前在途请求，供并发/连续 hydrate 复用。 */
  inFlight: Promise<void> | null
}

const RETRY_BASE_MS = 2000
const RETRY_MAX_MS = 60000

/** 仅读取 ApiError 等错误对象的 HTTP 状态码，不依赖具体错误类以保持模块独立可测。 */
function errorStatus(error: unknown): number | null {
  if (typeof error !== 'object' || error === null) return null
  const status = (error as { status?: unknown }).status
  return typeof status === 'number' ? status : null
}

/**
 * 历史附件元数据控制器：
 * - 按 file_id 缓存成功结果，并发或连续 hydrate 复用同一在途 Promise；
 * - 404 记为本作用域永久失败，其余错误按 2s 起、最长 60s 的指数退避定时重试；
 * - reset() 递增代数、清理定时器并中止旧请求，迟到响应不得写回；
 * - 不因 WebSocket 重连重置缓存，避免整批附件被重复请求。
 */
export function createAttachmentHydration(options: AttachmentHydrationOptions) {
  const now = options.now ?? (() => Date.now())
  let generation = 0
  let states = new Map<string, FileState>()
  let rowsByKey = new Map<string, string[]>()
  let controllers = new Map<string, AbortController>()
  let retryTimer: ReturnType<typeof setTimeout> | undefined
  /** 记录每行上次回调的成功附件顺序，避免游标推进时重复触发页面渲染。 */
  let emitted = new Map<string, string>()

  /** 清理唯一的退避重试定时器。 */
  function clearRetryTimer() {
    if (retryTimer !== undefined) {
      clearTimeout(retryTimer)
      retryTimer = undefined
    }
  }

  /** 取得或创建文件状态记录。 */
  function stateFor(fileId: string): FileState {
    let state = states.get(fileId)
    if (!state) {
      state = { value: null, permanent: false, attempts: 0, nextRetryAt: 0, inFlight: null }
      states.set(fileId, state)
    }
    return state
  }

  /** 用当前成功缓存重组某一行的附件列表并通知页面。 */
  function emitRow(rowKey: string) {
    const fileIds = rowsByKey.get(rowKey)
    if (!fileIds) return
    const refs: AttachmentReference[] = []
    for (const fileId of fileIds) {
      const value = states.get(fileId)?.value
      if (value) refs.push(value)
    }
    const signature = refs.map(item => item.file_id).join('\u0000')
    if (emitted.get(rowKey) === signature) return
    emitted.set(rowKey, signature)
    options.onRow(rowKey, refs)
  }

  /** 单个文件完成（成功或失败）后，回调所有包含该文件的行。 */
  function notifySettled(fileId: string) {
    for (const [rowKey, fileIds] of rowsByKey) {
      if (fileIds.includes(fileId)) emitRow(rowKey)
    }
  }

  /** 为最早到期的瞬时失败安排单个下次重试定时器。 */
  function scheduleRetry() {
    clearRetryTimer()
    const current = now()
    // 只考虑当前可见行引用的附件，避免行列表暂时为空时定时器空转。
    const activeIds = new Set<string>()
    for (const fileIds of rowsByKey.values()) for (const fileId of fileIds) activeIds.add(fileId)
    let earliest = Infinity
    for (const [fileId, state] of states) {
      if (!activeIds.has(fileId)) continue
      if (state.value || state.permanent || state.inFlight) continue
      if (state.nextRetryAt > 0 && state.nextRetryAt < earliest) earliest = state.nextRetryAt
    }
    if (!Number.isFinite(earliest)) return
    retryTimer = setTimeout(() => {
      retryTimer = undefined
      // 退避到期后按最近一次行映射重试；reset 已清理旧定时器，不会跨作用域写入。
      void hydrate(Array.from(rowsByKey, ([key, fileIds]) => ({ key, fileIds })))
    }, Math.max(0, earliest - current))
  }

  /** 发起或复用单个文件的元数据请求；代数变化后的迟到响应直接丢弃。 */
  function requestFile(state: FileState, fileId: string, gen: number): Promise<void> {
    if (state.inFlight) return state.inFlight
    const controller = new AbortController()
    controllers.set(fileId, controller)
    // 延后到微任务再调用 load，确保先登记 inFlight，避免同步异常或同步返回时遗漏清理。
    const task = Promise.resolve().then(async () => {
      if (gen !== generation) return
      try {
        const ref = await options.load(fileId, controller.signal)
        if (gen !== generation) return
        state.value = ref
        state.permanent = false
        state.attempts = 0
        state.nextRetryAt = 0
        notifySettled(fileId)
      } catch (error) {
        if (gen !== generation) return
        if (errorStatus(error) === 404) {
          // 文件已删除或无权限：当前作用域不再重复请求。
          state.permanent = true
          state.nextRetryAt = 0
        } else {
          // 瞬时失败按 2s、4s、8s… 退避，最长 60s；下次 hydrate 到期后再试。
          const delay = Math.min(RETRY_BASE_MS * 2 ** state.attempts, RETRY_MAX_MS)
          state.attempts += 1
          state.nextRetryAt = now() + delay
        }
        notifySettled(fileId)
      } finally {
        if (gen === generation) {
          state.inFlight = null
          if (controllers.get(fileId) === controller) controllers.delete(fileId)
          scheduleRetry()
        }
      }
    })
    state.inFlight = task
    return task
  }

  /**
   * 按当前可见的历史消息行水合附件元数据。
   * 已成功或 404 的文件不再请求；处于退避冷却中的文件等待定时器重试。
   */
  function hydrate(rows: AttachmentRowRefs[]): Promise<void> {
    const gen = generation
    const normalized: Array<[string, string[]]> = []
    for (const row of rows) {
      const unique: string[] = []
      for (const id of row.fileIds) {
        if (typeof id !== 'string' || !id || unique.includes(id)) continue
        unique.push(id)
      }
      normalized.push([row.key, unique])
    }
    rowsByKey = new Map(normalized)
    const current = now()
    const tasks: Promise<void>[] = []
    for (const [rowKey, fileIds] of normalized) {
      // 回显已缓存成功项（例如重挂/重连后再次 hydrate），不因等待慢请求而阻塞其他附件。
      emitRow(rowKey)
      for (const fileId of fileIds) {
        const state = stateFor(fileId)
        if (state.value || state.permanent) continue
        if (state.nextRetryAt > current) continue
        tasks.push(requestFile(state, fileId, gen))
      }
    }
    scheduleRetry()
    return Promise.all(tasks).then(() => undefined)
  }

  /** 切换会话、切换身份或卸载时调用：中止旧请求并清空当前作用域缓存。 */
  function reset(): void {
    generation += 1
    clearRetryTimer()
    for (const controller of controllers.values()) controller.abort()
    controllers = new Map()
    states = new Map()
    rowsByKey = new Map()
    emitted = new Map()
  }

  return { hydrate, reset }
}
