import test from 'node:test'
import assert from 'node:assert/strict'
import { readStorage, removeStorage, writeStorage } from '../src/utils/storage.ts'

/** 在 Node 中模拟浏览器存储与 SecurityError。 */
function withWindow(value) {
  const previous = globalThis.window
  globalThis.window = value
  return () => { globalThis.window = previous }
}

test('存储正常时读写删均生效', () => {
  const map = new Map()
  const restore = withWindow({
    localStorage: {
      getItem: key => map.get(key) ?? null,
      setItem: (key, value) => map.set(key, value),
      removeItem: key => map.delete(key),
    },
  })
  try {
    assert.equal(writeStorage('local', 'k', 'v'), true)
    assert.equal(readStorage('local', 'k'), 'v')
    assert.equal(removeStorage('local', 'k'), true)
    assert.equal(readStorage('local', 'k', 'fallback'), 'fallback')
  } finally {
    restore()
  }
})

test('访问 localStorage getter 或读写抛 SecurityError 时安全降级', () => {
  const restoreGetter = withWindow({
    get localStorage() { throw new Error('SecurityError') },
  })
  try {
    assert.equal(readStorage('local', 'k', 'fallback'), 'fallback')
    assert.equal(writeStorage('local', 'k', 'v'), false)
    assert.equal(removeStorage('local', 'k'), false)
  } finally {
    restoreGetter()
  }

  const restoreOps = withWindow({
    localStorage: {
      getItem() { throw new Error('SecurityError') },
      setItem() { throw new Error('SecurityError') },
      removeItem() { throw new Error('SecurityError') },
    },
  })
  try {
    assert.equal(readStorage('local', 'k', 'fallback'), 'fallback')
    assert.equal(writeStorage('local', 'k', 'v'), false)
    assert.equal(removeStorage('local', 'k'), false)
  } finally {
    restoreOps()
  }
})

test('无 window 环境不抛错', () => {
  const restore = withWindow(undefined)
  try {
    assert.equal(readStorage('session', 'k'), null)
    assert.equal(writeStorage('session', 'k', 'v'), false)
  } finally {
    restore()
  }
})
