<template>
  <n-drawer :show="show" width="min(1000px, 100vw)" @update:show="emit('update:show', $event)">
    <n-drawer-content title="生成记录" closable>
      <div class="records-intro">
        <p>查看用例生成的进度、失败原因和结果，在这里继续审核或重新生成。</p>
        <span>智能体任务全员可查看；页面生成、模型对比和 AI 评审仅显示你的作业。处理完成不代表质量通过或已经入库。</span>
      </div>
      <div class="records-tabs" role="tablist" aria-label="记录范围">
        <button role="tab" :aria-selected="!history" :class="{ active: !history }" @click="history = false">用例与 AI 作业</button>
        <button role="tab" :aria-selected="history" :class="{ active: history }" @click="history = true">历史任务（只读）</button>
      </div>
      <div class="records-filters">
        <n-input v-model:value="query" clearable :maxlength="100" :disabled="history" placeholder="搜索记录 ID、创建者或用例集" aria-label="搜索生成记录" />
        <n-select v-if="!history" v-model:value="kind" :options="kindOptions" aria-label="筛选生成操作" />
        <n-select v-else v-model:value="legacyKind" :options="legacyOptions" aria-label="筛选历史任务类型" />
        <n-select v-model:value="status" :options="statusOptions" aria-label="筛选生成状态" />
        <n-button :loading="loading" @click="load">刷新记录</n-button>
      </div>
      <p v-if="history" class="records-note">评测与压测已停用。这里只保留历史过程与报告，不提供新建、取消或重跑。</p>
      <div v-if="error" class="records-error" role="alert">{{ error }}<button class="btn btn-secondary btn-sm" @click="load">重试加载</button></div>
      <div v-if="loading && !rows.length && !legacyTasks.length" class="records-empty" role="status">正在加载记录…</div>
      <div v-else-if="!error && !(history ? legacyTasks.length : rows.length)" class="records-empty">
        {{ query || kind || status ? '没有符合筛选条件的记录' : history ? '暂无该类型的历史任务' : '暂无生成记录' }}
        <p v-if="!history">在用例页上传需求生成候选，或在智能体对话中确认生成任务后，记录会出现在这里。</p>
      </div>
      <Transition name="tab-swap" mode="out-in">
      <div v-if="!history" key="jobs" class="records-list">
        <article v-for="row in rows" :key="row.source + ':' + row.id" class="record-card" :data-record-id="row.id">
          <div class="record-heading">
            <strong>{{ kindLabels[row.kind] }}</strong>
            <span class="record-status" :class="row.status">{{ generationStatusLabels[row.status] }}</span>
          </div>
          <div class="record-meta">{{ row.source === 'task' ? '智能体 / 后台任务' : '用例页 AI 作业' }} · {{ row.creator_name || '账号已删除' }} · {{ formatDateTime(row.created_at) }}</div>
          <div class="record-id mono">{{ row.id }}</div>
          <div v-if="row.error" class="record-failure"><span>{{ row.error.code }}</span> {{ row.error.message }}</div>
          <div v-else-if="row.status === 'running' || row.status === 'queued'" class="record-progress">
            <span>{{ row.progress?.message || (row.status === 'queued' ? '等待后台领取' : '后台正在处理，尚无细分进度') }}</span>
            <template v-if="generationProgress(row) !== null">
              <span>{{ generationProgress(row) }}%</span>
              <div class="progress-track"><i :style="{ width: generationProgress(row) + '%' }"></i></div>
            </template>
          </div>
          <div v-if="row.case_set_id" class="record-result">{{ row.case_set_name }} · {{ setStatusLabel(row.case_set_status) }}</div>
          <div v-else-if="row.status === 'succeeded' && row.kind !== 'review'" class="records-note">{{ row.source === 'case_ai' ? '候选已生成；采纳并保存草稿后再审核入库。' : '结果集合已删除或不可访问。' }}</div>
          <div class="record-actions">
            <button class="btn btn-secondary btn-sm" :disabled="busy.has(row.id)" @click="openDetail(row)">查看详情</button>
            <button v-if="row.case_set_id" class="btn btn-primary btn-sm" @click="emit('open-set', row.case_set_id)">查看用例集</button>
            <button v-if="row.source === 'case_ai' && row.kind !== 'review' && row.has_result" class="btn btn-secondary btn-sm" :disabled="busy.has(row.id)" @click="resume(row.id)">继续审核候选</button>
            <router-link v-if="row.source === 'case_ai' && row.kind === 'compare'" class="btn btn-secondary btn-sm" :to="{ path: '/model-compare', query: { job_id: row.id } }" target="_blank" rel="noopener">完整对比（新页）</router-link>
            <button v-if="row.can_cancel" class="btn btn-secondary btn-sm danger-text" :disabled="busy.has(row.id)" @click="cancel(row)">取消任务</button>
            <button v-if="row.can_retry" class="btn btn-secondary btn-sm" :disabled="busy.has(row.id)" @click="retry(row)">{{ row.kind === 'review' ? '重新评审' : row.kind === 'compare' ? '重新对比' : '重新生成' }}</button>
          </div>
        </article>
      </div>
      <div v-else key="legacy" class="records-list">
        <article v-for="task in legacyTasks" :key="task.id" class="record-card">
          <div class="record-heading"><KindTag :kind="task.kind" /><StatusBadge :status="task.status" /></div>
          <div class="record-meta">{{ creatorDisplayName(task) }} · {{ formatDateTime(task.created_at) }}</div>
          <div class="record-id mono">{{ task.id }}</div>
          <div class="record-actions">
            <button class="btn btn-secondary btn-sm" @click="openTask(task.id)">查看详情</button>
            <router-link v-if="task.report_id" class="btn btn-secondary btn-sm" :to="`/reports/${task.report_id}`">查看历史报告</router-link>
          </div>
        </article>
      </div>
      </Transition>
      <div v-if="total" class="records-pagination">
        <span>第 {{ page }} 页 · 共 {{ total }} 项</span>
        <div><n-button :disabled="page <= 1 || loading" @click="changePage(-1)">上一页</n-button><n-button :disabled="page * pageSize >= total || loading" @click="changePage(1)">下一页</n-button></div>
      </div>
      <p class="records-note">面板打开且页面可见时每 5 秒刷新本页。进度缺失时不估算百分比。</p>
    </n-drawer-content>
  </n-drawer>
  <TaskDetailDrawer v-model:show="taskDetailOpen" :task="selectedTask" :readonly="selectedTask?.kind !== 'testcase'" :can-cancel="taskCanCancel" :can-rerun="taskCanRetry" @cancel="cancelSelectedTask" @rerun="retrySelectedTask" />
  <n-drawer :show="jobDetailOpen" width="min(680px, 100vw)" @update:show="jobDetailOpen = $event">
    <n-drawer-content title="AI 作业详情" closable>
      <div v-if="selectedJob" class="job-detail">
        <h3>{{ kindLabels[selectedJob.kind] }} · {{ generationStatusLabels[selectedJob.status] }}</h3>
        <p class="record-id mono">{{ selectedJob.job_id }}</p>
        <p v-if="selectedJob.error" class="record-failure">{{ selectedJob.error.code }} · {{ selectedJob.error.message }}</p>
        <p v-else-if="selectedJob.status === 'queued' || selectedJob.status === 'running'" role="status">后台仍在处理，完成后可从生成记录恢复结果，无需停留在生成弹窗。</p>
        <p v-if="selectedJob.request?.source_truncated || selectedJob.result?.source_truncated" class="record-failure">来源已裁剪到前 20000 字符，不能据此认为需求被完整覆盖。</p>
        <template v-if="selectedJob.status === 'succeeded' && selectedJob.result">
          <template v-if="selectedJob.kind === 'review'">
            <p>当次评审修订：{{ selectedJob.result.revision ?? selectedJob.request?.revision ?? '未知' }} · 用例数：{{ selectedJob.result.case_count ?? '未知' }}</p>
            <p>AI 评分：{{ selectedJob.result.score ?? '未知' }} · 结论：{{ verdictLabels[selectedJob.result.verdict || ''] || '未知' }}</p>
            <p>{{ selectedJob.result.summary }}</p>
            <div v-for="(issue, index) in selectedJob.result.issues || []" :key="index" class="record-card"><strong>{{ issue.case || '集合问题' }}</strong><p>{{ issue.detail }}</p><p>{{ issue.fix }}</p></div>
            <p class="records-note">这是历史评审结果；编辑后的用例需要对当前修订重新评审。</p>
          </template>
          <template v-else>
            <p v-if="selectedJob.kind === 'generate'">已生成 {{ selectedJob.result.items?.length ?? 0 }} 条候选；保存草稿后再审核入库。</p>
            <p v-for="run in selectedJob.result.runs || []" :key="run.profile_id">{{ run.profile_name }} · {{ run.model }}：{{ run.ok ? `${run.items.length} 条候选` : run.error?.message || '处理失败' }}</p>
            <p v-for="(check, index) in selectedJob.result.checks || []" :key="index" class="records-note">{{ check.message }}</p>
            <button class="btn btn-primary btn-md" @click="resume(selectedJob.job_id)">继续审核候选</button>
          </template>
        </template>
        <details v-if="selectedJob.request?.source_text"><summary>查看原需求快照（只读）</summary><pre class="source-preview">{{ selectedJob.request.source_text }}</pre></details>
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { NButton, NDrawer, NDrawerContent, NInput, NSelect, useDialog, useMessage } from 'naive-ui'
import { api } from '../../api/http'
import type { CaseAiJobDetail, GenerationRecord, Task } from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import { creatorDisplayName, formatDateTime } from '../../utils/format'
import { generationProgress, generationStatusLabels } from '../../utils/generationRecords'
import KindTag from '../common/KindTag.vue'
import StatusBadge from '../common/StatusBadge.vue'
import TaskDetailDrawer from './TaskDetailDrawer.vue'

