<template>
  <section class="pilot-section" aria-labelledby="pilot-feedback-title">
    <div class="pilot-section-head">
      <div>
        <h2 id="pilot-feedback-title">4. 留下可复盘的试点证据</h2>
        <p>记录只保存计数、内部 ID 和人工反馈，不保存需求原文或用例正文。</p>
      </div>
      <span class="pilot-local-badge">仅保存在当前浏览器</span>
    </div>

    <div class="pilot-feedback-grid">
      <fieldset>
        <legend>这次是否节省了时间？</legend>
        <div class="pilot-feedback-options">
          <label v-for="option in outcomes" :key="option.value" :class="{ active: feedback.outcome === option.value }">
            <input v-model="feedback.outcome" type="radio" :value="option.value" />
            <span>{{ option.label }}</span>
          </label>
        </div>
      </fieldset>
      <label>
        <span class="pilot-field-label">是否愿意再次使用</span>
        <select v-model="useAgainChoice" class="pilot-select">
          <option value="">未填写</option>
          <option value="yes">愿意</option>
          <option value="no">不愿意</option>
          <option value="unsure">不确定</option>
        </select>
      </label>
      <label>
        <span class="pilot-field-label">大致节省时间（分钟）</span>
        <input
          v-model="minutesInput"
          class="pilot-input"
          type="number"
          min="0"
          max="10000"
          inputmode="numeric"
          placeholder="不知道可以不填"
        />
      </label>
      <label>
        <span class="pilot-field-label">最大阻力</span>
        <select v-model="feedback.biggestFriction" class="pilot-select">
          <option value="">请选择</option>
          <option>不知道该写什么需求</option>
          <option>生成等待时间</option>
          <option>用例内容需要大改</option>
          <option>找不到需求依据</option>
          <option>编辑字段不方便</option>
          <option>导出格式不合适</option>
          <option>其他</option>
        </select>
      </label>
    </div>
    <label class="pilot-feedback-note">
      <span class="pilot-field-label">补充说明</span>
      <textarea
        v-model="feedback.note"
        class="pilot-textarea compact"
        rows="3"
        maxlength="1000"
        placeholder="例如：最耗时的是核对哪个分支、哪一步不敢点、希望下次改进什么。"
      />
    </label>

    <div v-if="error" class="pilot-alert error" role="alert">{{ error }}</div>
    <div class="pilot-actions">
      <button class="btn btn-primary" type="button" :disabled="!canSave" @click="save">
        保存本次试点记录
      </button>
      <span v-if="!canSave" class="pilot-help">至少完成一次生成后才能保存。</span>
    </div>

    <div v-if="rows.length" class="pilot-history">
      <div class="pilot-history-head">
        <h3>最近试点记录</h3>
        <span>最多保留 20 条，不跨设备同步</span>
      </div>
      <div class="pilot-history-list">
        <article v-for="row in rows" :key="row.id">
          <div class="pilot-history-main">
            <strong>{{ row.sourceName || '未命名试点' }}</strong>
            <span>
              {{ formatTime(row.createdAt) }} · 选 {{ row.selectedCount }}/{{ row.candidateCount }} 条 ·
              {{ row.savedSetId ? '已保存草稿' : '未保存草稿' }}
            </span>
          </div>
          <div class="pilot-history-actions">
            <button class="btn btn-secondary btn-sm" type="button" @click="download(row)">下载报告</button>
            <button class="btn btn-ghost btn-sm" type="button" @click="remove(row.id)">删除</button>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'

import {
  buildPilotMarkdownReport,
  makePilotRunId,
  readPilotRuns,
  removePilotRun,
  savePilotRun,
  type PilotFeedback,
  type PilotFeedbackOutcome,
  type PilotRunRecord,
} from '../../utils/pilot.ts'
import { getErrorMessage } from '../../utils/error.ts'

const props = defineProps<{
  record: PilotRunRecord
}>()

const emit = defineEmits<{
  saved: [record: PilotRunRecord]
}>()

const outcomes: Array<{ value: PilotFeedbackOutcome; label: string }> = [
  { value: 'yes', label: '是，节省了' },
  { value: 'maybe', label: '不确定' },
  { value: 'no', label: '没有节省' },
]

const feedback = reactive<PilotFeedback>({ ...props.record.feedback })
const useAgainChoice = ref(
  feedback.wouldUseAgain === true ? 'yes' : feedback.wouldUseAgain === false ? 'no' : '',
)
const minutesInput = ref<string | number>(feedback.minutesSaved === null ? '' : feedback.minutesSaved)
const rows = ref<PilotRunRecord[]>(readPilotRuns())
const error = ref('')

const canSave = computed(() => props.record.candidateCount > 0)

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function buildRecord(): PilotRunRecord {
  const rawMinutes = String(minutesInput.value ?? '').trim()
  const minutes = rawMinutes === '' ? null : Number(rawMinutes)
  return {
    ...props.record,
    id: props.record.id || makePilotRunId(),
    createdAt: props.record.createdAt || new Date().toISOString(),
    feedback: {
      outcome: feedback.outcome,
      wouldUseAgain: useAgainChoice.value === 'yes' ? true : useAgainChoice.value === 'no' ? false : null,
      minutesSaved: Number.isFinite(minutes) && Number(minutes) >= 0 ? Math.round(Number(minutes)) : null,
      biggestFriction: feedback.biggestFriction,
      note: feedback.note,
    },
  }
}

function save(): void {
  error.value = ''
  try {
    const saved = buildRecord()
    rows.value = savePilotRun(saved)
    emit('saved', saved)
  } catch (cause) {
    error.value = getErrorMessage(cause, '试点记录保存失败')
  }
}

function download(record: PilotRunRecord): void {
  const blob = new Blob([buildPilotMarkdownReport(record)], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `pilot-${record.createdAt.slice(0, 10)}-${record.id.slice(0, 8)}.md`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function remove(id: string): void {
  try {
    rows.value = removePilotRun(id)
  } catch (cause) {
    error.value = getErrorMessage(cause, '试点记录删除失败')
  }
}
</script>
