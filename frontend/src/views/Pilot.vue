<template>
  <div class="pilot-shell">
    <header class="pilot-page-head">
      <div>
        <p class="pilot-kicker">受控试点工作台</p>
        <h1>把一份需求变成可核对、可导出的测试用例</h1>
        <p class="pilot-page-desc">
          这条路径只做四件事：读取来源、生成候选、核对证据、保存与导出。每个提示都说明依据边界，不把 AI 自检当成质量证明。
        </p>
      </div>
      <div class="pilot-head-actions">
        <router-link class="btn btn-secondary" to="/cases">完整用例工作台</router-link>
        <button
          v-if="source && !showImpact && canManageBaseline"
          class="btn btn-ghost"
          type="button"
          @click="showImpact = true"
        >
          分析已有基线改版
        </button>
      </div>
    </header>

    <ol class="pilot-progress" aria-label="试点进度">
      <li v-for="(step, index) in progressSteps" :key="step.label" :class="{ done: step.done, active: step.active }">
        <span class="pilot-progress-index">{{ step.done ? '✓' : index + 1 }}</span>
        <span>{{ step.label }}</span>
      </li>
    </ol>

    <PilotSourcePicker @prepared="acceptSource" @clear="clearSource" />

    <section v-if="source" class="pilot-section" aria-labelledby="pilot-generate-title">
      <div class="pilot-section-head">
        <div>
          <h2 id="pilot-generate-title">生成候选用例</h2>
          <p>目标条数是生成上限，模型实际返回可能少于该值；只有你选择并保存后才会形成草稿。</p>
        </div>
        <div class="pilot-generate-settings">
          <label>
            <span>目标上限</span>
            <select v-model.number="maxCount" class="pilot-select compact" :disabled="generationBusy">
              <option :value="20">20 · 快速核对</option>
              <option :value="45">45 · 默认</option>
              <option :value="60">60 · 复杂需求</option>
              <option :value="80">80 · 上限</option>
            </select>
          </label>
          <button
            class="btn btn-primary"
            type="button"
            :disabled="generationBusy"
            @click="startGeneration"
          >
            {{ generationBusy ? '正在生成…' : candidates.length ? '重新生成' : '开始生成' }}
          </button>
        </div>
      </div>

      <div v-if="generation.status !== 'idle'" :class="['pilot-generation-state', generation.status]">
        <div class="pilot-generation-status">
          <span v-if="generationBusy" class="pilot-spinner" aria-hidden="true"></span>
          <span v-else class="pilot-status-mark" aria-hidden="true"></span>
          <div>
            <strong>{{ generationHeadline }}</strong>
            <p>{{ generationDetail }}</p>
          </div>
          <time v-if="generation.elapsedMs !== null">{{ (generation.elapsedMs / 1000).toFixed(1) }}s</time>
        </div>

        <ol v-if="generation.history.length" class="pilot-job-timeline" aria-label="作业状态时间线">
          <li v-for="event in generation.history" :key="`${event.status}-${event.at}`">
            <span class="timeline-dot" :class="event.status"></span>
            <span>{{ statusLabel(event.status) }}</span>
            <time>{{ formatClock(event.at) }}</time>
          </li>
        </ol>

        <div v-if="generationDiagnosis" class="pilot-diagnosis" role="status">
          <div>
            <strong>{{ generationDiagnosis.title }}</strong>
            <p>{{ generationDiagnosis.cause }}</p>
            <p class="next">{{ generationDiagnosis.nextStep }}</p>
          </div>
          <div class="pilot-diagnosis-actions">
            <button
              v-if="generation.status === 'timeout' && generation.jobId"
              class="btn btn-secondary"
              type="button"
              :disabled="generationBusy"
              @click="refreshCurrentJob"
            >
              查询原作业状态
            </button>
            <button
              v-if="generation.status === 'failed' && generation.jobId && generationDiagnosis.canRetry"
              class="btn btn-primary"
              type="button"
              :disabled="generationBusy"
              @click="retryGeneration"
            >
              明确重试一次
            </button>
          </div>
        </div>
      </div>

      <div v-if="generation.status === 'succeeded' && candidates.length" class="pilot-generation-meta">
        <span>服务端返回 <strong>{{ candidates.length }}</strong> 条候选</span>
        <span v-if="droppedSummary">已整理：重复/策略配额等 {{ droppedSummary }} 条</span>
        <span v-if="generationScope?.batches?.length">批次 {{ generationScope.batches.length }}</span>
        <span v-if="generationScope?.requirements_truncated" class="warning-text">来源需求摘要发生截断</span>
      </div>
      <div v-else-if="generation.status === 'succeeded'" class="pilot-alert warning">
        后台作业已完成，但没有返回可采纳候选。请检查来源是否过短或模型输出是否被质量规则全部整理。
      </div>
    </section>

    <PilotCandidateReview
      v-if="source && candidates.length && generation.status === 'succeeded'"
      :key="reviewKey"
      :source="source.result"
      :candidates="candidates"
      :job-id="generation.jobId || undefined"
      :busy="saveBusy"
      :can-monitor-changes="canManageBaseline"
      @save="saveDraft"
    />

    <section v-if="savedSet" class="pilot-section pilot-saved" aria-labelledby="pilot-saved-title">
      <div class="pilot-section-head">
        <div>
          <p class="pilot-kicker">草稿已保存</p>
          <h2 id="pilot-saved-title">{{ savedSet.name }}</h2>
          <p>当前是待确认草稿，不会自动入库。可继续导出、进入完整工作台，或启用需求版本监测。</p>
        </div>
        <div class="pilot-saved-actions">
          <button class="btn btn-primary" type="button" :disabled="exportBusy" @click="exportExcel">
            {{ exportBusy ? '正在导出…' : '导出 Excel' }}
          </button>
          <router-link class="btn btn-secondary" :to="{ path: '/cases', query: { set_id: savedSet.id } }">
            在完整工作台打开
          </router-link>
        </div>
      </div>
      <dl class="pilot-saved-facts">
        <div><dt>草稿 ID</dt><dd class="mono">{{ savedSet.id }}</dd></div>
        <div><dt>保存条数</dt><dd>{{ savedSet.generated_count }}</dd></div>
        <div><dt>修订号</dt><dd>{{ savedSet.revision }}</dd></div>
      </dl>

      <div v-if="monitorBusy" class="pilot-progress-inline" role="status">
        <span class="pilot-spinner" aria-hidden="true"></span>
        正在创建需求基线并确认词面关联…
      </div>
      <div v-else-if="monitorError" class="pilot-alert error">
        <span>{{ monitorError }}</span>
        <button class="btn btn-secondary btn-sm" type="button" @click="retryMonitoring">重试启用监测</button>
      </div>
      <div v-else-if="baseline" class="pilot-baseline-strip success">
        <div>
          <strong>版本监测已启用：{{ baseline.name }}</strong>
          <span>
            {{ coverage ? `已确认关联 ${coverage.covered}/${coverage.total} 条需求，${coverage.coverage_percent}%` : '基线已绑定' }}
            · 自动确认 {{ confirmedLinkCount }} 条高置信度线索
          </span>
        </div>
        <button v-if="canManageBaseline" class="btn btn-secondary btn-sm" type="button" @click="showImpact = true">分析下一次改版</button>
      </div>
      <div v-else-if="!monitorRequested && lastReviewPayload" class="pilot-baseline-strip">
        <div>
          <strong>本次未启用版本监测</strong>
          <span v-if="canManageBaseline">草稿已经保存；如需以后追踪需求改版影响，可现在补充确认词面关联。</span>
          <span v-else>草稿已经保存；需求基线确认与改版派生由团队负责人或管理员执行。</span>
        </div>
        <button v-if="canManageBaseline" class="btn btn-secondary btn-sm" type="button" @click="enableMonitoring">启用版本监测</button>
      </div>
    </section>

    <div v-if="saveError" class="pilot-alert error pilot-global-error" role="alert">
      <span>{{ saveError }}</span>
      <button
        v-if="pendingSaveIntent"
        class="btn btn-secondary btn-sm"
        type="button"
        :disabled="saveBusy"
        @click="recoverPendingSave"
      >
        核对原保存结果
      </button>
    </div>

    <PilotChangeImpact
      v-if="showImpact && canManageBaseline"
      :initial-baseline-id="baseline?.id || null"
      :initial-version-name="baseline ? `${baseline.name} · 改版` : ''"
      @impacted="handleImpacted"
    />

    <PilotFeedback
      v-if="candidates.length"
      :record="feedbackRecord"
      @saved="feedbackSaved = true"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from 'vue'

