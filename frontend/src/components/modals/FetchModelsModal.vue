<template>
  <n-modal
    :show="show"
    preset="card"
    title="从端点获取的模型列表 (/models)"
    style="width: 640px; max-width: 95vw"
    @update:show="$emit('update:show', $event)"
  >
    <div class="fetch-models-content">
      <!-- 顶部搜索与统计 -->
      <div class="search-bar">
        <n-input
          v-model:value="searchKeyword"
          placeholder="搜索模型名称或标识 (如 mimo / gpt / claude)..."
          clearable
          size="small"
        >
          <template #prefix>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="11" cy="11" r="8"></circle>
              <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
            </svg>
          </template>
        </n-input>
      </div>

      <!-- 模型列表区 -->
      <div class="models-list-wrap">
        <div v-if="filteredModels.length === 0" class="empty-tip">
          没有找到匹配的模型标识
        </div>
        <div
          v-for="m in filteredModels"
          :key="m.id"
          class="model-item-row"
          :class="{
            selected: selectedModelIds.includes(m.id),
            'model-item-row--blocked': isNonChat(m.id),
          }"
          @click="toggleSelect(m.id)"
        >
          <div class="model-meta">
            <div class="model-id-text mono">{{ m.id }}</div>
            <div class="model-sub-text">
              <span v-if="m.owned_by" class="tag-owned">{{ m.owned_by }}</span>
              <span v-if="metadata?.[m.id]?.display_name" class="tag-meta">{{ metadata[m.id].display_name }}</span>
              <span v-if="contextLabel(m.id)" class="tag-meta">{{ contextLabel(m.id) }}</span>
              <span v-if="reasoningLabel(m.id)" class="tag-meta">{{ reasoningLabel(m.id) }}</span>
              <span v-if="visualInputLabel(m.id)" class="tag-meta">{{ visualInputLabel(m.id) }}</span>
              <span
                v-for="parameter in m.parameters || []"
                :key="parameter.id"
                class="tag-parameter"
              >
                {{ parameter.id }}: {{ parameter.values.join(' / ') }}
              </span>
              <span v-if="isNonChat(m.id)" class="tag-warning">{{ nonChatLabel(m.id) }}</span>
            </div>
          </div>
          <div class="model-actions" @click.stop>
            <button
              class="btn btn-secondary btn-xs"
              :disabled="isNonChat(m.id)"
              :title="isNonChat(m.id) ? '该模型不是对话/Agent 模型，不能添加到协议档' : ''"
              @click="handleSinglePick(m)"
            >
              {{ isNonChat(m.id) ? '非对话模型' : '选用此模型' }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="modal-footer-row">
        <span class="small tertiary">
          共发现 {{ models.length }} 个模型，当前筛选 {{ filteredModels.length }} 个
        </span>
        <div style="display: flex; gap: 8px">
          <n-button size="small" @click="$emit('update:show', false)">关闭</n-button>
          <n-button
            v-if="selectedModelIds.length > 1"
            type="primary"
            size="small"
            @click="handleBatchAdd"
          >
            批量创建选中的 {{ selectedModelIds.length }} 个协议档
          </n-button>
        </div>
      </div>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import type { RemoteModel } from '../../api/types'
import { formatContextWindow, isNonChatModelSpec, type VendorModelSpec } from '../../utils/modelCatalog'

const props = defineProps<{
  show: boolean
  models: RemoteModel[]
  /** 预设里人工核对的模型元数据；仅用于展示与禁用已知非对话模型。 */
  metadata?: Record<string, VendorModelSpec>
}>()

const emit = defineEmits<{
  (e: 'update:show', val: boolean): void
  (e: 'select', model: RemoteModel): void
  (e: 'batch-create', modelIds: string[]): void
}>()

const searchKeyword = ref('')
const selectedModelIds = ref<string[]>([])

function modelMeta(id: string): VendorModelSpec | undefined {
  return props.metadata?.[id]
}

function isNonChat(id: string): boolean {
  return isNonChatModelSpec(modelMeta(id))
}

function contextLabel(id: string): string {
  const tokens = modelMeta(id)?.context_window
  return typeof tokens === 'number' && tokens > 0 ? `${formatContextWindow(tokens)} 上下文` : ''
}

function reasoningLabel(id: string): string {
  const meta = modelMeta(id)
  if (!meta?.reasoning && !meta?.reasoning_levels?.length) return ''
  return meta.reasoning_levels?.length ? `思考 ${meta.reasoning_levels.join('/')}` : '支持思考'
}

function visualInputLabel(id: string): string {
  const inputs = modelMeta(id)?.input_modalities || []
  if (inputs.includes('image') && inputs.includes('video')) return '图片/视频输入'
  if (inputs.includes('image')) return '图片输入'
  if (inputs.includes('audio')) return '音频输入'
  return ''
}

function nonChatLabel(id: string): string {
  const map: Record<string, string> = {
    image: '图片模型',
    video: '视频模型',
    audio: '音频模型',
    embedding: '向量模型',
    rerank: '重排模型',
  }
  return map[modelMeta(id)?.kind || ''] || '非对话模型'
}

const filteredModels = computed(() => {
  const kw = searchKeyword.value.trim().toLowerCase()
  if (!kw) return props.models
  return props.models.filter(
    (m) =>
      m.id.toLowerCase().includes(kw) ||
      (modelMeta(m.id)?.display_name || '').toLowerCase().includes(kw) ||
      (m.owned_by && m.owned_by.toLowerCase().includes(kw))
  )
})

function toggleSelect(id: string) {
  if (isNonChat(id)) return
  const idx = selectedModelIds.value.indexOf(id)
  if (idx >= 0) {
    selectedModelIds.value.splice(idx, 1)
  } else {
    selectedModelIds.value.push(id)
  }
}

function handleSinglePick(model: RemoteModel) {
  if (isNonChat(model.id)) return
  emit('select', model)
  emit('update:show', false)
}

function handleBatchAdd() {
  const ids = selectedModelIds.value.filter(id => !isNonChat(id))
  if (ids.length === 0) return
  emit('batch-create', ids)
  emit('update:show', false)
}
</script>

<style scoped>
.fetch-models-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.search-bar {
  margin-bottom: 4px;
}
.models-list-wrap {
  max-height: 380px;
  overflow-y: auto;
  border: 1px solid var(--border-subtle, rgba(229, 231, 235, 1));
  border-radius: 8px;
  background: var(--bg-surface, #fafafa);
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
@keyframes sel-glow {
  0%, 100% {
    border-color: rgba(14, 165, 233, 0.7);
    box-shadow: 0 0 12px rgba(14, 165, 233, 0.16);
  }
  50% {
    border-color: rgba(99, 102, 241, 0.85);
    box-shadow: 0 0 18px rgba(99, 102, 241, 0.26);
  }
}

.model-item-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 12px;
  border-radius: 8px;
  background: var(--bg-card, #ffffff);
  border: 1px solid var(--border-subtle, rgba(229, 231, 235, 0.8));
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}
.model-item-row:hover {
  background: rgba(14, 165, 233, 0.04);
  border-color: rgba(14, 165, 233, 0.4);
  transform: translateX(2px);
}
.model-item-row.selected {
  background: linear-gradient(120deg, rgba(14, 165, 233, 0.12), rgba(99, 102, 241, 0.1), rgba(168, 85, 247, 0.08));
  background-size: 200% 200%;
  animation: sel-glow 2.8s ease-in-out infinite;
}
.model-item-row--blocked {
  cursor: not-allowed;
  opacity: 0.72;
}
.model-item-row--blocked:hover {
  background: var(--bg-card, #ffffff);
  border-color: var(--border-subtle, rgba(229, 231, 235, 0.8));
  transform: none;
}
.model-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.model-id-text {
  font-size: var(--font-size-md);
  font-weight: 600;
  color: var(--text-primary, #111827);
}
.model-sub-text {
  display: flex;
  gap: 6px;
  font-size: var(--font-size-xs);
}
.tag-owned {
  background: rgba(100, 116, 139, 0.12);
  color: var(--text-secondary, #475569);
  padding: 1px 6px;
  border-radius: 4px;
}
.tag-meta {
  color: var(--text-secondary, #475569);
  background: rgba(14, 165, 233, 0.08);
  padding: 1px 6px;
  border-radius: 4px;
}
.tag-warning {
  color: var(--accent-warning, #b45309);
  background: rgba(245, 158, 11, 0.12);
  padding: 1px 6px;
  border-radius: 4px;
}
.tag-parameter {
  color: var(--text-tertiary, #94a3b8);
}
.empty-tip {
  padding: 32px;
  text-align: center;
  color: var(--text-tertiary, #94a3b8);
  font-size: var(--font-size-md);
}
.modal-footer-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
.btn-xs {
  font-size: var(--font-size-sm);
  padding: 3px 8px;
  border-radius: 4px;
}
.btn-xs:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}
</style>
