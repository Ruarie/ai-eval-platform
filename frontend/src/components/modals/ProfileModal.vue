<template>
  <n-modal
    :show="show"
    preset="card"
    :trap-focus="false"
    :auto-focus="false"
    :title="modalTitle"
    style="width: 620px; max-width: 95vw"
    @update:show="$emit('update:show', $event)"
  >
    <div class="profile-form">
      <p class="field-hint">填写 URL、API Key 和 Model ID 即可添加自己的模型，默认使用 OpenAI 兼容接口。密钥只写不回显。</p>
      <div class="field">
        <label class="field-label">服务 URL <span class="req">*</span></label>
        <n-input v-model:value="form.base_url" maxlength="1024" placeholder="https://api.example.com/v1" aria-label="服务 URL" />
        <span class="small tertiary">可填服务根地址、版本地址或完整 /chat/completions 地址；需能从服务器访问。</span>
      </div>

      <div class="field">
        <div class="row-between">
          <label class="field-label">API Key <span v-if="!isEdit" class="req">*</span></label>
          <span v-if="props.profile?.has_api_key" class="key-status-badge ok">● 已配置密钥</span>
        </div>
        <n-input
          v-model:value="form.api_key"
          type="password"
          maxlength="4096"
          show-password-on="click"
          aria-label="API Key"
          :placeholder="isEdit ? '留空保留原 Key；地址跨源变更须重新填写' : '请输入 API Key'"
        />
        <span class="small tertiary">同源地址编辑可留空保留 Key；变更协议、主机或端口须重新填写。免密本地服务可填写占位 Key。</span>
      </div>

      <div class="field">
        <label class="field-label">
          Model ID <span class="req">*</span>
          <ProviderLogo v-if="form.model.trim()" :provider="getModelLogoKey(form.model)" compact :size="16" />
        </label>
        <div class="row" style="gap: 6px">
          <n-input v-model:value="form.model" class="grow" maxlength="256" placeholder="请输入模型 ID，例如 gpt-4.1" aria-label="Model ID" @update:value="handleManualModelChange" />
          <n-button type="info" secondary size="small" :loading="fetchingModels" :disabled="form.full_url" title="按当前 URL 和 Key 获取模型目录，也可直接手动填写" @click="handleFetchRemoteModels">
            获取模型
          </n-button>
        </div>
        <span v-if="selectedModelSpec" class="small tertiary model-preset-hint">
          预设：{{ modelPresetSummary(selectedModelSpec) }}
        </span>
      </div>

      <div v-if="modelParameterDefinitions.length" class="field">
        <label class="field-label">模型请求字段（由 /models 目录提供）</label>
        <div class="model-parameter-grid">
          <div v-for="parameter in modelParameterDefinitions" :key="parameter.id" class="field">
            <label class="small tertiary">{{ parameter.id }}</label>
            <n-select
              :value="modelParameterValues[parameter.id] || null"
              :options="modelParameterOptions(parameter)"
              clearable
              placeholder="保持端点默认值"
              @update:value="value => updateModelParameter(parameter.id, value)"
            />
          </div>
        </div>
        <span class="small tertiary">
          已保存为 <code>{{ form.model }}</code>，调用时作为模型标识原样传给端点。
        </span>
        <span v-if="selectedModelOwner === 'cursorapi'" class="small tertiary">
          CursorAPI 仅从模型标识读取这些字段；原生 Function Calling 可用，但它不会向 OpenAI 流回传可展示的思考过程。
        </span>
      </div>

      <!-- 常规添加只暴露三项连接信息；旧协议与显式思考模板保留为可选高级配置。 -->
      <n-button text type="primary" class="advanced-toggle" :aria-expanded="advancedOpen" aria-controls="profile-advanced-settings" @click="advancedOpen = !advancedOpen">
        {{ advancedOpen ? '收起高级设置' : '高级设置（可选）' }}
      </n-button>
      <div v-show="advancedOpen" id="profile-advanced-settings" class="advanced-settings">
        <div class="field">
          <label class="field-label">供应商预设（可选）</label>
          <n-select
            :value="selectedPresetId"
            :options="providerPresetOptions"
            filterable
            clearable
            placeholder="搜索供应商或套餐，自动填充 URL / 协议 / 默认 Model ID"
            aria-label="供应商预设"
            @update:value="applyProviderPreset"
          />
          <span class="small tertiary">
            已收录 {{ CC_PROVIDER_PRESETS.length }} 个 cc-switch 供应商/套餐预设；选择后仍可手动修改，不支持当前协议的入口已标记并禁用。
          </span>
          <span v-if="selectedPreset?.api_key_url" class="small tertiary">
            预设：{{ selectedPreset.name }} ·
            <a :href="selectedPreset.api_key_url" target="_blank" rel="noopener noreferrer" class="quota-link">申请 API Key</a>
          </span>
        </div>
        <div class="field">
          <label class="field-label">显示名称（可选）</label>
          <n-input v-model:value="form.name" maxlength="128" placeholder="默认使用 Model ID" />
        </div>
        <div class="field">
          <label class="field-label">自定义请求头（可选）</label>
          <n-input
            v-model:value="customHeadersText"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
            placeholder="每行一个，格式 Name: Value，例如 X-Tenant-Id: team-a"
            aria-label="自定义请求头"
          />
          <span v-if="savedCustomHeaderNames.length" class="small tertiary">
            已配置：{{ savedCustomHeaderNames.join('、') }}；留空保持原值，填写后整体替换。
          </span>
          <span v-else class="small tertiary">仅支持非跳转类请求头；值只写不回显，会发送到当前服务 URL。</span>
          <n-checkbox
            v-if="isEdit && savedCustomHeaderNames.length"
            v-model:checked="clearCustomHeaders"
            label="清除已配置的自定义请求头"
          />
        </div>
        <div class="field">
          <label class="field-label">接口协议</label>
          <n-select :value="form.protocol" :options="ALL_PROTOCOL_OPTIONS" @update:value="handleProtocolChange" />
        </div>
        <div class="field">
          <label class="url-mode"><span>原样使用完整 URL</span><n-switch v-model:value="form.full_url" size="small" aria-label="完整 URL" /></label>
          <span class="small tertiary">开启后不追加协议路径，支持完整端点的查询参数；请手动填写 Model ID。</span>
        </div>
        <div class="field">
          <label class="field-label">思考模板（可选）</label>
          <n-select
            v-model:value="form.reasoning_template_id"
            :options="reasoningTemplateOptions"
            :loading="loadingTemplates"
            clearable
            placeholder="不选模板，直接添加"
          />
          <span class="small tertiary">{{ selectedTemplate?.description || '不选模板即可直接保存；选择后才会发送真实请求验证思考与工具能力，未通过不会保存。' }}</span>
          <span v-if="props.profile?.reasoning_probe_status" class="small tertiary">当前状态：{{ probeStatusText }}</span>
          <span v-if="isEdit" class="small tertiary">原生工具：{{ toolProbeStatusText }}</span>
        </div>

      <div v-if="form.protocol === 'anthropic_messages'" class="field">
        <label class="field-label">Anthropic Version Header</label>
        <n-input v-model:value="form.anthropic_version" placeholder="2023-06-01 (默认)" />
      </div>



      <div class="field">
        <label class="field-label">上下文窗口大小 (Context Window)</label>
        <n-input-number v-model:value="form.context_window" :min="1000" :max="10000000" :precision="0" :show-button="false" aria-label="上下文窗口大小" @update:value="contextWindowTouched = true" />
        <n-radio-group v-model:value="form.context_window" name="context_window_group" size="small" @update:value="contextWindowTouched = true">
          <n-space :size="8">
            <n-radio-button :value="200000">200k (默认)</n-radio-button>
            <n-radio-button :value="256000">256k</n-radio-button>
            <n-radio-button :value="500000">500k</n-radio-button>
            <n-radio-button :value="1000000">1M</n-radio-button>
          </n-space>
        </n-radio-group>
      </div>

      <div class="field">
        <label class="field-label">Agent 单回合输出上限 (Max Output Tokens)</label>
        <n-input-number
          v-model:value="form.max_output_tokens"
          :min="256"
          :max="131072"
          :step="1024"
          :precision="0"
          aria-label="输出上限"
          style="width: 220px"
          @update:value="maxOutputTouched = true"
        />
        <span class="small tertiary">模型单回合回答的最大输出 token 数（默认 8192）；长文档总结/导出类任务可调大，避免回答被截断。</span>
      </div>

      <div class="field">
        <label class="field-label">Agent 工具调用模式</label>
        <n-radio-group v-model:value="form.tool_call_mode" name="tool_call_mode_group" size="small">
          <n-space :size="8">
            <n-radio-button value="native">原生 ToolCall（默认）</n-radio-button>
            <n-radio-button value="legacy">兼容 JSON-ReAct</n-radio-button>
          </n-space>
        </n-radio-group>
        <span class="small tertiary">工具发送仍受平台开关控制。选择思考模板并启用 Agent 用途时，保存才会验证工具调用及结果回填。</span>
      </div>

      <div class="field">
        <label class="field-label">用途标签</label>
        <n-checkbox-group v-model:value="form.usages">
          <n-space>
            <n-checkbox value="target" label="可作为被测目标" />
            <n-checkbox value="judge" label="可作为大模型裁判" />
            <n-checkbox value="agent" label="可作为智能体后台" />
          </n-space>
        </n-checkbox-group>
      </div>
      <div v-if="isEdit && props.profile?.id && props.profile?.can_check" class="field">
        <label class="field-label">供应商额度（只读）</label>
        <div class="quota-row">
          <n-button size="small" secondary :loading="quotaLoading" @click="handleQueryQuota">查询额度</n-button>
          <span v-if="quotaSummary" class="small tertiary">{{ quotaSummary }}</span>
          <a v-if="quotaResult?.console_url" :href="quotaResult.console_url" target="_blank" rel="noopener noreferrer" class="small quota-link">控制台</a>
        </div>
      </div>
      </div>
    </div>

    <template #footer>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <n-button @click="$emit('update:show', false)">取消</n-button>
        <n-button type="primary" :loading="saving" @click="handleSave">
          {{ form.reasoning_template_id ? (isEdit ? '测试并更新' : '测试并添加') : (isEdit ? '保存修改' : '添加模型') }}
        </n-button>
      </div>
    </template>
  </n-modal>

  <FetchModelsModal
    v-model:show="showFetchModal"
    :models="fetchedModelList"
    :metadata="fetchedModelMetadata"
    @select="onModelSelect"
    @batch-create="onBatchCreate"
  />
