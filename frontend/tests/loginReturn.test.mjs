import test from 'node:test'
import assert from 'node:assert/strict'
import { safeLoginReturn } from '../src/utils/loginReturn.ts'

test('登录回跳拒绝控制字符和反斜杠，保留允许的站内参数', () => {
  for (const code of [0, 9, 10, 31, 92, 127]) {
    assert.equal(safeLoginReturn(`/cases?set_id=a${String.fromCharCode(code)}b`), null)
  }
  assert.equal(safeLoginReturn('//evil.example/cases'), null)
  assert.equal(safeLoginReturn('/cases?set_id=abc&ticket=secret'), '/cases?set_id=abc')
})
