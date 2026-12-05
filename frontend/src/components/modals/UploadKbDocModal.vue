<template>
  <n-modal
    :show="show"
    preset="card"
    :title="`上传文档到知识库「${target?.name || ''}」`"
    class="kb-upload-modal"
    style="width: 560px; max-width: calc(100vw - 24px)"
    :mask-closable="!uploading"
    :close-on-esc="!uploading"
    @update:show="close"
  >
    <div class="upload-form">
      <div class="kb-upload-help">
        单文件 ≤20MiB。支持文本、DOCX、文字层 PDF、XLSX/XLSM；Word 表格与 Excel 全部工作表保留。不执行宏或 OCR，扫描件请先转为可读文本。
      </div>

      <n-upload
        ref="uploadRef"
        :default-upload="false"
        :key="formEpoch"
        :max="1"
        :disabled="uploading"
        :accept="KB_DOC_EXTENSIONS.map(extension => '.' + extension).join(',')"
        @change="handleFileChange"
      >
        <n-upload-dragger>
          <div style="margin-bottom: 8px; color: var(--c-kb)">
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin: 0 auto">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
              <polyline points="14 2 14 8 20 8"></polyline>
              <line x1="12" y1="18" x2="12" y2="12"></line>
              <line x1="9" y1="15" x2="15" y2="15"></line>
            </svg>
          </div>
          <div style="font-weight: 500">点击或将知识库文档拖拽至此处</div>
        </n-upload-dragger>
      </n-upload>
      <p class="kb-upload-help">文本支持 UTF-8/GBK。上传受理后仍需等待引擎完成索引；正文解析失败与引擎受理失败不会标为已索引。</p>
      <p v-if="error" class="kb-upload-error" role="alert">{{ error }}</p>
      <p v-if="uploadedId" class="kb-upload-help">本次已保存文档 ID：{{ uploadedId }}。记录保留在文档目录中。</p>
    </div>

    <template #footer>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <n-button :disabled="uploading" @click="close(false)">{{ uploadedId ? '关闭' : '取消' }}</n-button>
        <n-button type="primary" :loading="uploading" :disabled="uploading" @click="handleUpload">{{ uploadedId ? '重新上传' : '上传并申请索引' }}</n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useMessage, type UploadFileInfo } from 'naive-ui'
import { api } from '../../api/http'
import type { KnowledgeBase } from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import { useAuthStore } from '../../stores/auth'
import { KB_DOC_EXTENSIONS, kbFileError } from '../../utils/kbWorkbench'

const props = defineProps<{
  show: boolean
  kb?: KnowledgeBase | null
}>()

const emit = defineEmits<{
  (e: 'update:show', val: boolean): void
  (e: 'success', kbId: string): void
  (e: 'busy', value: boolean): void
  (e: 'failure', error: unknown): void
}>()

const message = useMessage()
const uploading = ref(false)
const selectedFile = ref<File | null>(null)
const target = ref<KnowledgeBase | null>(null)
const error = ref('')
const uploadedId = ref('')
const formEpoch = ref(0)
const auth = useAuthStore()
const identity = computed(() => auth.user ? [auth.user.id, auth.user.role, auth.user.disabled].join('|') : '')
let epoch = 0

watch(
  [() => props.show, () => props.kb?.id, identity],
  () => {
    epoch += 1
    uploading.value = false
    emit('busy', false)
    if (props.show) {
      target.value = props.kb ? { ...props.kb } : null
      selectedFile.value = null
      uploadedId.value = ''
      error.value = ''
      formEpoch.value += 1
    }
  },
)

/** 在途上传不伪装成已取消；父页面同时保护切库与导航。 */
function close(show: boolean) { if (!uploading.value) emit('update:show', show) }

/** 只保留一个待上传文件，移除文件时同步清空，不沿用上次弹窗的文件列表。 */
function handleFileChange(options: { fileList: UploadFileInfo[] }) {
  if (uploading.value) return
  if (options.fileList.length > 0 && options.fileList[0].file) {
    selectedFile.value = options.fileList[0].file
  } else {
    selectedFile.value = null
  }
}

/** 固定本次目标，连点单飞；只按实际响应说明受理/失败/完成。 */
async function handleUpload() {
  if (uploading.value || !target.value?.id || !props.show) return
  if (!selectedFile.value) {
    message.warning('请选择要上传的文档')
    return
  }
  const validation = kbFileError(selectedFile.value)
  if (validation) { error.value = validation; return }

  const request = ++epoch
  const kbId = target.value.id
  uploading.value = true
  emit('busy', true)
  error.value = ''
  try {
    const result = await api.kb.uploadDoc(kbId, selectedFile.value)
    if (request !== epoch || !props.show) return
    uploadedId.value = result.doc_id
    emit('success', kbId)
    if (result.status === 'failed') {
      error.value = '文档已保存，但索引失败：' + (result.failure_reason || '未提供具体原因，请核对文档和 LightRAG 服务')
    } else if (result.status === 'indexing' || result.status === 'indexed') {
      message.success(result.status === 'indexing' ? '上传已受理，索引仍在进行，可在文档列表查看状态' : '本次响应标明文档已索引')
      uploading.value = false
      emit('busy', false)
      emit('update:show', false)
    } else {
      error.value = '文档已保存，服务器返回未知状态：' + result.status + '；不能判断索引是否成功'
    }
  } catch (err: unknown) {
    if (request !== epoch) return
    error.value = getErrorMessage(err, '上传结果未确认') + '；请先刷新文档目录核对是否已保存，再决定重试。'
    emit('failure', err)
  } finally {
    if (request === epoch) { uploading.value = false; emit('busy', false) }
  }
}
onBeforeUnmount(() => { epoch += 1 })
</script>

<style scoped>
.kb-upload-modal { font-size: var(--font-size-base); color: var(--text-primary); line-height: 1.7; }
.kb-upload-modal :deep(.n-button), .kb-upload-modal :deep(.n-upload), .kb-upload-modal :deep(.n-upload-file) { font-size: var(--font-size-base); }
.kb-upload-help { color: var(--text-secondary); margin: 0 0 12px; overflow-wrap: anywhere; }
.kb-upload-error { color: var(--danger); margin: 12px 0; overflow-wrap: anywhere; }
</style>
