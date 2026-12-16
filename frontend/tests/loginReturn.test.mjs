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


test('登录回跳保留报告详情、管理端和 MCP 深链的允许参数', () => {
  assert.equal(safeLoginReturn('/reports/report-1'), '/reports/report-1')
  assert.equal(safeLoginReturn('/reports/report-1?share=fixture-token'), '/reports/report-1?share=fixture-token')
  assert.equal(safeLoginReturn('/reports/report-1?kind=benchmark&task_id=task_1&page=2&evil=1'),
    '/reports/report-1?kind=benchmark&task_id=task_1&page=2')
  assert.equal(safeLoginReturn('/reports?kind=rag&page=3'), '/reports?kind=rag&page=3')
  assert.equal(safeLoginReturn('/admin/profiles?tab=mcp'), '/admin/profiles?tab=mcp')
  assert.equal(safeLoginReturn('/admin/users'), '/admin/users')
  assert.equal(safeLoginReturn('/mcp'), '/mcp')
  assert.equal(safeLoginReturn('/reports/report-1%2Fadmin'), null)
  assert.equal(safeLoginReturn('/reports/report%201'), null)
  assert.equal(safeLoginReturn('/admin/profiles?tab=<script>'), '/admin/profiles')
})
