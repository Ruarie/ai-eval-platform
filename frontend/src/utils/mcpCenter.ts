import type { McpChannelStatus, McpMetricsResponse, McpTool, McpToolMetric } from '../api/types'

/** 展示分组只认登记字段；未知通道不冒充原生工具或媒体服务。 */
export type McpChannelKey = 'native' | 'internal' | 'media' | 'unknown'
/** 颜色必须配合文字，注册/发现结果不是业务执行成功证据。 */
export type McpTone = 'neutral' | 'success' | 'warning' | 'error'
/** 三个现有受控通道的用途说明，不代表某一会话已获得全部权限。 */
export const MCP_CHANNELS = [
  { key: 'native' as const, title: '原生工具', subtitle: '原生 ToolCall',
    purpose: '读取需求与工作区、文件操作、联网检索和规划等；执行仍受权限与沙箱约束。',
    evidence: '只核对工具注册项，未执行文件、联网或沙箱工具，也未探测 Runner。' },
  { key: 'internal' as const, title: '内部 MCP', subtitle: '受控任务桥',
    purpose: '创建用例生成任务、查询状态与取消；生成由 Worker 执行，建单不等于完成。',
    evidence: '只核对任务工具注册项，不验证数据库连接、Worker 消费或用例质量。' },
  { key: 'media' as const, title: '媒体 MCP', subtitle: 'Streamable HTTP',
    purpose: '可选的图片生成与视频提交/查询；配置在现有媒体设置页维护。',
    evidence: '启用后只做初始化与工具发现，不生成图片/视频，不验证上游模型或额度。' },
]

/** 通道由 transport/server_id/category 判定，不靠工具名或说明猜测。 */
export function mcpToolChannel(tool: McpTool): McpChannelKey {
  if (tool.transport === 'native') return 'native'
  if (tool.server_id === 'media.generation') return 'media'
  if (tool.server_id === 'platform.tasks' || tool.category === 'internal_mcp') return 'internal'
  return 'unknown'
}

/** 目录标签允许保留未知项，不能默认套上已知接入方式。 */
export function mcpChannelLabel(key: McpChannelKey): string {
  return MCP_CHANNELS.find(channel => channel.key === key)?.title || '未识别通道'
}

/** 未返回的权限不默认“只读”；其它权限标识保留服务端原值。 */
export function mcpPermissionLabel(value?: string): string {
  return ({ read: '只读', write: '写入', network: '联网', danger: '高危' } as Record<string, string>)[value || ''] || value || '未标注'
}

/** 风险是登记策略而非评分，不能把未知风险当作低风险。 */
export function mcpRiskLabel(value?: string): string {
  return ({ read: '读取', modify: '修改', network: '联网', code: '代码执行', long: '后台作业' } as Record<string, string>)[value || ''] || value || '未标注'
}

/** false 仅表示未声明强制确认，最终仍由会话权限档位和执行门禁裁决。 */
export function mcpConfirmationLabel(value?: boolean): string {
  return value === true ? '声明需确认' : value === false ? '按会话权限裁决' : '未标注确认策略'
}

/** enabled 是目录登记状态，不是运行可用性；缺字段保持未知。 */
export function mcpRegistrationLabel(value?: boolean): string {
  return value === true ? '已登记' : value === false ? '已禁用' : '未标注'
}

/** 状态完全依据结构字段，不搜索“未启用”等自然语言片段。 */
export function mcpChannelState(key: McpChannelKey, channel?: McpChannelStatus): { label: string; tone: McpTone } {
  if (!channel) return { label: '尚无检查结果', tone: 'neutral' }
  if (key === 'media') {
    if (channel.status === 'controlled_standby') return { label: '未启用', tone: 'neutral' }
    if (channel.status === 'connected' && channel.ok === true) return { label: '目录发现通过', tone: 'success' }
    if (channel.status === 'unavailable' || channel.ok === false) return { label: '目录发现失败', tone: 'error' }
    return { label: '检查结果待核对', tone: 'warning' }
  }
  if (key === 'unknown' || typeof channel.ok !== 'boolean') return { label: '检查结果待核对', tone: 'warning' }
  return channel.ok ? { label: '注册检查通过', tone: 'success' } : { label: '注册检查异常', tone: 'error' }
}

/** 搜索与筛选只作用于已读取目录，不触发发现、工具执行或新注册。 */
export function filterMcpTools(tools: McpTool[], query: string, channel = '', permission = '', registration = ''): McpTool[] {
  const keyword = query.trim().toLocaleLowerCase()
  return tools.filter(tool => {
    if (channel && mcpToolChannel(tool) !== channel) return false
    if (permission && (tool.permission || '__unknown') !== permission) return false
    if (registration && (tool.enabled === true ? 'enabled' : tool.enabled === false ? 'disabled' : 'unknown') !== registration) return false
    return !keyword || [tool.name, tool.display_name, tool.short_name, tool.desc, tool.server_id,
      mcpChannelLabel(mcpToolChannel(tool)), mcpPermissionLabel(tool.permission), mcpRiskLabel(tool.risk_level)]
      .some(value => typeof value === 'string' && value.toLocaleLowerCase().includes(keyword))
  })
}

/** 数量/耗时保留真实零值；缺失、布尔、负数和非有限值不伪造。 */
export function mcpNumber(value: unknown, suffix = ''): string {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
    ? `${value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${suffix}` : '—'
}

/** Unix 秒只在有效日期范围内转换；缺失或越界时间不能冒充本次检查。 */
export function mcpUnixTimestamp(value: unknown): string | undefined {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return undefined
  const date = new Date(value * 1000)
  return Number.isFinite(date.getTime()) ? date.toISOString() : undefined
}