const props = defineProps<{ show: boolean; taskId?: string; initialHistory?: boolean }>()
const emit = defineEmits<{
  (event: 'update:show', show: boolean): void
  (event: 'resume', job: CaseAiJobDetail): void
  (event: 'open-set', id: string): void
}>()
const message = useMessage()
const dialog = useDialog()
const rows = ref<GenerationRecord[]>([])
const legacyTasks = ref<Task[]>([])
const history = ref(Boolean(props.initialHistory))
const legacyKind = ref('benchmark')
const query = ref('')
const kind = ref('')
const status = ref('')
const page = ref(1)
const pageSize = 50
const total = ref(0)
const loading = ref(false)
const error = ref('')
const busy = reactive(new Set<string>())
const taskDetailOpen = ref(false)
const selectedTask = ref<Task | null>(null)
const taskCanCancel = ref(false)
const taskCanRetry = ref(false)
const jobDetailOpen = ref(false)
const selectedJob = ref<CaseAiJobDetail | null>(null)
let requestId = 0
let detailId = 0
let timer: ReturnType<typeof setTimeout> | undefined
let searchTimer: ReturnType<typeof setTimeout> | undefined
const kindLabels = { generate: '用例生成', compare: '模型对比', review: 'AI 评审' }
const verdictLabels: Record<string, string> = { pass: '通过', needs_fix: '需修改', reject: '未通过' }
const kindOptions = [{ label: '全部操作', value: '' }, ...Object.entries(kindLabels).map(([value, label]) => ({ value, label }))]
const statusOptions = [{ label: '全部状态', value: '' }, ...Object.entries(generationStatusLabels).map(([value, label]) => ({ value, label }))]
const legacyOptions = [{ label: '历史基准评测', value: 'benchmark' }, { label: '历史知识库评测', value: 'rag' }, { label: '历史压测', value: 'stress' }]

