import assert from 'node:assert/strict'
import test from 'node:test'
import { isWorkspaceNameTooLong, WORKSPACE_NAME_MAX } from '../src/utils/workspaceName.ts'

test('工作区名称上限与后端 60 字一致，空白不计入后再判断', () => {
  assert.equal(WORKSPACE_NAME_MAX, 60)
  assert.equal(isWorkspaceNameTooLong('名'.repeat(60)), false)
  assert.equal(isWorkspaceNameTooLong(` ${'名'.repeat(60)} `), false)
  assert.equal(isWorkspaceNameTooLong('名'.repeat(61)), true)
})
