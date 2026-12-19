<template>
  <div class="loop-composer" :class="{ 'is-busy': busy || draft.submitting }" @dragover.prevent @drop.prevent="drop">
    <div v-if="busy || draft.submitting" class="composer-border-beam" aria-hidden="true"></div>
    <div v-if="draft.files.length" class="draft-files"><AttachmentPreview v-for="file in draft.files" :key="file.key" :attachment="{file_id:file.id,filename:file.filename,size:file.size,content_type:file.content_type,preview_url:file.source,uploading:file.uploading,uploadProgress:file.progress,error:!!file.error}" removable @remove="remove(file)"/></div>
    <textarea ref="input" v-model="draftState.content" aria-label="消息" placeholder="输入消息，或拖入附件" aria-keyshortcuts="Enter Shift+Enter" rows="1" @input="handleInput" @paste="() => nextTick(resize)" @keydown="keydown" />
    <div class="composer-bottom">
      <input ref="picker" type="file" multiple hidden :accept="ui?.attachments.upload_suffixes.join(',')" @change="pick"/>
      <button class="loop-control attach-trigger" aria-label="添加附件" type="button" :disabled="!ui" @click="picker?.click()"><n-icon :component="AddIcon" :size="15"/></button>
      <n-popover v-model:show="agentOpen" trigger="click" placement="top-start" :show-arrow="false">
        <template #trigger>
          <button class="loop-control model-trigger agent-trigger" type="button" aria-haspopup="dialog" :aria-expanded="agentOpen" :disabled="!agents.length">
            <span class="model-name">{{ agent?.name || (agents.length ? '请选择专家' : '通用助手') }}</span><n-icon :component="ChevronDownIcon" :size="13" class="model-chevron"/>
          </button>
        </template>
        <section class="model-popover" aria-label="选择 Agent 专家">
          <header><strong>本轮专家</strong><p>专家决定工作方法与可用工具，切换后下一轮生效。</p></header>
          <button v-for="item in agents" :key="item.id" class="model-option" :class="{selected:item.id===agent?.id}" type="button" @click="chooseAgent(item.id)">
            <span><strong>{{ item.name }}</strong><small>{{ item.badge }} · {{ item.description }}</small></span><n-icon v-if="item.id===agent?.id" :component="CheckmarkIcon" :size="16"/>
          </button>
        </section>
      </n-popover>
      <n-popover v-model:show="tierOpen" trigger="click" placement="top-start" :show-arrow="false">
        <template #trigger>
          <button
            class="loop-control model-trigger tier-trigger"
            :class="{ 'is-warning': activeTier.warning }"
            type="button"
            aria-haspopup="dialog"
            :aria-expanded="tierOpen"
            :title="`权限档位：${activeTier.title}`"
          >
            <span class="tier-trigger-icon" :class="{ 'is-warning': activeTier.warning }">
              <svg v-if="activeTier.icon === 'hand'" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M18 11V6a2 2 0 0 0-4 0v4M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8a6 6 0 0 0 12 0v-3a2 2 0 0 0-4 0" />
              </svg>
              <svg v-else-if="activeTier.icon === 'shield'" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                <polyline points="9 11 11 13 9 15" />
                <line x1="13" y1="15" x2="15" y2="15" />
              </svg>
              <svg v-else-if="activeTier.icon === 'warning'" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
              <svg v-else width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="3" />
                <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
              </svg>
            </span>
            <span class="model-name">{{ activeTier.title }}</span>
            <n-icon :component="ChevronDownIcon" :size="13" class="model-chevron" />
          </button>
        </template>
        <section class="tier-popover" aria-label="选择权限档位">
          <div class="tier-list">
            <button
              v-for="item in tierOptions"
              :key="item.value"
              class="tier-option"
              :class="{
                'is-selected': (permissionTier || '') === item.value,
                'is-warning': item.warning
              }"
              type="button"
              @click="chooseTier(item.value)"
            >
              <span class="tier-option-icon" :class="{ 'is-warning': item.warning }">
                <svg v-if="item.icon === 'hand'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M18 11V6a2 2 0 0 0-4 0v4M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8a6 6 0 0 0 12 0v-3a2 2 0 0 0-4 0" />
                </svg>
                <svg v-else-if="item.icon === 'shield'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                  <polyline points="9 11 11 13 9 15" />
                  <line x1="13" y1="15" x2="15" y2="15" />
                </svg>
                <svg v-else-if="item.icon === 'warning'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                  <line x1="12" y1="8" x2="12" y2="12" />
                  <line x1="12" y1="16" x2="12.01" y2="16" />
                </svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <circle cx="12" cy="12" r="3" />
                  <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
                </svg>
              </span>
              <span class="tier-option-content">
                <strong class="tier-option-title" :class="{ 'is-warning': item.warning }">{{ item.title }}</strong>
                <small class="tier-option-desc" :class="{ 'is-warning': item.warning }">{{ item.description }}</small>
              </span>
              <span v-if="(permissionTier || '') === item.value" class="tier-option-check">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="20 6 9 17 4 12"></polyline>
                </svg>
              </span>
            </button>
          </div>
        </section>
      </n-popover>
      <n-popover v-model:show="modelOpen" trigger="click" placement="top-start" :show-arrow="false">
        <template #trigger>
          <button class="loop-control model-trigger" type="button" aria-haspopup="dialog" :aria-expanded="modelOpen" :disabled="!profiles.length">
            <ProviderLogo v-if="profile" :provider="getModelLogoKey(profile.model)" compact/>
            <span class="model-name">{{ profile?.model || '未配置模型' }}</span><n-icon :component="ChevronDownIcon" :size="13" class="model-chevron"/>
          </button>
        </template>
        <section class="model-popover" aria-label="选择 AgentLoop 协议档">
          <header><strong>本轮模型</strong><p>仅列出可用于 AgentLoop 的协议档，切换后下一轮生效。</p></header>
          <button v-for="item in profiles" :key="item.id" class="model-option" :class="{selected:item.id===profile?.id}" type="button" @click="chooseModel(item.id)">
            <ProviderLogo :provider="getModelLogoKey(item.model)" compact/><span><strong>{{ item.name }}</strong><small>{{ item.model }} · {{ protocolLabel(item.protocol) }}</small></span><n-icon v-if="item.id===profile?.id" :component="CheckmarkIcon" :size="16"/>
          </button>
        </section>
      </n-popover>
      <ThinkingControl :model-value="effort" :allowed="profile?.allowed_efforts || []" :model="profile?.model" :note="profile?.reasoning_note" :mode="profile?.reasoning_mode" @update:model-value="value => emit('effort', value)"/>
      <LoopContextMeter :meter="meter"/>
      <button
        class="loop-send"
        :class="{ 'is-busy': busy, 'is-cancelling': cancelling, 'is-ready': ready && draft.content.trim().length > 0 }"
        :aria-label="sendLabel"
        :title="sendLabel"
        :disabled="busy ? !canStop : !canSend"
        type="button"
        @click="handleClickSend"
      >
        <svg
          v-if="busy"
          class="loop-send-icon stop-icon"
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
        >
          <rect x="6" y="6" width="12" height="12" rx="2" />
        </svg>
        <svg
          v-else
          class="loop-send-icon send-icon"
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <line x1="12" y1="19" x2="12" y2="5"></line>
          <polyline points="5 12 12 5 19 12"></polyline>
        </svg>
        <span class="sr-only">{{ sendLabel }}</span>
      </button>
    </div>
    <p v-if="draft.pending || draft.unsent" class="draft-note" role="status">
      {{ draft.unsent ? '原消息尚未发送。' : draft.submitting ? '提交结果待同步。' : '提交结果待核对。请先查看原会话，重发只会使用原内容和原选择。' }}
      <button type="button" :disabled="!ready || draft.submitting" @click="emit('retry')">使用原请求 ID 重发</button>
    </p>
    <p v-if="notice" class="draft-note" role="status">{{ notice }}</p>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { NIcon, NPopover } from 'naive-ui'