import { api, type CaseGenerateOptions } from '../api/http.ts'
import {
  ErrorCode,
  type CaseAiJobDetail,
  type CaseCoverage,
  type CaseSet,
  type CaseGenerateResult,
  type CaseGenerationScope,
  type RequirementBaselineDetail,
  type TestCase,
  type TestCaseInput,
} from '../api/types.ts'
import PilotCandidateReview from '../components/pilot/PilotCandidateReview.vue'
import PilotChangeImpact from '../components/pilot/PilotChangeImpact.vue'
import PilotFeedback from '../components/pilot/PilotFeedback.vue'
import PilotSourcePicker from '../components/pilot/PilotSourcePicker.vue'
import { useAuthStore } from '../stores/auth.ts'
import { getErrorMessage, getErrorStatus } from '../utils/error.ts'
import {
  analyzePilotEvidence,
  diagnosePilotFailure,
  makePilotRunId,
  type PilotEvidenceReport,
  type PilotPreparedSource,
  type PilotRunRecord,
} from '../utils/pilot.ts'

type JobViewStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'timeout' | 'cancelled' | 'idle'

interface GenerationState {
  status: JobViewStatus
  jobId: string
  errorCode: string
  errorMessage: string
  startedAt: number
  elapsedMs: number | null
  retryCount: number
  history: Array<{ status: Exclude<JobViewStatus, 'idle'>; at: number }>
}