</template>

<script setup lang="ts">
import { findCcProviderPresetByBaseUrl, findPresetVendor, findProtocolPresetByUrl, PROFILE_MODEL_SOURCES } from '../../utils/profileVendors'
import { CC_PROVIDER_PRESETS, type CcProviderPreset } from '../../utils/ccProviderPresets'
import {
  formatContextWindow,
  isNonChatModelSpec,
  presetFormDefaults,
  resolvePresetModelSpec,
  type VendorModelSpec,
} from '../../utils/modelCatalog'
import { getModelLogoKey } from '../../utils/providerLogo'
import ProviderLogo from '../ProviderLogo.vue'

import { onBeforeUnmount, ref, computed, watch } from 'vue'
import {
  useMessage,
  NRadioGroup,
  NRadioButton,
  NSpace,
  NCheckboxGroup,
  NCheckbox,
  NSelect,
  NInput,
  NInputNumber,
  NButton,
  NModal,
  NSwitch,
} from 'naive-ui'
import { api } from '../../api/http'
import type {
  Profile,
  ProfileCreateIn,
  ProtocolType,
  ProfileUsage,
  ReasoningTemplate,
  RemoteModel,
  RemoteModelParameter,
  RemoteModelMetadata,
  ProfileQuotaResult,
  ToolCallMode,
} from '../../api/types'
import FetchModelsModal from './FetchModelsModal.vue'
import { getErrorMessage } from '../../utils/error'

