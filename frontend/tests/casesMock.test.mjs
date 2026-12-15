import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 用例工作台 mock 行为契约（抽离 mock 层前的保护网）。
 *
 * 背景：`api/http.ts` 的 cases 命名空间有 26 处 mock 分支、221 行（占该命名空间
 * 55%），抽离到独立模块时需逐条改写。这些分支此前没有任何测试——mock 模式只在
 * 演示/开发时使用，笔误不会被线上暴露。
 *
 * 这里锁定三类抽离时最易改坏的语义：错误码与状态码、修订号并发校验、this 互调。
 */

/** 最小 Storage 替身：只实现数据模式判定与 vault 清理用到的接口。 */
function fakeStorage(entries = {}) {
  const map = new Map(Object.entries(entries))
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: key => map.delete(key),
    clear: () => map.clear(),
  }
}

/**
 * 模块只加载一次并全局共享。
 *
 * 早期版本为每个用例带查询串重新加载模块以隔离 mockStore，但带查询串的 `.ts` 动态
 * 导入在 Node 24 可用、CI 的 Node 20 会报 ERR_UNKNOWN_FILE_EXTENSION（已在 #425
 * 的 CI 上实测）。因此改为共享实例 + 用例自建隔离数据：mockStore.caseSets 是
 * MOCK_CASE_SETS 的浅拷贝、元素对象跨实例共享，本来就无法靠重新加载隔离，凡写
 * 状态的用例一律通过 freshSet() 自建用例集。
 */
const sharedApi = await (async () => {
  globalThis.__MOCK_ENABLED__ = true
  globalThis.sessionStorage = fakeStorage()
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock' })
  globalThis.window = { location: { search: '' } }
  globalThis.document = { documentElement: { setAttribute() {} } }
  const { api } = await import('../src/api/http.ts')
  return api
})()

/**
 * 每个用例开始前把模式锁回 mock。
 *
 * 本文件与 httpDataMode.test.mjs 在同一进程内运行，后者会改写 globalThis.localStorage
 * 与 window 来验证模式判定；若不锁回，本文件的用例会落到实时模式而发起真实请求。
 */
function lockMockMode() {
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock' })
  globalThis.window = { location: { search: '' } }
}

/** 返回共享的 mock API 实例，并锁定 mock 模式。 */
async function loadMockApi() {
  lockMockMode()
  return sharedApi
}

/** 断言抛出带指定错误码与状态码的 ApiError。 */
async function expectApiError(run, code, status) {
  try {
    await run()
    assert.fail(`应当抛出 ${code}，实际未抛出`)
  } catch (error) {
    assert.equal(error.code, code, `错误码应为 ${code}`)
    assert.equal(error.status, status, `状态码应为 ${status}`)
  }
}

/**
 * 新建一个隔离用例集并返回其 ID 与当前修订号。
 *
 * mockStore.caseSets 是 MOCK_CASE_SETS 的浅拷贝，元素对象仍共享——前一个用例
 * 修改 cs-pay 的 revision 或 status 会污染后续用例（已实测确认）。因此凡是会
 * 写状态的用例都自建用例集，不依赖初始数据。
 *
 * 注意：mock 的 createSet 用 `'cs-' + Date.now()` 生成 ID，同一毫秒内多次创建会
 * 撞 ID，导致 removeSet 删掉的是另一个同名集合。因此这里串行化并在每次创建后
 * 让出一毫秒，保证 ID 唯一（撞 ID 是 mock 实现的固有局限，不在本次改动范围）。
 */
let freshSeq = 0
async function freshSet(api, name = '隔离用例集') {
  const created = await api.cases.createSet({ name: `${name}-${++freshSeq}` })
  await new Promise(resolve => setTimeout(resolve, 2))
  return { id: created.id, revision: created.revision }
}

// ─── 读取：列表与详情 ───

test('listSets 按名称过滤并分页', async () => {
  const api = await loadMockApi()
  const all = await api.cases.listSets({ page: 1, page_size: 50 })
  assert.ok(all.total >= 3)
  const filtered = await api.cases.listSets({ page: 1, page_size: 50, q: '支付' })
  assert.equal(filtered.total, 1)
  assert.equal(filtered.items[0].name, 'PRD-支付')
})

test('listSets 分页切片不改变总数', async () => {
  const api = await loadMockApi()
  const first = await api.cases.listSets({ page: 1, page_size: 2 })
  assert.equal(first.items.length, 2)
  const second = await api.cases.listSets({ page: 2, page_size: 2 })
  assert.equal(second.total, first.total)
  assert.equal(second.items.length, Math.max(0, Math.min(2, first.total - 2)))
})

