import assert from 'node:assert/strict'
import test from 'node:test'
import {
  MCP_CHANNELS, mcpToolChannel, mcpChannelLabel, mcpChannelState, filterMcpTools,
  mcpPermissionLabel, mcpRiskLabel, mcpConfirmationLabel, mcpRegistrationLabel,
  mcpNumber, mcpUnixTimestamp, mcpToolMetric, mcpSchemaFields, mcpSchemaEmptyLabel,
  mcpJson, mcpCatalogValid, mcpHealthValid, mcpMetricsValid,
} from '../src/utils/mcpCenter.ts'

/** 样例只在内存，覆盖缺失契约与真实零值，不能当作线上登记或调用证据。 */
const tool = overrides => ({ name: 'platform.tasks.task.status', display_name: '查询任务状态',
  short_name: 'task.status', desc: '读取生成进度', permission: 'read', risk_level: 'read',
  transport: 'mcp', server_id: 'platform.tasks', enabled: true, ...overrides })

test('MCP 中心：只认元数据通道，不按展示名或前缀猜测', () => {
  assert.equal(MCP_CHANNELS.length, 3)
  assert.equal(mcpToolChannel(tool({ transport: 'native', server_id: 'platform.native' })), 'native')
  assert.equal(mcpToolChannel(tool()), 'internal')
  assert.equal(mcpToolChannel(tool({ server_id: 'media.generation' })), 'media')
  assert.equal(mcpToolChannel(tool({ server_id: '', category: 'internal_mcp' })), 'internal')
  assert.equal(mcpToolChannel({ name: 'media.generation.image.generate', display_name: '原生工具' }), 'unknown')
  assert.equal(mcpChannelLabel('unknown'), '未识别通道')
})

test('MCP 中心：缺权限/风险/登记/确认策略不能默认只读、低风险或可执行', () => {
  assert.equal(mcpPermissionLabel(), '未标注')
  assert.equal(mcpRiskLabel(), '未标注')
  assert.equal(mcpRegistrationLabel(), '未标注')
  assert.equal(mcpConfirmationLabel(), '未标注确认策略')
  assert.equal(mcpConfirmationLabel(false), '按会话权限裁决')
  assert.equal(mcpConfirmationLabel(true), '声明需确认')
  assert.equal(mcpPermissionLabel('new-tier'), 'new-tier')
  assert.equal(mcpRiskLabel('new-risk'), 'new-risk')
  assert.equal(mcpRegistrationLabel(false), '已禁用')
})

test('MCP 中心：媒体未启用为中性，失败不因消息声称正常而变通过', () => {
  assert.deepEqual(mcpChannelState('media', { ok: true, status: 'controlled_standby' }), { label: '未启用', tone: 'neutral' })
  assert.deepEqual(mcpChannelState('media', { ok: true, status: 'connected' }), { label: '目录发现通过', tone: 'success' })
  assert.equal(mcpChannelState('media', { ok: false, status: 'unavailable', message: '正常' }).tone, 'error')
  assert.equal(mcpChannelState('media', { ok: true, status: 'unknown', message: '已连接' }).tone, 'warning')
  assert.equal(mcpChannelState('media', { ok: false, status: 'connected' }).tone, 'error')
  assert.equal(mcpChannelState('media').tone, 'neutral')
})

test('MCP 中心：原生/内部只有注册结论，缺通道或布尔状态保持未知', () => {
  assert.equal(mcpChannelState('native', { ok: true }).label, '注册检查通过')
  assert.equal(mcpChannelState('internal', { ok: false }).label, '注册检查异常')
  assert.equal(mcpChannelState('internal', { ok: 'true' }).tone, 'warning')
  assert.equal(mcpChannelState('unknown', { ok: true }).tone, 'warning')
  assert.equal(mcpChannelState('native').label, '尚无检查结果')
})

test('MCP 中心：搜索筛选只改变已读目录，不修改顺序、来源或输入', () => {
  const rows = [tool(), tool({ name: 'write', short_name: 'write', transport: 'native', permission: 'write', server_id: 'platform.native' }),
    tool({ name: 'media.generation.image.generate', short_name: 'image.generate', server_id: 'media.generation', enabled: false }),
    { name: 'not-annotated', desc: '没有元信息' }]
  const before = structuredClone(rows)
  assert.deepEqual(filterMcpTools(rows, ''), rows)
  assert.deepEqual(filterMcpTools(rows, '  TASK.STATUS  ').map(row => row.name), ['platform.tasks.task.status'])
  assert.equal(filterMcpTools(rows, '读取').length, 3)
  assert.deepEqual(filterMcpTools(rows, '', 'media', 'read', 'disabled').map(row => row.name), ['media.generation.image.generate'])
  assert.deepEqual(filterMcpTools(rows, '', 'unknown', '__unknown', 'unknown').map(row => row.name), ['not-annotated'])
  assert.equal(filterMcpTools(rows, '无匹配').length, 0)
  assert.deepEqual(rows, before)
})

test('MCP 中心：数量保留零、单位和有限小数，缺失/布尔/字符串/负数不补零', () => {
  assert.equal(mcpNumber(0), '0')
  assert.equal(mcpNumber(0, ' ms'), '0 ms')
  assert.equal(mcpNumber(1200), '1,200')
  assert.equal(mcpNumber(1.234), '1.23')
  for (const value of [null, undefined, false, true, -1, NaN, Infinity, -Infinity, '0', {}, []]) {
    assert.equal(mcpNumber(value), '—')
  }
})

