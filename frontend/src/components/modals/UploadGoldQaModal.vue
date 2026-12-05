<template>
  <n-modal
    :show="show"
    preset="card"
    :title="`上传参考问答集至「${target?.name || ''}」`"
    class="gold-upload-modal"
    style="width: 500px; max-width: calc(100vw - 24px)"
    :mask-closable="!uploading"
    :close-on-esc="!uploading"
    @update:show="close"
  >
    <div class="upload-form">
      <div class="field">
        <label class="field-label">问答集名称 <span class="req">*</span></label>
        <n-input v-model:value="name" :disabled="uploading" :maxlength="100" :input-props="{ 'aria-label': '问答集名称' }" placeholder="例如：qa-v1 或 客服标准问答" />
      </div>

      <div class="field">
        <label class="field-label">QA 数据文件 (JSONL / CSV) <span class="req">*</span></label>
        <div class="gold-upload-help">
          UTF-8 JSON/JSONL/CSV，≤20MiB、≤10,000 有效行。包含 <code>question, reference</code>，可选 <code>expected_doc_ids</code>（期望召回的文档 ID 列表）。
        </div>
        <n-upload
          ref="uploadRef"
          :default-upload="false"
          :key="formEpoch"
          :max="1"
          :disabled="uploading"
          accept=".jsonl,.csv,.json"
          @change="handleFileChange"
        >
          <n-upload-dragger>
            <div style="margin-bottom: 8px; color: var(--c-kb)">
              <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin: 0 auto">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                <polyline points="17 8 12 3 7 8"></polyline>
                <line x1="12" y1="3" x2="12" y2="15"></line>
              </svg>
            </div>
            <div style="font-weight: 500">点击或将参考问答文件拖拽至此处</div>
          </n-upload-dragger>
        </n-upload>
      </div>

      <div class="gold-upload-help">
        同名上传会覆盖当前集合并升级版本，提交前须确认。未提供期望文档时命中指标不计算，参考比较不等于答案质量评测，不创建评测任务。
      </div>
      <p v-if="error" class="gold-upload-error" role="alert">{{ error }}</p>
    </div>

    <template #footer>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <n-button :disabled="uploading" @click="close(false)">取消</n-button>
        <n-button type="primary" :loading="uploading" :disabled="uploading" @click="handleUpload">确认上传</n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDialog, useMessage, type UploadFileInfo } from 'naive-ui'
import { api } from '../../api/http'
import type { KnowledgeBase } from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import { useAuthStore } from '../../stores/auth'
import { kbFileError } from '../../utils/kbWorkbench'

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
const dialog = useDialog()
const uploading = ref(false)
const name = ref('')
const selectedFile = ref<File | null>(null)
const target = ref<KnowledgeBase | null>(null)
const error = ref('')
const formEpoch = ref(0)
const auth = useAuthStore()
const identity = computed(() => auth.user ? [auth.user.id, auth.user.role, auth.user.disabled].join('|') : '')
let epoch = 0
let confirmation: { destroy: () => void } | undefined

watch(
  [() => props.show, () => props.kb?.id, identity],
  () => {
    epoch += 1
    confirmation?.destroy()
    confirmation = undefined
    uploading.value = false
    emit('busy', false)
    if (props.show) {
      name.value = ''
      selectedFile.value = null
      target.value = props.kb ? { ...props.kb } : null
      error.value = ''
      formEpoch.value += 1
    }
  },
)

/** 防止上一次弹窗文件沿用，在途确认/上传不接受继续编辑。 */
function handleFileChange(options: { fileList: UploadFileInfo[] }) {
  if (uploading.value) return
  if (options.fileList.length > 0 && options.fileList[0].file) {
    selectedFile.value = options.fileList[0].file
  } else {
    selectedFile.value = null
  }
}

/** 固定目标并显式确认覆盖风险，结果未知时保留文件，不自动重试写入。 */
async function handleUpload() {
  if (uploading.value || !target.value?.id || !props.show) return
  if (!name.value.trim()) {
    message.warning('请输入黄金 QA 数据集名称')
    return
  }
  if (!selectedFile.value) {
    message.warning('请选择要上传的数据文件')
    return
  }
  const validation = kbFileError(selectedFile.value, true)
  if (validation) { error.value = validation; return }

  const request = ++epoch
  const kbId = target.value.id
  const qaName = name.value.trim()
  const file = selectedFile.value
  uploading.value = true
  emit('busy', true)
  const confirmed = await new Promise<boolean>(resolve => {
    confirmation = dialog.warning({ title: '确认上传参考问答', content: '将文件保存至「' + target.value?.name + ' / ' + qaName + '」。如存在同名集合，将覆盖当前内容并升级版本。',
      positiveText: '确认上传', negativeText: '取消', onPositiveClick: () => resolve(true), onNegativeClick: () => resolve(false),
      onClose: () => resolve(false), onMaskClick: () => resolve(false), onAfterLeave: () => resolve(false) })
  })
  if (!confirmed || request !== epoch || !props.show) { if (request === epoch) { uploading.value = false; emit('busy', false) }; return }
  error.value = ''
  try {
    await api.kb.uploadGoldQA(kbId, file, qaName)
    if (request !== epoch || !props.show) return
    message.success('参考问答集已保存')
    uploading.value = false
    emit('busy', false)
    emit('update:show', false)
    emit('success', kbId)
  } catch (err: unknown) {
    if (request !== epoch) return
    error.value = getErrorMessage(err, '保存结果未确认') + '；文件保留，请先刷新问答目录确认是否已保存，再重试。'
    emit('failure', err)
  } finally {
    if (request === epoch) { uploading.value = false; emit('busy', false) }
  }
}
/** 在途上传不声称可取消服务端写入，关闭操作等到当前请求完成。 */
function close(show: boolean) { if (!uploading.value) emit('update:show', show) }
onBeforeUnmount(() => { epoch += 1; confirmation?.destroy() })
</script>

<style scoped>
.upload-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.gold-upload-modal { font-size: var(--font-size-base); color: var(--text-primary); line-height: 1.7; }
.gold-upload-modal :deep(.n-button), .gold-upload-modal :deep(.n-input), .gold-upload-modal :deep(.n-upload) { font-size: var(--font-size-base); }
.gold-upload-help { color: var(--text-secondary); overflow-wrap: anywhere; }
.gold-upload-error { color: var(--danger); overflow-wrap: anywhere; margin: 0; }
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.field-label {
  font-size: var(--font-size-md);
  font-weight: 500;
  color: var(--text-secondary);
}
.field-label .req {
  color: var(--accent-error);
}
</style>
