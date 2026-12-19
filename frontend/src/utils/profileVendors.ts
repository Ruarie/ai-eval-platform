import type { ProtocolType } from '../api/types'
import { getServiceLogoKey, type ProviderLogoKey } from './providerLogo.ts'
import type { ModelCatalogSource, VendorModelSpec } from './modelCatalog.ts'
import { CC_PROVIDER_PRESETS, type CcProviderPreset } from './ccProviderPresets.ts'

/** 单个供应商在指定协议下的官方快速填充配置。 */
export interface VendorProtocolPreset {
  base_url: string
  model: string
  note?: string
  /** 无认证本地服务使用 SDK 所需的占位 Key；不会替换已有密钥。 */
  api_key?: string
  /** 目录地址不在常规路径时使用的同源精确覆盖地址。 */
  models_url?: string
  /** 同一入口的兼容域名，仅用于预设识别与元数据查找，不改变实际请求地址。 */
  endpoint_aliases?: string[]
  /** 该入口人工核对过的模型元数据，供选择器展示与表单空字段补全。 */
  model_catalog?: Record<string, VendorModelSpec>
}

/** 供应商与协议是二维能力；不能用一个 URL 同时拼接两种协议路径。 */
export interface ProfileVendor {
  key: ProviderLogoKey
  name: string
  default_protocol: ProtocolType
  context_window: number
  protocols: Partial<Record<ProtocolType, VendorProtocolPreset>>
}

/** 套餐级预设；同一供应商按按量、Coding Plan、Token Plan 与地域拆分。 */
export interface ProfilePlanPreset {
  id: string
  vendor: ProviderLogoKey
  name: string
  plan: 'payg' | 'coding' | 'token_plan'
  region: 'cn' | 'intl'
  website_url?: string
  api_key_url?: string
  protocols: Partial<Record<ProtocolType, VendorProtocolPreset>>
}

function chatModel(displayName: string, extra: Partial<VendorModelSpec> = {}): VendorModelSpec {
  return { display_name: displayName, kind: 'chat', ...extra }
}

function nonChatModel(displayName: string, kind: NonNullable<VendorModelSpec['kind']>): VendorModelSpec {
  return { display_name: displayName, kind }
}

/**
 * 阿里云百炼 / 千问AI平台 / QwenCloud 已核对的模型元数据。
 *
 * 上下文窗口、思考档位与多模态信息来自 cc-switch 预设中记录的官方模型目录
 * （2026-12-19 核对）；未知型号只标记用途或保持未知，不按型号名前缀猜窗口。
 */