const props = defineProps<{
  show: boolean
  profile?: Profile | null
  /** 新建默认个人归属；旧平台记录编辑时保持原有归属。 */
  scope?: 'platform' | 'personal'
  /** 新建时的默认用途；「我的模型」默认勾选 agent，创建后即可在对话中选用。 */
  defaultUsages?: ProfileUsage[]
  initialData?: {
    base_url?: string
    full_url?: boolean
    protocol?: ProtocolType
    name?: string
  } | null
}>()

const emit = defineEmits<{
  (e: 'update:show', val: boolean): void
  (e: 'success'): void
}>()

const message = useMessage()
const saving = ref(false)
const fetchingModels = ref(false)
const showFetchModal = ref(false)
const fetchedModelList = ref<RemoteModel[]>([])
const advancedOpen = ref(false)
const selectedModelId = ref('')
const selectedModelOwner = ref<string | undefined>()
const modelParameterDefinitions = ref<RemoteModelParameter[]>([])
const modelParameterValues = ref<Record<string, string>>({})
const reasoningTemplates = ref<ReasoningTemplate[]>([])
const loadingTemplates = ref(false)
const contextWindowTouched = ref(false)
const maxOutputTouched = ref(false)
const customHeadersText = ref('')
const clearCustomHeaders = ref(false)
const savedCustomHeaderNames = ref<string[]>([])
const selectedPresetId = ref<string | null>(null)
const remoteModelMetadata = ref<Record<string, RemoteModelMetadata>>({})
let modelMetadataRequestId = 0
const quotaLoading = ref(false)
const quotaResult = ref<ProfileQuotaResult | null>(null)

const isEdit = computed(() => !!props.profile?.id)

/**
 * Esc 关闭协议档弹窗。
 * n-modal 关闭了 trap-focus/auto-focus，焦点通常不在弹窗内，Naive UI 的默认
 * Esc 监听收不到事件；这里补一个文档级监听，保证和平台其它弹窗行为一致。
 */
function handleEsc(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || saving.value) return
  event.preventDefault()
  emit('update:show', false)
}

watch(
  () => props.show,
  (visible) => {
    if (visible) document.addEventListener('keydown', handleEsc, true)
    else document.removeEventListener('keydown', handleEsc, true)
  },
)

onBeforeUnmount(() => document.removeEventListener('keydown', handleEsc, true))

