import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 数据集 mock 行为契约（抽离 mock 层前的保护网）。
 *
 * 背景：`api/http.ts` 的 datasets 命名空间有 15 处 mock 分支，其中 list 的 catch 块内
 * 另有一处回退（live 请求失败后在 mock 模式下落回本地数据）。抽离到独立模块时需逐条
 * 改写，这里锁定三类最容易改坏的语义：错误码与状态码、版本号递增、catch 回退只在
 * mock 模式生效。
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
 * 新建一个隔离数据集并返回其 ID 与版本号。
 *
 * mockStore.datasets 是 MOCK_DATASETS 的浅拷贝、元素对象跨实例共享，凡写状态的用例
 * 一律自建数据集，不依赖初始数据。mock 的 create 用 `'ds-' + Date.now()` 生成 ID，
 * 同毫秒多次创建会撞 ID，因此串行并让出间隔保证唯一。
 */
let freshSeq = 0
async function freshDataset(api, name = '隔离数据集') {
  const created = await api.datasets.create({ name: `${name}-${++freshSeq}` })
  await new Promise(resolve => setTimeout(resolve, 2))
  return { id: created.id, version: created.version }
}

// ─── 读取 ───

test('list 返回本地数据集列表', async () => {
  const api = await loadMockApi()
  const list = await api.datasets.list()
  assert.ok(Array.isArray(list))
  assert.ok(list.length > 0)
})

test('get 返回指定数据集', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const got = await api.datasets.get(ds.id)
  assert.equal(got.id, ds.id)
})

test('get 对不存在的数据集抛 NOT_FOUND 404', async () => {
  const api = await loadMockApi()
  await expectApiError(() => api.datasets.get('ds-missing'), 'NOT_FOUND', 404)
})

test('versions 在 mock 下返回空版本列表', async () => {
  const api = await loadMockApi()
  assert.deepEqual(await api.datasets.versions('ds-any'), { items: [], total: 0 })
})

test('listFolders 在 mock 下返回空数组', async () => {
  const api = await loadMockApi()
  assert.deepEqual(await api.datasets.listFolders(), [])
})

// ─── 写入与版本号 ───

test('create 新建数据集并置顶到列表', async () => {
  const api = await loadMockApi()
  const created = await api.datasets.create({ name: '新数据集' })
  assert.equal(created.version, 1)
  assert.equal(created.row_count, 0)
  assert.equal(created.pending_complete_count, 0)
  assert.equal(created.metric, 'contain')
  const list = await api.datasets.list()
  assert.equal(list[0].id, created.id)
})

test('create 缺省指标回落到 contain', async () => {
  const api = await loadMockApi()
  const created = await api.datasets.create({ name: '缺省指标' })
  assert.equal(created.metric, 'contain')
})

test('create 保留显式指定的指标', async () => {
  const api = await loadMockApi()
  const created = await api.datasets.create({ name: '指定指标', metric: 'exact' })
  assert.equal(created.metric, 'exact')
})

test('create 读取本地登录用户作为 owner', async () => {
  const api = await loadMockApi()
  globalThis.localStorage = fakeStorage({ ae_data_mode: 'mock', ae_user: 'tester' })
  const created = await api.datasets.create({ name: '带 owner' })
  assert.equal(created.owner, 'tester')
})

test('create 无本地用户时 owner 回落到 admin', async () => {
  const api = await loadMockApi()
  const created = await api.datasets.create({ name: '无 owner' })
  assert.equal(created.owner, 'admin')
})

test('update 合并字段到现有数据集', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const updated = await api.datasets.update(ds.id, { name: '改名后的数据集' })
  assert.equal(updated.name, '改名后的数据集')
  // 未传入的字段保持不变。
  assert.equal(updated.version, ds.version)
})

test('update 对不存在的数据集返回 undefined 而不抛错', async () => {
  // 原实现 findIndex 为 -1 时直接返回 mockStore.datasets[-1]，即 undefined。
  // 抽离时必须保持这一行为，不能改成抛错。
  const api = await loadMockApi()
  const updated = await api.datasets.update('ds-missing', { name: '不存在' })
  assert.equal(updated, undefined)
})

