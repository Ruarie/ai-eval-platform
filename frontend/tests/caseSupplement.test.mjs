import assert from 'node:assert/strict'
import test from 'node:test'
import { supplementSource, SUPPLEMENT_SOURCE_LIMIT } from '../src/utils/caseSupplement.ts'

test('补生成只拼接所选去重片段，保留内部空白与大小写', () => {
  const parts = [' FR-001 保留  中文间隔 ', ' ', 'FR-001 保留  中文间隔', 'FR-002区分A和a']
  assert.equal(supplementSource(parts).text, 'FR-001 保留  中文间隔\n\nFR-002区分A和a')
  assert.equal(supplementSource(parts).valid, true)
  assert.equal(supplementSource([' ', '\n']).valid, false)
})

test('补生成预算按 Unicode 码点计算，超限只拒绝不丢尾部', () => {
  const text = '😀'.repeat(SUPPLEMENT_SOURCE_LIMIT)
  assert.equal(supplementSource([text]).length, SUPPLEMENT_SOURCE_LIMIT)
  assert.equal(supplementSource([text]).valid, true)
  const tooLong = supplementSource([text, 'FR-002 文档尾部规则'])
  assert.equal(tooLong.valid, false)
  assert.ok(tooLong.text.endsWith('FR-002 文档尾部规则'))
})
