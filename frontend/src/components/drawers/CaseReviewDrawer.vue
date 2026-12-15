<template>
  <n-drawer :show="show" width="min(760px, 94vw)" @update:show="updateShow">
    <n-drawer-content :title="`AI 评审 · ${setName || '当前用例集'}`" closable>
      <div v-if="blockedReason" class="review-warning" role="status">{{ blockedReason }}</div>
      <div v-if="staleReason" class="review-warning" role="status">{{ staleReason }}</div>
      <div class="review-source">
        <label for="case-review-source">评审来源</label>
        <select id="case-review-source" v-model="sourceBaselineId" :disabled="loading">
          <option value="">沿用生成来源；无来源时仅做结构评审</option>
          <option v-for="baseline in baselines" :key="baseline.id" :value="baseline.id">
            {{ baseline.name }} · v{{ baseline.revision }}
          </option>
        </select>
        <button v-if="!baselines.length" class="btn btn-secondary btn-sm" :disabled="loading || sourceLoading" @click="loadBaselines">
          {{ sourceLoading ? '加载中…' : '查找已确认基线' }}
        </button>
        <p v-if="sourceHint" role="status">{{ sourceHint }}</p>
      </div>
      <div v-if="loading" class="review-state">
        正在评审 {{ caseCount ?? '全部' }} 条已保存用例（覆盖 / 可执行性 / 重复 / 分布），通常需要 20–60 秒…
      </div>

      <div v-else-if="error" class="review-state">
        <div class="review-error">{{ error }}</div>
        <button class="btn btn-secondary btn-sm" :disabled="!!blockedReason" @click="run">重试</button>
      </div>

      <template v-else-if="review">
        <div class="review-head">
          <div class="score-block">
            <span class="score" :class="staleReason ? 'score-stale' : `score-${review.verdict}`">{{ review.score }}</span>
            <span class="verdict">{{ verdictLabel }}</span>
          </div>
          <div class="head-meta">
            <div class="review-meta small tertiary">
              <span>评审 {{ reviewedCaseCount }} 条用例 · {{ reviewedAt }}</span>
              <span>评审修订 {{ revisionLabel(review.revision) }} · 当前 {{ revisionLabel(setRevision) }}</span>
              <span v-if="review.source_kind === 'structure'">本次仅做结构评审，无需求可对照</span>
              <span v-else-if="review.source_kind === 'baseline'">本次使用已确认需求基线</span>
              <span v-else-if="review.source_kind === 'generation'">本次沿用生成来源</span>
              <span v-if="review.source_truncated">需求超过 2 万字，仅评审前 2 万字</span>
            </div>
            <button class="btn btn-secondary btn-sm" :disabled="!!blockedReason" @click="run">重新评审</button>
          </div>
        </div>

        <p v-if="review.summary" class="review-summary">{{ review.summary }}</p>

        <div class="dimensions">
          <div v-for="item in dimensions" :key="item.key" class="dimension" :data-dimension="item.key">
            <div class="dim-head">
              <span class="small">{{ item.label }}</span>
              <span class="mono small dim-score" :class="item.tone">{{ item.score ?? '—' }}</span>
            </div>
            <div v-if="item.score !== null" class="dim-bar"><i :style="{ width: `${item.score}%` }" :class="item.tone"></i></div>
            <p v-if="item.note" class="small tertiary dim-note">{{ item.note }}</p>
          </div>
        </div>

        <div v-if="review.issues.length" class="issue-block">
          <div class="issue-title">发现 {{ review.issues.length }} 个问题</div>
          <div v-for="(issue, index) in review.issues" :key="index" class="issue">
            <div class="issue-head">
              <span class="chip">{{ typeLabel(issue.type) }}</span>
              <span class="issue-case">{{ issue.case || '（缺失）' }}</span>
            </div>
            <p class="issue-detail">{{ issue.detail }}</p>
            <p v-if="issue.fix" class="issue-fix"><b>建议：</b>{{ issue.fix }}</p>
          </div>
        </div>
        <div v-else class="issue-block">
          <div class="issue-title good">未发现明显问题</div>
        </div>
      </template>
      <div v-else class="review-state">
        <p>评审只读取已保存版本；保存后请手动开始，不会自动调用模型。</p>
        <button class="btn btn-secondary btn-sm" :disabled="!!blockedReason" @click="run">开始评审</button>
      </div>
      <p class="review-boundary">AI 评分不代表用例已执行或业务正确；仍需人工核对需求、业务分支与预期结果。</p>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { api } from '../../api/http'