test('delete 删除后不再能读取到', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  await api.datasets.delete(ds.id)
  await expectApiError(() => api.datasets.get(ds.id), 'NOT_FOUND', 404)
})

test('upload 递增版本号并写入固定行数', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const result = await api.datasets.upload(ds.id, new Blob(['x']))
  assert.equal(result.version, ds.version + 1)
  assert.equal(result.row_count, 25)
  const after = await api.datasets.get(ds.id)
  assert.equal(after.version, ds.version + 1)
})

test('upload 对不存在的数据集仍返回版本 2', async () => {
  // 原实现找不到数据集时不抛错，返回兜底版本号 2。
  const api = await loadMockApi()
  const result = await api.datasets.upload('ds-missing', new Blob(['x']))
  assert.equal(result.version, 2)
  assert.equal(result.row_count, 25)
})

// ─── 行读取与保存 ───

test('getRows 返回固定示例行与待补全行', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const result = await api.datasets.getRows(ds.id)
  assert.equal(result.version, ds.version)
  assert.ok(result.items.length >= 2)
  assert.equal(result.items[0].row_no, 1)
  assert.equal(result.items[1].row_no, 2)
})

test('getRows pending_complete 只返回待补全行', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const result = await api.datasets.getRows(ds.id, { pending_complete: true })
  assert.ok(result.items.length > 0)
  // 待补全行都是不完整行，不含固定示例行。
  assert.equal(result.items.some(item => item.row_no === 1), false)
})

test('getRows 对不存在的数据集版本回落为 1', async () => {
  const api = await loadMockApi()
  const result = await api.datasets.getRows('ds-missing')
  assert.equal(result.version, 1)
})

test('saveRows 以期望版本加一落库', async () => {
  const api = await loadMockApi()
  const ds = await freshDataset(api)
  const rows = [{ row_no: 1, question: '问题', reference: '答案', context: null }]
  const result = await api.datasets.saveRows(ds.id, rows, ds.version)
  assert.equal(result.version, ds.version + 1)
  assert.deepEqual(result.items, rows)
  const after = await api.datasets.get(ds.id)
  assert.equal(after.version, ds.version + 1)
})

test('saveRows 对不存在的数据集仍返回期望版本加一', async () => {
  const api = await loadMockApi()
  const rows = [{ row_no: 1, question: '问题', reference: '答案', context: null }]
  const result = await api.datasets.saveRows('ds-missing', rows, 5)
  assert.equal(result.version, 6)
})

test('generateRows 返回未落库的 AI 候选行', async () => {
  const api = await loadMockApi()
  const rows = await api.datasets.generateRows({ row_no: 9 })
  assert.equal(rows.length, 1)
  assert.equal(rows[0].row_no, 9)
  assert.match(rows[0].question, /AI 候选/)
})

test('generateRows 缺少 row_no 时用时间戳兜底', async () => {
  const api = await loadMockApi()
  const rows = await api.datasets.generateRows({})
  assert.ok(rows[0].row_no > 0)
})

// ─── 目录 ───

test('createFolder 返回新建目录', async () => {
  const api = await loadMockApi()
  const folder = await api.datasets.createFolder({ name: '新目录' })
  assert.equal(folder.name, '新目录')
  assert.equal(folder.parent_id, null)
  assert.equal(folder.sort_order, 0)
})

test('createFolder 保留显式指定的父目录', async () => {
  const api = await loadMockApi()
  const folder = await api.datasets.createFolder({ name: '子目录', parent_id: 'f-root' })
  assert.equal(folder.parent_id, 'f-root')
})

test('updateFolder 名称缺失时回落为默认名', async () => {
  const api = await loadMockApi()
  const folder = await api.datasets.updateFolder('f-1', {})
  assert.equal(folder.id, 'f-1')
  assert.equal(folder.name, '目录')
})

test('deleteFolder 在 mock 下静默返回', async () => {
  const api = await loadMockApi()
  await api.datasets.deleteFolder('f-1')
})