/** 集合当前状态与作业处理状态分别展示，避免混淆入库证据。 */
function setStatusLabel(value: string | null) {
  return value === 'confirmed' ? '已确认入库' : value === 'cancelled' ? '已废弃' : '草稿待审核'
}

/** 仅打开且前台可见时有界刷新，不拉全队列、不在关闭后继续轮询。 */
function schedule() {
  clearTimeout(timer)
  if (props.show && !document.hidden) timer = setTimeout(() => { void load() }, 5000)
}

/** 旧响应不能覆盖新的筛选或分页；失败保留上次结果并明确提示。 */
async function load() {
  if (!props.show || document.hidden) return
  clearTimeout(timer)
  const current = ++requestId
  loading.value = true
  try {
    const response = history.value
      ? await api.tasks.listPage({ kind: legacyKind.value, status: status.value || undefined, offset: (page.value - 1) * pageSize, limit: pageSize })
      : await api.cases.generationRecords({ kind: kind.value || undefined, status: status.value || undefined, q: query.value.trim() || undefined, offset: (page.value - 1) * pageSize, limit: pageSize })
    if (current !== requestId || !props.show) return
    if (!Array.isArray(response.items) || !Number.isFinite(response.total)) throw new Error('记录响应无效，请重试')
    if (page.value > 1 && (page.value - 1) * pageSize >= response.total) {
      page.value = 1
      void load()
      return
    }
    if (history.value) legacyTasks.value = response.items as Task[]
    else rows.value = response.items as GenerationRecord[]
    total.value = response.total
    error.value = ''
    if (jobDetailOpen.value && selectedJob.value && ['queued', 'running'].includes(selectedJob.value.status)) {
      const job = await api.cases.getAiJob(selectedJob.value.job_id)
      if (current === requestId && jobDetailOpen.value) selectedJob.value = job
    }
  } catch (err) {
    if (current === requestId) error.value = getErrorMessage(err, '加载生成记录失败，未展示的数据不代表没有任务')
  } finally {
    if (current === requestId) { loading.value = false; schedule() }
  }
}