interface ReviewSavePayload {
  cases: TestCaseInput[]
  evidence: PilotEvidenceReport
  monitorChanges: boolean
}

interface RawGenerationResult {
  items?: TestCase[]
  generation_scope?: CaseGenerationScope | null
  dropped?: CaseGenerateResult['dropped'] | null
  source_truncated?: boolean
}

const sampleWeights = { positive: 40, negative: 25, boundary: 15, equivalence: 10, state: 5, scenario: 5 }
const auth = useAuthStore()
const canManageBaseline = computed(() => auth.user?.role === 'owner' || auth.user?.role === 'admin')

const source = ref<PilotPreparedSource | null>(null)
const maxCount = ref(45)
const candidates = ref<TestCase[]>([])
const generationScope = ref<CaseGenerationScope | null>(null)
const dropped = ref<CaseGenerateResult['dropped'] | null>(null)
const reviewKey = ref(0)
const generation = reactive<GenerationState>({
  status: 'idle',
  jobId: '',
  errorCode: '',
  errorMessage: '',
  startedAt: 0,
  elapsedMs: null,
  retryCount: 0,
  history: [],
})
const generationController = ref<AbortController | null>(null)
const runToken = ref(0)

const saveBusy = ref(false)
const saveError = ref('')
const pendingSaveIntent = ref('')
const savedSet = ref<CaseSet | null>(null)
const lastReviewPayload = ref<ReviewSavePayload | null>(null)
let saveIntent = ''
let pendingMonitor = false

