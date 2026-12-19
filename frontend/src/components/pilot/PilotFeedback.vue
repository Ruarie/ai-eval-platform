<template>
  <section class="pilot-section" aria-labelledby="pilot-feedback-title">
    <div class="pilot-section-head">
      <div>
        <h2 id="pilot-feedback-title">4. 留下可复盘的试点证据</h2>
        <p>反馈保存到当前账号；最近运行摘要仍只保存在本浏览器，不包含需求原文或用例正文。</p>
      </div>
      <span class="pilot-local-badge">{{ loading ? '读取反馈中…' : serverFeedback ? '账号反馈已同步' : '账号反馈' }}</span>
    </div>

    <fieldset class="pilot-rating-field">
      <legend>总体评分</legend>
      <div class="pilot-rating-row" role="radiogroup" aria-label="总体评分">
        <button
          v-for="score in [1, 2, 3, 4, 5]"
          :key="score"
          type="button"
          role="radio"
          :aria-label="`${score} 分`"
          :aria-checked="overallRating === score"
          :class="{ selected: overallRating === score }"
          @click="overallRating = score"
        >
          {{ score }}
        </button>
        <span>{{ ratingLabels[overallRating || 0] || '请选择 1 到 5 分' }}</span>
      </div>
    </fieldset>

    <div class="pilot-feedback-grid">
      <label>
        <span class="pilot-field-label">完成耗时（分钟）</span>
        <input
          v-model="minutesSpent"
          class="pilot-input"
          type="number"
          min="1"
          max="480"
          inputmode="numeric"
          placeholder="1–480"
        />
      </label>
      <label>
        <span class="pilot-field-label">最有价值环节</span>
        <select v-model="mostValuable" class="pilot-select">
          <option value="">请选择</option>
          <option v-for="(label, value) in PILOT_VALUE_LABELS" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>
    </div>

    <div class="pilot-check-grid">
      <label>
        <input v-model="completedWithoutHelp" type="checkbox" />
        <span>无需开发人员帮助即可完成</span>
      </label>
      <label>
        <input v-model="wouldRecommend" type="checkbox" />
        <span>愿意推荐给同类团队</span>
      </label>
      <label>
        <input v-model="allowFollowUp" type="checkbox" />
        <span>允许后续回访</span>
      </label>
    </div>

    <label class="pilot-feedback-note">
      <span class="pilot-field-label">最大阻力或最想保留的能力</span>
      <textarea
        v-model="painPoint"
        class="pilot-textarea compact"
        rows="3"
        maxlength="2000"
        placeholder="例如：找到入口、改写步骤、等待时间、评审或导出"
      />
    </label>

    <div v-if="error" class="pilot-alert error" role="alert">{{ error }}</div>
    <div class="pilot-actions">
      <button class="btn btn-primary" type="button" :disabled="!canSave || saving" @click="save">
        {{ saving ? '正在保存反馈…' : serverFeedback ? '更新我的反馈' : '提交反馈' }}
      </button>
      <span v-if="!canSave" class="pilot-help">至少完成一次生成后才能保存。</span>
      <span v-else-if="serverFeedback" class="pilot-help">最近更新：{{ formatTime(serverFeedback.updated_at) }}</span>
    </div>

    <section v-if="isAdmin" class="pilot-admin-summary" aria-labelledby="pilot-feedback-summary-title">
      <div class="pilot-history-head">
        <h3 id="pilot-feedback-summary-title">试点反馈汇总</h3>
        <span>{{ summary ? `${summary.total} 份` : '读取中…' }}</span>
      </div>
      <p v-if="summaryError" class="pilot-help">{{ summaryError }}</p>
      <p v-else-if="summary && !summary.total" class="pilot-help">还没有成员提交反馈。</p>
      <template v-else-if="summary">
        <dl class="pilot-summary-grid">
          <div><dt>平均评分</dt><dd>{{ summary.average_rating ?? '—' }}<small v-if="summary.average_rating !== null"> / 5</small></dd></div>
          <div><dt>独立完成</dt><dd>{{ formatRate(summary.independent_completion_rate) }}</dd></div>
          <div><dt>愿意推荐</dt><dd>{{ formatRate(summary.recommend_rate) }}</dd></div>
          <div><dt>平均耗时</dt><dd>{{ summary.average_minutes ?? '—' }}<small v-if="summary.average_minutes !== null"> 分</small></dd></div>
        </dl>
        <ul class="pilot-value-list" aria-label="最有价值环节分布">
          <li v-for="item in summary.by_valuable" :key="item.value">
            <span>{{ PILOT_VALUE_LABELS[item.value] }}</span><strong>{{ item.count }}</strong>
          </li>
        </ul>
        <div v-if="summary.recent.length" class="pilot-summary-recent">
          <h4>最近反馈</h4>
          <article v-for="item in summary.recent.slice(0, 5)" :key="item.id">
            <strong>{{ item.username }} · {{ item.overall_rating }} 分 · {{ item.minutes_spent }} 分钟</strong>
            <p>{{ item.pain_point || '未填写文字反馈' }}</p>
          </article>
        </div>
      </template>
    </section>

    <div v-if="rows.length" class="pilot-history">
      <div class="pilot-history-head">
        <h3>本地运行报告</h3>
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
            <button class="btn btn-ghost btn-sm" type="button" @click="remove(row.id)">删除本地报告</button>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api } from '../../api/http.ts'
