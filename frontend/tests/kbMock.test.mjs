import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 知识库 mock 行为契约（抽离 mock 层前的保护网）。
 *
 * 背景：`api/http.ts` 的 kb 命名空间有 13 处 mock 分支。抽离到独立模块时需逐条改写，
 * 这里锁定三类最容易改坏的语义：错误码与状态码、mock 与 live 共用的 kbWorkbench
 * 映射结果一致、以及几处「找不到也不抛错」的既有行为（update）。
 *
 * 模块只加载一次：`getDataMode()` 每次调用都重读 window.location.search 与
 * localStorage，因此改写全局即可切换模式；带查询串的动态导入在 CI 的 Node 20 上会
 * 报 ERR_UNKNOWN_FILE_EXTENSION（已在 #425 的 CI 上实测）。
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
async function loadMockApi() {
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock' })
  globalThis.window = { location: { search: '' } }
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
 * 新建一个隔离知识库并返回其 ID。
 *
 * mockStore.kbs 是 MOCK_KBS 的浅拷贝、元素对象跨实例共享，凡写状态的用例一律自建
 * 知识库。mock 的 create 用 `'kb-' + Date.now()` 生成 ID，同毫秒多次创建会撞 ID，
 * 因此串行并让出间隔保证唯一。
 */
let freshSeq = 0
async function freshKb(api, name = '隔离知识库') {
  const created = await api.kb.create({ name: `${name}-${++freshSeq}`, kind: 'lightrag' })
  await new Promise(resolve => setTimeout(resolve, 2))
  return created
}

// ─── 读取 ───

test('list 返回本地知识库列表', async () => {
  const api = await loadMockApi()
  const list = await api.kb.list()
  assert.ok(Array.isArray(list))
  assert.ok(list.length > 0)
})

test('get 返回指定知识库', async () => {
  const api = await loadMockApi()
  const kb = await freshKb(api)
  const got = await api.kb.get(kb.id)
  assert.equal(got.id, kb.id)
})

test('get 对不存在的知识库抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.kb.get('kb-missing'), 'NOT_FOUND', 404)
})

test('listDocs 返回本地文档列表', async () => {
  const api = await loadMockApi()
  const docs = await api.kb.listDocs('kb-any')
  assert.ok(Array.isArray(docs))
})

// ─── 写入 ───

test('create 新建知识库并置顶到列表', async () => {
  const api = await loadMockApi()
  const created = await api.kb.create({ name: '新知识库', kind: 'lightrag' })
  assert.equal(created.kind, 'lightrag')
  assert.equal(created.doc_count, 0)
  assert.equal(created.is_core, false)
  const list = await api.kb.list()
  assert.equal(list[0].id, created.id)
})

test('create 外部对话型知识库 doc_count 为 null', async () => {
  const api = await loadMockApi()
  const created = await api.kb.create({ name: '外部知识库', kind: 'external_chat' })
  assert.equal(created.doc_count, null)
})

test('create 读取本地登录用户作为 owner', async () => {
  const api = await loadMockApi()
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock', ae_user: 'tester' })
  const created = await api.kb.create({ name: '带 owner', kind: 'lightrag' })
  assert.equal(created.owner, 'tester')
})

test('create 无本地用户时 owner 回落到 admin', async () => {
  const api = await loadMockApi()
  const created = await api.kb.create({ name: '无 owner', kind: 'lightrag' })
  assert.equal(created.owner, 'admin')
})

test('update 合并字段到现有知识库', async () => {
  const api = await loadMockApi()
  const kb = await freshKb(api)
  const updated = await api.kb.update(kb.id, { name: '改名后的知识库' })
  assert.equal(updated.name, '改名后的知识库')
  assert.equal(updated.kind, kb.kind)
})

test('update 对不存在的知识库返回 undefined 而不抛错', async () => {
  // 原实现 findIndex 为 -1 时返回 mockStore.kbs[-1]，即 undefined。
  // 调用方依赖它做存在性判断，改成抛错会改变语义。
  const api = await loadMockApi()
  const updated = await api.kb.update('kb-missing', { name: '不存在' })
  assert.equal(updated, undefined)
})

test('delete 删除后不再能读取到', async () => {
  const api = await loadMockApi()
  const kb = await freshKb(api)
  await api.kb.delete(kb.id)
  await expectApiError(() => api.kb.get(kb.id), 'NOT_FOUND', 404)
})

// ─── 文档与切块 ───

