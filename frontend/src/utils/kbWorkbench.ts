import type { GoldQA, KbChunk, KbDoc, KbGraph, KbQueryEvaluation, KbQueryResult, KnowledgeBase } from '../api/types'

/** 本地目录分页不冒充服务端分页；接口仍一次读取全部元信息。 */
export const KB_DOC_PAGE_SIZE = 20
export const KB_UPLOAD_LIMIT = 20 * 1024 * 1024
export const KB_DOC_EXTENSIONS = ['pdf', 'docx', 'xlsx', 'xlsm', 'md', 'txt', 'html', 'json', 'yaml', 'yml', 'csv', 'jsonl']
export const KB_QUERY_MODES = [
  { value: 'hybrid', label: '混合检索 · hybrid' },
  { value: 'local', label: '实体关联 · local' },
  { value: 'global', label: '全局关系 · global' },
  { value: 'naive', label: '向量检索 · naive' },
]

/** 只校验结构，不把缺失/异常响应填成成功空列表。 */
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value)
/** 原始文本校验，不把数字/对象强行转换成正文。 */
const text = (value: unknown): value is string => typeof value === 'string'
/** 标识不能为空，但保留服务器返回的原值。 */
const id = (value: unknown): value is string => text(value) && !!value.trim()
/** 计数仅接受非负安全整数。 */
const integer = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
/** 可空字段兼容未提供，不为其补造内容。 */
const optionalText = (value: unknown) => value === undefined || value === null || text(value)

/** 只接受真实有限比例；null、布尔和数字字符串均不转成零分。 */
export function kbRatio(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1 ? value : null
}

/** 把接口列表解析为独立副本，重复标识或畸形条目不成为“没有数据”。 */
export function kbList<T>(payload: unknown, valid: (row: unknown) => boolean, key: string, label: string): T[] {
  const rows: unknown = Array.isArray(payload) ? payload : object(payload) ? payload.items : undefined
  if (!Array.isArray(rows) || rows.some(row => !valid(row))) throw new Error(`${label}响应格式异常，请重试`)
  const keys = rows.map(row => (row as Record<string, unknown>)[key])
  if (new Set(keys).size !== keys.length) throw new Error(`${label}包含重复标识，请重试`)
  return rows.map(row => ({ ...(row as object) })) as T[]
}

/** 知识库目录必须具有实际类型、核心标记及文档计数。 */
export function kbCatalog(payload: unknown): KnowledgeBase[] {
  return kbList(payload, row => object(row) && id(row.id) && id(row.name)
    && ['lightrag', 'external_chat'].includes(String(row.kind)) && typeof row.is_core === 'boolean'
    && (row.doc_count === null || integer(row.doc_count)), 'id', '知识库目录')
}

/** 文档状态允许新增原值，不将未知状态误显示为索引中。 */
export function kbDocuments(payload: unknown): KbDoc[] {
  return kbList(payload, row => object(row) && id(row.doc_id) && id(row.filename) && id(row.status)
    && text(row.size) && optionalText(row.failure_reason), 'doc_id', '文档目录')
}

/** 正文预览只读取真实字符片段及其标识/计数。 */
export function kbChunks(payload: unknown): KbChunk[] {
  return kbList(payload, row => object(row) && id(row.chunk_id) && id(row.doc_id)
    && text(row.text) && integer(row.tokens), 'chunk_id', '正文预览')
}

/** 问答集必须属于当前知识库，版本与有效行数不猜测。 */
export function kbGoldQas(payload: unknown, kbId: string): GoldQA[] {
  return kbList(payload, row => object(row) && id(row.id) && row.kb_id === kbId && id(row.name)
    && integer(row.version) && integer(row.row_count), 'id', '参考问答目录')
}

/** 图谱是引擎只读事实：畸形响应/跨库/重复实体不伪装成空图。 */
export function kbGraph(payload: unknown, kbId: string): KbGraph {
  if (!object(payload) || payload.kb_id !== kbId || payload.engine !== 'lightrag'
    || typeof payload.truncated !== 'boolean' || !Array.isArray(payload.nodes) || !Array.isArray(payload.edges)) {
    throw new Error('图谱响应格式异常，请重试')
  }
  const nodes = payload.nodes.map(row => {
    if (!object(row) || !id(row.id) || !text(row.entity_type) || !text(row.description)
      || !integer(row.degree) || !Array.isArray(row.doc_ids) || !row.doc_ids.every(id)) throw new Error('图谱实体格式异常，请重试')
    return { ...row, id: row.id, entity_type: row.entity_type, description: row.description,
      degree: row.degree, doc_ids: [...row.doc_ids] as string[] }
  })
  const ids = new Set(nodes.map(row => row.id))
  if (ids.size !== nodes.length) throw new Error('图谱包含重复实体，请重试')
  const edges = payload.edges.map(row => {
    if (!object(row) || !id(row.source) || !id(row.target) || !ids.has(row.source) || !ids.has(row.target)
      || !text(row.description) || !(typeof row.weight === 'number' && Number.isFinite(row.weight))) {
      throw new Error('图谱关系格式异常，请重试')
    }
    return { ...row, source: row.source, target: row.target, description: row.description, weight: row.weight }
  })
  return { kb_id: kbId, engine: 'lightrag', truncated: payload.truncated, nodes, edges }
}