test('getSet 返回用例集与用例列表', async () => {
  const api = await loadMockApi()
  const set = await api.cases.getSet('cs-pay')
  assert.equal(set.id, 'cs-pay')
  assert.ok(Array.isArray(set.cases) && set.cases.length > 0)
})

test('getSet 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.getSet('cs-missing'), 'NOT_FOUND', 404)
})

test('listFolders 在 mock 下返回空数组', async () => {
  const api = await loadMockApi()
  assert.deepEqual(await api.cases.listFolders(), [])
})

// ─── 写入：创建与更新 ───

test('createSet 新建草稿并置顶到列表', async () => {
  const api = await loadMockApi()
  const before = (await api.cases.listSets({ page: 1, page_size: 50 })).total
  const created = await api.cases.createSet({ name: '新用例集' })
  assert.equal(created.status, 'generated')
  assert.equal(created.revision, 0)
  const list = await api.cases.listSets({ page: 1, page_size: 50 })
  assert.equal(list.total, before + 1)
  assert.equal(list.items[0].id, created.id)
})

test('createSetFromCandidates 复用 createSet 并写入候选', async () => {
  // 抽离时必须保持 this 互调：这里依赖 mock 对象内部调用 createSet。
  const api = await loadMockApi()
  const created = await api.cases.createSetFromCandidates({
    name: '候选用例集',
    cases: [{ strategy: '正向', priority: 'HX', module: '登录', name: '登录成功', expected: '进入首页' }],
  })
  assert.equal(created.revision, 1)
  assert.equal(created.generated_count, 1)
  assert.equal(created.cases.length, 1)
  assert.equal(created.cases[0].name, '登录成功')
})

test('updateSet 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.updateSet('cs-missing', { name: '改名' }), 'NOT_FOUND', 404)
})

test('updateSet 修改名称与扩展列', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  const updated = await api.cases.updateSet(set.id, {
    name: '改名后的支付',
    column_schema: [{ key: 'owner', name: '负责人', type: 'text' }],
  })
  assert.equal(updated.name, '改名后的支付')
  assert.equal(updated.column_schema[0].key, 'owner')
})

// ─── 修订号并发校验 ───

test('saveCases 修订号一致时保存并递增修订', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  const saved = await api.cases.saveCases(set.id, [
    { strategy: '正向', priority: 'HX', module: '登录', name: '登录成功', expected: '进入首页' },
  ], set.revision, [])
  assert.equal(saved.revision, set.revision + 1)
  assert.equal(saved.items.length, 1)
})

test('saveCases 修订号不一致时抛 CONCURRENCY 409', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await expectApiError(
    () => api.cases.saveCases(set.id, [], set.revision + 99, []),
    'CONCURRENCY', 409,
  )
})

test('saveCases 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.saveCases('cs-missing', [], 0, []), 'NOT_FOUND', 404)
})

test('confirmSet 修订号一致时置为已确认', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await api.cases.confirmSet(set.id, { ok: true, expected_revision: set.revision })
  const after = await api.cases.getSet(set.id)
  assert.equal(after.status, 'confirmed')
  assert.equal(after.confirmed_count, after.generated_count)
})

test('confirmSet 传 ok=false 时置为已废弃', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await api.cases.confirmSet(set.id, { ok: false, expected_revision: set.revision })
  const after = await api.cases.getSet(set.id)
  assert.equal(after.status, 'cancelled')
})

test('confirmSet 修订号不一致时抛 CONCURRENCY 409', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await expectApiError(
    () => api.cases.confirmSet(set.id, { ok: true, expected_revision: set.revision + 99 }),
    'CONCURRENCY', 409,
  )
})

test('confirmSet 对不存在的用例集静默返回', async () => {
  // 原实现找不到用例集时不抛错，直接返回。抽离时必须保持这一行为。
  const api = await loadMockApi()
  await api.cases.confirmSet('cs-missing', { ok: true, expected_revision: 0 })
})

test('cancelSet 修订号一致时置为已废弃', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await api.cases.cancelSet(set.id, set.revision)
  const after = await api.cases.getSet(set.id)
  assert.equal(after.status, 'cancelled')
})

test('cancelSet 修订号不一致时抛 CONCURRENCY 409', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await expectApiError(() => api.cases.cancelSet(set.id, set.revision + 99), 'CONCURRENCY', 409)
})

test('cancelSet 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.cancelSet('cs-missing', 0), 'NOT_FOUND', 404)
})

// ─── 删除与映射 ───

test('removeSet 删除后不再出现在列表', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await api.cases.removeSet(set.id)
  // 直接按 ID 读取确认已删除；列表分页会截断，不适合用来验证单个条目消失。
  await expectApiError(() => api.cases.getSet(set.id), 'NOT_FOUND', 404)
})