import AddIcon from 'naive-ui/es/_internal/icons/Add'
import CheckmarkIcon from 'naive-ui/es/_internal/icons/Checkmark'
import ChevronDownIcon from 'naive-ui/es/_internal/icons/ChevronDown'
import { api } from '../../../api/http'
import { createRequestId } from '../../../utils/requestId'
import type { ConversationMetrics, Effort, LoopAgent, LoopMeter, LoopProfile, LoopUi } from '../../../api/agentLoopTypes'
import type { DraftFile, LoopDraft } from '../../../agent/loop/store'
import AttachmentPreview from '../AttachmentPreview.vue'
import ProviderLogo from '../../ProviderLogo.vue'
import { getModelLogoKey } from '../../../utils/providerLogo'
import ThinkingControl from './ThinkingControl.vue'
import LoopContextMeter from './LoopContextMeter.vue'

const props = withDefaults(defineProps<{
  draft: LoopDraft
  ui: LoopUi | null
  profile: LoopProfile | null
  profiles: LoopProfile[]
  agent: LoopAgent | null
  agents: LoopAgent[]
  effort: Effort | null
  meter?: LoopMeter | null
  metrics?: ConversationMetrics
  busy: boolean
  cancelling: boolean
  canStop: boolean
  ready: boolean
  permissionTier?: string | null
}>(), {
  permissionTier: '',
  metrics: () => ({ inputTokens: 0, outputTokens: 0, modelLatencyMs: 0, outputTokensPerSecond: null, cacheReadTokens: 0, cacheHitRate: null })
})
/**
 * 草稿由页面 store 持有（按会话保存在 store.drafts，切换会话后仍保留），组件通过引用直接编辑。
 * 用 computed 取出这份共享引用再写入，明确「写的是 store 的草稿对象」而不是改 props 绑定本身。
 */
