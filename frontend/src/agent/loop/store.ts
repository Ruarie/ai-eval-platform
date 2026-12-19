import { reactive, markRaw, watch } from 'vue'
import { AgentLoopWebSocket, type LoopTransportOptions } from '../../api/agentLoopWs.ts'
import type { LoopCommand, LoopFrame } from '../../api/agentLoopTypes.ts'
import { createLoopState } from './reducer.ts'
import { applyTrace, createTrace } from './trace.ts'

/** 每会话独立草稿与冻结提交；object URL 仅在当前页面内存中存在。 */
export interface DraftFile { key: string; id?: string; filename: string; size: number; content_type?: string; source: string; uploading: boolean; progress: number; error?: string; removed: boolean }
export interface LoopDraft {
  content: string
  files: DraftFile[]
  /** 清稿或退出后终止后续排队上传。会话迁移仍持有同一个有效对象。 */
  disposed?: boolean
  /** 跟随原稿迁移，记录原始选择、发送前的专家失效和用户后续编辑。 */
  sentInput?: { edited: boolean; fileKeys: string[]; agentId?: string; agentInvalidated?: boolean }
  /** 已确认下架的专家不能在新目录加载时被默认值静默替换。 */
  needsAgentChoice?: boolean
  /** 首次订阅未完成，命令仍未交给 socket；允许用户修改后另发。 */
  unsent?: LoopCommand
  /** 已尝试写入，回执不明时只能明确重试同一条命令。 */
  pending?: LoopCommand
  pendingInteraction?: string
  cancelRequestId?: string
  submitting: boolean
  /** 跟随原稿展示，不能把后台会话的发送失败提示写到当前会话。 */
  sendError?: string
}

/** transport 工厂：默认创建真实 WebSocket 客户端；测试注入 fake 以驱动帧结算逻辑。 */
export type LoopClientFactory = (id: string, options: LoopTransportOptions) => AgentLoopWebSocket

