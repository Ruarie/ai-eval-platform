import test from 'node:test'
import assert from 'node:assert/strict'
import { getErrorFields, getErrorMessage, getErrorStatus, isRequestTimeoutError } from '../src/utils/error.ts'

test('getErrorMessage：Error、字符串与带 message 的对象都能取到文案', () => {
  assert.equal(getErrorMessage(new Error('保存失败：名称重复')), '保存失败：名称重复')
  assert.equal(getErrorMessage('网络断开'), '网络断开')
  assert.equal(getErrorMessage({ message: '接口返回 409' }), '接口返回 409')
})

test('getErrorMessage：空值、空文案和非字符串 message 回落到调用方兜底', () => {
  assert.equal(getErrorMessage(undefined, '加载失败'), '加载失败')
  assert.equal(getErrorMessage(null, '加载失败'), '加载失败')
  assert.equal(getErrorMessage(new Error(''), '加载失败'), '加载失败')
  assert.equal(getErrorMessage({ message: 42 }, '加载失败'), '加载失败')
  assert.equal(getErrorMessage('   ', '加载失败'), '加载失败')
  assert.equal(getErrorMessage(123), '请求失败，请稍后重试')
})

test('getErrorStatus / getErrorFields：只认正确形状，其余返回 undefined', () => {
  const apiError = Object.assign(new Error('冲突'), { status: 409, fields: { p0_waiver_reason: '必填' } })
  assert.equal(getErrorStatus(apiError), 409)
  assert.deepEqual(getErrorFields(apiError), { p0_waiver_reason: '必填' })
  assert.equal(getErrorStatus(new Error('x')), undefined)
  assert.equal(getErrorStatus({ status: '409' }), undefined)
  assert.equal(getErrorStatus(null), undefined)
  assert.equal(getErrorFields({ fields: 'oops' }), undefined)
  assert.equal(getErrorFields(undefined), undefined)
})

test('isRequestTimeoutError：只把真正的请求超时判为超时，主动取消与普通异常不算', () => {
  // 超时：ETIMEDOUT，或 axios 的 ECONNABORTED 且带超时文案（大小写不敏感）。
  assert.equal(isRequestTimeoutError({ code: 'ETIMEDOUT', message: 'connect ETIMEDOUT' }), true)
  assert.equal(isRequestTimeoutError({ code: 'ECONNABORTED', message: 'timeout of 50ms exceeded' }), true)
  assert.equal(isRequestTimeoutError({ code: 'ECONNABORTED', message: 'Timeout of 30000ms exceeded' }), true)
  // 非超时：主动取消、路由中止、空值与普通错误。
  assert.equal(isRequestTimeoutError({ code: 'ECONNABORTED', message: 'Request aborted' }), false)
  assert.equal(isRequestTimeoutError({ code: 'ERR_CANCELED', message: 'canceled' }), false)
  assert.equal(isRequestTimeoutError({ code: 'ECONNABORTED' }), false)
  assert.equal(isRequestTimeoutError({ code: 'ECONNABORTED', message: 'socket hang up' }), false)
  assert.equal(isRequestTimeoutError(new Error('timeout of 50ms exceeded')), false)
  assert.equal(isRequestTimeoutError(null), false)
  assert.equal(isRequestTimeoutError(undefined), false)
  assert.equal(isRequestTimeoutError('timeout'), false)
})