test('MCP 中心：Unix 秒转换真实时间，极端日期不抛异常或使用当前时间兜底', () => {
  assert.equal(mcpUnixTimestamp(0), '1970-01-01T00:00:00.000Z')
  assert.equal(mcpUnixTimestamp(1796342400.25), '2026-12-04T00:00:00.250Z')
  for (const value of [undefined, null, true, -1, NaN, Infinity, '1796342400', 8.64e12 + 1, Number.MAX_VALUE]) {
    assert.equal(mcpUnixTimestamp(value), undefined)
  }
})

test('MCP 中心：统计以准确 tool_id 关联，短名/后缀不混配，原生不进入 MCP 口径', () => {
  const metric = { tool_id: 'platform.tasks.task.status', total: 0, failure: 0 }
  const metrics = { tools: [metric, { tool_id: 'task.status', total: 9 }, { tool_id: 'other.task.status', total: 5 }], circuits: [], summary: {} }
  assert.equal(mcpToolMetric(tool(), metrics), metric)
  assert.equal(mcpToolMetric(tool({ name: 'display-only', tool_id: metric.tool_id }), metrics), metric)
  assert.equal(mcpToolMetric(tool({ name: 'not-task.status', short_name: 'task.status' }), metrics), undefined)
  assert.equal(mcpToolMetric(tool({ transport: 'native', tool_id: metric.tool_id }), metrics), undefined)
  assert.equal(mcpToolMetric(tool(), null), undefined)
})

test('MCP 中心：顶层字段保留联合类型、required、零与 false 约束，原始 Schema 不改写', () => {
  const schema = { type: 'object', required: ['path'], properties: {
    path: { type: ['string', 'null'], description: '相对路径', minLength: 0, default: '' },
    offset: { type: 'integer', minimum: 0, default: 0 },
    include: { type: 'boolean', default: false },
    nested: { type: 'array', items: { oneOf: [{ type: 'object', properties: { value: { enum: [0, false] } } }, { $ref: '#/$defs/value' }] } },
    unknown: { $ref: '#/$defs/value' },
  }, $defs: { value: { anyOf: [{ type: 'null' }, { type: 'string' }] } } }
  const before = structuredClone(schema)
  const fields = mcpSchemaFields(schema)
  assert.equal(fields[0].type, 'string / null')
  assert.equal(fields[0].required, true)
  assert.equal(fields[1].required, false)
  assert.match(fields[1].constraints, /minimum: 0；default: 0/)
  assert.match(fields[2].constraints, /default: false/)
  assert.equal(fields[3].type, 'array')
  assert.equal(fields[4].type, '未标注')
  assert.deepEqual(JSON.parse(mcpJson(schema)), before)
  assert.deepEqual(schema, before)
})

test('MCP 中心：缺 Schema 不推断无参数，数组/联合约束与布尔 Schema 不被补造', () => {
  for (const value of [undefined, null, {}, []]) {
    assert.equal(mcpSchemaFields(value).length, 0)
    assert.match(mcpSchemaEmptyLabel(value), /不能据此推断/)
  }
  assert.match(mcpSchemaEmptyLabel({ type: 'object', additionalProperties: false }), /明确不接受额外字段/)
  assert.match(mcpSchemaEmptyLabel({ type: 'array', items: { type: 'string' } }), /完整 Schema/)
  assert.match(mcpSchemaEmptyLabel({ anyOf: [{ type: 'string' }, { type: 'integer' }] }), /完整 Schema/)
  assert.match(mcpSchemaEmptyLabel(false), /不接受任何值/)
  assert.match(mcpSchemaEmptyLabel(true), /允许任意值/)
  assert.equal(mcpJson(undefined), '未返回')
  assert.equal(mcpJson(false), 'false')
})

test('MCP 中心：畸形/重复目录失败，不静默裁剪；缺可选元数据可以保持未知', () => {
  assert.equal(mcpCatalogValid({ items: [{ name: 'read' }], total: 1 }), true)
  assert.equal(mcpCatalogValid({ items: [], total: 0 }), true)
  assert.equal(mcpCatalogValid({ items: [tool()], total: 3 }), true)
  for (const value of [null, {}, { items: [], total: true }, { items: [null], total: 1 },
    { items: [{ name: ' ' }], total: 1 }, { items: [tool(), tool()], total: 2 },
    { items: [tool({ short_name: {} })], total: 1 }, { items: [tool({ permission: [] })], total: 1 },
    { items: [tool({ recovery_policy: { default_hint: {} } })], total: 1 }]) {
    assert.equal(mcpCatalogValid(value), false)
  }
})

test('MCP 中心：缺通道是未知，通道畸形是读取失败，不能接受伪布尔通过', () => {
  assert.equal(mcpHealthValid({ ok: true, channels: {} }), true)
  assert.equal(mcpHealthValid({ ok: false, channels: { native: {}, external_gateway: null } }), true)
  for (const value of [null, { ok: 'true', channels: {} }, { ok: true, channels: [] },
    { ok: true, channels: { native: [] } }, { ok: true, channels: { internal_mcp: { ok: 'true' } } }]) {
    assert.equal(mcpHealthValid(value), false)
  }
})

test('MCP 中心：指标空快照与缺数字合法，坏条目/重复标识不是无记录', () => {
  const value = { tools: [{ tool_id: 'task.status' }], circuits: [{ server_id: 'platform.tasks' }], summary: {} }
  assert.equal(mcpMetricsValid(value), true)
  assert.equal(mcpMetricsValid({ tools: [], circuits: [], summary: { total_calls: 0 } }), true)
  for (const invalid of [null, { tools: [], circuits: [], summary: [] },
    { ...value, tools: [null] }, { ...value, circuits: [false] },
    { ...value, tools: [value.tools[0], value.tools[0]] }, { ...value, circuits: [{ server_id: ' ' }] },
    { ...value, tools: [{ tool_id: 'id', last_error_code: {} }] }]) {
    assert.equal(mcpMetricsValid(invalid), false)
  }
})