export const QWEN_MODEL_CATALOG: Record<string, VendorModelSpec> = {
  'qwen3.8-max': chatModel('Qwen3.8 Max', {
    context_window: 983616,
    reasoning: true,
    reasoning_levels: ['low', 'medium', 'xhigh'],
    default_reasoning_level: 'xhigh',
    input_modalities: ['text'],
    output_modalities: ['text'],
    supports_parallel_tool_calls: false,
  }),
  'qwen3.8-flash': chatModel('Qwen3.8 Flash', {
    context_window: 983616,
    reasoning: true,
    reasoning_levels: ['low', 'medium', 'xhigh'],
    default_reasoning_level: 'xhigh',
    input_modalities: ['text'],
    output_modalities: ['text'],
    supports_parallel_tool_calls: false,
  }),
  'qwen3.8-2.4t-a95b': chatModel('Qwen3.8 2.4T A95B', {
    context_window: 983616,
    reasoning: true,
    reasoning_levels: ['low', 'medium', 'xhigh'],
    default_reasoning_level: 'xhigh',
    input_modalities: ['text'],
    output_modalities: ['text'],
    supports_parallel_tool_calls: false,
  }),
  'qwen3.8-27b': chatModel('Qwen3.8 27B', {
    context_window: 983616,
    reasoning: true,
    reasoning_levels: ['low', 'medium', 'xhigh'],
    default_reasoning_level: 'xhigh',
    input_modalities: ['text', 'image'],
    output_modalities: ['text'],
    supports_parallel_tool_calls: false,
  }),
  'qwen3.7-max': chatModel('Qwen3.7 Max', {
    context_window: 1000000,
    input_modalities: ['text'],
    output_modalities: ['text'],
  }),
  'qwen3.7-plus': chatModel('Qwen3.7 Plus', { context_window: 1000000 }),
  'qwen3.6-plus': chatModel('Qwen3.6 Plus', { context_window: 1000000 }),
  'qwen3.6-flash': chatModel('Qwen3.6 Flash'),
  'qwen3-coder-plus': chatModel('Qwen3 Coder Plus', {
    context_window: 131072,
    input_modalities: ['text'],
    output_modalities: ['text'],
  }),
  'qwen4-max': chatModel('Qwen4 Max'),
  'qwen4-max-preview': chatModel('Qwen4 Max Preview'),
  auto: chatModel('Auto', { note: '由平台自动路由到可用模型。' }),
  'glm-5': chatModel('GLM-5'),
  'glm-5.1': chatModel('GLM-5.1'),
  'glm-5.2': chatModel('GLM-5.2'),
  'glm-5.3': chatModel('GLM-5.3'),
  'glm-5.4': chatModel('GLM-5.4'),
  'MiniMax-M2.5': chatModel('MiniMax M2.5'),
  'kimi-k2.5': chatModel('Kimi K2.5'),
  'kimi-k2.6': chatModel('Kimi K2.6'),
  'kimi-k2.7-code': chatModel('Kimi K2.7 Code'),
  'kimi-k3.1-pro': chatModel('Kimi K3.1 Pro'),
  'deepseek-v4-pro': chatModel('DeepSeek V4 Pro'),
  'deepseek-v4-pro-0813': chatModel('DeepSeek V4 Pro 0813'),
  'deepseek-v4-flash-0731': chatModel('DeepSeek V4 Flash 0731'),
  'deepseek-v4.1-flash': chatModel('DeepSeek V4.1 Flash'),
  'deepseek-v4.1-flash-1017': chatModel('DeepSeek V4.1 Flash 1017'),
  'deepseek-v4.1-flash-1214': chatModel('DeepSeek V4.1 Flash 1214'),
  'qwen-image-2.0': nonChatModel('Qwen Image 2.0', 'image'),
  'qwen-image-2.0-pro': nonChatModel('Qwen Image 2.0 Pro', 'image'),
  'qwen-image-3.0-pro': nonChatModel('Qwen Image 3.0 Pro', 'image'),
  'wan2.7-image': nonChatModel('Wan 2.7 Image', 'image'),
  'wan2.7-image-pro': nonChatModel('Wan 2.7 Image Pro', 'image'),
  'wan3.0-video': nonChatModel('Wan 3.0 Video', 'video'),
  happywan: nonChatModel('HappyWan', 'video'),
  'qwen-audio-3.0-tts-plus': nonChatModel('Qwen Audio 3.0 TTS Plus', 'audio'),
  'qwen-audio-3.0-asr-flash': nonChatModel('Qwen Audio 3.0 ASR Flash', 'audio'),
  'qwen-audio-3.0-realtime-plus': nonChatModel('Qwen Audio 3.0 Realtime Plus', 'audio'),
}

function qwenProtocol(
  baseUrl: string,
  model: string,
  extra: Partial<VendorProtocolPreset> = {},
): VendorProtocolPreset {
  return { base_url: baseUrl, model, model_catalog: QWEN_MODEL_CATALOG, ...extra }
}

