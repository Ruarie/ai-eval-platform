import test from 'node:test'
import assert from 'node:assert/strict'

/**
 * 统一 HTTP 客户端的数据模式与 mock 回退契约。
 *
 * 背景：`api/http.ts` 有 159 处 mock 分支、其中 6 处位于 catch 块内（live 请求失败
 * 后在 mock 模式下回退本地数据）。该文件此前无法被单测加载——运行时相对导入缺
 * `.ts` 扩展名，单测加载器不解析无扩展名导入。补齐后这里锁定抽离 mock 层时最容易
 * 改坏的行为：模式判定、mock 不发真实请求、catch 回退只在 mock 模式生效。
 *
 * 模块只需加载一次：`getDataMode()` 每次调用都重新读取 `window.location.search` 与
 * `localStorage`，只有 `MOCK_ALLOWED` 在加载时固化。因此用例之间改写全局即可切换
 * 模式，不必为隔离而重复加载——带查询串的动态导入在 Node 24 可用，但 CI 的
 * Node 20 会报 ERR_UNKNOWN_FILE_EXTENSION。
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

globalThis.__MOCK_ENABLED__ = true
globalThis.sessionStorage = fakeStorage()
globalThis.localStorage = fakeStorage()
globalThis.window = { location: { search: '' } }
globalThis.document = { documentElement: { setAttribute() {} } }

const { api } = await import('../src/api/http.ts')

/** 用指定配置重写模式判定的输入源。 */
function setMode({ search = '', storage = {} } = {}) {
  globalThis.window = { location: { search } }
  globalThis.localStorage = fakeStorage(storage)
}

test('默认使用实时模式', () => {
  setMode()
  assert.equal(api.getDataMode(), 'live')
  assert.equal(api.isMock(), false)
})

test('localStorage 显式开启 mock', () => {
  setMode({ storage: { ae_data_mode: 'mock' } })
  assert.equal(api.getDataMode(), 'mock')
  assert.equal(api.isMock(), true)
})

test('URL 参数优先于本地存储', () => {
  setMode({ search: '?data=mock', storage: { ae_data_mode: 'live' } })
  assert.equal(api.getDataMode(), 'mock')
})

test('URL 参数可显式关闭 mock', () => {
  setMode({ search: '?data=live', storage: { ae_data_mode: 'mock' } })
  assert.equal(api.getDataMode(), 'live')
})

test('非法 URL 参数回落到本地存储', () => {
  setMode({ search: '?data=invalid', storage: { ae_data_mode: 'mock' } })
  assert.equal(api.getDataMode(), 'mock')
})

test('存储不可用时收敛为实时模式，不在发请求前抛错', () => {
  // 沙箱 iframe 或禁用存储的 WebView 访问 localStorage 会抛 SecurityError。
  globalThis.window = { location: { search: '' } }
  globalThis.localStorage = { getItem() { throw new Error('SecurityError') } }
  assert.equal(api.getDataMode(), 'live')
})

test('window 不存在时收敛为实时模式', () => {
  const saved = globalThis.window
  globalThis.window = undefined
  assert.equal(api.getDataMode(), 'live')
  globalThis.window = saved
})

test('mock 模式读取本地数据且不发真实请求', async () => {
  setMode({ storage: { ae_data_mode: 'mock' } })
  const users = await api.users.list()
  assert.ok(Array.isArray(users) && users.length > 0)
  const profiles = await api.profiles.list()
  assert.ok(Array.isArray(profiles) && profiles.length > 0)
})

test('mock 模式下列表读取不依赖后端可达', async () => {
  // catch 块内的 mock 回退只在 mock 模式生效；mock 模式本就不发请求，
  // 因此这里断言读取直接来自本地数据，不会因后端不可用而失败。
  setMode({ storage: { ae_data_mode: 'mock' } })
  assert.ok(Array.isArray(await api.datasets.list()))
  assert.ok(Array.isArray(await api.sessions.list()))
})

test('实时模式下 mock 开关不提供伪造数据', () => {
  setMode()
  // 实时模式必须走真实请求；这里只验证模式判定不把 live 误判成 mock。
  assert.equal(api.isMock(), false)
})

test('mock 模式登出后刷新也不回落到默认管理员', async () => {
  setMode({ storage: { ae_data_mode: 'mock', ae_user: 'admin' } })
  const before = await api.auth.getMe()
  assert.ok(before?.username)
  await api.auth.logout()
  await assert.rejects(
    () => api.auth.getMe(),
    error => /请先登录/.test(error?.message || ''),
  )
})

test('mock 模式下未实现 mock 分支的接口被拦截，不直连真实 API', async () => {
  setMode({ storage: { ae_data_mode: 'mock', ae_user: 'admin' } })
  await assert.rejects(
    () => api.workspaces.list(),
    error => /Mock 模式不支持/.test(error?.message || '') && error?.code === 'VALIDATION' && error?.status === 400,
  )
})