/** 校验单次参考依据，旧服务器没提供时保留未知。 */
function evaluation(payload: unknown): KbQueryEvaluation | null {
  if (payload === undefined || payload === null) return null
  if (!object(payload) || !['none', 'exact', 'contains', 'ambiguous'].includes(String(payload.match))
    || !Array.isArray(payload.expected_doc_ids) || !payload.expected_doc_ids.every(id)
    || !optionalText(payload.gold_qa_id) || !optionalText(payload.gold_qa_name)
    || !optionalText(payload.question) || !optionalText(payload.reference)
    || !(payload.gold_qa_version == null || integer(payload.gold_qa_version))) throw new Error('检索参考依据格式异常，请重试')
  if (['exact', 'contains'].includes(String(payload.match)) && (!id(payload.gold_qa_id)
    || !id(payload.gold_qa_name) || !id(payload.question) || !integer(payload.gold_qa_version))) throw new Error('检索参考依据不完整，请重试')
  return { match: payload.match as KbQueryEvaluation['match'], gold_qa_id: payload.gold_qa_id as string | null ?? null,
    gold_qa_name: payload.gold_qa_name as string | null ?? null, gold_qa_version: payload.gold_qa_version as number | null ?? null,
    question: payload.question as string | null ?? null, reference: payload.reference as string | null ?? null,
    expected_doc_ids: [...payload.expected_doc_ids] as string[] }
}

/** 完整结果只按实际字段投影，不按切块 ID 猜文档，也不使用示例补齐。 */
export function kbQueryResult(payload: unknown): KbQueryResult {
  if (!object(payload) || !text(payload.query) || !text(payload.mode) || !Array.isArray(payload.items)
    || !object(payload.metrics) || !optionalText(payload.answer)) throw new Error('检索响应格式异常，请重试')
  const source = payload.engine
  if (!(source == null || ['lightrag', 'local', 'external_chat'].includes(String(source)))
    || !(payload.degraded == null || typeof payload.degraded === 'boolean')) throw new Error('检索来源格式异常，请重试')
  if (source && (payload.degraded !== (source === 'local'))) throw new Error('检索来源与降级标记不一致，请重试')
  const basis = evaluation(payload.evaluation)
  const expected = !!basis && ['exact', 'contains'].includes(basis.match) && basis.expected_doc_ids.length > 0
  const reference = !!basis && ['exact', 'contains'].includes(basis.match) && !!basis.reference?.trim()
  return {
    query: payload.query, mode: payload.mode, answer: payload.answer as string | null ?? null,
    engine: source as KbQueryResult['engine'] ?? null, degraded: payload.degraded as boolean | null ?? null,
    evaluation: basis,
    items: payload.items.map(row => {
      if (!object(row) || !id(row.chunk_id) || !text(row.doc_name) || !text(row.text)
        || !optionalText(row.doc_id) || typeof row.hit !== 'boolean') throw new Error('检索片段格式异常，请重试')
      return { chunk_id: row.chunk_id, doc_id: row.doc_id as string | null ?? null, doc_name: row.doc_name,
        text: row.text, hit: expected && row.hit === true, similarity: kbRatio(row.similarity) }
    }),
    metrics: { hit_rate: expected ? kbRatio(payload.metrics.hit_rate) : null,
      mrr: expected ? kbRatio(payload.metrics.mrr) : null, recall: expected ? kbRatio(payload.metrics.recall) : null,
      contain: reference ? kbRatio(payload.metrics.contain) : null },
  }
}

/** 目录状态使用成对语义色，未知状态原样保留。 */
export function kbDocStatus(status: string): { label: string; tone: string } {
  if (status === 'indexed') return { label: '已索引', tone: 'success' }
  if (status === 'indexing') return { label: '索引中', tone: 'pending' }
  if (status === 'failed') return { label: '索引失败', tone: 'error' }
  return { label: status || '状态未知', tone: 'neutral' }
}

/** 来源展示只依赖服务器声明，不从模式或片段编号推断。 */
export function kbSourceLabel(source: KbQueryResult['engine']): string {
  return source === 'lightrag' ? 'LightRAG 引擎' : source === 'local' ? '本地关键词兜底'
    : source === 'external_chat' ? '绑定的外部 Chat 服务' : '服务器未提供检索来源'
}

/** 筛选只作用于本次目录，不修改真实总数或文档选择。 */
export function filterKbDocs(docs: KbDoc[], query: string, status: string): KbDoc[] {
  const keyword = query.trim().toLocaleLowerCase()
  return docs.filter(doc => (!status || doc.status === status)
    && (!keyword || [doc.filename, doc.doc_id].some(value => value.toLocaleLowerCase().includes(keyword))))
}

/** 上传前快速校验与后端相同的 20MiB 上限，不代替服务端安全解析。 */
export function kbFileError(file: { name: string; size: number }, gold = false): string {
  if (!file.size) return '文件不能为空'
  if (file.size > KB_UPLOAD_LIMIT) return '单文件不能超过 20MiB'
  const extensions = gold ? ['json', 'jsonl', 'csv'] : KB_DOC_EXTENSIONS
  const extension = file.name.split('.').pop()?.toLowerCase()
  return !extension || !extensions.includes(extension) ? '不支持该文件格式，请选择支持的文档' : ''
}

/** 缺失时间显示未记录，非法时间保留原值方便排查。 */
export function kbTime(value: string | null | undefined): string {
  if (!value) return '未记录'
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? date.toLocaleString('zh-CN', { hour12: false }) : value
}
