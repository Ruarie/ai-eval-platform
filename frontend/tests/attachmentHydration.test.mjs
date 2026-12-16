import assert from 'node:assert/strict'
import test, { mock } from 'node:test'
import { createAttachmentHydration } from '../src/agent/loop/attachmentHydration.ts'

/** 构造与后端附件元数据同形的成功结果。 */
const ref = (fileId) => ({
  file_id: fileId,
  filename: `${fileId}.txt`,
  size: 5,
  content_type: 'text/plain',
  content_url: `/api/files/${fileId}/content`,
})

/** 可手动控制完成时机的 Promise，用于模拟并发与迟到响应。 */
function deferred() {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

/** 等待微任务链执行完，避免依赖真实计时等待。 */
const flush = () => new Promise(resolve => setImmediate(resolve))

test('一成功一 404：成功项立即可见，每个 file_id 只请求一次且 404 不重试', async (t) => {
  mock.timers.enable({ apis: ['setTimeout'] })
  t.after(() => mock.timers.reset())
  const calls = []
  const rows = []
  const hydration = createAttachmentHydration({
    now: () => 0,
    load: async (fileId) => {
      calls.push(fileId)
      if (fileId === 'missing') throw Object.assign(new Error('not found'), { status: 404 })
      return ref(fileId)
    },
    onRow: (key, refs) => rows.push({ key, refs: refs.map(item => item.file_id) }),
  })
  const row = { key: 'u:1', fileIds: ['ok', 'missing'] }
  await hydration.hydrate([row])
  assert.deepEqual([...calls].sort(), ['missing', 'ok'])
  // 成功附件在 404 失败后仍然保留，行回调只包含成功项。
  assert.deepEqual(rows.at(-1), { key: 'u:1', refs: ['ok'] })
  // 后续持久帧再次 hydrate 或推进时间都不会重新请求成功项与 404。
  await hydration.hydrate([row])
  mock.timers.tick(120000)
  assert.equal(calls.length, 2)
  assert.deepEqual(rows.at(-1), { key: 'u:1', refs: ['ok'] })
})

test('瞬时失败按指数退避冷却，并发 hydrate 复用同一在途请求', async (t) => {
  mock.timers.enable({ apis: ['setTimeout'] })
  t.after(() => mock.timers.reset())
  let clock = 1000
  const calls = []
  const pending = []
  const rows = []
  const hydration = createAttachmentHydration({
    now: () => clock,
    load: (fileId) => {
      calls.push(fileId)
      const d = deferred()
      pending.push(d)
      return d.promise
    },
    onRow: (key, refs) => rows.push({ key, refs: refs.map(item => item.file_id) }),
  })
  const row = { key: 'u:1', fileIds: ['flaky'] }
  // 并发两次 hydrate 只发起一次在途请求。
  const first = hydration.hydrate([row])
  const second = hydration.hydrate([row])
  await flush()
  assert.equal(calls.length, 1)
  pending[0].reject(new Error('网络错误'))
  await Promise.all([first, second])
  assert.equal(calls.length, 1)
  // 第一次失败后冷却 2s：期间再次 hydrate 不请求，仅重新安排同一个退避定时器。
  const during = hydration.hydrate([row])
  assert.equal(calls.length, 1)
  await during
  clock += 1999
  mock.timers.tick(1999)
  await flush()
  assert.equal(calls.length, 1)
  // 到期后发起第二次请求；再次失败则下一次退避为 4s。
  clock += 1
  mock.timers.tick(1)
  await flush()
  assert.equal(calls.length, 2)
  pending[1].reject(new Error('网络错误'))
  await flush()
  clock += 3999
  mock.timers.tick(3999)
  await flush()
  assert.equal(calls.length, 2)
  clock += 1
  mock.timers.tick(1)
  await flush()
  assert.equal(calls.length, 3)
  // 第三次成功：成功项显示并缓存，后续 hydrate 不再请求。
  pending[2].resolve(ref('flaky'))
  await flush()
  assert.deepEqual(rows.at(-1), { key: 'u:1', refs: ['flaky'] })
  await hydration.hydrate([row])
  assert.equal(calls.length, 3)
})

test('reset 中止旧请求、丢弃迟到响应，新作用域可重新请求同一文件', async (t) => {
  mock.timers.enable({ apis: ['setTimeout'] })
  t.after(() => mock.timers.reset())
  const signals = []
  const pending = []
  const rows = []
  const hydration = createAttachmentHydration({
    now: () => 0,
    load: (fileId, signal) => {
      signals.push(signal)
      const d = deferred()
      pending.push(d)
      return d.promise
    },
    onRow: (key, refs) => rows.push({ key, refs: refs.map(item => item.file_id) }),
  })
  const first = hydration.hydrate([{ key: 'u:1', fileIds: ['old'] }])
  await flush()
  assert.equal(pending.length, 1)
  hydration.reset()
  assert.equal(signals[0].aborted, true)
  // 旧请求在 reset 后才返回，不能写入已清空的作用域。
  pending[0].resolve(ref('old'))
  await first
  assert.deepEqual(rows, [{ key: 'u:1', refs: [] }])
  const second = hydration.hydrate([{ key: 'u:2', fileIds: ['old'] }])
  await flush()
  assert.equal(pending.length, 2)
  pending[1].resolve(ref('old'))
  await second
  assert.deepEqual(rows.at(-1), { key: 'u:2', refs: ['old'] })
})