const draftState = computed(() => props.draft)
const emit = defineEmits<{
  submit: []
  stop: []
  retry: []
  effort: [Effort]
  model: [string]
  agent: [string]
  updatePermissionTier: [string]
}>()
const picker = ref<HTMLInputElement>(), input = ref<HTMLTextAreaElement>(), notice = ref('')
const modelOpen = ref(false), agentOpen = ref(false), tierOpen = ref(false)

interface TierOption {
  value: string
  title: string
  description: string
  icon: 'hand' | 'shield' | 'warning' | 'inherit'
  warning?: boolean
}

const tierOptions: TierOption[] = [
  {
    value: 'tier1',
    title: '请求批准',
    description: '编辑外部文件和使用互联网时始终询问',
    icon: 'hand',
  },
  {
    value: 'tier2',
    title: '帮我批准',
    description: '仅对检测到的风险操作请求批准',
    icon: 'shield',
  },
  {
    value: 'tier3',
    title: '完全访问权限',
    description: '可不受限制地访问互联网和沙箱工作区',
    icon: 'warning',
    warning: true,
  },
  {
    value: '',
    title: '继承全局默认',
    description: '沿用系统设置的权限档位',
    icon: 'inherit',
  },
]

const activeTier = computed(() => {
  const cur = props.permissionTier || ''
  return tierOptions.find(t => t.value === cur) || tierOptions[3]
})

function chooseTier(value: string) {
  tierOpen.value = false
  emit('updatePermissionTier', value)
}
const canSend = computed(() => props.ready && !!props.draft.content.trim() && !props.draft.submitting && !props.draft.pending
  && !props.draft.files.some(file => file.uploading || file.error))
