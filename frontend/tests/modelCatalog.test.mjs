import assert from 'node:assert/strict'
import test from 'node:test'
import {
  formatContextWindow,
  isNonChatModelSpec,
  normalizeCatalogModelId,
  normalizeModelEndpoint,
  presetFormDefaults,
  resolvePresetModelSpec,
} from '../src/utils/modelCatalog.ts'
import { PROFILE_MODEL_SOURCES, QWEN_MODEL_CATALOG } from '../src/utils/profileVendors.ts'

test('模型入口归一化去掉版本段与请求路径但保留套餐路径差异', () => {
  assert.equal(
    normalizeModelEndpoint('https://API.example.com/v1/chat/completions'),
    normalizeModelEndpoint('https://api.example.com/v1'),
  )
  assert.equal(normalizeModelEndpoint('https://api.z.ai/api/paas/v4'), 'api.z.ai/api/paas')
  assert.equal(normalizeModelEndpoint('https://api.z.ai/api/coding/paas/v4'), 'api.z.ai/api/coding/paas')
  assert.equal(
    normalizeModelEndpoint('https://gateway.example/apps/anthropic'),
    'gateway.example/apps/anthropic',
  )
  assert.equal(normalizeModelEndpoint(''), null)
  assert.equal(normalizeModelEndpoint('not a url'), null)
})

test('模型 ID 查找键忽略命名空间、变体与方括号参数', () => {
  assert.equal(normalizeCatalogModelId('Qwen/Qwen3.8-Max'), 'qwen3.8-max')
  assert.equal(normalizeCatalogModelId('qwen3.8-max[1m]'), 'qwen3.8-max')
  assert.equal(normalizeCatalogModelId('grok-4.6[effort=High]'), 'grok-4.6')
  assert.equal(normalizeCatalogModelId('llama3:latest'), 'llama3')
})

test('按当前入口和协议解析预设模型元数据，不跨套餐或协议混用', () => {
  const spec = resolvePresetModelSpec(
    'qwen3.8-max',
    'https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic/v1/messages',
    'anthropic_messages',
    PROFILE_MODEL_SOURCES,
  )
  assert.equal(spec?.context_window, 983616)
  assert.equal(spec?.default_reasoning_level, 'xhigh')
  // 同一入口但协议不匹配时不能套用 Anthropic 入口下的目录。
  assert.equal(
    resolvePresetModelSpec(
      'qwen3.8-max',
      'https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic',
      'openai_chat',
      PROFILE_MODEL_SOURCES,
    ),
    undefined,
  )
  // 未登记的模型保持未知，不按名前缀猜元数据。
  assert.equal(
    resolvePresetModelSpec(
      'some-future-model',
      'https://token-plan.maas.qianwenaiapi.com/apps/anthropic',
      'anthropic_messages',
      PROFILE_MODEL_SOURCES,
    ),
    undefined,
  )
})

test('带命名空间与参数的模型 ID 仍能命中预设目录', () => {
  const spec = resolvePresetModelSpec(
    'Qwen/Qwen3.8-Max[1m]',
    'https://dashscope.aliyuncs.com/compatible-mode/v1',
    'openai_chat',
    PROFILE_MODEL_SOURCES,
  )
  assert.equal(spec?.display_name, 'Qwen3.8 Max')
})

test('预设补全只返回 schema 合法数值，非对话模型可识别', () => {
  assert.deepEqual(
    presetFormDefaults({
      ...QWEN_MODEL_CATALOG['qwen3.8-max'],
      max_output_tokens: 128,
    }),
    { context_window: 983616 },
  )
  assert.deepEqual(
    presetFormDefaults({ context_window: 999, max_output_tokens: 65536 }),
    { max_output_tokens: 65536 },
  )
  assert.deepEqual(presetFormDefaults(undefined), {})
  assert.equal(isNonChatModelSpec(QWEN_MODEL_CATALOG['qwen-image-2.0']), true)
  assert.equal(isNonChatModelSpec(QWEN_MODEL_CATALOG['qwen3.8-max']), false)
  assert.equal(isNonChatModelSpec(undefined), false)
})

test('上下文窗口按 1024 或 1000 进位格式化', () => {
  assert.equal(formatContextWindow(262144), '256K')
  assert.equal(formatContextWindow(1000000), '1M')
  assert.equal(formatContextWindow(983616), '984K')
  assert.equal(formatContextWindow(131072), '128K')
  assert.equal(formatContextWindow(512), '512')
})
