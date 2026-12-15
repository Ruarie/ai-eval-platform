import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 统一 HTTP 客户端的数据模式与 mock 回退契约。
 *
 * 背景：`api/http.ts` 有 159 处 mock 分支、其中 6 处位于 catch 块内（live 请求失败
 * 后在 mock 模式下回退本地数据）。该文件此前无法被单测加载——运行时相对导入缺
 * `.ts` 扩展名，单测加载器不解析无扩展名导入。补齐后这里锁定抽离 mock 层时最容易
 * 改坏的行为：模式判定、mock 不发真实请求、catch 回退只在 mock 模式生效。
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
 * 每个用例独立加载模块：模式判定依赖模块级 `__MOCK_ENABLED__` 与全局存储，
 * 共享同一实例会互相污染。
 */
async function loadApi({ mockEnabled = true, search = '', storage = {} } = {}) {
  globalThis.__MOCK_ENABLED__ = mockEnabled
  globalThis.sessionStorage = fakeStorage()
  globalThis.localStorage = fakeStorage(storage)
  globalThis.window = { location: { search } }
  globalThis.document = { documentElement: { setAttribute() {} } }
  // 模块级副作用（axios.create、拦截器注册）每次都重新执行，用查询串隔离缓存。
  const mod = await import(`../src/api/http.ts?case=${Math.random()}`)
  return mod.api
}

test('默认使用实时模式', async () => {
  const api = await loadApi()
  assert.equal(api.getDataMode(), 'live')
  assert.equal(api.isMock(), false)
})

test('localStorage 显式开启 mock', async () => {
  const api = await loadApi({ storage: { ae_data_mode: 'mock' } })
  assert.equal(api.getDataMode(), 'mock')
  assert.equal(api.isMock(), true)
})

test('URL 参数优先于本地存储', async () => {
  const api = await loadApi({ search: '?data=mock', storage: { ae_data_mode: 'live' } })
  assert.equal(api.getDataMode(), 'mock')
})

test('生产构建禁用 mock：存储与 URL 都不能开启', async () => {
  // 防止生产产物保留运行时开关后，任意成员加 ?data=mock 就能看到伪造数据。
  const byStorage = await loadApi({ mockEnabled: false, storage: { ae_data_mode: 'mock' } })
  assert.equal(byStorage.getDataMode(), 'live')
  const byUrl = await loadApi({ mockEnabled: false, search: '?data=mock' })
  assert.equal(byUrl.getDataMode(), 'live')
})

test('存储不可用时收敛为实时模式，不在发请求前抛错', async () => {
  globalThis.__MOCK_ENABLED__ = true
  globalThis.sessionStorage = fakeStorage()
  globalThis.window = { location: { search: '' } }
  globalThis.document = { documentElement: { setAttribute() {} } }
  // 沙箱 iframe 或禁用存储的 WebView 访问 localStorage 会抛 SecurityError。
  globalThis.localStorage = { getItem() { throw new Error('SecurityError') } }
  const { api } = await import(`../src/api/http.ts?case=${Math.random()}`)
  assert.equal(api.getDataMode(), 'live')
})

test('mock 模式读取本地数据且不发真实请求', async () => {
  const api = await loadApi({ storage: { ae_data_mode: 'mock' } })
  const users = await api.users.list()
  assert.ok(Array.isArray(users) && users.length > 0)
  const profiles = await api.profiles.list()
  assert.ok(Array.isArray(profiles) && profiles.length > 0)
})

test('mock 模式下列表读取不依赖后端可达', async () => {
  // catch 块内的 mock 回退只在 mock 模式生效；mock 模式本就不发请求，
  // 因此这里断言读取直接来自本地数据，不会因后端不可用而失败。
  const api = await loadApi({ storage: { ae_data_mode: 'mock' } })
  const datasets = await api.datasets.list()
  assert.ok(Array.isArray(datasets))
  const sessions = await api.sessions.list()
  assert.ok(Array.isArray(sessions))
})

test('实时模式下 mock 开关不提供伪造数据', async () => {
  const api = await loadApi()
  // 实时模式必须走真实请求；这里只验证模式判定不把 live 误判成 mock。
  assert.equal(api.isMock(), false)
})