const form = ref<{
  name: string
  protocol: ProtocolType
  base_url: string
  full_url: boolean
  model: string
  api_key: string
  anthropic_version?: string
  usages: ProfileUsage[]
  context_window: number
  max_output_tokens: number
  tool_call_mode: ToolCallMode
  reasoning_template_id: string | null
  visibility: 'platform' | 'personal'
}>({
  name: '',
  protocol: 'openai_chat',
  base_url: '',
  model: '',
  api_key: '',
  anthropic_version: '2023-06-01',
  usages: ['agent'],
  context_window: 200000,
  max_output_tokens: 8192,
  tool_call_mode: 'native',
  full_url: false,
  reasoning_template_id: null,
  visibility: 'personal',
})

function remoteMetadataToSpec(metadata: RemoteModelMetadata | undefined): VendorModelSpec | undefined {
  if (!metadata) return undefined
  return {
    display_name: metadata.display_name,
    kind: metadata.kind,
    context_window: metadata.context_window,
    max_output_tokens: metadata.max_output_tokens,
    reasoning: metadata.reasoning,
    reasoning_levels: metadata.reasoning_levels,
    default_reasoning_level: metadata.default_reasoning_level,
    input_modalities: metadata.input_modalities,
    output_modalities: metadata.output_modalities,
    supports_parallel_tool_calls: metadata.supports_parallel_tool_calls,
  }
}

function mergedModelSpec(modelId: string): VendorModelSpec | undefined {
  const local = resolvePresetModelSpec(
    modelId,
    form.value.base_url,
    form.value.protocol,
    PROFILE_MODEL_SOURCES,
  )
  return local || remoteMetadataToSpec(remoteModelMetadata.value[modelId])
}

const selectedModelSpec = computed(() => mergedModelSpec(form.value.model))

const providerPresetOptions = computed(() => CC_PROVIDER_PRESETS.map((preset) => ({
  label: preset.unsupported_reason ? `${preset.name}（当前不支持）` : preset.name,
  value: preset.id,
  disabled: Boolean(preset.unsupported_reason) || Object.keys(preset.protocols).length === 0,
})))

const selectedPreset = computed<CcProviderPreset | null>(() => (
  CC_PROVIDER_PRESETS.find((preset) => preset.id === selectedPresetId.value) || null
))

function applyProviderPreset(id: string | null) {
  if (!id) {
    selectedPresetId.value = null
    return
  }
  const preset = CC_PROVIDER_PRESETS.find((item) => item.id === id)
  if (!preset) return
  if (preset.unsupported_reason) {
    message.warning(preset.unsupported_reason)
    return
  }
  const protocol = form.value.protocol && preset.protocols[form.value.protocol]
    ? form.value.protocol
    : (['openai_chat', 'openai_responses', 'anthropic_messages'] as ProtocolType[])
      .find((candidate) => Boolean(preset.protocols[candidate]))
  const connection = protocol ? preset.protocols[protocol] : undefined
  if (!protocol || !connection) {
    message.warning('该预设没有当前平台支持的协议入口，请手动填写服务 URL 与 Model ID')
    return
  }
  selectedPresetId.value = preset.id
  form.value.name = preset.name.slice(0, 128)
  form.value.protocol = protocol
  form.value.base_url = connection.base_url
  form.value.model = connection.model
  form.value.full_url = false
  clearModelParameters()
  if (connection.model) {
    void loadRemoteModelMetadata([connection.model], connection.base_url, protocol)
  }
  message.success(connection.model
    ? `已应用预设：${preset.name}，仍可手动修改`
    : `已应用预设：${preset.name}，请填写或获取 Model ID`)
}

const fetchedModelMetadata = computed<Record<string, VendorModelSpec>>(() => {
  const result: Record<string, VendorModelSpec> = {}
  for (const model of fetchedModelList.value) {
    const spec = mergedModelSpec(model.id)
    if (spec) result[model.id] = spec
  }
  return result
})

const NON_CHAT_LABELS: Record<string, string> = {
  image: '图片模型',
  video: '视频模型',
  audio: '音频模型',
  embedding: '向量模型',
  rerank: '重排模型',
}

function modelPresetSummary(spec: VendorModelSpec): string {
  if (isNonChatModelSpec(spec)) {
    return `${NON_CHAT_LABELS[spec.kind || ''] || '非对话模型'}（非对话模型，不能添加）`
  }
  const parts: string[] = []
  if (spec.context_window) parts.push(`${formatContextWindow(spec.context_window)} 上下文`)
  if (spec.reasoning_levels?.length) parts.push(`思考 ${spec.reasoning_levels.join('/')}`)
  else if (spec.reasoning) parts.push('支持思考')
  if (spec.input_modalities?.includes('image')) parts.push('支持图片输入')
  if (spec.note) parts.push(spec.note)
  return parts.join(' · ') || '已登记模型'
}

