import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const SCHEMA = readFileSync(new URL('../../backend/api/app/schemas/agent.py', import.meta.url), 'utf8')
const TYPES = readFileSync(new URL('../src/api/types.ts', import.meta.url), 'utf8')

/** 读取 Pydantic v2 类中声明在类体顶层的字段名；只用于轻量漂移仲裁，不替代完整 OpenAPI 生成。 */
function backendFields(className) {
  const start = SCHEMA.indexOf(`class ${className}(ApiModel):`)
  assert.notEqual(start, -1, `后端缺少契约类 ${className}`)
  const rest = SCHEMA.slice(start)
  const nextClass = rest.slice(1).search(/^class [A-Za-z_][A-Za-z0-9_]*\(ApiModel\):/m)
  const block = nextClass === -1 ? rest : rest.slice(0, nextClass + 1)
  return [...block.matchAll(/^ {4}([a-z_][a-z0-9_]*)\s*:/gm)].map(match => match[1])
}

/** 读取前端接口顶层字段；可选标记不改变字段名，单独由类型检查约束。 */
function frontendFields(interfaceName) {
  const match = TYPES.match(new RegExp(`export interface ${interfaceName} \\{([\\s\\S]*?)\\n\\}`))
  assert.ok(match, `前端缺少接口 ${interfaceName}`)
  return [...match[1].matchAll(/^ {2}([a-z_][a-z0-9_]*)\??\s*:/gm)].map(item => item[1])
}

const pairs = [
  ['RequirementChangeFieldOut', 'RequirementChangeField'],
  ['RequirementChangeItemOut', 'RequirementChangeItem'],
  ['RequirementDiffOut', 'RequirementDiff'],
  ['RequirementImpactCaseOut', 'RequirementImpactCase'],
  ['RequirementImpactSetOut', 'RequirementImpactSet'],
  ['RequirementImpactOut', 'RequirementImpact'],
]

test('需求变更契约：Pydantic 响应字段与前端手写类型保持同名字段集合', () => {
  for (const [backendName, frontendName] of pairs) {
    assert.deepEqual(
      [...backendFields(backendName)].sort(),
      [...frontendFields(frontendName)].sort(),
      `${backendName} 与 ${frontendName} 字段漂移`,
    )
  }
})
