import assert from 'node:assert/strict'
import test from 'node:test'
import { getModelLogoKey, getServiceLogoKey } from '../src/utils/providerLogo.ts'
import {
  findCcProviderPresetByBaseUrl,
  findCcProviderPresetByName,
  findProfilePlanPreset,
  findPresetVendor,
  getProfileVendor,
  getVendorProtocolPreset,
  PROFILE_PLAN_PRESETS,
  PROFILE_VENDORS,
  QWEN_MODEL_CATALOG,
} from '../src/utils/profileVendors.ts'
import { CC_PROVIDER_PRESETS } from '../src/utils/ccProviderPresets.ts'

test('新建供应商包含 New API 与 Ollama', () => {
  assert.deepEqual(PROFILE_VENDORS.map(v => v.key), ['zhipu', 'deepseek', 'qwen', 'moonshot', 'minimax', 'nvidia', 'volcengine', 'gemini', 'openai', 'anthropic', 'newapi', 'ollama'])
})

test('供应商协议矩阵保存各自官方 Base URL', () => {
  const bothProtocols = ['zhipu', 'deepseek', 'qwen', 'moonshot', 'minimax', 'nvidia', 'volcengine']
  for (const key of bothProtocols) {
    assert.ok(getVendorProtocolPreset(key, 'openai_chat'), `${key} 缺少 OpenAI 预设`)
    assert.ok(getVendorProtocolPreset(key, 'anthropic_messages'), `${key} 缺少 Anthropic 预设`)
  }
  assert.equal(getVendorProtocolPreset('deepseek', 'openai_chat').base_url, 'https://api.deepseek.com')
  assert.equal(getVendorProtocolPreset('deepseek', 'anthropic_messages').base_url, 'https://api.deepseek.com/anthropic')
  assert.equal(getVendorProtocolPreset('deepseek', 'anthropic_messages').model, 'deepseek-flash')
  assert.equal(getVendorProtocolPreset('qwen', 'anthropic_messages').base_url, 'https://dashscope.aliyuncs.com/apps/anthropic')
  assert.equal(getVendorProtocolPreset('moonshot', 'anthropic_messages').base_url, 'https://api.moonshot.cn/anthropic')
  assert.equal(getVendorProtocolPreset('minimax', 'anthropic_messages').base_url, 'https://api.minimax.cn/anthropic')
  assert.equal(getVendorProtocolPreset('volcengine', 'anthropic_messages').base_url, 'https://ark.cn-beijing.volces.com/api/coding')
  assert.equal(getVendorProtocolPreset('nvidia', 'anthropic_messages').base_url, '')
})

test('没有官方兼容层的供应商不伪造协议入口', () => {
  assert.equal(getVendorProtocolPreset('gemini', 'anthropic_messages'), undefined)
  assert.equal(getVendorProtocolPreset('openai', 'anthropic_messages'), undefined)
  assert.equal(getVendorProtocolPreset('anthropic', 'openai_chat'), undefined)
})

test('编辑时只按已登记协议地址恢复供应商', () => {
  assert.equal(findPresetVendor('https://api.deepseek.com/anthropic/v1/messages', 'anthropic_messages'), 'deepseek')
  assert.equal(findPresetVendor('https://internal.example/v1', 'openai_chat'), null)
})