/** 详情深链可读当前页以外的任务；停用类型强制只读。 */
async function openTask(id: string) {
  const current = ++detailId
  try {
    const task = await api.tasks.get(id)
    const user = await api.auth.getMe()
    if (current !== detailId || !props.show) return
    const owner = (task.creator_id || task.created_by) === user.id
    const canManageTasks = user.role === 'owner' || user.role === 'admin'
    if (task.kind !== 'testcase') { history.value = true; legacyKind.value = task.kind }
    selectedTask.value = task
    taskCanCancel.value = task.kind === 'testcase' && (owner || canManageTasks) && !['succeeded', 'failed', 'cancelled'].includes(task.status)
    taskCanRetry.value = task.kind === 'testcase' && owner && ['succeeded', 'failed', 'cancelled'].includes(task.status)
    taskDetailOpen.value = true
  } catch (err) { if (current === detailId) message.error(getErrorMessage(err, '任务不存在或无法读取')) }
}

/** 大结果仅在明确查看详情时读取，列表查询不读取候选正文。 */
async function openDetail(row: GenerationRecord) {
  if (row.source === 'task') { await openTask(row.id); return }
  const current = ++detailId
  busy.add(row.id)
  try {
    const job = await api.cases.getAiJob(row.id)
    if (current === detailId && props.show) { selectedJob.value = job; jobDetailOpen.value = true }
  } catch (err) { message.error(getErrorMessage(err, '读取作业详情失败')) }
  finally { busy.delete(row.id) }
}

/** 恢复只交给父页面做人工作业，不自动采纳、保存或确认入库。 */
async function resume(id: string) {
  if (busy.has(id)) return
  const current = ++detailId
  busy.add(id)
  try {
    const job = await api.cases.getAiJob(id)
    if (current !== detailId || !props.show) return
    if (job.status !== 'succeeded' || !job.result) { message.info('作业尚未成功完成，请稍后查看'); return }
    emit('resume', job)
  } catch (err) { message.error(getErrorMessage(err, '恢复候选失败')) }
  finally { busy.delete(id) }
}

/** 取消仍走原任务控制面；页面 AI 作业没有取消能力，不显示虚假的操作。 */
function cancel(row: Pick<GenerationRecord, 'id' | 'can_cancel'>) {
  if (!row.can_cancel || busy.has(row.id)) return
  dialog.warning({ title: '取消生成任务？', content: '后台会在执行检查点停止。若任务正在等待确认，取消会同时废弃关联草稿、关闭待审评审并通知草稿创建人。确认取消？', positiveText: '确认取消', negativeText: '保留任务',
    onPositiveClick: async () => {
      if (busy.has(row.id)) return
      busy.add(row.id)
      try { await api.tasks.cancel(row.id); taskDetailOpen.value = false; message.success('任务已取消'); await load() }
      catch (err) { message.error(getErrorMessage(err, '取消失败')) }
      finally { busy.delete(row.id) }
    },
  })
}

/** 重试必须二次确认，创建新记录；评审使用当前版本，候选不会自动保存。 */
function retry(row: Pick<GenerationRecord, 'id' | 'source' | 'kind' | 'can_retry'>) {
  if (!row.can_retry || busy.has(row.id)) return
  dialog.warning({ title: row.kind === 'review' ? '重新评审？' : '重新生成 / 对比？',
    content: row.kind === 'review' ? '将对当前用例版本重新发起 AI 评审，历史结果保留。确认继续？' : '将按原来源、条数和策略新建后台作业并调用模型；历史结果保留，不会自动采纳或入库。确认继续？',
    positiveText: '确认重试', negativeText: '取消',
    onPositiveClick: async () => {
      if (busy.has(row.id)) return
      busy.add(row.id)
      try {
        if (row.source === 'task') await api.tasks.rerun(row.id)
        else await api.cases.retryAiJob(row.id)
        taskDetailOpen.value = false; jobDetailOpen.value = false
        status.value = ''; query.value = ''; page.value = 1
        message.success('新作业已入队，可在生成记录中继续查看')
        await load()
      } catch (err) { message.error(getErrorMessage(err, '重试失败，未创建新的可执行作业')) }
      finally { busy.delete(row.id) }
    },
  })
}