/** 页面拥有连接池；切换视图不销毁正在执行的会话。 */
export function createLoopStore(
  onRevoke: (id: string) => void,
  createClient: LoopClientFactory = (id, options) => new AgentLoopWebSocket(id, options),
) {
  const sessions = reactive<Record<string, ReturnType<typeof createLoopState>>>({})
  const traces = reactive<Record<string, ReturnType<typeof createTrace>>>({})
  const drafts = reactive<Record<string, LoopDraft>>({})
  const clients = new Map<string, AgentLoopWebSocket>()
  // 已关闭连接的最多十份恢复状态；草稿独立保存，淘汰后由 cursor=0 重建。
  const cached = new Set<string>()
  const restoring = reactive(new Set<string>())
  const idleSince = new Map<string, number>()
  const taskHints = new Map<string, string>()
  const receiptTimers = new Map<string, ReturnType<typeof setTimeout>>()
  let focused = ''
  // 只记录本地输入是否发生过变化。用户输入又清空、添加又移除附件，也不能被旧的初始化结果覆盖。
  let draftVersion = 0
  watch(() => {
    const local = drafts.draft
    return [local, local?.content, local?.files.length, local?.submitting, local?.pending]
  }, () => { draftVersion++ }, { flush: 'sync' })

  /** 报告、搜索定位与默认工作区共用一次请求开始时的空稿条件。 */
  function guardEmptyDraft() {
    const local = draft('draft')
    const version = draftVersion
    return () => version === draftVersion && !focused && drafts.draft === local
      && !local.content && !local.files.length && !local.submitting && !local.pending
  }
  /** 清理授权正文和诊断；恢复必须从 cursor=0 重建。 */
  function remove(id: string) {
    clearReceiptTimer(id)
    clients.get(id)?.close()
    clients.delete(id)
    cached.delete(id)
    restoring.delete(id)
    idleSince.delete(id)
    taskHints.delete(id)
    delete sessions[id]
    delete traces[id]
    const source = drafts[id]
    if (source) source.disposed = true
    for (const file of source?.files || []) {
      file.removed = true
      URL.revokeObjectURL(file.source)
    }
    delete drafts[id]
  }
  function draft(id: string) {
    // 赋值表达式返回原对象。再从响应式映射取一次，确保首次输入与后续归属校验拿到同一份草稿。
    drafts[id] ??= { content: '', files: [], submitting: false }
    return drafts[id]
  }
  /** 新会话建好后把「草稿」槽位里的输入迁到真实会话下，避免页面直接改写 store 内部映射。 */
  function adoptDraft(fromId: string, toId: string, expected = drafts[fromId]): boolean {
    const source = drafts[fromId]
    if (!source || source !== expected || !toId || drafts[toId]) return false
    drafts[toId] = source
    delete drafts[fromId]
    return true
  }
  /** 首次订阅完成并已发出命令后，标记本连接为回合控制者。 */
  function markControlled(id: string) { if (sessions[id]) sessions[id].controlled = true }
  /** 只回收后台且已同步的空闲连接，活动 Worker 与未确认提交不能误判为结束。 */
  function releaseIdle(now = Date.now()) {
    for (const [id, client] of clients) {
      const state = sessions[id], pending = drafts[id], taskId = taskHints.get(id)
      const protectedSession = id === focused || !state.ready || !!state.activeTurn || state.cancelling
        || !!pending?.pending || !!pending?.submitting
        || Object.values(state.interactions).some(item => !item.resolved)
        || Object.values(state.tasks).some(item => item.event !== 'task.end')
        || !!taskId && state.tasks[taskId]?.event !== 'task.end'
        || Object.values(state.executions).some(item => item.event === 'execution.quarantined')
      if (protectedSession) { idleSince.delete(id); continue }
      const since = idleSince.get(id)
      if (since === undefined) { idleSince.set(id, now); continue }
      if (now - since < 60000) continue
      client.close(); clients.delete(id); idleSince.delete(id)
      state.ready = false; state.controlled = false; state.connection = 'offline'
      // 诊断正文不跨连接复用；对话缓存只有重新授权并回放完成后才能显示。
      traces[id] = createTrace()
      cached.add(id)
    }
    while (cached.size > 10) {
      const id = cached.values().next().value!
      cached.delete(id); delete sessions[id]; delete traces[id]; taskHints.delete(id)
    }
  }
  /** 切换即建立或复用连接；快速往返不触发关闭/重建。 */
  function focus(id: string, activeTaskId?: string) {
    if (id !== focused) draftVersion++
    focused = id
    if (activeTaskId) taskHints.set(id, activeTaskId)
    else taskHints.delete(id)
    if (id) open(id)
    releaseIdle()
  }
  function open(id: string, preparedTicket?: Promise<string>): AgentLoopWebSocket {
    if (clients.has(id)) return clients.get(id)!
    if (sessions[id]) { restoring.add(id); sessions[id].ready = false; sessions[id].controlled = false }
    sessions[id] ??= createLoopState(id); traces[id] ??= createTrace()
    cached.delete(id)
    // 新建会话时短票可与 REST 建会并行；首次失败后的重连仍重新领取一次性短票。
    let firstTicket = preparedTicket
    const client = markRaw(createClient(id, {
      ticket: async () => {
        const ticket = firstTicket
        firstTicket = undefined
        if (ticket) return await ticket
        // 延迟导入：store 模块保持无 HTTP 依赖，单测无需浏览器 mock。
        const { api } = await import('../../api/http.ts')
        return (await api.auth.getWsTicket()).ticket
      },
      state: () => sessions[id], replace: value => { sessions[id] = value },
      onFrame: frame => {
        // 按已通过 transport 去重的业务事件重新计时，避免漏掉两次清理之间完成的短回合。
        // 心跳、订阅控制帧和诊断帧不续期，空闲连接仍能按时回收。
        if (id !== focused && (frame.durability === 'persistent'
          || frame.durability === 'transient' && frame.type.startsWith('assistant.'))) idleSince.set(id, Date.now())
        if (frame.type === 'replay.completed') restoring.delete(id)
        applyTrace(traces[id], frame)
        settle(id, frame)
      },
      onDisconnect: () => markUnconfirmed(id),
      onRevoke: () => { queueMicrotask(() => { remove(id); onRevoke(id) }) },
    }))
    clients.set(id, client); void client.connect(); return client
  }
  function clearReceiptTimer(id: string) {
    clearTimeout(receiptTimers.get(id))
    receiptTimers.delete(id)
  }
  /** 断线、超时或无标识拒绝只能证明结果待核对，不能替其他命令作出失败结论。 */
  function markUnconfirmed(id: string) {
    clearReceiptTimer(id)
    const source = drafts[id]
    if (source?.pending) source.submitting = false
  }
  function unlockInteraction(id: string, source: LoopDraft) {
    const interaction = source.pendingInteraction && sessions[id].interactions[source.pendingInteraction]
    if (interaction) interaction.submitting = false
    delete source.pendingInteraction
  }
  /** 回执按请求 ID 归属；缺回执时仅接受对应的持久回显或交互终态，包括重同步快照。 */
  function settle(id: string, frame: LoopFrame) {
    const source = drafts[id]
    if (!source || (frame.session_id && frame.session_id !== id)) return
    const state = sessions[id]
    if (frame.type === 'command.rejected') {
      if (!frame.request_id) {
        markUnconfirmed(id)
        return
      }
      if (frame.request_id === source.cancelRequestId) {
        state.cancelling = false
        state.error = frame.data.message || '取消命令未接受'
        delete source.cancelRequestId
        return
      }
    }
    const pending = source.pending
    if (!pending) return
    const sameRequest = !!frame.request_id && frame.request_id === pending.request_id
    const rejected = sameRequest && frame.type === 'command.rejected'
    const messageId = pending.data.client_message_id
    const replayed = frame.type === 'replay.completed'
    const echoed = pending.type === 'turn.submit' && !!messageId && (
      (frame.type === 'user.message' && frame.data.client_message_id === messageId)
      || (replayed && state.messages[messageId]?.client_message_id === messageId)
    )
    const matchesInteraction = (event: LoopFrame) =>
      event.type === pending.type.replace('.respond', '.resolved')
      && !!pending.data.interaction_id && event.data.interaction_id === pending.data.interaction_id
      && (['turn_id', 'attempt_id', 'call_id'] as const).every(key => event.correlation[key] === pending.data[key])
    const resolved = pending.type.endsWith('.respond')
      && (matchesInteraction(frame) || (replayed && state.facts.some(matchesInteraction)))
    if (!rejected && !(sameRequest && frame.type === 'command.accepted') && !echoed && !resolved) return

    clearReceiptTimer(id)
    if (rejected) {
      state.error = frame.data.message || '命令未接受'
      unlockInteraction(id, source)
    } else if (pending.type === 'turn.submit') {
      // 受理后仅清除原冻结内容，用户在运行中编辑的下一轮草稿保留。
      if (!source.sentInput?.edited && source.content === pending.data.content) source.content = ''
      for (const file of source.files) {
        const submitted = source.sentInput
          ? source.sentInput.fileKeys.includes(file.key)
          : pending.data.attachment_refs?.includes(file.id)
        if (submitted) {
          file.removed = true
          URL.revokeObjectURL(file.source)
        }
      }
      source.files = source.files.filter(file => !file.removed)
      if (frame.type === 'command.accepted' && state.activeTurn !== null) state.controlled = true
    }
    delete source.pending
    delete source.sentInput
    delete source.pendingInteraction
    delete source.sendError
    source.submitting = false
  }
  /** 消息与交互共用回执等待。15 秒后只改变提示，不自动补发或分配新 ID。 */
  function send(id: string, command: LoopCommand) {
    const client = clients.get(id)
    if (!client || (command.session_id && command.session_id !== id)) return false
    if (command.type !== 'turn.submit' && !command.type.endsWith('.respond')) return client.send(command)
    const source = drafts[id]
    // 只允许原样重试，不能借相同 request_id 替换正文、专家或交互选择。
    if (!source || (source.pending && (source.submitting || source.pending !== command))) return false
    delete source.unsent
    delete source.sendError
    clearReceiptTimer(id)
    const result = client.write(command)
    if (result === 'offline' || result === 'oversize') {
      source.submitting = false
      // 重试这一次没写入，仍然不能证明上一次未发。原请求继续等待核对。
      if (source.pending) return false
      if (result === 'oversize') {
        delete source.sentInput
        source.sendError = '内容过长，请缩短后再提交'
      } else if (command.type === 'turn.submit') source.unsent = command
      else source.sendError = '连接中断，回复尚未发送。请在恢复后重新提交'
      unlockInteraction(id, source)
      return false
    }
    source.pending = command
    source.submitting = result === 'sent'
    if (result === 'unknown') return false
    if (command.type === 'turn.submit') markControlled(id)
    receiptTimers.set(id, setTimeout(() => markUnconfirmed(id), 15_000))
    return true
  }
  function close() { focused = ''; for (const id of new Set([...clients.keys(), ...Object.keys(sessions), ...Object.keys(drafts)])) remove(id) }
  return { sessions, traces, drafts, draft, guardEmptyDraft, adoptDraft, markControlled, clients, restoring, focus, releaseIdle, open, send, remove, close }
}
export type LoopStore = ReturnType<typeof createLoopStore>