import type {
  PilotFeedback as ServerPilotFeedback,
  PilotFeedbackInput,
  PilotFeedbackSummary,
  PilotValue,
} from '../../api/types.ts'
import { useAuthStore } from '../../stores/auth.ts'
import { getErrorMessage } from '../../utils/error.ts'
import {
  buildPilotMarkdownReport,
  makePilotRunId,
  PILOT_VALUE_LABELS,
  readPilotRuns,
  removePilotRun,
  savePilotRun,
  type PilotFeedback,
  type PilotRunRecord,
} from '../../utils/pilot.ts'

const props = defineProps<{
  record: PilotRunRecord
}>()

const emit = defineEmits<{
  saved: [record: PilotRunRecord]
}>()

const auth = useAuthStore()
const isAdmin = computed(() => auth.user?.role === 'admin')
const ratingLabels: Record<number, string> = {
  1: '很不满意',
  2: '较不满意',
  3: '一般',
  4: '满意',
  5: '非常满意',
}

const overallRating = ref<number | null>(null)
const minutesSpent = ref<string | number>('')
const mostValuable = ref<PilotValue | ''>('')
const completedWithoutHelp = ref(false)
const wouldRecommend = ref(false)
const allowFollowUp = ref(false)
const painPoint = ref('')
const serverFeedback = ref<ServerPilotFeedback | null>(null)
const summary = ref<PilotFeedbackSummary | null>(null)
const summaryError = ref('')
const rows = ref<PilotRunRecord[]>(readPilotRuns())
const error = ref('')
const loading = ref(false)
const saving = ref(false)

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

function formatRate(value: number | null): string {
  return value === null ? '—' : `${(value * 100).toFixed(1)}%`
}

/** 将服务端反馈覆盖到表单，避免页面显示旧草稿值。 */
function applyServerFeedback(row: ServerPilotFeedback): void {
  serverFeedback.value = row
  overallRating.value = row.overall_rating
  minutesSpent.value = row.minutes_spent
  mostValuable.value = row.most_valuable
  completedWithoutHelp.value = row.completed_without_help
  wouldRecommend.value = row.would_recommend
  painPoint.value = row.pain_point
  allowFollowUp.value = row.allow_follow_up
}

/** 管理员聚合独立失败，不影响成员自己的反馈保存。 */
async function loadSummary(): Promise<void> {
  if (!isAdmin.value) return
  summaryError.value = ''
  try {
    summary.value = await api.pilot.feedbackSummary()
  } catch (cause) {
    summaryError.value = getErrorMessage(cause, '试点反馈汇总读取失败')
  }
}

onMounted(async () => {
  loading.value = true
  try {
    const existing = await api.pilot.myFeedback()
    if (existing) {
      applyServerFeedback(existing)
      emit('saved', props.record)
    }
  } catch (cause) {
    error.value = getErrorMessage(cause, '读取已保存的试点反馈失败')
  } finally {
    loading.value = false
  }
  await loadSummary()
})

