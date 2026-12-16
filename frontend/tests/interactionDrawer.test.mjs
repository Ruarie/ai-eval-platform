import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parse, compileScript } from '@vue/compiler-sfc'
import ts from 'typescript'
import * as Vue from 'vue'
import { renderToString } from 'vue/server-renderer'
import { applyFrame, createLoopState, restoreSnapshot } from '../src/agent/loop/reducer.ts'

const drawerFile = join(
  dirname(fileURLToPath(import.meta.url)),
  '../src/components/agent/loop/InteractionDrawer.vue',
)

/** 把编译后的 Vue import 声明改写为注入绑定，便于在 node:test 直接渲染真实 SFC。 */
function rewriteVueImports(code) {
  return code.replace(/import\s*\{([\s\S]*?)\}\s*from\s*['"]vue['"];?/g, (_, names) => {
    const bindings = names
      .split(',')
      .map(part => part.trim())
      .filter(Boolean)
      .map(spec => {
        const alias = spec.match(/^(\w+)\s+as\s+(\w+)$/)
        return alias ? `${alias[1]}: ${alias[2]}` : spec
      })
      .join(', ')
    return `const { ${bindings} } = __vue;`
  })
}

/** 编译真实 InteractionDrawer.vue 为可直接执行的组件工厂（使用项目锁定的 Vue 编译器）。 */
function loadDrawer() {
  const source = readFileSync(drawerFile, 'utf8')
  const { descriptor, errors } = parse(source, { filename: drawerFile })
  assert.equal(errors.length, 0)
  const compiled = compileScript(descriptor, {
    id: 'interaction-drawer-test',
    inlineTemplate: true,
  })
  const js = ts.transpileModule(compiled.content, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
  }).outputText
  const executable = rewriteVueImports(js).replace(/export default/, 'return')
  assert.equal(/^\s*import\s/m.test(executable), false, '编译产物不应残留 ESM import')
  const hooks = []
  const runtimeVue = { ...Vue, onBeforeUnmount: (fn) => hooks.push(fn) }
  const component = new Function('__vue', executable)(runtimeVue)
  return { component, hooks }
}

const drawer = loadDrawer()

/** 渲染一次真实组件并在结束后执行卸载钩子，避免组件内定时器悬停。 */
async function renderDrawer(interaction, props = {}) {
  drawer.hooks.length = 0
  try {
    const app = Vue.createSSRApp(drawer.component, {
      interaction,
      canControl: true,
      online: true,
      ...props,
    })
    return await renderToString(app)
  } finally {
    for (const hook of drawer.hooks.splice(0)) hook()
  }
}

/** 构造审批交互夹具字段，仅保存本测试需要的展示信息。 */
function approvalInteraction(extra = {}) {
  return {
    key: 'approval-1',
    interaction_id: 'approval-1',
    kind: 'approval',
    resolved: false,
    nonce: 'nonce-memory-only',
    name: 'bash',
    expires_at: Date.now() / 1000 + 300,
    correlation: { turn: 1, turn_id: 's:1', attempt_id: 'a', call_id: 'c' },
    event: 'approval.requested',
    ...extra,
  }
}

test('审批抽屉展示权限档位、风险等级、目标与命令预览', async () => {
  const html = await renderDrawer(approvalInteraction({
    permission_tier: 'tier2',
    risk_level: 'code',
    display: {
      version: 1,
      target: '',
      format: 'text',
      truncated: true,
      arguments_preview: '{\n  "command": "rm -rf /tmp/demo"\n}',
    },
  }))
  assert.match(html, /工具权限请求/)
  assert.match(html, /档2 帮我批准/)
  assert.match(html, /风险等级/)
  assert.match(html, />code</)
  assert.match(html, /rm -rf \/tmp\/demo/)
  assert.match(html, /参数预览过长/)
  assert.equal(html.includes('>目标<'), false, '空 target 不渲染目标行')
})