const monitorRequested = ref(false)
const monitorBusy = ref(false)
const monitorError = ref('')
const baseline = ref<RequirementBaselineDetail | null>(null)
const coverage = ref<CaseCoverage | null>(null)
const confirmedLinkCount = ref(0)

const exportBusy = ref(false)
const exportError = ref('')
const showImpact = ref(false)
const impactAffectedCases = ref<number | null>(null)
const feedbackSaved = ref(false)
const runId = ref(makePilotRunId())
const runCreatedAt = ref(new Date().toISOString())
const finalEvidence = ref<PilotEvidenceReport | null>(null)

const generationBusy = computed(() => ['queued', 'running'].includes(generation.status))

const progressSteps = computed(() => [
  { label: '需求', done: Boolean(source.value), active: !source.value },
  { label: '生成', done: candidates.value.length > 0, active: Boolean(source.value) && !candidates.value.length && !generationBusy.value },
  { label: '核对', done: Boolean(savedSet.value), active: candidates.value.length > 0 && !savedSet.value },
  { label: '改版', done: impactAffectedCases.value !== null, active: showImpact.value && impactAffectedCases.value === null },
  { label: '复盘', done: feedbackSaved.value, active: Boolean(savedSet.value) && !feedbackSaved.value && !showImpact.value },
])

const generationHeadline = computed(() => {
  if (generation.status === 'queued') return '作业已进入队列'
  if (generation.status === 'running') return 'Worker 正在生成候选用例'
  if (generation.status === 'succeeded') return '候选已返回，尚未保存'
  if (generation.status === 'timeout') return '客户端已停止等待'
  if (generation.status === 'failed') return '生成没有完成'
  return '等待开始'
})

const generationDetail = computed(() => {
  if (generation.status === 'queued') return '入队成功不代表正在调用模型；页面会继续读取真实作业状态。'
  if (generation.status === 'running') return '可停留在当前页；关闭页面只停止等待，不会自动取消后台作业。'
  if (generation.status === 'succeeded') return `本次作业 ${generation.jobId || '（同步响应）'}，生成等待 ${((generation.elapsedMs || 0) / 1000).toFixed(1)} 秒。`
  if (generation.status === 'timeout') return '后台状态未知，先查询原作业，避免立刻重复创建。'
  if (generation.status === 'failed') return `${generation.errorCode || 'INTERNAL'} · ${generation.errorMessage || '未返回可安全展示的错误详情'}`
  return ''
})

const generationDiagnosis = computed(() => {
  if (!['failed', 'timeout'].includes(generation.status)) return null
  return diagnosePilotFailure({
    status: generation.status === 'timeout' ? 'timeout' : 'failed',
    code: generation.errorCode,
    message: generation.errorMessage,
  })
})

const droppedSummary = computed(() => {
  if (!dropped.value) return ''
  return [
    dropped.value.dropped_unknown_strategy,
    dropped.value.dropped_over_quota,
    dropped.value.dropped_duplicate,
    dropped.value.dropped_wording_duplicate,
  ].filter((value): value is number => typeof value === 'number' && value > 0).reduce((sum, value) => sum + value, 0) || ''
})

const feedbackRecord = computed<PilotRunRecord>(() => {
  const evidence = finalEvidence.value || (source.value
    ? analyzePilotEvidence(source.value.result.requirements, candidates.value)
    : null)
  return {
    id: runId.value,
    createdAt: runCreatedAt.value,
    sourceKind: source.value?.kind || 'unknown',
    sourceName: source.value?.name || '',
    sourceChars: source.value?.result.source_text.length || 0,
    sourceTruncated: Boolean(source.value?.result.source_truncated),
    requirementCount: source.value?.result.requirements.length || 0,
    candidateCount: candidates.value.length,
    selectedCount: lastReviewPayload.value?.cases.length || 0,
    warningCount: evidence?.cases.filter((item) => item.warnings.length).length || 0,
    branchGapCount: evidence?.gaps.length || 0,
    generationElapsedMs: generation.elapsedMs,
    retryCount: generation.retryCount,
    jobId: generation.jobId || null,
    savedSetId: savedSet.value?.id || null,
    savedSetName: savedSet.value?.name || null,
    baselineId: baseline.value?.id || null,
    baselineName: baseline.value?.name || null,
    impactAffectedCases: impactAffectedCases.value,
    feedback: {
      outcome: '',
      wouldUseAgain: null,
      minutesSaved: null,
      biggestFriction: '',
      note: '',
    },
  }
})