test('removeSet 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.removeSet('cs-missing'), 'NOT_FOUND', 404)
})

test('mapCases 把指定用例标记为已映射', async () => {
  const api = await loadMockApi()
  // mapCases 改写共享的 mockStore.cases，先用 saveCases 写入本用例自有的用例行，
  // 避免依赖可能被前序用例改写过的初始数据。
  const set = await freshSet(api)
  await api.cases.saveCases(set.id, [
    { id: 'c-map-1', strategy: '正向', priority: 'HX', module: '登录', name: '登录成功', expected: '进入首页', mapped: false, pending: true },
  ], set.revision, [])
  await api.cases.mapCases(set.id, { target: 'dataset', target_id: 'ds-1', case_ids: ['c-map-1'] })
  const after = await api.cases.getSet(set.id)
  const mapped = after.cases.find(item => item.id === 'c-map-1')
  assert.equal(mapped.mapped, true)
  assert.equal(mapped.pending, false)
})

// ─── AI 相关：候选、评审与覆盖 ───

test('generateCases 返回未落库候选与丢弃统计', async () => {
  const api = await loadMockApi()
  const result = await api.cases.generateCases({ source_text: '需求正文', max_count: 1 })
  assert.equal(result.items.length, 1)
  assert.equal(result.sourceTruncated, false)
  assert.deepEqual(result.dropped, { dropped_unknown_strategy: 0, dropped_over_quota: 0 })
})

test('prepareCompareSource 缺少正文时抛 VALIDATION', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.cases.prepareCompareSource({ source_text: '   ' }), 'VALIDATION', undefined)
})

test('prepareCompareSource 超长正文按 20000 字符截断', async () => {
  const api = await loadMockApi()
  const long = 'x'.repeat(25000)
  const result = await api.cases.prepareCompareSource({ source_text: long })
  assert.equal(result.source_text.length, 20000)
  assert.equal(result.source_truncated, true)
})

test('compareCases 返回两侧运行与对照结果', async () => {
  const api = await loadMockApi()
  const result = await api.cases.compareCases({
    source_text: '需求正文', source_sha256: 'abc', max_count: 1,
    profile_ids: ['p-1', 'p-2'], strategy_weights: { positive: 100 },
  })
  assert.equal(result.runs.length, 2)
  assert.equal(result.comparison.winner, 'tie')
  assert.equal(result.runs[0].ok, true)
})

test('reviewSet 返回示例评审结论且明确标注非真实输出', async () => {
  const api = await loadMockApi()
  const review = await api.cases.reviewSet('cs-pay')
  assert.equal(review.verdict, 'needs_fix')
  assert.equal(review.score, 72)
  // 演示数据必须自述身份，避免被当作真实模型评审结果。
  assert.match(review.summary, /示例模式/)
})

test('checkCoverage 返回未覆盖清单与用例数', async () => {
  const api = await loadMockApi()
  const result = await api.cases.checkCoverage({
    source_text: '需求正文',
    cases: [{ name: '用例一' }, { name: '用例二' }],
  })
  assert.deepEqual(result.uncovered, [])
  assert.equal(result.caseCount, 2)
  assert.match(result.notes, /示例模式/)
})

test('aiFillCases 按请求的用例 ID 逐条返回补全候选', async () => {
  const api = await loadMockApi()
  const filled = await api.cases.aiFillCases('cs-pay', { case_ids: ['c-001', 'c-002'] })
  assert.equal(filled.length, 2)
  assert.deepEqual(filled.map(item => item.id), ['c-001', 'c-002'])
  assert.ok(filled[0].expected)
})

// ─── 导入导出与目录 ───

test('exportSet 返回当前用例的 JSON Blob', async () => {
  const api = await loadMockApi()
  const blob = await api.cases.exportSet('cs-pay', 'xlsx')
  assert.ok(blob instanceof Blob)
  assert.equal(blob.type, 'application/json')
})

test('downloadImportTemplate 返回模板 Blob', async () => {
  const api = await loadMockApi()
  const blob = await api.cases.downloadImportTemplate()
  assert.ok(blob instanceof Blob)
  assert.match(blob.type, /spreadsheetml/)
})

test('importExcel 修订号一致时递增修订并返回导入结果', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  const result = await api.cases.importExcel(set.id, new Blob(['x']), 'append', set.revision)
  assert.equal(result.ok, true)
  assert.equal(result.revision, set.revision + 1)
  assert.equal(result.imported_count, 1)
})