/** 新档选择已知模型时补全空着的窗口/输出上限；编辑旧档或用户手填过则不覆盖。 */
function applyKnownModelDefaults(spec: VendorModelSpec | undefined): string[] {
  if (!spec || isEdit.value || isNonChatModelSpec(spec)) return []
  const defaults = presetFormDefaults(spec)
  const filled: string[] = []
  if (!contextWindowTouched.value && defaults.context_window !== undefined) {
    form.value.context_window = defaults.context_window
    filled.push(`上下文窗口 ${formatContextWindow(defaults.context_window)}`)
  }
  if (!maxOutputTouched.value && defaults.max_output_tokens !== undefined) {
    form.value.max_output_tokens = defaults.max_output_tokens
    filled.push(`输出上限 ${defaults.max_output_tokens}`)
  }
  return filled
}

watch(selectedModelSpec, (spec) => {
  if (props.show) applyKnownModelDefaults(spec)
})

const quotaSummary = computed(() => {
  const result = quotaResult.value
  if (!result) return ''
  if (result.ok && result.kind === 'balance' && result.balances?.length) {
    const balances = result.balances.map(item => `${item.currency} ${item.total.toFixed(2)}`).join(' / ')
    return result.is_available === false ? `余额 ${balances}（余额不足或不可用）` : `余额 ${balances}`
  }
  if (result.ok && result.kind === 'coding_plan') {
    if (!result.tiers?.length) return result.message
    const labels: Record<string, string> = {
      five_hour: '5 小时', weekly_limit: '每周', month_total: '月总额', month_code: '月编程',
    }
    return result.tiers.map((tier) => {
      const name = tier.name.startsWith('five_hour') ? '5 小时' : (labels[tier.name] || tier.name)
      return `${name} ${tier.utilization_percent.toFixed(1)}%`
    }).join(' · ')
  }
  return result.message
})

async function handleQueryQuota() {
  if (!props.profile?.id || quotaLoading.value) return
  quotaLoading.value = true
  quotaResult.value = null
  try {
    quotaResult.value = await api.profiles.quota(props.profile.id)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '额度查询失败'))
  } finally {
    quotaLoading.value = false
  }
}

const modalTitle = computed(() => {
  return isEdit.value ? '编辑模型' : '新增我的模型'
})

const ALL_PROTOCOL_OPTIONS: Array<{ label: string; value: ProtocolType }> = [
  { label: 'OpenAI Chat (/chat/completions)', value: 'openai_chat' },
  { label: 'OpenAI Responses (/responses)', value: 'openai_responses' },
  { label: 'Anthropic Messages (/messages)', value: 'anthropic_messages' },
]

const TEMPLATE_PROVIDER: Record<string, string> = { gemini: 'google' }
const reasoningTemplateOptions = computed(() => {
  const options = reasoningTemplates.value.map(template => ({ label: template.name, value: template.id }))
  const current = form.value.reasoning_template_id
  // 目录不可用或旧模板失效时仍保留用户原有配置，不能悄悄替换成别的模板。
  if (current && !options.some(option => option.value === current)) {
    options.unshift({ label: props.profile?.reasoning_template_name || '原有模板（保存时重新验证）', value: current })
  }
  return options
})
const selectedTemplate = computed(() => reasoningTemplates.value.find(template => template.id === form.value.reasoning_template_id) || null)
const probeStatusText = computed(() => ({ legacy: '旧规则兼容', unverified: '待验证', passed: '已通过', partial: '部分通过', failed: '验证失败' }[props.profile?.reasoning_probe_status || 'legacy']))
const toolProbeStatusText = computed(() => ({ unverified: '未验证', passed: '往返已通过（单档位）', failed: '未通过，请检查模型或通道配置', skipped: '未执行' }[props.profile?.tool_probe_status || 'unverified']))
// 目录只在高级设置中加载，连续输入时仅采用最后一次响应，不自动选择模板。
let templateLoadRevision = 0

function currentProvider() {
  const vendor = findPresetVendor(form.value.base_url, form.value.protocol, form.value.name, form.value.reasoning_template_id)
    || props.profile?.provider || 'newapi'
  return TEMPLATE_PROVIDER[vendor] || vendor
}

async function loadReasoningTemplates() {
  const revision = ++templateLoadRevision
  const provider = currentProvider()
  const model = form.value.model.trim()
  if (!advancedOpen.value || !model) {
    loadingTemplates.value = false
    reasoningTemplates.value = []
    return
  }
  loadingTemplates.value = true
  try {
    const templates = await api.profiles.listReasoningTemplates(provider, form.value.protocol, model)
    if (revision !== templateLoadRevision) return
    reasoningTemplates.value = templates
  } catch (err: unknown) {
    if (revision !== templateLoadRevision) return
    reasoningTemplates.value = []
    message.error(getErrorMessage(err, '获取思考模板失败'))
  } finally {
    if (revision === templateLoadRevision) loadingTemplates.value = false
  }
}

function handleProtocolChange(protocol: ProtocolType) {
  // 选择协议不再触发供应商预设，保留用户填写的 URL、Key 与 Model ID。
  form.value.protocol = protocol
}