const sendLabel = computed(() => props.busy ? (props.cancelling ? '正在取消' : '停止执行') : props.draft.submitting ? '正在提交' : '发送')
const protocolLabels: Record<string, string> = { openai_chat: 'OpenAI 兼容', openai_responses: 'Responses', anthropic_messages: 'Anthropic' }
function handleClickSend() {
  if (props.busy) { emit('stop'); return }
  emit('submit')
}
/** IME 选词不提交；运行中的 Enter 保留下一轮草稿。 */
function keydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault()
    if (!props.busy && canSend.value) {
      emit('submit')
    }
  }
}
function handleInput() {
  // 用户清空后重新写入相同文字仍是下一份草稿，不能只按字符串是否相等结算。
  if (draftState.value.sentInput) draftState.value.sentInput.edited = true
  resize()
}
function resize() {
  const el = input.value
  if (!el) return
  if (!props.draft.content) {
    el.style.height = ''
    el.style.overflowY = 'hidden'
    return
  }
  el.style.height = 'auto'
  const scrollH = el.scrollHeight
  const targetH = Math.min(200, Math.max(52, scrollH))
  el.style.height = `${targetH}px`
  el.style.overflowY = scrollH > 200 ? 'auto' : 'hidden'
}
watch([() => props.draft, () => props.draft?.content], () => {
  nextTick(resize)
}, { immediate: true })
function focus() { nextTick(() => { input.value?.focus(); resize() }) }
function chooseModel(id: string) { modelOpen.value = false; emit('model', id) }
function chooseAgent(id: string) { agentOpen.value = false; emit('agent', id) }
function protocolLabel(protocol: string) { return protocolLabels[protocol] || protocol }
defineExpose({ focus })
/** Tombstone 先标记再移除；迟到上传只结束请求，不能复活草稿引用。 */
function remove(file: DraftFile) {
  file.removed = true
  URL.revokeObjectURL(file.source)
  const draft = draftState.value
  draft.files = draft.files.filter(f => f.key !== file.key)
}
async function upload(files: File[]) {
  // 新建/切换会话时能力尚在读取，不能把此时拖入的文件误报为不支持的类型。
  if (!props.ui) { notice.value = '正在读取附件能力，请稍后重试'; return }
  const draft = props.draft
  const caps = props.ui.attachments
  for (const file of files) {
    if (draft.disposed) return
    const suffix = '.' + file.name.split('.').pop()?.toLowerCase()
    if (!caps || !caps.upload_suffixes.includes(suffix) || file.size > caps.max_bytes || (caps.image_suffixes.includes(suffix) && file.size > caps.max_image_bytes)) { notice.value = `附件 ${file.name} 不符合服务端类型或大小限制`; continue }
    const value: DraftFile = { key: createRequestId(), filename: file.name, size: file.size, content_type: file.type, source: URL.createObjectURL(file), uploading: true, progress: 0, removed: false }
    draft.files.push(value)
    // 操作响应式代理，上传回调仍然绑定原会话草稿。
    const staged = draft.files[draft.files.length - 1]
    try { const result = await api.files.upload(file, progress => { if (!staged.removed) staged.progress = progress }); if (!staged.removed) Object.assign(staged, { id: result.id, uploading: false, progress: 100 }) }
    catch { if (!staged.removed) { staged.uploading = false; staged.error = '上传失败，请移除后重试' } }
  }
}
function pick(event: Event) { const el = event.target as HTMLInputElement; void upload(Array.from(el.files || [])); el.value = '' }
function drop(event: DragEvent) { void upload(Array.from(event.dataTransfer?.files || [])) }
</script>
<style scoped>
/* 输入区保持不透明，在长对话上方也能清楚识别。 */
.loop-composer {
  --composer-radius: 22px;
  position: relative;
  isolation: isolate;
  border: 1px solid var(--glass-stroke);
  border-radius: var(--composer-radius);
  background: var(--glass-fill-strong);
  -webkit-backdrop-filter: blur(24px) saturate(175%);
  backdrop-filter: blur(24px) saturate(175%);
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a);
  padding: 13px 15px 11px;
  transition: border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out), transform var(--t-fast) var(--ease-out);
}
.loop-composer::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 0;
  border-radius: inherit;
  pointer-events: none;
  background: var(--glass-sheen);
  opacity: 0.72;
}
.loop-composer:hover {
  border-color: color-mix(in srgb, var(--accent-ai) 24%, var(--glass-stroke));
  box-shadow: var(--glass-shadow-float), inset 0 1px 0 var(--glass-rim-a);
}
.loop-composer:focus-within {
  border-color: var(--accent-ai);
  box-shadow: var(--glass-shadow-float), var(--focus-ring), inset 0 1px 0 var(--glass-rim-a);
}
.loop-composer textarea {
  display: block;
  box-sizing: border-box;
  resize: none;
  width: 100%;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font: inherit;
  font-size: var(--font-size-base);
  min-height: 52px;
  max-height: 200px;
  padding: 6px 8px 8px;
  line-height: 1.6;
}
.loop-composer textarea::placeholder {
  color: var(--text-tertiary);
}
.loop-composer textarea:focus,
.loop-composer textarea:focus-visible {
  border: 0 !important;
  outline: 0 !important;
  box-shadow: none !important;
}

