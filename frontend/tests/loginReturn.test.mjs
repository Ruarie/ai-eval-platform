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

test('登录回跳保留 /agent 会话与 /kb 知识库深链标识，并丢弃危险或重复参数', () => {
  assert.equal(safeLoginReturn('/agent?session_id=abc-123'), '/agent?session_id=abc-123')
  assert.equal(safeLoginReturn('/agent?session_id=abc-123&ticket=secret'), '/agent?session_id=abc-123')
  assert.equal(safeLoginReturn('/kb?kb_id=kb-1'), '/kb?kb_id=kb-1')
  assert.equal(safeLoginReturn('/kb?kb_id=kb-1&evil=1'), '/kb?kb_id=kb-1')
  // 非法字符、路径穿越、空值、超长与重复参数均被丢弃，仅保留同源路径。
  assert.equal(safeLoginReturn('/agent?session_id=<script>'), '/agent')
  assert.equal(safeLoginReturn(`/agent?session_id=${'a'.repeat(129)}`), '/agent')
  assert.equal(safeLoginReturn('/agent?session_id=abc&session_id=def'), '/agent')
  assert.equal(safeLoginReturn('/agent?session_id='), '/agent')
  assert.equal(safeLoginReturn('/kb?kb_id=../x'), '/kb')
  assert.equal(safeLoginReturn('/kb?kb_id=a%2Fb'), '/kb')
  assert.equal(safeLoginReturn('/kb?kb_id=a&kb_id=b'), '/kb')
  // 既未登记的参数仍被清理。
  assert.equal(safeLoginReturn('/agent?session_id=abc-123&report_id=r1&interpret=1'), '/agent?session_id=abc-123')
})

test('登录回跳保留旧 /tasks 深链的 id 与 task_id 参数', () => {
  assert.equal(safeLoginReturn('/tasks?id=t1'), '/tasks?id=t1')
  assert.equal(safeLoginReturn('/tasks?task_id=t1'), '/tasks?task_id=t1')
  assert.equal(safeLoginReturn('/tasks?id=t1&task_id=t2&evil=1'), '/tasks?id=t1&task_id=t2')
  assert.equal(safeLoginReturn('/tasks?id=<script>'), '/tasks')
  assert.equal(safeLoginReturn('/tasks?task_id=../x'), '/tasks')
  assert.equal(safeLoginReturn(`/tasks?task_id=${'a'.repeat(129)}`), '/tasks')
})
