import assert from 'node:assert/strict'
import test, { afterEach } from 'node:test'
import { clearLoggingOut, isLoggingOut, markLoggingOut } from '../src/utils/logoutState.ts'

// 每个用例后复位模块级标记，避免登出状态泄漏到后续用例。
afterEach(() => clearLoggingOut())

test('登出标记默认关闭，标记与复位互转', () => {
  assert.equal(isLoggingOut(), false)
  markLoggingOut()
  assert.equal(isLoggingOut(), true)
  // 重复标记保持幂等。
  markLoggingOut()
  assert.equal(isLoggingOut(), true)
  clearLoggingOut()
  assert.equal(isLoggingOut(), false)
})
