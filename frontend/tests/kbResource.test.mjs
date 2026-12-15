import test from 'node:test'
import assert from 'node:assert/strict'
import { useKbResource } from '../src/composables/useKbResource.ts'

/**
 * 独立读资源的并发契约：单飞、取消、代数与 ABA 切换。
 *
 * 该 composable 被知识库页六处读取与图谱抽屉共用，注释声称「单飞、取消与代数同时
 * 使用，后者覆盖传输忽略取消/ABA 切换」，此前没有任何测试保护。这里逐条锁定语义，
 * 避免后续重构把「迟到响应不覆盖新目标」这类隐性保证改掉。
 */

/** 可手动兑现的读取替身：记录调用次数与收到的取消信号。 */
function deferredRead() {
  let release
  const gate = new Promise(resolve => { release = resolve })
  const calls = []
  return {
    calls,
    read: async (signal) => {
      calls.push(signal)
      await gate
      return `result-${calls.length}`
    },
    release: () => release(),
  }
}

test('同目标读取单飞：在飞期间重复调用不发起第二次请求', async () => {
  const resource = useKbResource(() => true, () => {})
  const fake = deferredRead()
  const first = resource.load('kb-1', fake.read, '读取失败')
  const second = resource.load('kb-1', fake.read, '读取失败')
  fake.release()
  await Promise.all([first, second])
  assert.equal(fake.calls.length, 1)
  assert.equal(resource.data.value, 'result-1')
})

test('切换目标时先清空旧快照，迟到响应不覆盖新目标', async () => {
  const resource = useKbResource(() => true, () => {})
  let releaseOld
  const oldGate = new Promise(resolve => { releaseOld = resolve })
  const oldRead = async () => { await oldGate; return 'old-data' }

  const oldLoad = resource.load('kb-old', oldRead, '读取失败')
  // 切到新目标：旧请求尚未返回，此时快照必须先清空，避免旧数据冒充新目标结果。
  const newLoad = resource.load('kb-new', async () => 'new-data', '读取失败')
  assert.equal(resource.data.value, null)

  await newLoad
  assert.equal(resource.data.value, 'new-data')

  // 旧请求迟到返回：代数已推进，结果必须被丢弃。
  releaseOld()
  await oldLoad
  assert.equal(resource.data.value, 'new-data')
})

test('失败保留旧成功快照，并回调 onFailure', async () => {
  const failures = []
  const resource = useKbResource(() => true, reason => failures.push(reason))
  await resource.load('kb-1', async () => 'good-data', '读取失败')
  assert.equal(resource.data.value, 'good-data')

  await resource.load('kb-2', async () => { throw new Error('接口不可用') }, '读取失败')
  assert.equal(resource.error.value, '接口不可用')
  assert.equal(failures.length, 1)
  // 目标已切换，快照按契约清空，不把旧库数据当作新库结果展示。
  assert.equal(resource.data.value, null)
})

test('目标不变时失败保留上一次成功快照', async () => {
  const resource = useKbResource(() => true, () => {})
  await resource.load('kb-1', async () => 'good-data', '读取失败')
  await resource.load('kb-1', async () => { throw new Error('临时失败') }, '读取失败')
  assert.equal(resource.data.value, 'good-data')
  assert.equal(resource.error.value, '临时失败')
})

test('available 变为 false 时丢弃在飞响应', async () => {
  let available = true
  const resource = useKbResource(() => available, () => {})
  let release
  const gate = new Promise(resolve => { release = resolve })
  const load = resource.load('kb-1', async () => { await gate; return 'late-data' }, '读取失败')
  // 身份/停用/卸载使资源不可用：迟到响应不得写回。
  available = false
  release()
  await load
  assert.equal(resource.data.value, null)
})

test('cancel 撤销在飞请求：写入前读取失效，不写回迟到结果', async () => {
  const resource = useKbResource(() => true, () => {})
  let release
  const gate = new Promise(resolve => { release = resolve })
  const load = resource.load('kb-1', async () => { await gate; return 'new-data' }, '读取失败')
  resource.cancel()
  release()
  await load
  // cancel 让在飞请求失效：迟到结果被丢弃，loading 归位。
  assert.equal(resource.data.value, null)
  assert.equal(resource.loading.value, false)
})

test('cancel 不影响已完成快照，同目标重新读取仍可成功', async () => {
  const resource = useKbResource(() => true, () => {})
  await resource.load('kb-1', async () => 'good-data', '读取失败')
  resource.cancel()
  assert.equal(resource.data.value, 'good-data')
  assert.equal(resource.loading.value, false)

  await resource.load('kb-1', async () => 'refreshed', '读取失败')
  assert.equal(resource.data.value, 'refreshed')
})

test('reset 清空快照、错误与读取时间', async () => {
  const resource = useKbResource(() => true, () => {})
  await resource.load('kb-1', async () => 'good-data', '读取失败')
  assert.ok(resource.readAt.value)
  resource.reset()
  assert.equal(resource.data.value, null)
  assert.equal(resource.error.value, '')
  assert.equal(resource.readAt.value, '')
})

test('cancel 会中止在飞请求的信号', async () => {
  const resource = useKbResource(() => true, () => {})
  let capturedSignal = null
  let release
  const gate = new Promise(resolve => { release = resolve })
  const load = resource.load('kb-1', async signal => {
    capturedSignal = signal
    await gate
    return 'data'
  }, '读取失败')
  assert.equal(capturedSignal.aborted, false)
  resource.cancel()
  assert.equal(capturedSignal.aborted, true)
  release()
  await load
})

test('不可用时不发起读取', async () => {
  let calls = 0
  const resource = useKbResource(() => false, () => {})
  await resource.load('kb-1', async () => { calls += 1; return 'data' }, '读取失败')
  assert.equal(calls, 0)
  assert.equal(resource.data.value, null)
})
