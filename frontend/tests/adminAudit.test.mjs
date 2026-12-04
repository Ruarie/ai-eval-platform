import assert from 'node:assert/strict'
import test from 'node:test'
import { auditActionLabel } from '../src/utils/auditActions.ts'
import {
  AUDIT_PAGE_SIZE, emptyAuditFilters, normalizeAuditFilters, auditDateBounds, auditQuery,
  auditQuickRange, auditTime, auditFilterText, auditActor, auditTarget, auditTargetLabel,
  auditShortId, auditEntrySnapshot, auditValue, auditPageValid, auditActionsValid,
} from '../src/utils/adminAudit.ts'

/** 内存样例不读取线上日志、凭据或业务库。 */
const entry = overrides => ({ id: 1, at: '2026-12-04T00:00:00.123Z', action: 'profile_update',
  actor_name: '管理员', actor_id: 'audit-unit-admin', target: { type: 'profile', id: 'model-unit-id' },
  ip: '127.0.0.1', detail: { count: 0, enabled: false }, ...overrides })

test('审计筛选：默认不限制日期，规范化副本不修改草稿，64 码点限制与空白收敛', () => {
  assert.equal(AUDIT_PAGE_SIZE, 50)
  assert.deepEqual(emptyAuditFilters(), { range: null, action: null, targetId: '' })
  const draft = { range: [new Date(2026, 11, 4, 13).getTime(), new Date(2026, 11, 4, 22).getTime()],
    action: ' profile_update ', targetId: '  sample-object  ' }
  const before = structuredClone(draft)
  const normalized = normalizeAuditFilters(draft)
  assert.equal(normalized.action, 'profile_update')
  assert.equal(normalized.targetId, 'sample-object')
  assert.equal(new Date(normalized.range[0]).getHours(), 0)
  assert.deepEqual(draft, before)
  assert.equal(normalizeAuditFilters({ range: null, action: ' ', targetId: ' ' }).action, null)
  assert.equal(normalizeAuditFilters({ range: null, action: 'a'.repeat(64), targetId: '😀'.repeat(64) }).targetId, '😀'.repeat(64))
  assert.throws(() => normalizeAuditFilters({ range: null, action: 'a'.repeat(65), targetId: '' }), /64/)
  assert.throws(() => normalizeAuditFilters({ range: null, action: null, targetId: '😀'.repeat(65) }), /64/)
})

test('审计日期：本地开始日包含，结束日下一天零点排除，不漏最后一毫秒', () => {
  const priorTimezone = process.env.TZ
  process.env.TZ = 'Asia/Shanghai'
  try {
    const range = [new Date(2026, 11, 3, 12).getTime(), new Date(2026, 11, 4, 18).getTime()]
    assert.deepEqual(auditDateBounds(range), { from: '2026-12-02T16:00:00.000Z', to: '2026-12-04T16:00:00.000Z' })
    const bounds = auditDateBounds(range)
    assert.ok(new Date(2026, 11, 4, 23, 59, 59, 999).getTime() < Date.parse(bounds.to))
    assert.equal(new Date(2026, 11, 5).getTime(), Date.parse(bounds.to))
    assert.deepEqual(auditDateBounds(null), {})
  } finally {
    if (priorTimezone === undefined) delete process.env.TZ
    else process.env.TZ = priorTimezone
  }
})

test('审计日期：夏令时单日实际 23/25 小时，不能用固定 86400000 毫秒', () => {
  const priorTimezone = process.env.TZ
  process.env.TZ = 'America/New_York'
  try {
    for (const [month, day, hours] of [[2, 8, 23], [10, 1, 25]]) {
      const start = new Date(2026, month, day).getTime()
      const bounds = auditDateBounds([start, start])
      assert.equal(Date.parse(bounds.to) - Date.parse(bounds.from), hours * 3600000)
    }
  } finally {
    if (priorTimezone === undefined) delete process.env.TZ
    else process.env.TZ = priorTimezone
  }
})

test('审计日期：拒绝非法、逆序和无法取下一日的日期，不发出无效 ISO', () => {
  assert.throws(() => auditDateBounds([NaN, 0]), /有效日期/)
  assert.throws(() => auditDateBounds([0, Infinity]), /有效日期/)
  assert.throws(() => auditDateBounds([new Date(2026, 11, 4).getTime(), new Date(2026, 11, 3).getTime()]), /开始日期/)
  assert.throws(() => auditDateBounds([8640000000000000, 8640000000000000]), /有效日期/)
})