.composer-bottom {
  display: flex;
  min-width: 0;
  min-height: 34px;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
  row-gap: 4px;
}

.loop-control {
  display: inline-flex;
  min-width: 0;
  flex: 0 0 auto;
  align-items: center;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  padding: 5px 10px;
  font-size: var(--font-size-sm);
  line-height: 18px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out);
}
.loop-control:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.loop-control:disabled {
  cursor: default;
  opacity: 0.5;
}
.attach-trigger {
  width: 30px;
  height: 30px;
  justify-content: center;
  padding: 0;
}
.model-trigger {
  max-width: min(250px, 42vw);
  gap: 5px;
}
.model-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.model-chevron {
  flex: 0 0 auto;
  color: var(--text-tertiary);
}

.model-popover {
  width: min(330px, calc(100vw - 30px));
  padding: 5px;
}
.model-popover header {
  padding: 7px 8px 9px;
}
.model-popover header strong {
  font-size: var(--font-size-md);
  color: var(--text-primary);
}
.model-popover header p {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}
.model-option {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: var(--text-secondary);
  padding: 8px 10px;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.model-option:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.model-option.selected {
  background: var(--primary-weak);
  border-color: var(--primary-border);
  color: var(--text-primary);
}
.model-option > span {
  display: grid;
  min-width: 0;
  gap: 1px;
}
.model-option strong,
.model-option small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.model-option strong {
  font-size: var(--font-size-sm);
  color: var(--text-primary);
}
.model-option small {
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
}
.model-option > .n-icon {
  margin-left: auto;
  color: var(--accent-ai);
}

.loop-send {
  display: inline-flex;
  flex: 0 0 auto;
  width: 34px;
  height: 34px;
  margin-left: auto;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 50%;
  background: var(--bg-elevated);
  color: var(--text-tertiary);
  padding: 0;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out), transform var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out), opacity var(--t-fast) var(--ease-out);
}
.loop-send:not(:disabled) {
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  box-shadow: var(--shadow-sm);
}
.loop-send:not(:disabled):hover {
  background: var(--btn-primary-hover);
  color: var(--btn-primary-fg);
  transform: scale(1.04);
  box-shadow: var(--shadow-md);
}
.loop-send:not(:disabled):active {
  transform: scale(0.96);
}
.loop-send:disabled {
  cursor: not-allowed;
  opacity: 0.58;
}
.loop-send.is-cancelling {
  opacity: 0.8;
  cursor: wait;
}
.loop-send-icon {
  display: block;
  flex-shrink: 0;
}

.draft-files {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 2px 2px 5px;
}
.draft-note {
  margin: 6px 5px 1px;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
}
.draft-note button {
  border: 0;
  background: transparent;
  color: var(--accent-ai);
  padding: 0;
  text-decoration: underline;
  cursor: pointer;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

.tier-trigger {
  gap: 5px;
}
.tier-trigger.is-warning,
.tier-trigger-icon.is-warning {
  color: var(--c-warning);
}
.tier-trigger-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-secondary);
  flex-shrink: 0;
}
.tier-popover {
  width: min(320px, calc(100vw - 30px));
  padding: 5px;
}
.tier-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.tier-option {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 10px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  padding: 8px 10px;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out);
}
.tier-option:hover {
  background: var(--bg-hover);
}
.tier-option.is-selected {
  background: var(--primary-weak);
  border-color: var(--primary-border);
}
.tier-option-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 24px;
  width: 24px;
  height: 24px;
  color: var(--text-secondary);
}
.tier-option-icon.is-warning {
  color: var(--c-warning);
}
.tier-option-content {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1 1 auto;
  gap: 1px;
}
.tier-option-title {
  font-size: var(--font-size-md);
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.35;
}
.tier-option-title.is-warning {
  color: var(--c-warning);
}
.tier-option-desc {
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  line-height: 1.4;
}
.tier-option-desc.is-warning {
  color: var(--c-warning);
}
.tier-option-check {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-left: auto;
  flex: 0 0 auto;
  color: var(--accent-ai);
}