function parseCustomHeadersInput(): Record<string, string> | null {
  const headers: Record<string, string> = {}
  const seen = new Set<string>()
  for (const rawLine of customHeadersText.value.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue
    const separator = line.indexOf(':')
    if (separator <= 0) {
      message.warning('自定义请求头格式应为 Name: Value')
      return null
    }
    const name = line.slice(0, separator).trim()
    const value = line.slice(separator + 1).trim()
    if (!name) {
      message.warning('自定义请求头名称不能为空')
      return null
    }
    const lower = name.toLowerCase()
    if (seen.has(lower)) {
      message.warning(`自定义请求头 ${name} 重复`)
      return null
    }
    seen.add(lower)
    headers[name] = value
  }
  return headers
}

function customHeadersForSave(): Record<string, string> | undefined | null {
  const parsed = parseCustomHeadersInput()
  if (parsed === null) return null
  if (Object.keys(parsed).length) return parsed
  if (clearCustomHeaders.value) return {}
  return undefined
}

async function loadRemoteModelMetadata(ids: string[], baseUrl: string, protocol: ProtocolType): Promise<void> {
  const requestId = ++modelMetadataRequestId
  remoteModelMetadata.value = {}
  if (!ids.length || !baseUrl) return
  try {
    const result = await api.profiles.fetchModelMetadata({ protocol, base_url: baseUrl, models: ids })
    if (requestId !== modelMetadataRequestId || !props.show) return
    remoteModelMetadata.value = result.items || {}
  } catch {
    // 公共目录不可用时保留本地预设元数据，不阻断选模型。
  }
}

async function handleFetchRemoteModels() {
  if (!form.value.base_url.trim()) {
    message.warning('请先填写服务 URL')
    return
  }
  const headers = customHeadersForSave()
  if (headers === null) return
  fetchingModels.value = true
  try {
    const baseUrl = form.value.base_url.trim()
    const preset = findProtocolPresetByUrl(baseUrl, form.value.protocol)
    const res = await api.profiles.fetchModels({
      base_url: baseUrl,
      full_url: form.value.full_url,
      protocol: form.value.protocol,
      api_key: form.value.api_key.trim() || undefined,
      profile_id: props.profile?.id,
      anthropic_version: form.value.anthropic_version?.trim() || undefined,
      models_url: preset?.models_url,
      custom_headers: headers,
    })
    const list = Array.isArray(res) ? res : res.models || []
    if (!list.length) {
      message.warning('服务端未返回可用模型列表，请手动输入模型标识名')
      return
    }
    fetchedModelList.value = list
    showFetchModal.value = true
    void loadRemoteModelMetadata(list.map(item => item.id), baseUrl, form.value.protocol)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '获取远程模型列表失败，请检查 Base URL 与 API Key'))
  } finally {
    fetchingModels.value = false
  }
}

function clearModelParameters() {
  selectedModelId.value = ''
  selectedModelOwner.value = undefined
  modelParameterDefinitions.value = []
  modelParameterValues.value = {}
}

function configuredModelName() {
  const parameters = modelParameterDefinitions.value
    .map((parameter) => {
      const value = modelParameterValues.value[parameter.id]
      return value ? `${parameter.id}=${value}` : ''
    })
    .filter(Boolean)
  return parameters.length ? `${selectedModelId.value}[${parameters.join(',')}]` : selectedModelId.value
}

function modelParameterOptions(parameter: RemoteModelParameter) {
  return parameter.values.map((value) => ({ label: value, value }))
}

function updateModelParameter(parameterId: string, value: string | null) {
  if (value) {
    modelParameterValues.value[parameterId] = value
  } else {
    delete modelParameterValues.value[parameterId]
  }
  form.value.model = configuredModelName()
}

function handleManualModelChange(model: string) {
  if (selectedModelId.value && model !== configuredModelName()) {
    clearModelParameters()
  }
}

function onModelSelect(model: RemoteModel) {
  const spec = mergedModelSpec(model.id)
  if (isNonChatModelSpec(spec)) {
    message.warning('该模型不是对话/Agent 模型，不能添加到协议档')
    return
  }
  selectedModelId.value = model.id
  selectedModelOwner.value = model.owned_by?.toLowerCase()
  modelParameterDefinitions.value = model.parameters || []
  modelParameterValues.value = {}
  form.value.model = model.id
  const filled = applyKnownModelDefaults(spec)
  message.info(
    filled.length
      ? `已选用模型: ${model.id}；已按预设补全 ${filled.join('、')}，请核对`
      : `已选用模型: ${model.id}`,
  )
}

