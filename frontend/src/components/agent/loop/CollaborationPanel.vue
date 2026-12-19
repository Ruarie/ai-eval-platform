<template>
  <section v-if="current" class="collaboration-panel" aria-label="专家协作">
    <button class="collaboration-header" type="button" :aria-expanded="open" @click="open = !open">
      <span class="collaboration-title"><i :class="current.status"/>专家协作</span>
      <span class="collaboration-summary">第 {{ current.root_turn }} 轮 · {{ statusLabel(current.status) }} · {{ current.runs.length }} 位专家</span>
      <span class="collaboration-budget">调用 {{ current.budget.calls || 0 }}/{{ current.budget.max_calls || 80 }}</span>
      <span aria-hidden="true">{{ open ? '⌃' : '⌄' }}</span>
    </button>
    <div v-if="open" class="collaboration-body">
      <div class="collaboration-goal">
        <div><strong>协作目标</strong><p>{{ current.goal }}</p></div>
        <button v-if="canControl && current.status === 'running'" type="button" class="stop-all" :disabled="stopping === current.id" @click="cancelAll">停止全部</button>
      </div>
      <div v-if="current.runs.length" class="agent-runs">
        <article v-for="run in current.runs" :key="run.run_id" class="agent-run">
          <header>
            <div><strong>{{ run.expert.name }}</strong><span>{{ run.model || '默认模型' }}</span></div>
            <span class="run-status" :class="run.status">{{ statusLabel(run.status) }}</span>
          </header>
          <p class="run-goal">{{ run.goal }}</p>
          <p class="run-contract">交付：{{ run.output_contract }}</p>
          <p v-if="run.result?.deliverable" class="run-contract">
            结构校验通过（草稿） · {{ deliverableLabel(run.result.deliverable.kind) }}
          </p>
          <p v-else-if="run.result?.validation?.status === 'rejected'" class="panel-error">交付校验失败，不能交给下一阶段使用。</p>
          <footer>
            <button v-if="run.result_available" type="button" @click="toggleResult(run.run_id)">{{ expanded.has(run.run_id) ? '收起成果' : '查看成果' }}</button>
            <button v-if="canControl && ['queued','running'].includes(run.status)" type="button" class="stop-run" :disabled="stopping === run.run_id" @click="cancelRun(run.run_id)">停止</button>
          </footer>
          <div v-if="expanded.has(run.run_id)" class="run-result">
            <template v-if="run.result?.deliverable">
              <p>交付 ID：{{ run.result.deliverable.deliverable_id }} · 第 {{ run.result.deliverable.revision }} 版</p>
              <p>场景：{{ run.result.deliverable.scope.scenario_ids.join('、') }} · 上游引用 {{ run.result.deliverable.based_on_refs.length }} 份</p>
              <p>校验仅覆盖结构与内部引用，来源、许可、答案与评分规则仍需审核。</p>
              <details v-if="run.result.reference"><summary>查看精确引用</summary><pre>{{ JSON.stringify(run.result.reference, null, 2) }}</pre></details>
            </template>
            <ul v-if="run.result?.validation?.issues.length">
              <li v-for="(issue, index) in run.result.validation.issues" :key="index">{{ issue.path }}：{{ issue.code }}</li>
            </ul>
            <p v-if="run.result?.content">{{ run.result.content }}</p>
            <p v-else class="muted">{{ run.error_code ? `运行失败：${run.error_code}` : '没有可展示的成果正文。' }}</p>
          </div>
        </article>
      </div>
      <p v-else class="muted">协调器正在创建专家实例…</p>
      <p v-if="loadError" class="panel-error">{{ loadError }}</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../../../api/http'
import type { AgentCollaborationDetail, AgentCollaborationStatus, AgentRunStatus, ExpertDeliverable } from '../../../api/types'
import { getErrorMessage } from '../../../utils/error'

const props = defineProps<{ sessionId: string; canControl: boolean }>()
const current = ref<AgentCollaborationDetail | null>(null)
const open = ref(true)
const stopping = ref('')
const loadError = ref('')
const expanded = ref(new Set<string>())
let timer: ReturnType<typeof setTimeout> | null = null
let generation = 0

// 将持久运行状态转换为界面文案。
function statusLabel(status: AgentCollaborationStatus | AgentRunStatus): string {
  return { queued: '排队中', running: '执行中', succeeded: '已完成', failed: '失败', cancelled: '已停止' }[status]
}

// 明确成果属于评测准备阶段，避免把评分草案误认为正式结果。
function deliverableLabel(kind: ExpertDeliverable['kind']): string {
  return { benchmark_blueprint: '评测蓝图', data_manifest_candidate: '数据候选', scoring_policy_draft: '评分草案' }[kind]
}

// 后台页跳过请求但保留下一次调度，返回页面后自动恢复刷新。
function schedule(active: boolean) {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => {
    if (document.visibilityState === 'visible') void load()
    else schedule(active)
  }, active ? 1500 : 8000)
}

// 会话切换或重新加载后丢弃旧请求结果，避免跨会话显示专家成果。
async function load() {
  const token = ++generation
  if (!props.sessionId) { current.value = null; return }
  try {
    const list = await api.collaborations.list(props.sessionId)
    if (token !== generation) return
    const latest = list[0]
    const detail = latest ? await api.collaborations.get(latest.id) : null
    if (token !== generation) return
    current.value = detail
    loadError.value = ''
  } catch (error: unknown) {
    if (token === generation) loadError.value = getErrorMessage(error, '专家协作状态读取失败')
  } finally {
    if (token === generation) schedule(current.value?.status === 'running')
  }
}