/* 运行中的输入框使用主题强调色。 */
.loop-composer.is-busy {
  border-color: var(--primary-border);
  box-shadow: var(--glass-shadow-float), 0 0 0 2px var(--primary-weak), inset 0 1px 0 var(--glass-rim-a);
}

.draft-files,
.loop-composer textarea,
.composer-bottom,
.draft-note {
  position: relative;
  z-index: 3;
}

.composer-border-beam {
  position: absolute;
  inset: -1.5px;
  border-radius: inherit;
  padding: 1.5px;
  pointer-events: none;
  overflow: hidden;
  -webkit-mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  -webkit-mask-composite: xor;
  mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  mask-composite: exclude;
  z-index: 2;
  contain: strict;
  transform: translateZ(0);
}

.composer-border-beam::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  width: 240%;
  height: 480%;
  transform: translate(-50%, -50%) rotate(0deg);
  background: conic-gradient(
    from 0deg at 50% 50%,
    transparent 0deg,
    transparent 232deg,
    var(--beam-c1) 286deg,
    var(--beam-c2) 326deg,
    var(--beam-c3) 350deg,
    transparent 360deg
  );
  animation: composer-beam-spin 4.2s linear infinite;
  will-change: transform;
}

@keyframes composer-beam-spin {
  from {
    transform: translate(-50%, -50%) rotate(0deg);
  }
  to {
    transform: translate(-50%, -50%) rotate(360deg);
  }
}

@media (max-width: 560px) {
  .loop-composer {
    --composer-radius: 20px;
    padding: 8px 10px;
  }
  .loop-composer textarea {
    font-size: var(--font-size-base);
  }
  .loop-control { padding-inline: 6px; }
  .model-trigger {
    max-width: 44vw;
  }
  .model-popover {
    width: min(310px, calc(100vw - 22px));
  }
}

@media (prefers-reduced-motion: reduce) {
  .loop-composer,
  .loop-send,
  .composer-border-beam::before {
    transition: none;
    animation: none !important;
  }
}
</style>

<style scoped>
/* 输入区光学增强：运行光束加速、悬停高光与发送按钮流光。 */
@keyframes composer-send-sheen {
  from { background-position: 150% 0; }
  to { background-position: -150% 0; }
}

.loop-composer {
  isolation: isolate;
}

.loop-composer:hover {
  border-color: color-mix(in srgb, var(--accent-ai) 34%, var(--glass-stroke));
  box-shadow: var(--glass-shadow-float), 0 0 34px -15px var(--beam-c1), inset 0 1px 0 var(--glass-rim-a);
}

.loop-composer:focus-within {
  box-shadow:
    var(--glass-shadow-float),
    var(--focus-ring),
    0 0 42px -14px var(--beam-c2),
    inset 0 1px 0 var(--glass-rim-a);
}

.loop-composer.is-busy {
  box-shadow:
    var(--glass-shadow-float),
    0 0 0 2px var(--primary-weak),
    0 0 42px -14px var(--beam-c1),
    inset 0 1px 0 var(--glass-rim-a);
}

.composer-border-beam {
  opacity: 0.96;
  filter: saturate(1.28) drop-shadow(0 0 8px color-mix(in srgb, var(--beam-c2) 42%, transparent));
}

.composer-border-beam::before {
  animation-duration: 2.7s;
}

.loop-send:not(:disabled):hover {
  background-image: linear-gradient(
    112deg,
    transparent 16%,
    rgba(255, 255, 255, 0.42) 40%,
    rgba(255, 255, 255, 0.10) 54%,
    transparent 72%
  );
  background-size: 230% 100%;
  animation: composer-send-sheen 820ms var(--ease-out);
  transform: scale(1.07) rotate(-4deg);
  box-shadow: var(--shadow-md), 0 0 24px -7px var(--beam-c2);
}

.model-option.selected,
.tier-option.is-selected {
  box-shadow: inset 3px 0 0 var(--accent-ai), 0 0 20px -14px var(--beam-c1);
}

@media (prefers-reduced-motion: reduce) {
  .composer-border-beam::before,
  .loop-send:not(:disabled):hover {
    animation: none !important;
  }

  .loop-send:not(:disabled):hover {
    transform: none !important;
  }
}
</style>