function statusLabel(status: string): string {
  return ({
    queued: '已入队',
    running: '执行中',
    succeeded: '已完成',
    failed: '失败',
    timeout: '等待超时',
    cancelled: '已停止等待',
  } as Record<string, string>)[status] || status
}

function formatClock(at: number): string {
  return new Date(at).toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function pushStatus(status: Exclude<JobViewStatus, 'idle'>, at = Date.now()): void {
  const last = generation.history[generation.history.length - 1]
  if (last?.status === status) return
  generation.history.push({ status, at })
}

function resetRunArtifacts(): void {
  candidates.value = []
  generationScope.value = null
  dropped.value = null
  savedSet.value = null
  saveBusy.value = false
  saveError.value = ''
  pendingSaveIntent.value = ''
  saveIntent = ''
  lastReviewPayload.value = null
  monitorRequested.value = false
  monitorBusy.value = false
  monitorError.value = ''
  baseline.value = null
  coverage.value = null
  confirmedLinkCount.value = 0
  exportError.value = ''
  showImpact.value = false
  impactAffectedCases.value = null
  feedbackSaved.value = false
  finalEvidence.value = null
  runId.value = makePilotRunId()
  runCreatedAt.value = new Date().toISOString()
}

function abortGeneration(): void {
  generationController.value?.abort()
  generationController.value = null
  if (generationBusy.value) pushStatus('cancelled')
}

function acceptSource(next: PilotPreparedSource): void {
  abortGeneration()
  runToken.value += 1
  source.value = next
  resetRunArtifacts()
  Object.assign(generation, {
    status: 'idle',
    jobId: '',
    errorCode: '',
    errorMessage: '',
    startedAt: 0,
    elapsedMs: null,
    retryCount: 0,
    history: [],
  })
}

function clearSource(): void {
  acceptSourceless()
}

function acceptSourceless(): void {
  abortGeneration()
  runToken.value += 1
  source.value = null
  resetRunArtifacts()
  generation.status = 'idle'
  generation.history = []
}

function onJobUpdate(job: CaseAiJobDetail, token: number): void {
  if (token !== runToken.value) return
  generation.jobId = job.job_id || generation.jobId
  if (job.status === 'queued' || job.status === 'running' || job.status === 'succeeded' || job.status === 'failed') {
    generation.status = job.status
    pushStatus(job.status)
  }
  if (job.status === 'failed') {
    generation.errorCode = job.error?.code || ''
    generation.errorMessage = job.error?.message || ''
  }
}

function applyRawResult(raw: RawGenerationResult | TestCase[], jobId?: string): void {
  const payload: RawGenerationResult = Array.isArray(raw) ? { items: raw } : raw
  const items = payload.items || []
  candidates.value = items.map((item) => ({ ...item }))
  generationScope.value = payload.generation_scope || null
  dropped.value = payload.dropped || null
  if (source.value && payload.source_truncated) {
    source.value = { ...source.value, result: { ...source.value.result, source_truncated: true } }
  }
  if (jobId) generation.jobId = jobId
  reviewKey.value += 1
  saveIntent = ''
  pendingSaveIntent.value = ''
}

function finalizeSuccess(raw: RawGenerationResult | TestCase[], jobId: string | undefined, token: number): void {
  if (token !== runToken.value) return
  generation.status = 'succeeded'
  generation.jobId = jobId || generation.jobId
  generation.elapsedMs = Math.max(0, Math.round(performance.now() - generation.startedAt))
  pushStatus('succeeded')
  applyRawResult(raw, generation.jobId)
}

function generationOptions(token: number, signal: AbortSignal): CaseGenerateOptions {
  return {
    signal,
    onQueued: (jobId) => {
      if (token !== runToken.value) return
      generation.jobId = jobId
      generation.status = 'queued'
      pushStatus('queued')
    },
    onUpdate: (job) => onJobUpdate(job, token),
    pollIntervalMs: 800,
  }
}

function normalizeGenerationError(cause: unknown): { code: string; message: string; status: 'failed' | 'timeout' } {
  const code = typeof (cause as { code?: unknown })?.code === 'string'
    ? String((cause as { code?: unknown }).code)
    : ''
  const message = getErrorMessage(cause, '生成作业失败')
  return { code, message, status: code === ErrorCode.TIMEOUT ? 'timeout' : 'failed' }
}

async function startGeneration(): Promise<void> {
  if (!source.value || generationBusy.value) return
  abortGeneration()
  const token = ++runToken.value
  const controller = new AbortController()
  generationController.value = controller
  resetRunArtifacts()
  Object.assign(generation, {
    status: 'queued',
    jobId: '',
    errorCode: '',
    errorMessage: '',
    startedAt: performance.now(),
    elapsedMs: null,
    retryCount: 0,
    history: [{ status: 'queued', at: Date.now() }],
  })
  try {
    const result = await api.cases.generateCases({
      source_text: source.value.result.source_text,
      max_count: maxCount.value,
      strategy_weights: sampleWeights,
    }, generationOptions(token, controller.signal))
    if (token !== runToken.value) return
    finalizeSuccess({
      items: result.items,
      source_truncated: result.sourceTruncated,
      generation_scope: result.generationScope,
      dropped: result.dropped,
    }, result.jobId, token)
  } catch (cause) {
    if (token !== runToken.value || controller.signal.aborted) return
    const normalized = normalizeGenerationError(cause)
    generation.status = normalized.status
    generation.errorCode = normalized.code
    generation.errorMessage = normalized.message
    generation.elapsedMs = Math.max(0, Math.round(performance.now() - generation.startedAt))
    pushStatus(normalized.status)
  } finally {
    if (generationController.value === controller) generationController.value = null
  }
}

async function retryGeneration(): Promise<void> {
  if (!source.value || !generation.jobId || generationBusy.value) return
  const originalJobId = generation.jobId
  const token = ++runToken.value
  const controller = new AbortController()
  generationController.value = controller
  Object.assign(generation, {
    status: 'queued',
    errorCode: '',
    errorMessage: '',
    elapsedMs: null,
    history: [],
  })
  generation.retryCount += 1
  generation.startedAt = performance.now()
  try {
    const queued = await api.cases.retryAiJob(originalJobId)
    if (token !== runToken.value) return
    generation.jobId = queued.job_id
    pushStatus('queued')
    const raw = await api.cases.waitAiJob(queued.job_id, {
      signal: controller.signal,
      onUpdate: (job) => onJobUpdate(job, token),
      pollIntervalMs: 800,
    })
    finalizeSuccess(raw, queued.job_id, token)
  } catch (cause) {
    if (token !== runToken.value || controller.signal.aborted) return
    const normalized = normalizeGenerationError(cause)
    generation.status = normalized.status
    generation.errorCode = normalized.code
    generation.errorMessage = normalized.message
    generation.elapsedMs = Math.max(0, Math.round(performance.now() - generation.startedAt))
    pushStatus(normalized.status)
  } finally {
    if (generationController.value === controller) generationController.value = null
  }
}

async function resumeJobWait(jobId: string, token: number): Promise<void> {
  const controller = new AbortController()
  generationController.value = controller
  try {
    const raw = await api.cases.waitAiJob(jobId, {
      signal: controller.signal,
      onUpdate: (job) => onJobUpdate(job, token),
      pollIntervalMs: 800,
    })
    finalizeSuccess(raw, jobId, token)
  } catch (cause) {
    if (token !== runToken.value || controller.signal.aborted) return
    const normalized = normalizeGenerationError(cause)
    generation.status = normalized.status
    generation.errorCode = normalized.code
    generation.errorMessage = normalized.message
    generation.elapsedMs = Math.max(0, Math.round(performance.now() - generation.startedAt))
    pushStatus(normalized.status)
  } finally {
    if (generationController.value === controller) generationController.value = null
  }
}

async function refreshCurrentJob(): Promise<void> {
  if (!generation.jobId || generationBusy.value) return
  const token = runToken.value
  const jobId = generation.jobId
  try {
    const job = await api.cases.getAiJob(jobId)
    if (token !== runToken.value) return
    onJobUpdate(job, token)
    if (job.status === 'succeeded' && job.result) {
      finalizeSuccess(job.result, job.job_id, token)
    } else if (job.status === 'failed') {
      generation.errorCode = job.error?.code || ''
      generation.errorMessage = job.error?.message || ''
      generation.elapsedMs = Math.max(0, Math.round(performance.now() - generation.startedAt))
    } else if (job.status === 'queued' || job.status === 'running') {
      await resumeJobWait(job.job_id, token)
    }
  } catch (cause) {
    if (token === runToken.value) generation.errorMessage = getErrorMessage(cause, '作业状态查询失败')
  }
}

function newSaveIntent(): string {
  return makePilotRunId().replace(/[^A-Za-z0-9_-]/g, '').slice(0, 64) || `save${Date.now()}`
}

async function fetchReceipt(intent: string): Promise<string> {
  const receipt = await api.cases.getAdoptionIntent(intent)
  return receipt.case_set_id
}

async function saveDraft(payload: ReviewSavePayload): Promise<void> {
  if (saveBusy.value || !source.value || generationBusy.value) return
  const token = runToken.value
  saveBusy.value = true
  saveError.value = ''
  pendingSaveIntent.value = ''
  lastReviewPayload.value = payload
  pendingMonitor = payload.monitorChanges
  monitorRequested.value = payload.monitorChanges
  finalEvidence.value = payload.evidence
  saveIntent = newSaveIntent()
  const draftName = `${source.value.name} · 试点草稿`
  try {
    let set: CaseSet
    try {
      set = await api.cases.createSetFromCandidates({
        name: draftName,
        cases: payload.cases,
        source_job_id: generation.jobId || undefined,
        save_intent_id: saveIntent,
      })
      if (token !== runToken.value) return
    } catch (cause) {
      const status = getErrorStatus(cause)
      if (status !== undefined && status < 500) throw cause
      await new Promise((resolve) => setTimeout(resolve, 700))
      if (token !== runToken.value) return
      try {
        const setId = await fetchReceipt(saveIntent)
        if (token !== runToken.value) return
        set = await api.cases.getSet(setId)
      } catch {
        if (token !== runToken.value) return
        pendingSaveIntent.value = saveIntent
        saveError.value = '保存请求结果未知。先核对原保存回执，不要立即重复提交。'
        return
      }
    }
    if (token !== runToken.value) return
    savedSet.value = set
    saveIntent = ''
    pendingSaveIntent.value = ''
    if (pendingMonitor && finalEvidence.value) await enableMonitoring()
  } catch (cause) {
    if (token === runToken.value) saveError.value = getErrorMessage(cause, '草稿保存失败')
  } finally {
    if (token === runToken.value) saveBusy.value = false
  }
}

async function recoverPendingSave(): Promise<void> {
  const intent = pendingSaveIntent.value
  if (!intent || saveBusy.value) return
  const token = runToken.value
  saveBusy.value = true
  saveError.value = ''
  try {
    const setId = await fetchReceipt(intent)
    if (token !== runToken.value) return
    savedSet.value = await api.cases.getSet(setId)
    if (token !== runToken.value) return
    pendingSaveIntent.value = ''
    saveIntent = ''
    if (pendingMonitor && finalEvidence.value) await enableMonitoring()
  } catch (cause) {
    if (token !== runToken.value) return
    const status = getErrorStatus(cause)
    saveError.value = status === 404
      ? '尚未查到原保存回执。服务器可能仍在处理；可稍后再次核对，不要盲目再次保存。'
      : getErrorMessage(cause, '保存回执核对失败')
  } finally {
    if (token === runToken.value) saveBusy.value = false
  }
}

async function enableMonitoring(): Promise<void> {
  const set = savedSet.value
  const evidence = finalEvidence.value
  const currentSource = source.value
  if (!set || !currentSource || !evidence) return
  const token = runToken.value
  monitorBusy.value = true
  monitorError.value = ''
  try {
    let confirmed = baseline.value
    if (!confirmed) {
      const created = await api.requirements.createBaseline({
        name: `${currentSource.name} · 基线`,
        source_text: currentSource.result.source_text,
        source_kind: currentSource.kind === 'file' ? 'file' : 'text',
        source_name: currentSource.name,
      })
      if (token !== runToken.value) return
      confirmed = await api.requirements.confirmBaseline(created.id)
      if (token !== runToken.value) return
      baseline.value = confirmed
    }
    await api.requirements.bind(set.id, confirmed.id)
    if (token !== runToken.value) return
    const auto = await api.requirements.autoLink(set.id, confirmed.id, 0.45)
    if (token !== runToken.value) return
    const grouped = new Map<string, string[]>()
    for (const link of auto.links) {
      const current = grouped.get(link.case_item_id) || []
      if (!current.includes(link.requirement_id)) current.push(link.requirement_id)
      grouped.set(link.case_item_id, current)
    }
    if (grouped.size) {
      await api.requirements.link(
        set.id,
        confirmed.id,
        [...grouped.entries()].map(([case_item_id, requirement_ids]) => ({ case_item_id, requirement_ids })),
        set.revision,
      )
      if (token !== runToken.value) return
    }
    confirmedLinkCount.value = auto.links.length
    coverage.value = await api.requirements.coverage(set.id)
    if (token !== runToken.value) return
    monitorRequested.value = true
  } catch (cause) {
    if (token === runToken.value) {
      monitorError.value = getErrorMessage(cause, '需求版本监测启用失败；草稿本身已保存')
    }
  } finally {
    if (token === runToken.value) monitorBusy.value = false
  }
}

function retryMonitoring(): void {
  void enableMonitoring()
}

function sanitizeFilename(value: string): string {
  const forbidden = '<>:"/\\|?*'
  const cleaned = [...value]
    .map((char) => char.charCodeAt(0) < 32 || forbidden.includes(char) ? '_' : char)
    .join('')
    .slice(0, 80)
  return cleaned || 'pilot-cases'
}

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

async function exportExcel(): Promise<void> {
  if (!savedSet.value || exportBusy.value) return
  exportBusy.value = true
  exportError.value = ''
  try {
    const blob = await api.cases.exportSet(savedSet.value.id, 'xlsx')
    downloadBlob(blob, `${sanitizeFilename(savedSet.value.name)}.xlsx`)
  } catch (cause) {
    exportError.value = getErrorMessage(cause, 'Excel 导出失败')
    saveError.value = exportError.value
  } finally {
    exportBusy.value = false
  }
}

function handleImpacted(payload: { affectedCases: number }): void {
  impactAffectedCases.value = payload.affectedCases
}

onBeforeUnmount(abortGeneration)
</script>

<style src="../styles/views/pilot.css"></style>
