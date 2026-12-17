import test from 'node:test'
import assert from 'node:assert/strict'
import {
  enforcementMode,
  isKnownRole,
  normalizeRole,
  pathAllowedForRole,
  roleHasAccess,
  roleHome,
  roleLabel,
} from '../src/utils/roleAccess.ts'
import { safeLoginReturn } from '../src/utils/loginReturn.ts'

test('未知与历史角色归一为 unknown 并按 fail-closed 处理', () => {
  assert.equal(normalizeRole('admin'), 'admin')
  assert.equal(normalizeRole('owner'), 'owner')
  assert.equal(normalizeRole('member'), 'member')
  assert.equal(normalizeRole('engineer'), 'unknown')
  assert.equal(normalizeRole('readonly'), 'unknown')
  assert.equal(normalizeRole(null), 'unknown')
  assert.equal(isKnownRole('unknown'), false)
  assert.equal(roleLabel('engineer'), '未知角色')
  assert.equal(roleHasAccess('unknown', ['member', 'owner', 'admin']), false)
})

test('三端登录落地页与角色中文名', () => {
  assert.equal(roleHome('admin'), '/admin')
  assert.equal(roleHome('owner'), '/owner')
  assert.equal(roleHome('member'), '/agent')
  assert.equal(roleHome('unknown'), '/forbidden')
  assert.equal(roleLabel('admin'), '管理员')
  assert.equal(roleLabel('owner'), '团队负责人')
  assert.equal(roleLabel('member'), '成员')
})

test('enforce 模式缺省/未知按 enforce，返回路径仅允许当前角色访问', () => {
  assert.equal(enforcementMode({ role_enforcement_mode: 'audit' }), 'audit')
  assert.equal(enforcementMode({ role_enforcement_mode: 'off' }), 'off')
  assert.equal(enforcementMode({ role_enforcement_mode: 'enforce' }), 'enforce')
  assert.equal(enforcementMode({}), 'enforce')
  assert.equal(enforcementMode(null), 'enforce')

  assert.equal(pathAllowedForRole('/cases', 'member'), true)
  assert.equal(pathAllowedForRole('/owner', 'member'), false)
  assert.equal(pathAllowedForRole('/owner/members', 'owner'), true)
  assert.equal(pathAllowedForRole('/owner/members', 'admin'), true)
  assert.equal(pathAllowedForRole('/owner/audit', 'owner'), true)
  assert.equal(pathAllowedForRole('/owner/audit', 'member'), false)
  assert.equal(pathAllowedForRole('/datasets/catalog', 'member'), true)
  assert.equal(pathAllowedForRole('/dispatch', 'owner'), true)
  assert.equal(pathAllowedForRole('/dispatch', 'member'), false)
  assert.equal(pathAllowedForRole('/admin/users', 'owner'), false)
  assert.equal(pathAllowedForRole('/admin/users', 'admin'), true)
  assert.equal(pathAllowedForRole('/mcp', 'owner'), false)
  assert.equal(pathAllowedForRole('/forbidden', 'unknown'), true)
  assert.equal(pathAllowedForRole('/cases', 'unknown'), false)
})

test('登录回跳白名单包含 Owner 页面与无权页', () => {
  assert.equal(safeLoginReturn('/owner'), '/owner')
  assert.equal(safeLoginReturn('/owner/members'), '/owner/members')
  assert.equal(safeLoginReturn('/owner/audit'), '/owner/audit')
  assert.equal(safeLoginReturn('/datasets/catalog'), '/datasets/catalog')
  assert.equal(safeLoginReturn('/forbidden'), '/forbidden')
  assert.equal(safeLoginReturn('/owner/members?evil=1'), '/owner/members')
})