async function onBatchCreate(modelIds: string[]) {
  if (!modelIds.length) return
  const parsedHeaders = customHeadersForSave()
  if (parsedHeaders === null) return
  const blocked = modelIds.filter((id) => isNonChatModelSpec(mergedModelSpec(id)))
  if (blocked.length) {
    message.warning(`已跳过非对话模型：${blocked.join('、')}`)
  }
  const allowedIds = modelIds.filter(id => !blocked.includes(id))
  if (!allowedIds.length) return
  if (!form.value.base_url.trim() || !form.value.api_key.trim()) {
    message.warning('批量添加请填写服务 URL 和 API Key')
    return
  }
  saving.value = true
  let count = 0
  try {
    let toolFailures = 0
    for (const mId of allowedIds) {
      const payload = { ...modelPayload(mId), name: mId.slice(0, 128), visibility: form.value.visibility }
      if (parsedHeaders !== undefined) payload.custom_headers = parsedHeaders
      if (form.value.reasoning_template_id) {
        const result = await api.profiles.probeCreate({ ...payload, reasoning_template_id: form.value.reasoning_template_id })
        if (!result.ok) {
          message.error(`${mId}：${result.message}`)
          return
        }
        if (result.probe.tool_probe?.status === 'failed') toolFailures++
      } else {
        await api.profiles.create(payload)
      }
      count++
    }
    if (toolFailures) message.warning(`已创建 ${count} 个协议档，其中 ${toolFailures} 个原生工具未通过，请检查后再用于 Agent。`, { duration: 10000 })
    else message.success(`已批量创建 ${count} 个模型协议档！`)
    emit('update:show', false)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '批量创建失败'))
  } finally {
    saving.value = false
    // 部分成功后也刷新列表，避免已保存的模型被后续失败遮住。
    if (count) emit('success')
  }
}

watch(
  [() => props.show, () => props.profile],
  ([showVal, profileVal]) => {
    ++templateLoadRevision
    loadingTemplates.value = false
    if (showVal) {
      clearModelParameters()
      reasoningTemplates.value = []
      fetchedModelList.value = []
      showFetchModal.value = false
      customHeadersText.value = ''
      clearCustomHeaders.value = false
      savedCustomHeaderNames.value = [...(profileVal?.custom_header_names || [])]
      const presetBaseUrl = profileVal?.base_url || props.initialData?.base_url
      const presetProtocol = profileVal?.protocol || props.initialData?.protocol
      selectedPresetId.value = presetBaseUrl
        ? (findCcProviderPresetByBaseUrl(presetBaseUrl, presetProtocol)?.id || null)
        : null
      remoteModelMetadata.value = {}
      modelMetadataRequestId++
      quotaResult.value = null
      quotaLoading.value = false
      // 编辑旧档时已有窗口/输出值是用户保存的配置，不自动覆盖；新档可随模型预设补全。
      contextWindowTouched.value = Boolean(profileVal)
      maxOutputTouched.value = Boolean(profileVal)
      // 有特殊协议或旧模板的编辑默认展开高级区，不丢弃已有验证配置。
      advancedOpen.value = Boolean(profileVal && (profileVal.protocol !== 'openai_chat' || profileVal.reasoning_template_id))
      if (profileVal) {
        form.value = {
          name: profileVal.name || '',
          protocol: profileVal.protocol || 'openai_chat',
          base_url: profileVal.base_url || '',
          model: profileVal.model || '',
          api_key: '',
          anthropic_version: profileVal.anthropic_version || '2023-06-01',
          usages: profileVal.usages ? [...profileVal.usages] : ['agent'],
          context_window: profileVal.context_window || 200000,
          max_output_tokens: profileVal.max_output_tokens || 8192,
          tool_call_mode: profileVal.tool_call_mode || 'native',
          full_url: profileVal.full_url ?? false,
          reasoning_template_id: profileVal.reasoning_template_id || null,
          visibility: profileVal.visibility || props.scope || 'personal',
        }
      } else if (props.initialData) {
        form.value = {
          name: props.initialData.name || '',
          protocol: props.initialData.protocol || 'openai_chat',
          base_url: props.initialData.base_url || '',
          model: '',
          api_key: '',
          anthropic_version: '2023-06-01',
          usages: props.defaultUsages ? [...props.defaultUsages] : ['agent'],
          context_window: 200000,
          max_output_tokens: 8192,
          tool_call_mode: 'native',
          full_url: props.initialData.full_url ?? false,
          reasoning_template_id: null,
          visibility: props.scope || 'personal',
        }
      } else {
        form.value = {
          name: '',
          protocol: 'openai_chat',
          base_url: '',
          model: '',
          api_key: '',
          anthropic_version: '2023-06-01',
          usages: props.defaultUsages ? [...props.defaultUsages] : ['agent'],
          context_window: 200000,
          max_output_tokens: 8192,
          tool_call_mode: 'native',
          full_url: false,
          reasoning_template_id: null,
          visibility: props.scope || 'personal',
        }
      }
      if (advancedOpen.value) void loadReasoningTemplates()
    }
  },
  { immediate: true },
)

watch(
  [advancedOpen, () => form.value.protocol, () => form.value.model, () => form.value.base_url],
  () => {
    if (props.show) void loadReasoningTemplates()
  },
)

