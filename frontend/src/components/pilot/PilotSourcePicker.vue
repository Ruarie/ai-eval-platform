<template>
  <section class="pilot-section" aria-labelledby="pilot-source-title">
    <div class="pilot-section-head">
      <div>
        <h2 id="pilot-source-title">1. 准备一份真实需求</h2>
        <p>优先使用获准脱敏的原文；平台最多把前 20,000 字符交给生成模型。</p>
      </div>
      <span class="pilot-limit-badge">单次来源上限 20,000 字</span>
    </div>

    <div class="pilot-segmented" role="tablist" aria-label="需求来源">
      <button
        v-for="item in modes"
        :key="item.value"
        type="button"
        role="tab"
        :aria-selected="mode === item.value"
        :class="{ active: mode === item.value }"
        @click="switchMode(item.value)"
      >
        {{ item.label }}
      </button>
    </div>

    <Transition name="tab-swap" mode="out-in">
    <div v-if="mode === 'sample'" key="sample" class="pilot-source-body">
      <div class="pilot-sample-list" role="radiogroup" aria-label="内置示例需求">
        <button
          v-for="sample in PILOT_SAMPLES"
          :key="sample.id"
          type="button"
          role="radio"
          :aria-checked="sampleId === sample.id"
          :class="['pilot-sample-option', { active: sampleId === sample.id }]"
          @click="sampleId = sample.id"
        >
          <strong>{{ sample.name }}</strong>
          <span>{{ sample.scenario }}</span>
        </button>
      </div>
      <pre class="pilot-source-preview">{{ selectedSample?.source }}</pre>
    </div>

    <div v-else-if="mode === 'text'" key="text" class="pilot-source-body">
      <label class="pilot-field-label" for="pilot-source-name">需求名称</label>
      <input
        id="pilot-source-name"
        v-model="sourceName"
        class="pilot-input"
        maxlength="80"
        placeholder="例如：手机号登录需求（留空时取正文一级标题或文件名）"
        @input="markDirty"
      />
      <label class="pilot-field-label" for="pilot-source-textarea">粘贴需求正文</label>
      <textarea
        id="pilot-source-textarea"
        v-model="sourceText"
        class="pilot-textarea"
        rows="10"
        placeholder="建议保留 FR-01、NFR-01 等编号，便于后续版本比较。"
        @input="clearUploadedDocument"
      />
      <div class="pilot-upload-row">
        <label class="btn btn-secondary pilot-file-button">
          <input
            ref="fileInput"
            type="file"
            accept=".md,.txt,.html,.pdf,.doc,.docx,.xlsx,.csv,.json,.yaml,.yml"
            :disabled="uploading"
            @change="handleFile"
          />
          {{ uploading ? `上传中 ${uploadProgress}%` : '上传 Word / PDF / 表格' }}
        </label>
        <span v-if="uploadedName" class="pilot-upload-note">
          已上传 {{ uploadedName }}，将使用服务端安全解析；重新编辑正文会改用文本来源。
        </span>
        <span v-else class="pilot-upload-note">扫描 PDF 与旧版 DOC 不承诺可读取，失败时请粘贴文字。</span>
      </div>
    </div>

    <div v-else key="github" class="pilot-source-body">
      <label class="pilot-field-label" for="pilot-github-url">公开 GitHub Issue 地址</label>
      <div class="pilot-inline-form">
        <input
          id="pilot-github-url"
          v-model="githubUrl"
          class="pilot-input"
          type="url"
          inputmode="url"
          placeholder="https://github.com/owner/repo/issues/123"
          @keydown.enter.prevent="prepare"
        />
      </div>
      <p class="pilot-help">
        只读取公开仓库 Issue，固定访问 api.github.com，不需要也不会读取浏览器中的 GitHub 凭据。私有 Issue 请先脱敏后粘贴。
      </p>
    </div>
    </Transition>

    <div v-if="error" class="pilot-alert error" role="alert">{{ error }}</div>
    <div v-if="prepared && !dirty" class="pilot-ready-strip" role="status">
      <span class="pilot-ready-dot" aria-hidden="true"></span>
      <div>
        <strong>{{ prepared.name }}</strong>
        <span>
          已解析 {{ prepared.result.requirements.length }} 条带编号需求，
          {{ prepared.result.source_text.length.toLocaleString() }} 字符
          <template v-if="prepared.result.source_truncated">（原文已按平台上限裁剪）</template>
        </span>
      </div>
    </div>

    <div class="pilot-actions">
      <button class="btn btn-primary" type="button" :disabled="!canPrepare || loading" @click="prepare">
        {{ loading ? '正在解析来源…' : prepared && !dirty ? '重新解析' : '解析并继续' }}
      </button>
      <button v-if="prepared" class="btn btn-ghost" type="button" :disabled="loading" @click="emitClear">
        清空本次结果
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { api } from '../../api/http.ts'
import { getErrorMessage } from '../../utils/error.ts'
import {
  fetchGitHubIssue,
  inferPilotSourceName,
  parseGitHubIssueUrl,
  PILOT_SAMPLES,
  type PilotPreparedSource,
  type PilotSample,
} from '../../utils/pilot.ts'

type SourceMode = 'sample' | 'text' | 'github'

const emit = defineEmits<{
  prepared: [value: PilotPreparedSource]
  clear: []
}>()