test('importExcel 修订号不一致时抛 CONCURRENCY 409', async () => {
  const api = await loadMockApi()
  const set = await freshSet(api)
  await expectApiError(
    () => api.cases.importExcel(set.id, new Blob(['x']), 'append', set.revision + 99),
    'CONCURRENCY', 409,
  )
})

test('importExcel 对不存在的用例集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(
    () => api.cases.importExcel('cs-missing', new Blob(['x']), 'append', 0),
    'NOT_FOUND', 404,
  )
})

test('importExcelAsNew 先建集再导入并返回新集合 ID', async () => {
  // 抽离时必须保持 this 互调：createSet → importExcel 的顺序不能变。
  const api = await loadMockApi()
  const before = (await api.cases.listSets({ page: 1, page_size: 50 })).total
  const result = await api.cases.importExcelAsNew('导入的新集', new Blob(['x']))
  assert.ok(result.case_set_id)
  assert.equal(result.ok, true)
  // 新建集合 revision 为 0，导入后递增到 1。
  assert.equal(result.revision, 1)
  const list = await api.cases.listSets({ page: 1, page_size: 50 })
  assert.equal(list.total, before + 1)
})

test('createFolder 返回新建目录', async () => {
  const api = await loadMockApi()
  const folder = await api.cases.createFolder({ name: '新目录' })
  assert.equal(folder.name, '新目录')
  assert.equal(folder.parent_id, null)
})

test('updateFolder 名称缺失时回落为默认名', async () => {
  const api = await loadMockApi()
  const folder = await api.cases.updateFolder('f-1', {})
  assert.equal(folder.id, 'f-1')
  assert.equal(folder.name, '目录')
})

test('deleteFolder 在 mock 下静默返回', async () => {
  const api = await loadMockApi()
  await api.cases.deleteFolder('f-1')
})

// ─── 回执与记录 ───

test('getAdoptionIntent 在 mock 下抛 NOT_FOUND 404', async () => {
  // mock 没有真实回执语义；必须抛 404 而非伪造成功。
  const api = await loadMockApi()
  await expectApiError(() => api.cases.getAdoptionIntent('intent-1'), 'NOT_FOUND', 404)
})

test('generationRecords 把用例任务映射为 generate 记录', async () => {
  const api = await loadMockApi()
  const records = await api.cases.generationRecords({})
  // mockStore.tasks 中 kind='testcase' 的任务会被映射成 kind='generate' 的记录；
  // 若夹具里一条都没有，这个断言会失败而不是静默通过。
  assert.ok(records.total > 0, '夹具应至少包含一条用例任务')
  assert.equal(records.items.length, records.total)
  assert.equal(records.items.every(row => row.kind === 'generate'), true)
  assert.equal(records.items.every(row => row.source === 'task'), true)
})

test('generationRecords 按 kind 与状态过滤', async () => {
  const api = await loadMockApi()
  const all = await api.cases.generationRecords({})
  // 映射后的 kind 恒为 generate，因此按 generate 过滤应与不过滤一致。
  const byKind = await api.cases.generationRecords({ kind: 'generate' })
  assert.equal(byKind.total, all.total)
  // 不存在的 kind 与状态必须筛成空，而不是回落到全量。
  const otherKind = await api.cases.generationRecords({ kind: 'compare' })
  assert.equal(otherKind.total, 0)
  const otherStatus = await api.cases.generationRecords({ status: 'not-a-real-status' })
  assert.equal(otherStatus.total, 0)
})

test('generationRecords 按关键字过滤任务 ID 与创建者', async () => {
  const api = await loadMockApi()
  const all = await api.cases.generationRecords({})
  const first = all.items[0]
  const byId = await api.cases.generationRecords({ q: first.id })
  assert.equal(byId.total, 1)
  assert.equal(byId.items[0].id, first.id)
  const none = await api.cases.generationRecords({ q: 'zzz-不存在的关键字' })
  assert.equal(none.total, 0)
})

test('generationRecords 按 offset 与 limit 分页', async () => {
  const api = await loadMockApi()
  const all = await api.cases.generationRecords({})
  assert.ok(all.total >= 1, '分页断言需要至少一条记录')
  const firstPage = await api.cases.generationRecords({ offset: 0, limit: 1 })
  // total 始终是过滤后的总数，不随分页变化。
  assert.equal(firstPage.total, all.total)
  assert.equal(firstPage.items.length, Math.min(1, all.total))
  assert.equal(firstPage.items[0].id, all.items[0].id)
  // offset 落在总数之后时返回空页，且 total 不变。
  const beyond = await api.cases.generationRecords({ offset: all.total + 5, limit: 10 })
  assert.equal(beyond.items.length, 0)
  assert.equal(beyond.total, all.total)
})