/** 单个与批量添加共用默认值；名称自动取模型 ID，不再要求用户另填。 */
function modelPayload(model = form.value.model.trim()): ProfileCreateIn {
  const defaults = presetFormDefaults(mergedModelSpec(model))
  const contextWindow = !contextWindowTouched.value && defaults.context_window !== undefined
    ? defaults.context_window
    : form.value.context_window
  const maxOutputTokens = !maxOutputTouched.value && defaults.max_output_tokens !== undefined
    ? defaults.max_output_tokens
    : form.value.max_output_tokens
  return {
    name: form.value.name.trim() || model.slice(0, 128),
    protocol: form.value.protocol,
    base_url: form.value.base_url.trim(),
    full_url: form.value.full_url,
    model,
    api_key: form.value.api_key.trim(),
    anthropic_version: form.value.anthropic_version?.trim() || undefined,
    usages: form.value.usages,
    context_window: contextWindow,
    max_output_tokens: maxOutputTokens,
    tool_call_mode: form.value.tool_call_mode,
  }
}

async function handleSave() {
  if (saving.value) return
  if (props.profile?.is_builtin) {
    message.warning('平台内置模型请在服务器环境变量中修改')
    return
  }
  if (!form.value.model.trim() || !form.value.base_url.trim()) {
    message.warning('请填写服务 URL 和 Model ID')
    return
  }
  if (isNonChatModelSpec(selectedModelSpec.value)) {
    message.warning('该模型不是对话/Agent 模型，不能添加到协议档')
    return
  }
  const customHeaders = customHeadersForSave()
  if (customHeaders === null) return
  if (!isEdit.value && !form.value.api_key.trim()) {
    message.warning('请填写 API Key')
    return
  }

  saving.value = true
  try {
    const payload = modelPayload()
    if (customHeaders !== undefined) payload.custom_headers = customHeaders
    const templateId = form.value.reasoning_template_id
    if (templateId) {
      // 只有显式模板走探测；旧模板编辑仍必须验证，不静默沿用过期能力。
      const result = isEdit.value && props.profile?.id
        ? await api.profiles.probeUpdate(props.profile.id, { ...payload, reasoning_template_id: templateId })
        : await api.profiles.probeCreate({ ...payload, visibility: form.value.visibility, reasoning_template_id: templateId })
      if (!result.ok) {
        message.error(result.message)
        return
      }
      if (result.probe.tool_probe?.status === 'failed') message.warning(result.message, { duration: 10000 })
      else message.success(result.message)
    } else if (isEdit.value && props.profile?.id) {
      await api.profiles.update(props.profile.id, {
        ...payload,
        // 用户主动清除旧模板时显式失效探测，不把取消选择误作保留。
        reasoning_template_id: props.profile.reasoning_template_id ? null : undefined,
      })
      message.success('模型已更新')
    } else {
      await api.profiles.create({ ...payload, visibility: form.value.visibility })
      message.success('模型已添加，可在自己的对话中选用')
    }
    emit('update:show', false)
    emit('success')
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '保存失败，请检查配置'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.url-mode{display:flex;align-items:center;gap:8px;font-size:var(--font-size-sm);color:var(--text-secondary)}
.model-preset-hint { line-height: 1.5; }
.quota-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.quota-link { color: var(--accent-ai); text-decoration: none; }
.advanced-toggle { align-self: flex-start; }
.advanced-settings { display: flex; flex-direction: column; gap: 12px; padding-top: 12px; border-top: 1px solid var(--border-color); }

.profile-form {
  max-height: calc(100dvh - 200px);
  overflow-y: auto;
  padding-right: 8px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.field-label {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: var(--font-size-md);
  font-weight: 500;
  color: var(--text-secondary);
}
.field-label .req {
  color: var(--accent-error);
}
.form-row {
  display: grid;
  grid-template-columns: 1fr 1.3fr;
  gap: 12px;
}
.model-parameter-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.profile-tabs {
  margin-top: 4px;
}
.tab-pane-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 10px;
}
.tab-intro-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  background: var(--bg-elevated, rgba(255, 255, 255, 0.03));
  border: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.08));
  border-radius: 8px;
  padding: 10px 12px;
}
.tab-intro-icon {
  font-size: 18px;
  line-height: 1;
}
.tab-intro-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
}
.tab-intro-text b {
  color: var(--text-primary);
  font-size: var(--font-size-md);
}
.key-status-badge {
  font-size: var(--font-size-xs);
  padding: 1px 6px;
  border-radius: 4px;
}
.key-status-badge.ok {
  color: #10b981;
  background: rgba(16, 185, 129, 0.1);
  border: 1px solid rgba(16, 185, 129, 0.2);
}
.key-status-badge.none {
  color: var(--text-tertiary);
  background: rgba(255, 255, 255, 0.04);
}
@media(max-width:560px){.form-row{grid-template-columns:1fr}}
</style>