/** 详情操作复用同一确认与控制面，权限来自当前用户与任务真实归属。 */
function cancelSelectedTask() {
  if (selectedTask.value) cancel({ id: selectedTask.value.id, can_cancel: taskCanCancel.value })
}
function retrySelectedTask() {
  if (selectedTask.value) retry({ id: selectedTask.value.id, source: 'task', kind: 'generate', can_retry: taskCanRetry.value })
}
function changePage(direction: number) { page.value += direction; void load() }
function resetFilters() {
  clearTimeout(searchTimer); rows.value = []; legacyTasks.value = []; total.value = 0; page.value = 1
  void load()
}
function visibilityChanged() { if (document.hidden) clearTimeout(timer); else if (props.show) void load() }
watch([kind, status, history, legacyKind], resetFilters)
watch(query, () => {
  ++requestId; clearTimeout(timer); clearTimeout(searchTimer)
  searchTimer = setTimeout(resetFilters, 350)
})
watch(() => [props.show, props.taskId, props.initialHistory] as const, ([visible]) => {
  ++requestId; ++detailId; clearTimeout(timer); clearTimeout(searchTimer)
  if (visible) { history.value = Boolean(props.initialHistory); void load(); if (props.taskId) void openTask(props.taskId) }
  else { loading.value = false; taskDetailOpen.value = false; jobDetailOpen.value = false }
}, { immediate: true })
onMounted(() => document.addEventListener('visibilitychange', visibilityChanged))
onUnmounted(() => {
  ++requestId; ++detailId; clearTimeout(timer); clearTimeout(searchTimer)
  document.removeEventListener('visibilitychange', visibilityChanged)
})
</script>

<style scoped>
.records-intro p { margin: 0 0 8px; font-size: var(--font-size-md); }
.records-intro span, .records-note, .record-meta { color: var(--text-secondary); font-size: var(--font-size-sm); line-height: 1.6; }
.records-tabs { display: flex; gap: 8px; margin: 20px 0 16px; }
.records-tabs button { padding: 10px 14px; border: 1px solid var(--border); background: var(--bg-main); color: var(--text-secondary); border-radius: 8px; cursor: pointer; font: inherit; }
.records-tabs button.active { color: var(--primary); border-color: var(--primary); background: var(--primary-weak); }
.records-filters { display: grid; grid-template-columns: minmax(200px, 1fr) 140px 140px auto; gap: 10px; align-items: center; }
.records-list { display: grid; gap: 12px; margin-top: 16px; }
.record-card { padding: 16px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg-main); min-width: 0; }
.record-heading { display: flex; align-items: center; gap: 12px; justify-content: space-between; font-size: var(--font-size-md); }
.record-status { padding: 4px 10px; border-radius: 6px; font-size: var(--font-size-sm); background: var(--bg-elevated); color: var(--text-secondary); }
.record-status.running, .record-status.queued { color: var(--primary); background: var(--primary-weak); }
.record-status.failed, .record-failure { color: var(--accent-error); }
.record-status.awaiting_case_confirm { color: var(--accent-warning); background: color-mix(in srgb, var(--accent-warning) 12%, transparent); }
.record-meta { margin-top: 8px; }
.record-id { margin: 6px 0; font-size: var(--font-size-sm); color: var(--text-tertiary); overflow-wrap: anywhere; }
.record-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.record-result, .record-failure, .record-progress { font-size: var(--font-size-md); line-height: 1.65; margin-top: 10px; overflow-wrap: anywhere; }
.record-progress { display: flex; flex-wrap: wrap; gap: 8px; }
.progress-track { flex-basis: 100%; height: 5px; border-radius: 6px; background: var(--bg-elevated); overflow: hidden; }
.progress-track i { display: block; height: 100%; background: var(--primary); }
.records-empty { padding: 48px 16px; text-align: center; color: var(--text-secondary); font-size: var(--font-size-md); line-height: 1.7; }
.records-error { margin-top: 14px; padding: 14px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; border: 1px solid var(--accent-error); color: var(--accent-error); border-radius: 8px; }
.records-pagination { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 20px 0; font-size: var(--font-size-sm); }
.records-pagination > div { display: flex; gap: 8px; }
.job-detail { font-size: var(--font-size-md); line-height: 1.7; overflow-wrap: anywhere; }
.source-preview { padding: 12px; background: var(--bg-elevated); white-space: pre-wrap; overflow-wrap: anywhere; max-height: 280px; overflow: auto; font: inherit; }
summary { cursor: pointer; margin-top: 16px; }
@media (max-width: 680px) { .records-filters { grid-template-columns: 1fr 1fr; } .records-filters :first-child { grid-column: 1 / -1; } .record-card { padding: 12px; } .records-pagination { align-items: flex-start; flex-direction: column; } }
</style>