test('审计分页：只投影真实六种参数，每页 50，拒绝非法或溢出页码', () => {
  assert.deepEqual(auditQuery(emptyAuditFilters(), 1), { action: undefined, target_id: undefined, offset: 0, limit: 50 })
  assert.deepEqual(auditQuery({ range: null, action: 'case_set_confirm', targetId: 'set-001' }, 3),
    { action: 'case_set_confirm', target_id: 'set-001', offset: 100, limit: 50 })
  for (const page of [0, -1, 1.5, NaN, Infinity, Number.MAX_SAFE_INTEGER]) {
    assert.throws(() => auditQuery(emptyAuditFilters(), page), /页码/)
  }
})

test('审计快捷日期：按日历跨月和闰年，选项本身不生成查询', () => {
  const now = new Date(2024, 2, 1, 17, 30)
  const [from, to] = auditQuickRange(7, now)
  assert.equal(new Date(from).getDate(), 24)
  assert.equal(new Date(from).getMonth(), 1)
  assert.equal(new Date(to).getDate(), 1)
  assert.equal(new Date(to).getHours(), 0)
  assert.deepEqual(auditQuickRange(1, now), [to, to])
})

test('审计展示：中文动作复用，未知/原型标识保持原文，筛选摘要不伪造数量', () => {
  assert.equal(auditActionLabel('profile_update'), '更新协议档')
  for (const action of ['future_action', 'constructor', 'toString', '__proto__']) assert.equal(auditActionLabel(action), action)
  assert.equal(auditFilterText(emptyAuditFilters()), '全部日期 · 全部操作')
  assert.equal(auditFilterText({ range: null, action: 'future_action', targetId: 'test-id' }),
    '全部日期 · future_action · 对象 ID 包含“test-id”')
})

test('审计展示：操作人缺失不推断系统，新旧对象兼容，长 ID 显式预览', () => {
  assert.equal(auditActor(entry()), '管理员')
  assert.equal(auditActor(entry({ actor_name: '', actor_id: 'member-id' })), '成员 member-id')
  assert.equal(auditActor(entry({ actor_name: null, actor_id: null })), '未记录操作人')
  assert.deepEqual(auditTarget(entry()), { type: 'profile', id: 'model-unit-id' })
  assert.deepEqual(auditTarget(entry({ target: null, target_type: 'case_set', target_id: 'legacy-set' })), { type: 'case_set', id: 'legacy-set' })
  assert.deepEqual(auditTarget({ action: 'unknown' }), { type: null, id: null })
  assert.equal(auditTargetLabel('profile'), '模型配置')
  assert.equal(auditTargetLabel('future_entity'), 'future_entity')
  assert.equal(auditTargetLabel('__proto__'), '__proto__')
  assert.equal(auditTargetLabel(null), '未记录类型')
  assert.equal(auditShortId('short'), 'short')
  assert.equal(auditShortId('1234567890abcdefghij123456'), '1234567890…123456')
})

test('审计时间：年份、秒与毫秒保留，缺失/非法值不冒充本次时间', () => {
  const stamp = auditTime('2026-12-04T00:00:00.123Z')
  assert.match(stamp.date, /^2026-12-0[34]$/)
  assert.match(stamp.time, /^\d{2}:\d{2}:\d{2}$/)
  assert.ok(stamp.full.endsWith('.123'))
  assert.deepEqual(auditTime('invalid-date'), { date: 'invalid-date', time: '', full: 'invalid-date' })
  assert.equal(auditTime(null).full, '未记录时间')
  assert.equal(auditTime(undefined).full, '未记录时间')
})

test('审计明细：0、false、null、空文本、数组和嵌套对象不被过滤', () => {
  assert.equal(auditValue(0), '0')
  assert.equal(auditValue(false), 'false')
  assert.equal(auditValue(null), 'null')
  assert.equal(auditValue(''), '""')
  assert.equal(auditValue(' \n'), ' \n')
  const nested = { data: [0, false, null, '', { extra: 'unknown' }] }
  assert.deepEqual(JSON.parse(auditValue(nested)), nested)
  assert.equal(auditValue('<img src=x onerror=alert(1)>'), '<img src=x onerror=alert(1)>')
})