import type { RequirementBaseline } from '../../api/types'
import { getErrorMessage } from '../../utils/error'

const props = defineProps<{
  show: boolean
  setId: string
  setName?: string
  caseCount?: number
  setRevision?: number | null
  hasUnsavedChanges?: boolean
  busy?: boolean
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'reviewed', setId: string, review: Review): void
}>()

/** 已保存版本的评审事实；是否仍适用于当前页面另外核对，不修改服务端结论。 */
type Review = Awaited<ReturnType<typeof api.cases.reviewSet>>

const DIMENSION_LABELS: Record<string, string> = {
  coverage: '覆盖度',
  executability: '可执行性',
  dedup: '去重与冗余',
  distribution: '策略分布',
}
const TYPE_LABELS: Record<string, string> = {
  coverage: '覆盖',
  executability: '可执行性',
  dedup: '重复',
  distribution: '分布',
}
const VERDICT_LABELS: Record<string, string> = {
  pass: '通过',
  needs_fix: '待修改',
  reject: '不通过',
}

const review = ref<Review | null>(null)
const loading = ref(false)
const error = ref('')
let requestGeneration = 0
let sourceGeneration = 0
const sourceBaselineId = ref('')
const baselines = ref<RequirementBaseline[]>([])
const sourceLoading = ref(false)
const sourceHint = ref('')

/** 只读加载基线目录；切换目标后忽略迟到返回。 */
async function loadBaselines(): Promise<void> {
  if (sourceLoading.value) return
  const generation = ++sourceGeneration
  sourceLoading.value = true
  sourceHint.value = ''
  try {
    const rows = await api.requirements.listBaselines()
    if (generation !== sourceGeneration || !props.show) return
    baselines.value = rows.filter(row => row.status === 'confirmed' && row.requirement_count > 0)
    if (!baselines.value.length) sourceHint.value = '目录中没有可用的已确认需求基线。'
  } catch (err) {
    if (generation === sourceGeneration && props.show) sourceHint.value = getErrorMessage(err, '读取需求基线失败')
  } finally {
    if (generation === sourceGeneration) sourceLoading.value = false
  }
}

/** 修订号和条数必须是真正的非负整数，旧/损坏记录不能借类型转换冒充。 */
function validInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

const blockedReason = computed(() => {
  if (!props.setId) return '请先选择用例集。'
  if (props.busy) return '正在加载、保存或确认用例，请完成后再评审。'
  if (props.hasUnsavedChanges) return '有未保存的修改，请先保存后再评审。'
  if (!validInteger(props.setRevision)) return '尚未加载有效用例修订，请加载完成后再评审。'
  if (props.caseCount === 0) return '用例集为空，请先添加用例。'
  return ''
})

const reviewedCaseCount = computed(() => validInteger(review.value?.case_count) ? review.value.case_count : '未知')

const staleReason = computed(() => {
  const result = review.value
  if (!result) return ''
  if (!validInteger(result.revision) || !validInteger(props.setRevision)) return '评审缺少有效修订信息，请重新评审。'
  if (result.revision !== props.setRevision) return '评审已过期，请对当前修订重新评审。'
  if (!validInteger(result.case_count) || !validInteger(props.caseCount) || result.case_count !== props.caseCount) {
    return `评审未覆盖当前全部用例（评审 ${reviewedCaseCount.value} 条，当前 ${validInteger(props.caseCount) ? props.caseCount : '未知'} 条），请重新评审。`
  }
  if (props.hasUnsavedChanges) return '此结果只针对已保存版本，不包含当前未保存修改。'
  return ''
})

/** 失效只阻止旧响应更新页面，不取消已经入队的后台评审作业。 */
function invalidateRequest(): void {
  requestGeneration++
  sourceGeneration++
  sourceBaselineId.value = ''
  baselines.value = []
  sourceHint.value = ''
  sourceLoading.value = false
  loading.value = false
  review.value = null
  error.value = ''
}

function updateShow(visible: boolean): void {
  if (!visible) invalidateRequest()
  emit('update:show', visible)
}

/** 只发起一个当前目标请求；成功、错误及 finally 均须核对同一代数。 */
async function run(): Promise<void> {
  if (!props.show || loading.value || blockedReason.value) return
  const targetId = props.setId
  const generation = ++requestGeneration
  const isCurrent = () => generation === requestGeneration && props.show && props.setId === targetId
  loading.value = true
  review.value = null
  error.value = ''
  try {
    const result = await api.cases.reviewSet(targetId, sourceBaselineId.value
      ? { source_baseline_id: sourceBaselineId.value }
      : undefined)
    if (isCurrent()) {
      review.value = result
      emit('reviewed', targetId, result)
    }
  } catch (err) {
    if (isCurrent()) error.value = getErrorMessage(err, '评审失败，请稍后重试')
  } finally {
    if (isCurrent()) loading.value = false
  }
}