test('uploadDoc 追加文档并返回 indexed 状态', async () => {
  const api = await loadMockApi()
  const before = (await api.kb.listDocs('kb-any')).length
  const doc = await api.kb.uploadDoc('kb-any', new File(['x'], 'manual.pdf'))
  assert.equal(doc.filename, 'manual.pdf')
  assert.equal(doc.status, 'indexed')
  const after = await api.kb.listDocs('kb-any')
  assert.equal(after.length, before + 1)
})

test('deleteDoc 按文档 ID 删除', async () => {
  const api = await loadMockApi()
  const doc = await api.kb.uploadDoc('kb-any', new File(['x'], 'to-delete.md'))
  await api.kb.deleteDoc('kb-any', doc.doc_id)
  const docs = await api.kb.listDocs('kb-any')
  assert.equal(docs.some(item => item.doc_id === doc.doc_id), false)
})

test('getDocChunks 切块数量随 chunk_size 变化', async () => {
  // 256 → 14 块、1024 → 4 块、其它 → 8 块；这是 mock 的演示数据约定。
  const api = await loadMockApi()
  const params = (chunk_size) => ({ chunk_size, overlap: 0 })
  assert.equal((await api.kb.getDocChunks('kb', 'd-01', params(256))).length, 14)
  assert.equal((await api.kb.getDocChunks('kb', 'd-01', params(1024))).length, 4)
  assert.equal((await api.kb.getDocChunks('kb', 'd-01', params(512))).length, 8)
})

test('getDocChunks 切块 ID 按序号补零且归属指定文档', async () => {
  const api = await loadMockApi()
  const chunks = await api.kb.getDocChunks('kb', 'd-07', { chunk_size: 1024, overlap: 0 })
  assert.equal(chunks[0].chunk_id, 'd-07#c01')
  assert.equal(chunks[0].doc_id, 'd-07')
  assert.ok(chunks[0].tokens > 0)
  assert.ok(chunks[0].text)
})

// ─── 检索与图谱 ───

test('query 无评测依据时指标为空且片段不标记命中', async () => {
  // mock 的 evaluation.match 为 'none'，kbQueryResult 因此把四项指标全部置空、
  // 并把每个片段的 hit 置 false——没有期望文档时不能展示命中率。
  const api = await loadMockApi()
  const result = await api.kb.query('kb-any', { query: '产品手册' })
  assert.equal(result.mode, 'hybrid')
  assert.equal(result.items.length, 2)
  assert.equal(result.metrics.hit_rate, null)
  assert.equal(result.metrics.mrr, null)
  assert.equal(result.items.every(item => item.hit === false), true)
  // 相似度仍在 0-1 区间内保留。
  assert.ok(result.items[0].similarity > 0 && result.items[0].similarity <= 1)
})

test('query 保留显式指定的检索模式', async () => {
  const api = await loadMockApi()
  const result = await api.kb.query('kb-any', { query: '问题', mode: 'local' })
  assert.equal(result.mode, 'local')
})

test('getGraph 返回实体节点与关系边', async () => {
  const api = await loadMockApi()
  const graph = await api.kb.getGraph('kb-1')
  assert.equal(graph.kb_id, 'kb-1')
  assert.equal(graph.nodes.length, 3)
  assert.equal(graph.edges.length, 2)
  assert.equal(graph.truncated, false)
})

// ─── 黄金 QA ───

test('getGoldQA 只返回指定知识库的条目', async () => {
  const api = await loadMockApi()
  const kb = await freshKb(api)
  await api.kb.uploadGoldQA(kb.id, new File(['x'], 'qa.jsonl'), '上传的 QA')
  const list = await api.kb.getGoldQA(kb.id)
  assert.ok(list.length >= 1)
  assert.equal(list.every(item => item.kb_id === kb.id), true)
})

test('uploadGoldQA 追加条目并读取本地用户作为 owner', async () => {
  const api = await loadMockApi()
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock', ae_user: 'tester' })
  const kb = await freshKb(api)
  const qa = await api.kb.uploadGoldQA(kb.id, new File(['x'], 'qa.jsonl'), '测试 QA')
  assert.equal(qa.kb_id, kb.id)
  assert.equal(qa.name, '测试 QA')
  assert.equal(qa.version, 1)
  assert.equal(qa.row_count, 20)
  assert.equal(qa.owner, 'tester')
})

test('uploadGoldQA 名称缺失时回落为 qa-upload', async () => {
  const api = await loadMockApi()
  const kb = await freshKb(api)
  const qa = await api.kb.uploadGoldQA(kb.id, new File(['x'], 'qa.jsonl'), '')
  assert.equal(qa.name, 'qa-upload')
})
