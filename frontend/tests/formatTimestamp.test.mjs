import test from 'node:test'
import assert from 'node:assert/strict'
import { formatTimestamp } from '../src/utils/format.ts'

test('formatTimestamp：空值显示占位，无法解析原样展示，正常值本地化', () => {
  assert.equal(formatTimestamp(undefined), '—')
  assert.equal(formatTimestamp(null), '—')
  assert.equal(formatTimestamp('', ''), '')
  assert.equal(formatTimestamp('not-a-date'), 'not-a-date')
  const value = '2026-11-30T08:05:09Z'
  assert.equal(formatTimestamp(value), new Date(value).toLocaleString('zh-CN', { hour12: false }))
})
