import type { Data, LoopCommand } from '../api/agentLoopTypes.ts'
import { createRequestId } from './requestId.ts'

/** 与后端 ws_v2.Submit 和 parse_command 一致，正文按码点，完整命令按线上 UTF-8 字节计。 */
const MAX_CONTENT_POINTS = 60_000
export const MAX_ATTACHMENT_REFS = 32
const MAX_FRAME_BYTES = 65_536
const utf8 = new TextEncoder()

export function createLoopCommand(sessionId: string, type: string, data: Data): LoopCommand {
  return { protocol_version: 2, type, session_id: sessionId, request_id: createRequestId(), data }
}

/** UTF-8 字节数不会小于 UTF-16 码元数，先排除巨型粘贴，再处理代理对。 */
function tooLong(value: unknown, limit: number): boolean {
  return typeof value === 'string' && value.length > limit
    && (value.length > MAX_FRAME_BYTES || Array.from(value).length > limit)
}

/** 这两类输入在服务端解析阶段就可能被拒绝，拒绝帧没有可用于结算的请求 ID。 */
function exceedsInputLimits({ type, data }: LoopCommand): boolean {
  if (type === 'turn.submit') {
    return tooLong(data.content, MAX_CONTENT_POINTS) || data.attachment_refs?.length > MAX_ATTACHMENT_REFS
  }
  if (type !== 'question.respond' || !Array.isArray(data.answers)) return false
  return data.answers.length > 32 || data.answers.some(item => {
    const values = Array.isArray(item?.answer) ? item.answer : [item?.answer]
    return values.length > 32 || values.some((value: unknown) => tooLong(value, 16_000)) || tooLong(item?.custom, 16_000)
  })
}

/** 返回可直接写入 socket 的原始 JSON。保留转义、空白和附件，不截断或猜测信封开销。 */
export function encodeLoopCommand(command: LoopCommand): string | null {
  if (exceedsInputLimits(command)) return null
  const json = JSON.stringify(command)
  return json.length <= MAX_FRAME_BYTES && utf8.encode(json).byteLength <= MAX_FRAME_BYTES ? json : null
}