/** 新建入口的供应商；真实模型可通过 /models 获取，旧协议档仍可编辑。 */
export const PROFILE_VENDORS: ProfileVendor[] = [
  {
    key: 'zhipu', name: 'GLM · 智谱', default_protocol: 'openai_chat', context_window: 200000,
    protocols: {
      openai_chat: { base_url: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-5.3' },
      anthropic_messages: { base_url: 'https://open.bigmodel.cn/api/anthropic', model: 'glm-5.3' },
    },
  },
  {
    key: 'deepseek', name: 'DeepSeek', default_protocol: 'openai_chat', context_window: 1000000,
    protocols: {
      openai_chat: { base_url: 'https://api.deepseek.com', model: 'deepseek-flash' },
      anthropic_messages: { base_url: 'https://api.deepseek.com/anthropic', model: 'deepseek-flash' },
    },
  },
  {
    key: 'qwen', name: '阿里百炼', default_protocol: 'openai_chat', context_window: 128000,
    protocols: {
      openai_chat: {
        base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus',
        model_catalog: QWEN_MODEL_CATALOG,
        note: '华北 2（北京）按量付费共享域名；API Key 必须与地域及计费方案一致。',
      },
      anthropic_messages: {
        base_url: 'https://dashscope.aliyuncs.com/apps/anthropic', model: 'qwen-plus',
        model_catalog: QWEN_MODEL_CATALOG,
        note: '华北 2（北京）按量付费共享域名；API Key 必须与地域及计费方案一致。',
      },
    },
  },
  {
    key: 'moonshot', name: 'Kimi · 月之暗面', default_protocol: 'openai_chat', context_window: 256000,
    protocols: {
      openai_chat: { base_url: 'https://api.moonshot.cn/v1', model: 'kimi-k2.5' },
      anthropic_messages: { base_url: 'https://api.moonshot.cn/anthropic', model: 'kimi-k3' },
    },
  },
  {
    key: 'minimax', name: 'MiniMax', default_protocol: 'anthropic_messages', context_window: 204800,
    protocols: {
      openai_chat: { base_url: 'https://api.minimax.cn/v1', model: 'MiniMax-M3' },
      anthropic_messages: { base_url: 'https://api.minimax.cn/anthropic', model: 'MiniMax-M3' },
    },
  },
  {
    key: 'nvidia', name: 'NVIDIA NIM', default_protocol: 'openai_chat', context_window: 1000000,
    protocols: {
      openai_chat: { base_url: 'https://integrate.api.nvidia.com/v1', model: 'nvidia/nemotron-3-super-120b-a12b' },
      anthropic_messages: {
        base_url: '', model: 'nvidia/nemotron-3-super-120b-a12b',
        note: 'NIM 2.x 在部署地址提供 /v1/messages，但没有统一公网 Base URL；请填写实际 NIM 地址，扩展思考能力以真实探测为准。',
      },
    },
  },
  {
    key: 'volcengine', name: '火山引擎', default_protocol: 'openai_chat', context_window: 256000,
    protocols: {
      openai_chat: { base_url: 'https://ark.cn-beijing.volces.com/api/v3', model: 'doubao-seed-1-8-251228' },
      anthropic_messages: {
        base_url: 'https://ark.cn-beijing.volces.com/api/coding', model: 'ark-code-latest',
        note: 'Anthropic 兼容入口仅用于方舟 Coding Plan，必须使用对应套餐的 API Key。',
      },
    },
  },
  {
    key: 'gemini', name: 'Google Gemini', default_protocol: 'openai_chat', context_window: 1048576,
    protocols: {
      openai_chat: { base_url: 'https://generativelanguage.googleapis.com/v1beta/openai/', model: 'gemini-2.5-flash' },
    },
  },
  {
    key: 'openai', name: 'OpenAI', default_protocol: 'openai_chat', context_window: 1050000,
    protocols: {
      openai_chat: { base_url: 'https://api.openai.com/v1', model: 'gpt-5.4' },
      openai_responses: { base_url: 'https://api.openai.com/v1', model: 'gpt-5.4' },
    },
  },
  {
    key: 'anthropic', name: 'Anthropic', default_protocol: 'anthropic_messages', context_window: 200000,
    protocols: {
      anthropic_messages: { base_url: 'https://api.anthropic.com', model: 'claude-sonnet-4-6' },
    },
  },
  {
    key: 'newapi', name: 'New API', default_protocol: 'openai_chat', context_window: 128000,
    protocols: {
      openai_chat: { base_url: '', model: '', note: '填写你的 New API 网关地址和模型 ID；协议支持由上游通道决定。' },
      openai_responses: { base_url: '', model: '', note: '填写你的 New API 网关地址；Responses 能力以通道配置和真实验证为准。' },
      anthropic_messages: { base_url: '', model: '', note: '填写你的 New API 网关地址；Messages 能力以通道配置和真实验证为准。' },
    },
  },
  {
    key: 'ollama', name: 'Ollama', default_protocol: 'openai_chat', context_window: 32768,
    protocols: {
      openai_chat: { base_url: 'http://localhost:11434/v1', model: '', api_key: 'ollama', note: '请改为 API/Worker 可访问的地址；容器内 localhost 指容器自身。无认证服务可用占位 Key ollama，认证代理须填写真实 Key。上下文应与已部署模型一致。' },
      openai_responses: { base_url: 'http://localhost:11434/v1', model: '', api_key: 'ollama', note: '需要 Ollama 0.13.3+；使用无状态 Responses。请填写 API/Worker 可访问的地址和已部署模型；认证代理须填写真实 Key。' },
    },
  },
]

/**
 * 千问AI平台与 QwenCloud 的套餐级入口。
 *
 * 不同套餐与地域的 Base URL、Key 体系互不通用；这里只作为识别与元数据来源，
 * 不恢复已下线的供应商选择入口，也不自动替换用户填写的连接信息。
 */
export const PROFILE_PLAN_PRESETS: ProfilePlanPreset[] = [
  {
    id: 'qwen-cn-payg',
    vendor: 'qwen',
    name: '千问AI平台 · 按量付费',
    plan: 'payg',
    region: 'cn',
    website_url: 'https://platform.qianwenai.com/',
    api_key_url: 'https://platform.qianwenai.com/home/api-keys',
    protocols: {
      openai_chat: qwenProtocol(
        'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'qwen3.8-max',
        { endpoint_aliases: ['https://maas.qianwenaiapi.com/compatible-mode/v1'] },
      ),
      openai_responses: qwenProtocol(
        'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'qwen3.8-max',
        {
          endpoint_aliases: ['https://maas.qianwenaiapi.com/compatible-mode/v1'],
          note: '兼容模式同一 Base URL 原生提供 OpenAI Responses。',
        },
      ),
      anthropic_messages: qwenProtocol(
        'https://dashscope.aliyuncs.com/apps/anthropic',
        'qwen3.8-max',
        { endpoint_aliases: ['https://maas.qianwenaiapi.com/apps/anthropic'] },
      ),
    },
  },
  {
    id: 'qwen-cn-coding',
    vendor: 'qwen',
    name: '千问AI平台 · Coding Plan',
    plan: 'coding',
    region: 'cn',
    website_url: 'https://bailian.console.aliyun.com',
    protocols: {
      anthropic_messages: qwenProtocol(
        'https://coding.dashscope.aliyuncs.com/apps/anthropic',
        'qwen3.7-plus',
      ),
    },
  },
  {
    id: 'qwen-cn-token-plan',
    vendor: 'qwen',
    name: '千问AI平台 · Token Plan',
    plan: 'token_plan',
    region: 'cn',
    website_url: 'https://platform.qianwenai.com/pricing/token-plan',
    api_key_url: 'https://platform.qianwenai.com/home/api-keys',
    protocols: {
      openai_chat: qwenProtocol(
        'https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1',
        'qwen3.8-max',
        { endpoint_aliases: ['https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'] },
      ),
      openai_responses: qwenProtocol(
        'https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1',
        'qwen3.8-max',
        {
          endpoint_aliases: ['https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'],
          note: '兼容模式同一 Base URL 原生提供 OpenAI Responses。',
        },
      ),
      anthropic_messages: qwenProtocol(
        'https://token-plan.maas.qianwenaiapi.com/apps/anthropic',
        'qwen3.8-max',
        { endpoint_aliases: ['https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic'] },
      ),
    },
  },
  {
    id: 'qwencloud-payg',
    vendor: 'qwen',
    name: 'QwenCloud · 按量付费',
    plan: 'payg',
    region: 'intl',
    website_url: 'https://home.qwencloud.com/',
    api_key_url: 'https://home.qwencloud.com/api-keys',
    protocols: {
      openai_chat: qwenProtocol(
        'https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1',
        'qwen3.8-max',
        { endpoint_aliases: ['https://dashscope-intl.aliyuncs.com/compatible-mode/v1'] },
      ),
      openai_responses: qwenProtocol(
        'https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1',
        'qwen3.8-max',
        {
          endpoint_aliases: ['https://dashscope-intl.aliyuncs.com/compatible-mode/v1'],
          note: '兼容模式同一 Base URL 原生提供 OpenAI Responses。',
        },
      ),
      anthropic_messages: qwenProtocol(
        'https://ap-southeast-1.maas.qwencloudapi.com/apps/anthropic',
        'qwen3.8-max',
        { endpoint_aliases: ['https://dashscope-intl.aliyuncs.com/apps/anthropic'] },
      ),
    },
  },
  {
    id: 'qwencloud-coding',
    vendor: 'qwen',
    name: 'QwenCloud · Coding Plan',
    plan: 'coding',
    region: 'intl',
    website_url: 'https://www.qwencloud.com',
    api_key_url: 'https://home.qwencloud.com/api-keys',
    protocols: {
      openai_chat: qwenProtocol(
        'https://coding-intl.dashscope.aliyuncs.com/v1',
        'qwen3.7-plus',
      ),
      anthropic_messages: qwenProtocol(
        'https://coding-intl.dashscope.aliyuncs.com/apps/anthropic',
        'qwen3.7-plus',
      ),
    },
  },
  {
    id: 'qwencloud-token-plan',
    vendor: 'qwen',
    name: 'QwenCloud · Token Plan',
    plan: 'token_plan',
    region: 'intl',
    website_url: 'https://www.qwencloud.com/pricing/token-plan',
    api_key_url: 'https://home.qwencloud.com/api-keys',
    protocols: {
      openai_chat: qwenProtocol(
        'https://token-plan.maas.qwencloudapi.com/compatible-mode/v1',
        'qwen3.8-max',
        { endpoint_aliases: ['https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1'] },
      ),
      openai_responses: qwenProtocol(
        'https://token-plan.maas.qwencloudapi.com/compatible-mode/v1',
        'qwen3.8-max',
        {
          endpoint_aliases: ['https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1'],
          note: '兼容模式同一 Base URL 原生提供 OpenAI Responses。',
        },
      ),
      anthropic_messages: qwenProtocol(
        'https://token-plan.maas.qwencloudapi.com/apps/anthropic',
        'qwen3.8-max',
        { endpoint_aliases: ['https://token-plan.ap-southeast-1.maas.aliyuncs.com/apps/anthropic'] },
      ),
    },
  },
]

function matchesPresetBase(preset: VendorProtocolPreset, normalized: string): boolean {
  if (!normalized) return false
  return [preset.base_url, ...(preset.endpoint_aliases || [])].some((candidate) => {
    const expected = (candidate || '').trim().replace(/\/+$/, '').toLowerCase()
    return Boolean(expected) && (normalized === expected || normalized.startsWith(`${expected}/`))
  })
}

/** 按供应商和协议读取官方预设；未登记表示快速填充不宣称支持该组合。 */
export function getVendorProtocolPreset(vendorKey: string | null, protocol: ProtocolType): VendorProtocolPreset | undefined {
  return PROFILE_VENDORS.find(vendor => vendor.key === vendorKey)?.protocols[protocol]
}

/** 按 Base URL 与协议匹配套餐级预设（含兼容域名别名）。 */
export function findProfilePlanPreset(baseUrl: string | undefined, protocol: ProtocolType): ProfilePlanPreset | null {
  const normalized = (baseUrl || '').trim().replace(/\/+$/, '').toLowerCase()
  if (!normalized) return null
  return PROFILE_PLAN_PRESETS.find((plan) => {
    const preset = plan.protocols[protocol]
    return Boolean(preset && matchesPresetBase(preset, normalized))
  }) || null
}

/** 按 Base URL 与协议查找登记的入口预设（含套餐与兼容域名别名）。 */
export function findProtocolPresetByUrl(baseUrl: string | undefined, protocol: ProtocolType): VendorProtocolPreset | undefined {
  const normalized = (baseUrl || '').trim().replace(/\/+$/, '').toLowerCase()
  if (!normalized) return undefined
  for (const plan of PROFILE_PLAN_PRESETS) {
    const preset = plan.protocols[protocol]
    if (preset && matchesPresetBase(preset, normalized)) return preset
  }
  for (const vendor of PROFILE_VENDORS) {
    const preset = vendor.protocols[protocol]
    if (preset && matchesPresetBase(preset, normalized)) return preset
  }
  const ccPreset = findCcProviderPresetByBaseUrl(baseUrl, protocol)
  if (ccPreset) {
    const selected = ccPreset.protocols[protocol]
    if (selected) {
      return {
        base_url: selected.base_url,
        model: selected.model,
        endpoint_aliases: ccPreset.endpoint_candidates,
      }
    }
  }
  return undefined
}

function ccPresetMatchesBase(preset: CcProviderPreset, protocol: ProtocolType | undefined, normalized: string): boolean {
  const protocols = protocol ? [protocol] : (['openai_chat', 'openai_responses', 'anthropic_messages'] as ProtocolType[])
  for (const candidateProtocol of protocols) {
    const selected = preset.protocols[candidateProtocol]
    if (!selected) continue
    const candidates = [selected.base_url, ...(preset.endpoint_candidates || [])]
    if (candidates.some((candidate) => {
      const expected = (candidate || '').trim().replace(/\/+$/, '').toLowerCase()
      return Boolean(expected) && (normalized === expected || normalized.startsWith(`${expected}/`))
    })) return true
  }
  return false
}

/** 在 cc-switch 归一化预设中按 Base URL 查找；同 URL 多个协议时可按协议收窄。 */
export function findCcProviderPresetByBaseUrl(
  baseUrl: string | undefined,
  protocol?: ProtocolType,
): CcProviderPreset | undefined {
  const normalized = (baseUrl || '').trim().replace(/\/+$/, '').toLowerCase()
  if (!normalized) return undefined
  return CC_PROVIDER_PRESETS.find((preset) => ccPresetMatchesBase(preset, protocol, normalized))
}

/** 按预设名称或别名恢复供应商图标，匹配不到返回 undefined。 */
export function findCcProviderPresetByName(name: string | undefined): CcProviderPreset | undefined {
  const normalized = (name || '').trim().toLowerCase()
  if (!normalized) return undefined
  return CC_PROVIDER_PRESETS.find((preset) => {
    const expected = preset.name.trim().toLowerCase()
    return normalized === expected || normalized.startsWith(`${expected} (`)
  })
}

/** 优先按显式网关模板恢复供应商，再匹配官方预设地址或自建服务名称。 */
export function findPresetVendor(baseUrl: string | undefined, protocol: ProtocolType, name?: string, reasoningTemplateId?: string | null): ProviderLogoKey | null {
  if (reasoningTemplateId?.startsWith('newapi-')) return 'newapi'
  const normalized = (baseUrl || '').trim().replace(/\/+$/, '').toLowerCase()
  if (!normalized) return null
  const plan = PROFILE_PLAN_PRESETS.find((candidate) => {
    const preset = candidate.protocols[protocol]
    return Boolean(preset && matchesPresetBase(preset, normalized))
  })
  if (plan) return plan.vendor
  const matched = PROFILE_VENDORS.find((vendor) => {
    const preset = vendor.protocols[protocol]
    return Boolean(preset && matchesPresetBase(preset, normalized))
  })
  if (matched) return matched.key
  const ccPreset = findCcProviderPresetByBaseUrl(baseUrl, protocol)
  if (ccPreset) return ccPreset.vendor
  // 自建服务没有固定域名，按现有协议档名称恢复显式供应商，保留其模板选择。
  const service = getServiceLogoKey({ base_url: baseUrl, name })
  return service === 'newapi' || service === 'ollama' ? service : null
}

/** 管理页按网关模板、服务端点与协议档名称分组，不读取模型 ID。 */
export function getProfileVendor(profile: { provider?: string; base_url?: string; name?: string; reasoning_template_id?: string | null }): ProviderLogoKey {
  const service = getServiceLogoKey(profile)
  if (service !== 'custom') return service
  return findCcProviderPresetByBaseUrl(profile.base_url)?.vendor
    || findCcProviderPresetByName(profile.name)?.vendor
    || service
}

const catalogSources: ModelCatalogSource[] = []
for (const vendor of PROFILE_VENDORS) {
  for (const [protocol, preset] of Object.entries(vendor.protocols) as [ProtocolType, VendorProtocolPreset][]) {
    if (!preset?.model_catalog) continue
    catalogSources.push({
      protocol,
      base_url: preset.base_url,
      endpoint_aliases: preset.endpoint_aliases,
      model_catalog: preset.model_catalog,
    })
  }
}
for (const plan of PROFILE_PLAN_PRESETS) {
  for (const [protocol, preset] of Object.entries(plan.protocols) as [ProtocolType, VendorProtocolPreset][]) {
    if (!preset?.model_catalog) continue
    catalogSources.push({
      protocol,
      base_url: preset.base_url,
      endpoint_aliases: preset.endpoint_aliases,
      model_catalog: preset.model_catalog,
    })
  }
}

/** 所有预设入口的模型元数据来源，按定义顺序查找。 */
export const PROFILE_MODEL_SOURCES: readonly ModelCatalogSource[] = catalogSources