function validatePayload(): PilotFeedbackInput | null {
  if (overallRating.value === null || overallRating.value < 1 || overallRating.value > 5) {
    error.value = '请选择 1 到 5 分的总体评分'
    return null
  }
  const minutes = Number(String(minutesSpent.value ?? '').trim())
  if (!Number.isInteger(minutes) || minutes < 1 || minutes > 480) {
    error.value = '完成耗时必须是 1 到 480 之间的整数分钟'
    return null
  }
  if (!mostValuable.value) {
    error.value = '请选择最有价值环节'
    return null
  }
  if (painPoint.value.length > 2000) {
    error.value = '文字反馈不能超过 2000 字'
    return null
  }
  return {
    overall_rating: overallRating.value,
    completed_without_help: completedWithoutHelp.value,
    minutes_spent: minutes,
    most_valuable: mostValuable.value,
    would_recommend: wouldRecommend.value,
    pain_point: painPoint.value.trim(),
    allow_follow_up: allowFollowUp.value,
    case_set_id: props.record.savedSetId || serverFeedback.value?.case_set_id || null,
  }
}

/** 先保存账号反馈，再把同一事实写入本地运行报告；服务端失败不伪装成功。 */
async function save(): Promise<void> {
  if (saving.value) return
  error.value = ''
  const payload = validatePayload()
  if (!payload) return
  saving.value = true
  try {
    const saved = await api.pilot.saveFeedback(payload)
    applyServerFeedback(saved)
    const localFeedback: PilotFeedback = {
      overallRating: saved.overall_rating,
      completedWithoutHelp: saved.completed_without_help,
      minutesSpent: saved.minutes_spent,
      mostValuable: saved.most_valuable,
      wouldRecommend: saved.would_recommend,
      painPoint: saved.pain_point,
      allowFollowUp: saved.allow_follow_up,
      outcome: saved.completed_without_help ? 'yes' : 'no',
      wouldUseAgain: saved.would_recommend,
      minutesSaved: null,
      biggestFriction: saved.pain_point,
      note: saved.pain_point,
    }
    const savedRecord: PilotRunRecord = {
      ...props.record,
      id: props.record.id || makePilotRunId(),
      createdAt: props.record.createdAt || new Date().toISOString(),
      feedback: localFeedback,
    }
    rows.value = savePilotRun(savedRecord)
    emit('saved', savedRecord)
    await loadSummary()
  } catch (cause) {
    error.value = getErrorMessage(cause, '试点反馈保存失败')
  } finally {
    saving.value = false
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
    error.value = getErrorMessage(cause, '本地试点报告删除失败')
  }
}
</script>

<style scoped>
.pilot-rating-field {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  margin: 0 0 14px;
}
.pilot-rating-field legend { padding: 0 4px; font-size: var(--font-size-sm); color: var(--text-secondary); }
.pilot-rating-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pilot-rating-row button {
  width: 38px; height: 38px; border: 1px solid var(--border-strong); border-radius: 50%;
  background: var(--bg-card); color: var(--text-primary); cursor: pointer; font-weight: 700;
}
.pilot-rating-row button.selected {
  border-color: var(--accent-solid); background: var(--accent-solid); color: var(--brand-ink);
}
.pilot-rating-row span { color: var(--text-secondary); font-size: var(--font-size-sm); }
.pilot-check-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 18px; margin: 12px 0;
}
.pilot-check-grid label { display: flex; align-items: center; gap: 8px; color: var(--text-secondary); }
.pilot-admin-summary { margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--border-subtle); }
.pilot-summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; margin: 12px 0; }
.pilot-summary-grid div { background: var(--bg-elevated); border-radius: var(--radius-md); padding: 10px 12px; }
.pilot-summary-grid dt { color: var(--text-tertiary); font-size: var(--font-size-xs); }
.pilot-summary-grid dd { margin: 4px 0 0; color: var(--text-primary); font-size: var(--font-size-xl); font-weight: 700; }
.pilot-summary-grid small { font-size: var(--font-size-xs); font-weight: 400; color: var(--text-secondary); }
.pilot-value-list { list-style: none; display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 6px 12px; padding: 0; margin: 0 0 12px; }
.pilot-value-list li { display: flex; justify-content: space-between; color: var(--text-secondary); font-size: var(--font-size-sm); }
.pilot-summary-recent h4 { margin: 12px 0 8px; }
.pilot-summary-recent article { padding: 8px 0; border-top: 1px solid var(--border-subtle); }
.pilot-summary-recent p { margin: 4px 0 0; color: var(--text-secondary); white-space: pre-wrap; }
</style>