// 停止整组后重新读取服务端事实状态。
async function cancelAll() {
  if (!current.value || stopping.value) return
  stopping.value = current.value.id
  try { await api.collaborations.cancel(current.value.id); await load() }
  catch (error: unknown) { loadError.value = getErrorMessage(error, '停止专家协作失败') }
  finally { stopping.value = '' }
}

// 停止单个专家，其余专家仍按原计划运行。
async function cancelRun(runId: string) {
  if (stopping.value) return
  stopping.value = runId
  try { await api.collaborations.cancelRun(runId); await load() }
  catch (error: unknown) { loadError.value = getErrorMessage(error, '停止专家失败') }
  finally { stopping.value = '' }
}

// 独立展开每位专家的成果。
function toggleResult(runId: string) {
  const next = new Set(expanded.value)
  if (next.has(runId)) next.delete(runId)
  else next.add(runId)
  expanded.value = next
}

watch(() => props.sessionId, () => {
  generation++
  if (timer) clearTimeout(timer)
  current.value = null
  expanded.value = new Set()
  loadError.value = ''
  void load()
}, { immediate: true })
onBeforeUnmount(() => { generation++; if (timer) clearTimeout(timer) })
</script>

<style scoped>
.collaboration-panel {
  margin: 10px 18px 0;
  overflow: hidden;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(20px) saturate(160%);
  backdrop-filter: blur(20px) saturate(160%);
  box-shadow: var(--glass-shadow);
}

.collaboration-header {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 14px;
  border: 0;
  background: color-mix(in srgb, var(--bg-elevated) 70%, transparent);
  color: var(--text-primary);
  cursor: pointer;
  text-align: left;
  transition: background-color 180ms ease;
}

.collaboration-header:hover {
  background: var(--bg-elevated);
}

.collaboration-title {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--text-primary);
  font-weight: 650;
}

.collaboration-title i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--text-tertiary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--text-tertiary) 16%, transparent);
}

.collaboration-title i.running {
  background: var(--accent-info);
  animation: collab-pulse 1.5s ease-in-out infinite;
}

.collaboration-title i.failed { background: var(--accent-error); }
.collaboration-title i.cancelled { background: var(--text-tertiary); }
.collaboration-title i.succeeded { background: var(--accent-success); }

.collaboration-summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.collaboration-budget {
  color: var(--text-tertiary);
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  font-variant-numeric: tabular-nums;
}

.collaboration-body {
  padding: 13px;
  background: color-mix(in srgb, var(--bg-surface) 54%, transparent);
}

.collaboration-goal {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 10px;
}

.collaboration-goal > div {
  flex: 1;
  min-width: 0;
}

.collaboration-goal strong {
  color: var(--text-primary);
  font-size: var(--font-size-sm);
}

.collaboration-goal p {
  margin: 5px 0;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  white-space: pre-wrap;
}

.stop-all,
.stop-run {
  color: var(--accent-error) !important;
}

.agent-runs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 9px;
}

.agent-run {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--glass-bg);
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
}

.agent-run header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.agent-run header div {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.agent-run header strong {
  color: var(--text-primary);
}

.agent-run header span {
  overflow: hidden;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.run-status {
  height: fit-content;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: var(--font-size-xs);
  font-weight: 600;
}

.run-status.running {
  background: var(--t-info);
  color: var(--c-info);
}

.run-status.failed {
  background: var(--t-error);
  color: var(--c-error);
}

.run-status.succeeded {
  background: var(--t-success);
  color: var(--c-success);
}

.run-status.cancelled {
  background: var(--bg-elevated);
  color: var(--text-secondary);
}

.run-goal {
  display: -webkit-box;
  margin: 8px 0;
  overflow: hidden;
  color: var(--text-primary);
  font-size: var(--font-size-sm);
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.run-contract {
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  line-height: 1.55;
}

.agent-run footer {
  display: flex;
  gap: 10px;
  margin-top: 8px;
}

.agent-run button,
.stop-all {
  border: 0;
  background: transparent;
  color: var(--accent-ai);
  cursor: pointer;
  font-size: var(--font-size-sm);
  text-decoration: underline;
}

.agent-run button:disabled,
.stop-all:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.run-result {
  max-height: 240px;
  margin-top: 9px;
  padding: 10px;
  overflow: auto;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  white-space: pre-wrap;
}

.run-result p { margin: 0; }

.run-result details { margin-top: 8px; }

.run-result summary {
  color: var(--accent-ai);
  cursor: pointer;
}

.run-result pre {
  margin: 7px 0 0;
  padding: 9px;
  overflow: auto;
  border-radius: var(--radius-sm);
  background: var(--code-bg);
  color: var(--code-text);
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  line-height: 1.55;
}

.muted {
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
}

.panel-error {
  margin: 9px 0 0;
  color: var(--accent-error);
  font-size: var(--font-size-sm);
}

@keyframes collab-pulse {
  50% { opacity: 0.35; }
}

@media (prefers-reduced-motion: reduce) {
  .collaboration-title i { animation: none !important; }
}

@media (max-width: 768px) {
  .collaboration-panel { margin: 8px; }
  .collaboration-header { flex-wrap: wrap; }
  .collaboration-summary {
    order: 3;
    flex-basis: 100%;
  }
}
</style>
