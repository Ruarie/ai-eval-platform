import type { ProtocolType } from '../api/types.ts'

/** 模型在对话/Agent 场景中的用途分类；未知值不阻断选择。 */
export type ModelKind = 'chat' | 'image' | 'video' | 'audio' | 'embedding' | 'rerank'

/** 预设中人工核对过的模型元数据，用于选模型时补全空字段和展示标签。 */
export interface VendorModelSpec {
  display_name?: string
  kind?: ModelKind
  context_window?: number
  max_output_tokens?: number
  reasoning?: boolean
  reasoning_levels?: string[]
  default_reasoning_level?: string
  input_modalities?: string[]
  output_modalities?: string[]
  supports_parallel_tool_calls?: boolean
  note?: string
}

/** 一个协议入口及其可用的已核对模型目录。 */
export interface ModelCatalogSource {
  protocol: ProtocolType
  base_url: string
  endpoint_aliases?: string[]
  model_catalog?: Record<string, VendorModelSpec>
}

const VERSION_SEGMENT = /^v\d+(?:(?:alpha|beta)\d*)?$/i
const REQUEST_SEGMENTS = new Set(['responses', 'messages'])

/**
 * 把模型入口归一成「域名 + 路径」，去掉末尾版本段与请求路径。
 *
 * 例如 `https://api.example.com/v1/chat/completions` 与
 * `https://API.example.com/v1` 归一后相同；`/zen/v1` 与 `/zen/go/v1`
 * 仍保持不同路径，避免不同套餐的模型元数据混用。
 */
export function normalizeModelEndpoint(url: string | undefined | null): string | null {
  const trimmed = (url || '').trim()
  if (!trimmed) return null
  let parsed: URL
  try {
    parsed = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`)
  } catch {
    return null
  }
  const segments = parsed.pathname
    .split('/')
    .filter(Boolean)
    .map(segment => segment.toLowerCase())
  for (;;) {
    const last = segments[segments.length - 1]
    if (last === 'completions' && segments[segments.length - 2] === 'chat') {
      segments.length -= 2
    } else if (last && (REQUEST_SEGMENTS.has(last) || VERSION_SEGMENT.test(last))) {
      segments.length -= 1
    } else {
      break
    }
  }
  return [parsed.hostname.toLowerCase(), ...segments].join('/')
}

/**
 * 归一化模型 ID 供预设目录查找：去掉 `vendor/` 前缀、`:variant`、`[参数]`
 * 后缀并转小写；实际保存与请求仍使用用户原始 Model ID。
 */
export function normalizeCatalogModelId(modelId: string): string {
  const withoutParams = modelId.trim().replace(/\s*\[[^\]]*\]\s*$/, '')
  const afterSlash = withoutParams.slice(withoutParams.lastIndexOf('/') + 1)
  const beforeColon = afterSlash.split(':')[0] ?? ''
  return beforeColon.trim().replace(/@/g, '-').toLowerCase()
}

function findModelInCatalog(
  catalog: Readonly<Record<string, VendorModelSpec>>,
  modelId: string,
): VendorModelSpec | undefined {
  const exact = catalog[modelId]
  if (exact !== undefined) return exact
  const lower = modelId.toLowerCase()
  const normalized = normalizeCatalogModelId(modelId)
  let normalizedMatch: VendorModelSpec | undefined
  for (const [id, spec] of Object.entries(catalog)) {
    if (id.toLowerCase() === lower) return spec
    if (normalizedMatch === undefined && normalizeCatalogModelId(id) === normalized) {
      normalizedMatch = spec
    }
  }
  return normalizedMatch
}

/**
 * 按当前 Base URL、协议与模型 ID 查找预设里人工核对的元数据。
 *
 * 只采用与当前入口同协议且归一地址匹配的来源；匹配不到返回 undefined，
 * 不按模型名前缀猜测上下文窗口或能力。
 */
export function resolvePresetModelSpec(
  modelId: string,
  baseUrl: string,
  protocol: ProtocolType,
  sources: readonly ModelCatalogSource[],
): VendorModelSpec | undefined {
  const id = modelId.trim()
  const endpoint = normalizeModelEndpoint(baseUrl)
  if (!id || !endpoint) return undefined
  for (const source of sources) {
    if (source.protocol !== protocol || !source.model_catalog) continue
    const endpoints = [source.base_url, ...(source.endpoint_aliases || [])]
      .map(normalizeModelEndpoint)
      .filter((item): item is string => Boolean(item))
    if (!endpoints.includes(endpoint)) continue
    const match = findModelInCatalog(source.model_catalog, id)
    if (match) return match
  }
  return undefined
}

/** 已知非对话用途的模型不应作为聊天/Agent 协议档保存。 */
export function isNonChatModelSpec(spec: VendorModelSpec | undefined): boolean {
  return Boolean(spec?.kind && spec.kind !== 'chat')
}

/** 上下文窗口展示格式：能被 1024 整除按 1024 进位，否则按 1000。 */
export function formatContextWindow(tokens: number): string {
  const base = tokens % 1024 === 0 ? 1024 : 1000
  if (tokens >= base * base) {
    return `${Number((tokens / (base * base)).toPrecision(3))}M`
  }
  if (tokens >= base) return `${Number((tokens / base).toPrecision(3))}K`
  return String(tokens)
}

export interface ModelFormDefaults {
  context_window?: number
  max_output_tokens?: number
}

/**
 * 从预设元数据提取可自动补全的表单字段，并限制在协议档 schema 允许范围内。
 * 超范围或缺失的值不返回，由用户手工填写。
 */
export function presetFormDefaults(spec: VendorModelSpec | undefined): ModelFormDefaults {
  if (!spec) return {}
  const result: ModelFormDefaults = {}
  if (
    Number.isInteger(spec.context_window)
    && spec.context_window !== undefined
    && spec.context_window >= 1000
    && spec.context_window <= 10000000
  ) {
    result.context_window = spec.context_window
  }
  if (
    Number.isInteger(spec.max_output_tokens)
    && spec.max_output_tokens !== undefined
    && spec.max_output_tokens >= 256
    && spec.max_output_tokens <= 131072
  ) {
    result.max_output_tokens = spec.max_output_tokens
  }
  return result
}