watch(
  [() => props.show, () => props.setId],
  invalidateRequest,
  { immediate: true },
)

onBeforeUnmount(invalidateRequest)

const verdictLabel = computed(() => {
  const label = VERDICT_LABELS[review.value?.verdict || ''] || '—'
  return staleReason.value ? `历史结论：${label}` : label
})

const dimensions = computed(() => {
  const source = review.value?.dimensions || {}
  return Object.keys(DIMENSION_LABELS).map((key) => {
    const rawScore = source[key]?.score
    const score = typeof rawScore === 'number' && Number.isFinite(rawScore) ? Math.max(0, Math.min(100, rawScore)) : null
    return {
      key,
      label: DIMENSION_LABELS[key],
      score,
      note: source[key]?.note || '',
      tone: score === null ? 'tertiary' : score >= 80 ? 'good' : score >= 60 ? 'warn' : 'bad',
    }
  })
})

const reviewedAt = computed(() => {
  const value = review.value?.reviewed_at
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
})

function typeLabel(type: string): string {
  return TYPE_LABELS[type] || type || '其它'
}

function revisionLabel(revision: unknown): string {
  return validInteger(revision) ? `r${revision}` : '未知'
}
</script>

<style scoped>
.review-source {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--text-primary);
  font-size: var(--font-size-base);
}
.review-source select {
  max-width: 100%;
  min-height: 38px;
  color: var(--text-primary);
  background: var(--bg-panel, var(--bg-page));
  font: inherit;
}
.review-state {
  padding: 48px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-size-base);
  line-height: 1.7;
}

.review-warning {
  border: 1px solid var(--accent-warning);
  background: color-mix(in srgb, var(--accent-warning) 8%, transparent);
  color: var(--text-primary);
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: var(--font-size-base);
  line-height: 1.7;
  overflow-wrap: anywhere;
}

.review-boundary {
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
  line-height: 1.7;
  margin: 20px 0 0;
}

.review-error {
  color: var(--accent-error);
  margin-bottom: 10px;
}

.review-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.score-block {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.score {
  font-size: 34px;
  font-weight: 700;
  line-height: 1;
}

/* 语义颜色跟随明暗主题，避免浅色深绿文字在深色背景中失去对比。 */
.score-pass { color: var(--accent-success); }
.score-needs_fix { color: var(--accent-warning); }
.score-reject { color: var(--accent-error); }
.score-stale { color: var(--text-tertiary); }

.verdict {
  font-size: var(--font-size-md);
  color: var(--text-secondary);
}

.head-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  min-width: 0;
}

.review-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow-wrap: anywhere;
}

.review-summary {
  font-size: var(--font-size-base);
  line-height: 1.7;
  color: var(--text-secondary);
  background: rgba(15, 23, 42, 0.04);
  border-radius: 8px;
  padding: 10px 12px;
  margin: 0 0 14px;
  overflow-wrap: anywhere;
}

.dimensions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.dimension {
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  padding: 10px 12px;
}

.dim-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.dim-bar {
  height: 5px;
  border-radius: 3px;
  background: rgba(15, 23, 42, 0.08);
  overflow: hidden;
}

.dim-bar i {
  display: block;
  height: 100%;
  border-radius: 3px;
}

.dim-bar i.good { background: var(--accent-success); }
.dim-bar i.warn { background: var(--accent-warning); }
.dim-bar i.bad { background: var(--accent-error); }

.dim-note {
  margin: 6px 0 0;
  line-height: 1.6;
}

.issue-block {
  border-top: 1px solid var(--border, #e5e7eb);
  padding-top: 12px;
}

.issue-title {
  font-size: var(--font-size-md);
  font-weight: 600;
  margin-bottom: 10px;
}

.issue-title.good {
  color: var(--accent-success);
}

.issue {
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 10px;
}

.issue-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.issue-case {
  font-size: var(--font-size-base);
  font-weight: 500;
  word-break: break-all;
}

.issue-detail {
  font-size: var(--font-size-base);
  line-height: 1.65;
  color: var(--text-secondary);
  margin: 0 0 4px;
}

.issue-fix {
  font-size: var(--font-size-base);
  line-height: 1.65;
  color: var(--accent-success);
  margin: 0;
}
</style>