test('审计明细：明确凭据递归脱敏，camelCase/头部/前缀识别但不误伤 Token 用量', () => {
  const raw = entry({ detail: { password: 'unit-password', apiKey: 'unit-key', PLATFORM_MODEL_API_KEY: 'unit-key-2',
    accessToken: 'unit-access', clientSecret: 'unit-secret', sshPrivateKey: 'unit-private',
    headers: { Authorization: 'Bearer unit-token', 'Set-Cookie': 'unit-cookie' },
    nested: [{ token: 'unit-token', apiKEY: 'unit-key-3' }],
    prompt_tokens: 0, completion_tokens: 22, token_count: 0, has_api_key: true,
    nested_flags: { enabled: false, unknown: null }, description: '真实正文' } })
  const before = structuredClone(raw)
  const safe = auditEntrySnapshot(raw)
  for (const key of ['password', 'apiKey', 'PLATFORM_MODEL_API_KEY', 'accessToken', 'clientSecret', 'sshPrivateKey']) {
    assert.equal(safe.detail[key], '［凭据已隐藏］')
  }
  assert.equal(safe.detail.headers.Authorization, '［凭据已隐藏］')
  assert.equal(safe.detail.headers['Set-Cookie'], '［凭据已隐藏］')
  assert.equal(safe.detail.nested[0].apiKEY, '［凭据已隐藏］')
  assert.equal(safe.detail.nested[0].token, '［凭据已隐藏］')
  assert.equal(safe.detail.prompt_tokens, 0)
  assert.equal(safe.detail.token_count, 0)
  assert.equal(safe.detail.has_api_key, true)
  assert.deepEqual(safe.detail.nested_flags, { enabled: false, unknown: null })
  assert.equal(safe.detail.description, '真实正文')
  assert.deepEqual(raw, before)
})

test('审计明细：深复制保留未知/原型 JSON 键，原文和打开快照互不污染', () => {
  const raw = entry({ detail: JSON.parse('{"__proto__":{"tag":"original"},"constructor":false,"extra":{"items":[0,false,null]}}'),
    future_field: { value: false } })
  const safe = auditEntrySnapshot(raw)
  const opened = auditEntrySnapshot(safe)
  raw.detail.extra.items.push('new')
  safe.detail.extra.items[0] = 42
  assert.deepEqual(opened.detail.extra.items, [0, false, null])
  assert.ok(Object.hasOwn(opened.detail, '__proto__'))
  assert.deepEqual(opened.detail.__proto__, { tag: 'original' })
  assert.equal(opened.detail.constructor, false)
  assert.deepEqual(opened.future_field, { value: false })
  assert.equal(Object.prototype.tag, undefined)
})

test('审计响应：合法空页/旧字段/未知值可读，坏行、重复、坏 total 和过量不补零', () => {
  assert.equal(auditPageValid({ items: [], total: 0 }), true)
  assert.equal(auditPageValid({ items: [], total: 120 }), true)
  assert.equal(auditPageValid({ items: [entry({ detail: null, actor_name: null, target: null })], total: 1 }), true)
  assert.equal(auditPageValid({ items: [entry({ at: undefined, ts: 'unknown-time', action: 'constructor', target: null,
    target_type: 'future_entity', target_id: 'old-id' })], total: 200 }), true)
  for (const value of [null, [], {}, { items: [], total: -1 }, { items: [], total: true },
    { items: [], total: '0' }, { items: [], total: NaN }, { items: [], total: 0.1 },
    { items: [entry()], total: 0 }, { items: [entry(), entry()], total: 2 },
    { items: [entry({ id: 1.1 })], total: 1 }, { items: [entry({ action: '' })], total: 1 },
    { items: [entry({ actor_name: {} })], total: 1 }, { items: [entry({ target: [] })], total: 1 },
    { items: [entry({ target: { type: {}, id: 'x' } })], total: 1 }, { items: [entry({ detail: [] })], total: 1 },
    { items: Array.from({ length: 51 }, (_, id) => entry({ id })), total: 51 }]) {
    assert.equal(auditPageValid(value), false)
  }
})

test('审计操作目录：必须真实标识与整数次数，未知原型动作允许但重复/坏项拒绝', () => {
  assert.equal(auditActionsValid([]), true)
  assert.equal(auditActionsValid([{ action: 'profile_update', count: 120 }, { action: 'constructor', count: 0 }]), true)
  for (const value of [undefined, null, {}, [null], [{ action: '', count: 1 }],
    [{ action: 'x', count: null }], [{ action: 'x', count: true }], [{ action: 'x', count: -1 }],
    [{ action: 'x', count: 0.1 }], [{ action: 'a'.repeat(65), count: 1 }],
    [{ action: 'x', count: 1 }, { action: 'x', count: 2 }]]) assert.equal(auditActionsValid(value), false)
})
