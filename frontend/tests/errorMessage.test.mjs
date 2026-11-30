import test from 'node:test'
import assert from 'node:assert/strict'
import { getErrorMessage } from '../src/utils/error.ts'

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