test('模型品牌与托管供应商严格分离', () => {
  const hosted = { base_url: 'https://integrate.api.nvidia.com/v1', provider: 'nvidia' }
  assert.equal(getModelLogoKey('z-ai/glm-4.7'), 'zhipu')
  assert.equal(getModelLogoKey('moonshotai/kimi-k2.5'), 'moonshot')
  assert.equal(getServiceLogoKey(hosted), 'nvidia')
  assert.equal(getProfileVendor(hosted), 'nvidia')
  assert.equal(getServiceLogoKey({ base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', name: 'MaaS DeepSeek' }), 'qwen')
  assert.equal(getModelLogoKey('deepseek-v4-flash-0731'), 'deepseek')
})

test('供应商图标不受 OpenAI 兼容适配器和模型名称干扰', () => {
  const siliconFlow = {
    base_url: 'https://api.siliconflow.cn/v1',
    name: '硅基流动上的 DeepSeek',
    provider: 'openai',
  }
  assert.equal(getServiceLogoKey(siliconFlow), 'siliconflow')
  assert.equal(getProfileVendor(siliconFlow), 'siliconflow')
  assert.equal(getModelLogoKey('deepseek-v4-flash'), 'deepseek')
  assert.equal(getServiceLogoKey({ base_url: 'https://internal.example/v1', provider: 'qwen' }), 'qwen')
})

test('路径型模型 ID 仍按品牌显示，未知模型稳定兜底', () => {
  assert.equal(getModelLogoKey('openrouter/deepseek/deepseek-r1'), 'deepseek')
  assert.equal(getModelLogoKey('Qwen/Qwen3.5-Plus'), 'qwen')
  assert.equal(getModelLogoKey('unknown-private-model'), 'custom')
})


test('Responses 和自建服务预设不会伪造公网端点或模型', () => {
  assert.equal(getVendorProtocolPreset('openai', 'openai_responses').base_url, 'https://api.openai.com/v1')
  assert.equal(getVendorProtocolPreset('newapi', 'openai_responses').base_url, '')
  assert.equal(getVendorProtocolPreset('ollama', 'openai_chat').api_key, 'ollama')
  assert.equal(getVendorProtocolPreset('ollama', 'openai_responses').model, '')
  assert.equal(getServiceLogoKey({base_url: 'https://gateway.example/v1', name: 'New API (gpt-5.4)'}), 'newapi')
  assert.equal(findPresetVendor('https://gateway.example/v1', 'openai_chat', 'New API (gpt-5.4)'), 'newapi')
  assert.equal(findPresetVendor('http://private.example:8080/v1', 'openai_chat', 'Ollama (qwen3:8b)'), 'ollama')
})


test('New API 档改名后仍按已保存模板恢复供应商和品牌', () => {
  for (const id of ['newapi-chat-effort-v1', 'newapi-responses-effort-v1', 'newapi-messages-effort-v1', 'newapi-no-reasoning-v1']) {
    const profile = { base_url: 'https://private.example/v1', name: '研发主模型', provider: 'anthropic', reasoning_template_id: id }
    assert.equal(getProfileVendor(profile), 'newapi')
    assert.equal(getServiceLogoKey(profile), 'newapi')
    assert.equal(findPresetVendor(profile.base_url, 'openai_chat', profile.name, id), 'newapi')
  }
})

test('千问与 QwenCloud 套餐级预设覆盖按量、Coding 与 Token Plan', () => {
  assert.deepEqual(
    PROFILE_PLAN_PRESETS.map(plan => plan.id),
    [
      'qwen-cn-payg',
      'qwen-cn-coding',
      'qwen-cn-token-plan',
      'qwencloud-payg',
      'qwencloud-coding',
      'qwencloud-token-plan',
    ],
  )
  const cnToken = findProfilePlanPreset('https://token-plan.maas.qianwenaiapi.com/apps/anthropic', 'anthropic_messages')
  assert.equal(cnToken?.id, 'qwen-cn-token-plan')
  assert.equal(cnToken?.protocols.anthropic_messages?.model, 'qwen3.8-max')
  assert.equal(cnToken?.protocols.anthropic_messages?.models_url, undefined)
  // 兼容域名也必须命中同一套餐与模型元数据。
  assert.equal(
    findProfilePlanPreset('https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1', 'openai_chat')?.id,
    'qwen-cn-token-plan',
  )
  assert.equal(
    findProfilePlanPreset('https://coding-intl.dashscope.aliyuncs.com/v1', 'openai_chat')?.id,
    'qwencloud-coding',
  )
  assert.equal(findPresetVendor('https://token-plan.maas.qianwenaiapi.com/apps/anthropic', 'anthropic_messages'), 'qwen')
  assert.equal(findPresetVendor('https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1', 'openai_chat'), 'qwen')
  assert.equal(getServiceLogoKey({ base_url: 'https://token-plan.maas.qwencloudapi.com/apps/anthropic' }), 'qwen')
})

test('千问预设记录已核对的模型窗口、思考档位与非对话用途', () => {
  const max = QWEN_MODEL_CATALOG['qwen3.8-max']
  assert.equal(max.context_window, 983616)
  assert.deepEqual(max.reasoning_levels, ['low', 'medium', 'xhigh'])
  assert.equal(max.default_reasoning_level, 'xhigh')
  assert.equal(max.supports_parallel_tool_calls, false)
  assert.equal(QWEN_MODEL_CATALOG['qwen3.8-27b'].input_modalities?.includes('image'), true)
  assert.equal(QWEN_MODEL_CATALOG['qwen-image-2.0'].kind, 'image')
  assert.equal(QWEN_MODEL_CATALOG['wan3.0-video'].kind, 'video')
  assert.equal(QWEN_MODEL_CATALOG['qwen-audio-3.0-tts-plus'].kind, 'audio')
})

test('导入 cc-switch 顶层供应商预设并覆盖主流与长尾入口', () => {
  assert.equal(CC_PROVIDER_PRESETS.length, 176)
  assert.equal(CC_PROVIDER_PRESETS.filter(preset => Object.keys(preset.protocols).length > 0).length, 164)
  assert.equal(CC_PROVIDER_PRESETS.filter(preset => !preset.unsupported_reason).length, 160)
  for (const name of [
    'Kimi', 'DeepSeek', 'QwenCloud Token Plan', 'OpenRouter', 'Together AI', 'Nous Research',
    'SiliconFlow', 'Groq', 'Mistral AI', 'Tencent Token Plan', 'Baidu Qianfan Token Plan',
    'StepFun Step Plan', 'Nebius Token Factory', 'AWS Bedrock', 'Google Official', 'NewAPI',
  ]) {
    assert.ok(CC_PROVIDER_PRESETS.some(preset => preset.name === name), `缺少 cc-switch 预设：${name}`)
  }
  // 归一化会剔除推广/返利参数，不能把 cc-switch 的赞助链接带进平台。
  for (const preset of CC_PROVIDER_PRESETS) {
    for (const url of [preset.website_url, preset.api_key_url, ...(preset.endpoint_candidates || [])]) {
      if (!url) continue
      assert.equal(/[?&](?:aff|utm_|track_id)/i.test(url), false, `预设含有推广参数：${preset.name} ${url}`)
    }
  }
})

test('cc-switch 归一化预设参与 URL 识别、Logo 推断和协议填充', () => {
  const together = findCcProviderPresetByBaseUrl('https://api.together.xyz/v1', 'openai_chat')
  assert.equal(together?.name, 'Together AI')
  assert.equal(together?.protocols.openai_chat?.model, 'Qwen/Qwen3.7-Max')
  assert.equal(findCcProviderPresetByName('OpenRouter (聚合)')?.name, 'OpenRouter')
  assert.equal(findPresetVendor('https://api.together.xyz/v1', 'openai_chat'), 'together')
  assert.equal(getServiceLogoKey({ base_url: 'https://api.together.xyz/v1' }), 'together')
  assert.equal(getProfileVendor({ base_url: 'https://api.together.xyz/v1' }), 'together')
  assert.equal(findCcProviderPresetByName('Together AI')?.vendor, 'together')
  // 同源多协议的 cc-switch 预设可提供不同入口，仍按当前协议取对应 Base URL。
  const deepseek = findCcProviderPresetByBaseUrl('https://api.deepseek.com/anthropic', 'anthropic_messages')
  assert.equal(deepseek?.name, 'DeepSeek')
  assert.equal(deepseek?.protocols.openai_chat?.base_url, 'https://api.deepseek.com/v1')
})