/** 只以准确 tool_id 关联 Host 度量，绝不把短名/后缀相同的工具混配。 */
export function mcpToolMetric(tool: McpTool, metrics: McpMetricsResponse | null): McpToolMetric | undefined {
  if (mcpToolChannel(tool) === 'native') return undefined
  return metrics?.tools.find(item => item.tool_id === (tool.tool_id || tool.name))
}

/** 安全地读取 Schema 结构；展示不解析引用、不执行任何声明。 */
function record(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined
}

/** 可选说明缺失时保持未知，错误的对象/数组不能进入文本、图标或筛选入口。 */
function optionalStrings(value: Record<string, unknown>, keys: string[]): boolean {
  return keys.every(key => value[key] == null || typeof value[key] === 'string')
}

/** 拒绝坏条目和重复 ID；不把不完整或畸形目录静默裁剪成正常空清单。 */
export function mcpCatalogValid(value: unknown): boolean {
  const root = record(value)
  if (!root || !Array.isArray(root.items) || !Number.isSafeInteger(root.total) || (root.total as number) < 0) return false
  const ids = new Set<string>()
  return root.items.every(raw => {
    const tool = record(raw)
    if (!tool || typeof tool.name !== 'string' || !tool.name.trim() || ids.has(tool.name)) return false
    ids.add(tool.name)
    if (!optionalStrings(tool, ['desc', 'display_name', 'short_name', 'tool_id', 'server_id',
      'transport', 'category', 'permission', 'risk_level', 'execution_mode'])) return false
    const recovery = tool.recovery_policy == null ? undefined : record(tool.recovery_policy)
    return tool.recovery_policy == null || !!recovery && optionalStrings(recovery, ['default_hint'])
  })
}

/** 缺通道保留未知，已有通道却不是结构对象时报告读取失败，不能展示为通过。 */
export function mcpHealthValid(value: unknown): boolean {
  const root = record(value)
  const channels = record(root?.channels)
  return !!root && typeof root.ok === 'boolean' && !!channels
    && ['native', 'internal_mcp', 'external_gateway'].every(key => {
      if (channels[key] == null) return true
      const channel = record(channels[key])
      return !!channel && (channel.ok == null || typeof channel.ok === 'boolean')
        && optionalStrings(channel, ['status'])
    })
}

/** 统计只接受可定位的条目；缺计数字段仍由 mcpNumber 展示未知，不补零。 */
export function mcpMetricsValid(value: unknown): boolean {
  const root = record(value)
  const summary = record(root?.summary)
  if (!root || !Array.isArray(root.tools) || !Array.isArray(root.circuits) || !summary) return false
  const toolIds = new Set<string>()
  const serverIds = new Set<string>()
  return root.tools.every(raw => {
    const metric = record(raw)
    if (!metric || typeof metric.tool_id !== 'string' || !metric.tool_id.trim() || toolIds.has(metric.tool_id)) return false
    toolIds.add(metric.tool_id)
    return optionalStrings(metric, ['last_error_code'])
  }) && root.circuits.every(raw => {
    const circuit = record(raw)
    if (!circuit || typeof circuit.server_id !== 'string' || !circuit.server_id.trim() || serverIds.has(circuit.server_id)) return false
    serverIds.add(circuit.server_id)
    return optionalStrings(circuit, ['state'])
  })
}

/** 顶层字段摘要与原始 Schema 同时保留，嵌套约束不被摘要替代。 */
export interface McpSchemaField {
  name: string
  type: string
  required: boolean
  description: string
  constraints: string
}

/** 声明类型允许 null/数组联合，未知类型保持占位。 */
function schemaType(value: unknown): string {
  return typeof value === 'string' ? value : Array.isArray(value) ? value.filter(item => typeof item === 'string').join(' / ') || '未标注' : '未标注'
}

/** 约束只按实际存在字段投影，0/false/空字符串等值仍保留原样。 */
export function mcpSchemaFields(schema: unknown): McpSchemaField[] {
  const root = record(schema)
  const properties = record(root?.properties)
  const required = new Set(Array.isArray(root?.required) ? root.required : [])
  return Object.entries(properties || {}).map(([name, value]) => {
    const field = record(value) || {}
    const constraints = ['enum', 'minimum', 'maximum', 'minLength', 'maxLength', 'minItems', 'maxItems', 'pattern', 'default']
      .filter(key => Object.prototype.hasOwnProperty.call(field, key))
      .map(key => `${key}: ${JSON.stringify(field[key])}`).join('；')
    return { name, type: schemaType(field.type), required: required.has(name),
      description: typeof field.description === 'string' ? field.description : '未标注说明', constraints }
  })
}

/** 缺失 Schema 不等于无参数；只有显式禁止额外字段的空 object 可这样说明。 */
export function mcpSchemaEmptyLabel(schema: unknown): string {
  if (schema === false) return '此 Schema 明确不接受任何值。'
  if (schema === true) return '此 Schema 允许任意值，未声明字段约束。'
  const root = record(schema)
  if (schema == null) return '接口未返回此 Schema，不能据此推断参数或返回值。'
  if (!root) return '接口未提供可判读的 Schema，不能据此推断参数或返回值。'
  if (!Object.keys(root).length) return '接口返回空 Schema，未声明结构约束，不能据此推断参数或返回值。'
  if (root.type === 'object' && root.additionalProperties === false && !Object.keys(record(root.properties) || {}).length
    && (!Array.isArray(root.required) || !root.required.length)) return '此 Schema 明确不接受额外字段。'
  return '未声明顶层字段清单，请查看完整 Schema。'
}

/** 仅格式化接口已提供的 JSON，不补造样例、源码或默认返回结构。 */
export function mcpJson(value: unknown): string {
  return value == null ? '未返回' : JSON.stringify(value, null, 2)
}
