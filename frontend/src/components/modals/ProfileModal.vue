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
          <label class="field-label">显示名称（可选）</label>
          <n-input v-model:value="form.name" maxlength="128" placeholder="默认使用 Model ID" />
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
        <n-input-number v-model:value="form.context_window" :min="1000" :max="10000000" :precision="0" :show-button="false" aria-label="上下文窗口大小" />
        <n-radio-group v-model:value="form.context_window" name="context_window_group" size="small">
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
    @select="onModelSelect"
    @batch-create="onBatchCreate"
  />
</template>

<script setup lang="ts">
import { findPresetVendor } from '../../utils/profileVendors'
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

async function handleFetchRemoteModels() {
  if (!form.value.base_url.trim()) {
    message.warning('请先填写服务 URL')
    return
  }
  fetchingModels.value = true
  try {
    const res = await api.profiles.fetchModels({
      base_url: form.value.base_url.trim(),
      full_url: form.value.full_url,
      protocol: form.value.protocol,
      api_key: form.value.api_key.trim() || undefined,
      profile_id: props.profile?.id,
      anthropic_version: form.value.anthropic_version?.trim() || undefined,
    })
    const list = Array.isArray(res) ? res : res.models || []
    if (!list.length) {
      message.warning('服务端未返回可用模型列表，请手动输入模型标识名')
      return
    }
    fetchedModelList.value = list
    showFetchModal.value = true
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
  selectedModelId.value = model.id
  selectedModelOwner.value = model.owned_by?.toLowerCase()
  modelParameterDefinitions.value = model.parameters || []
  modelParameterValues.value = {}
  form.value.model = model.id
  message.info(`已选用模型: ${model.id}`)
}

async function onBatchCreate(modelIds: string[]) {
  if (!modelIds.length) return
  if (!form.value.base_url.trim() || !form.value.api_key.trim()) {
    message.warning('批量添加请填写服务 URL 和 API Key')
    return
  }
  saving.value = true
  let count = 0
  try {
    let toolFailures = 0
    for (const mId of modelIds) {
      const payload = { ...modelPayload(mId), name: mId.slice(0, 128), visibility: form.value.visibility }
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
  return {
    name: form.value.name.trim() || model.slice(0, 128),
    protocol: form.value.protocol,
    base_url: form.value.base_url.trim(),
    full_url: form.value.full_url,
    model,
    api_key: form.value.api_key.trim(),
    anthropic_version: form.value.anthropic_version?.trim() || undefined,
    usages: form.value.usages,
    context_window: form.value.context_window,
    max_output_tokens: form.value.max_output_tokens,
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
  if (!isEdit.value && !form.value.api_key.trim()) {
    message.warning('请填写 API Key')
    return
  }

  saving.value = true
  try {
    const payload = modelPayload()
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
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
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