test('结构化审批预览显示目标且不显示截断提示', async () => {
  const html = await renderDrawer(approvalInteraction({
    permission_tier: 'tier1',
    risk_level: 'code',
    name: 'write',
    display: {
      target: 'notes/a.txt',
      truncated: false,
      arguments_preview: '{"path": "notes/a.txt", "content": "hello"}',
      unavailable_reason: '',
    },
  }))
  assert.match(html, />目标</)
  assert.match(html, /notes\/a\.txt/)
  assert.match(html, /&quot;content&quot;: &quot;hello&quot;/)
  assert.equal(html.includes('参数预览过长'), false)
})

test('结构化预览展示不可用说明，旧形状 display 回退 JSON 且无 display 不崩溃', async () => {
  const unavailable = await renderDrawer(approvalInteraction({
    name: 'mystery_tool',
    display: { unavailable_reason: '该工具尚未登记展示字段', arguments_preview: '{}' },
  }))
  assert.match(unavailable, /该工具尚未登记展示字段/)

  // 真实未知工具投影没有 arguments_preview，回退 JSON 仍应展示原因且不崩溃。
  const unknownTool = await renderDrawer(approvalInteraction({
    name: 'mystery_tool',
    display: {
      version: 1,
      title: 'mystery_tool',
      wire_name: 'mystery_tool',
      format: 'text',
      truncated: false,
      unavailable_reason: '该工具尚未登记展示字段',
    },
  }))
  assert.match(unknownTool, /该工具尚未登记展示字段/)
  assert.match(unknownTool, /unavailable_reason/)

  const legacy = await renderDrawer(approvalInteraction({
    display: { kind: 'testcase', spec: { max_count: 80 } },
    legacy_shape: true,
  }))
  assert.match(legacy, /testcase/)
  assert.match(legacy, /max_count/)
  assert.equal(legacy.includes('参数预览过长'), false)

  const noDisplay = await renderDrawer(approvalInteraction({
    permission_tier: 'tier3',
    risk_level: 'code',
    display: undefined,
  }))
  assert.match(noDisplay, /档3 完全访问/)
  assert.equal(noDisplay.includes('approval-preview'), false)
})

test('受限占位与旧字段缺失仍渲染安全提示', async () => {
  const restricted = await renderDrawer(approvalInteraction({
    restricted: true,
    display: { arguments_preview: '{"command": "rm -rf /tmp/secret"}' },
  }))
  assert.match(restricted, /交互内容受权限限制/)
  assert.equal(restricted.includes('rm -rf /tmp/secret'), false)
  assert.equal(restricted.includes('允许一次'), false)
})

test('reducer 与快照恢复保留审批三字段和 display 预览', () => {
  const frame = {
    protocol_version: 2,
    type: 'approval.requested',
    durability: 'persistent',
    session_id: 's',
    cursor: 1,
    ts: '2026-12-16T00:00:00Z',
    correlation: { turn: 1, turn_id: 's:1', step: 1, attempt_id: 'a', call_id: 'c' },
    data: {
      interaction_id: 'i',
      nonce: 'nonce-memory-only',
      name: 'bash',
      permission_tier: 'tier2',
      risk_level: 'code',
      expires_at: 9999999999,
      display: {
        target: '',
        arguments_preview: '{\n  "command": "rm -rf /tmp/demo"\n}',
        truncated: false,
      },
    },
  }
  const state = createLoopState('s')
  assert.equal(applyFrame(state, frame), 'applied')
  const card = state.interactions.i
  assert.equal(card.permission_tier, 'tier2')
  assert.equal(card.risk_level, 'code')
  assert.equal(card.display.arguments_preview, frame.data.display.arguments_preview)
  const restored = restoreSnapshot('s', 1, { timeline: [frame] })
  assert.equal(restored.interactions.i.permission_tier, 'tier2')
  assert.equal(restored.interactions.i.risk_level, 'code')
  assert.equal(restored.interactions.i.display.target, '')
})
