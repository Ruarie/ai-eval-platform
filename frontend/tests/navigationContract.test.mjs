import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

/** 核对已声明的侧栏入口、路由标题、角色范围和 README 分类，避免名称及权限漂移。 */
test('导航与路由标题、角色范围和入口清单一致', () => {
  const layout = readFileSync(new URL('../src/layouts/MainLayout.vue', import.meta.url), 'utf8')
  const router = readFileSync(new URL('../src/router/index.ts', import.meta.url), 'utf8')
  const readme = readFileSync(new URL('../../README.md', import.meta.url), 'utf8')
  const navSection = layout.split('const navGroups = [')[1].split('const visibleNavGroups')[0]
  const nav = [...navSection.matchAll(/\{ path: '([^']+)', label: '([^']+)'([^\n]*)\}/g)]
  assert.ok(nav.length > 10, '应能读取实际导航入口')
  for (const [, path, label, options] of nav) {
    const line = router.split('\n').find(item => item.includes(`{ path: '${path.slice(1)}',`))
    assert.ok(line, `${path} 缺少路由`)
    assert.ok(line.includes(`title: '${label}'`), `${path} 的导航与标题不一致`)
    const roleKey = options.includes('ADMIN_ROLES')
      ? 'ADMIN_ROLES'
      : options.includes('OWNER_ROLES')
        ? 'OWNER_ROLES'
        : null
    if (roleKey) {
      assert.ok(line.includes(`roles: ${roleKey}`), `${path} 的角色范围不一致`)
    } else {
      assert.ok(!line.includes('roles:'), `${path} 不应限制角色`)
    }
    const category = roleKey === 'ADMIN_ROLES'
      ? '管理员'
      : roleKey === 'OWNER_ROLES'
        ? '团队管理'
        : path === '/reports'
          ? '只读历史'
          : '可用'
    const row = readme.split('\n').find(item => item.startsWith(`| ${category} |`))
    assert.ok(row?.includes(`\`${path}\``), `${path} 未列入 README 的${category}入口`)
  }
  const stopped = ['/plaza', '/agents', '/skills', '/scripts', '/rules', '/rag', '/admin/resources']
  const stoppedRow = readme.split('\n').find(item => item.startsWith('| 已停用 |'))
  for (const path of stopped) {
    assert.ok(stoppedRow?.includes(`\`${path}\``), `${path} 未列入停用入口`)
    assert.ok(!router.split('\n').some(line => line.includes(`{ path: '${path.slice(1)}',`)), `${path} 不应仍有路由`)
  }
})