const modes: Array<{ value: SourceMode; label: string }> = [
  { value: 'sample', label: '示例需求' },
  { value: 'text', label: '粘贴或文件' },
  { value: 'github', label: 'GitHub Issue' },
]

const mode = ref<SourceMode>('sample')
const sampleId = ref(PILOT_SAMPLES[0].id)
const sourceName = ref('')
const sourceText = ref('')
const githubUrl = ref('')
const uploadedDocumentId = ref('')
const uploadedName = ref('')
const uploading = ref(false)
const uploadProgress = ref(0)
const fileInput = ref<HTMLInputElement | null>(null)
const loading = ref(false)
const error = ref('')
const prepared = ref<PilotPreparedSource | null>(null)
const dirty = ref(false)
let controller: AbortController | null = null
let uploadToken = 0

const selectedSample = computed<PilotSample | undefined>(() => (
  PILOT_SAMPLES.find((item) => item.id === sampleId.value)
))

const canPrepare = computed(() => {
  if (mode.value === 'sample') return Boolean(selectedSample.value)
  if (mode.value === 'text') return Boolean(uploadedDocumentId.value || sourceText.value.trim())
  return parseGitHubIssueUrl(githubUrl.value) !== null
})

function markDirty(): void {
  dirty.value = true
  error.value = ''
}

function abortPending(): void {
  controller?.abort()
  controller = null
}

function switchMode(next: SourceMode): void {
  if (mode.value === next) return
  abortPending()
  uploadToken += 1
  uploading.value = false
  uploadProgress.value = 0
  mode.value = next
  loading.value = false
  error.value = ''
  markDirty()
}

watch(sampleId, markDirty)
watch(sourceName, markDirty)
watch(githubUrl, markDirty)

function clearUploadedDocument(): void {
  uploadToken += 1
  uploading.value = false
  uploadedDocumentId.value = ''
  uploadedName.value = ''
  uploadProgress.value = 0
  markDirty()
}

async function handleFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  abortPending()
  const token = ++uploadToken
  error.value = ''
  uploading.value = true
  uploadProgress.value = 0
  try {
    const uploaded = await api.files.upload(file, (percent) => { uploadProgress.value = percent }, 120_000)
    if (token !== uploadToken || mode.value !== 'text') return
    uploadedName.value = uploaded.filename
    if (!sourceName.value.trim()) {
      sourceName.value = file.name.replace(/\.[^.]+$/, '').slice(0, 80)
    }
    if (api.isMock()) {
      const extension = file.name.split('.').pop()?.toLowerCase() || ''
      if (!['md', 'txt', 'html', 'csv', 'json', 'yaml', 'yml'].includes(extension)) {
        uploadedName.value = ''
        error.value = '示例 Mock 模式只读取文本类文件；Word/PDF 请在实时 API 模式验证。'
        return
      }
      uploadedDocumentId.value = ''
      const text = await file.text()
      if (token !== uploadToken || mode.value !== 'text') return
      sourceText.value = text
    } else {
      uploadedDocumentId.value = uploaded.id
      sourceText.value = ''
    }
    markDirty()
  } catch (cause) {
    if (token === uploadToken) error.value = getErrorMessage(cause, '文件上传失败')
  } finally {
    if (token === uploadToken) uploading.value = false
    if (fileInput.value) fileInput.value.value = ''
  }
}

async function prepare(): Promise<void> {
  if (!canPrepare.value || loading.value) return
  abortPending()
  const requestController = new AbortController()
  controller = requestController
  loading.value = true
  error.value = ''
  try {
    let kind: PilotPreparedSource['kind'] = mode.value
    let name = ''
    let url: string | null = null
    let payload: { source_text?: string; source_doc_id?: string }
    if (mode.value === 'sample') {
      const sample = selectedSample.value
      if (!sample) return
      name = sample.name
      payload = { source_text: sample.source }
    } else if (mode.value === 'text') {
      const fallbackName = uploadedName.value
        ? uploadedName.value.replace(/\.[^.]+$/, '')
        : '粘贴的需求正文'
      const displayName = sourceName.value.trim()
        || inferPilotSourceName(sourceText.value, fallbackName)
      if (uploadedDocumentId.value) {
        kind = 'file'
        name = displayName || '上传的需求文档'
        payload = { source_doc_id: uploadedDocumentId.value }
      } else {
        kind = uploadedName.value ? 'file' : 'text'
        name = displayName
        payload = { source_text: sourceText.value.trim() }
      }
    } else {
      const issue = await fetchGitHubIssue(githubUrl.value, { signal: requestController.signal })
      const target = parseGitHubIssueUrl(githubUrl.value)
      kind = 'github'
      name = target ? `GitHub ${target.owner}/${target.repo}#${target.number}` : issue.title
      url = issue.htmlUrl
      payload = { source_text: issue.sourceText }
    }
    const result = await api.cases.prepareCompareSource(payload, requestController.signal)
    if (requestController.signal.aborted) return
    prepared.value = { kind, name, url, result }
    dirty.value = false
    emit('prepared', prepared.value)
  } catch (cause) {
    if (!requestController.signal.aborted) error.value = getErrorMessage(cause, '需求来源解析失败')
  } finally {
    if (controller === requestController) {
      controller = null
      loading.value = false
    }
  }
}

function emitClear(): void {
  abortPending()
  uploadToken += 1
  uploading.value = false
  loading.value = false
  prepared.value = null
  dirty.value = false
  error.value = ''
  emit('clear')
}

onBeforeUnmount(abortPending)
</script>
