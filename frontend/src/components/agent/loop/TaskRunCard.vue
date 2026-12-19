<template>
  <article
    class="task-run-card"
    :class="`is-${snapshot.status || tool.status}`"
    :data-task-tool="snapshot.action"
    :data-task-id="snapshot.taskId || undefined"
  >
    <header class="task-run-summary">
      <span class="task-run-icon"><ToolIcon :name="snapshot.action" /></span>
      <span class="task-run-title">
        <strong>{{ taskActionLabels[snapshot.action] || snapshot.action }}</strong>
        <small>{{ snapshot.taskId || '等待任务编号返回' }}</small>
      </span>
      <span class="task-run-state">{{ taskStatusLabels[snapshot.status || ''] || statusLabels[tool.status] || tool.status }}</span>
    </header>

    <div class="task-run-body">
      <div v-if="snapshot.progress || snapshot.status === 'queued' || snapshot.status === 'running'" class="task-run-progress">
        <div class="task-run-progress-head">
          <span>{{ snapshot.message || (snapshot.status === 'queued' ? '已入队，等待 Worker 执行' : '正在同步 Worker 进度') }}</span>
          <strong v-if="percent !== null">{{ percent }}%</strong>
        </div>
        <div class="task-run-progress-track" role="progressbar" :aria-valuenow="percent ?? undefined" aria-valuemin="0" aria-valuemax="100">
          <i :style="{ width: `${percent ?? 8}%` }" />
        </div>
      </div>

      <dl class="task-run-meta">
        <template v-if="snapshot.kind"><dt>类型</dt><dd>{{ snapshot.kind }}</dd></template>
        <template v-if="snapshot.taskId"><dt>任务</dt><dd class="task-run-id">{{ snapshot.taskId }}</dd></template>
      </dl>

      <router-link v-if="snapshot.reportId" class="task-run-report" :to="`/reports/${snapshot.reportId}`">查看评测报告</router-link>
      <router-link v-if="navigation" class="task-run-report" :to="navigation" target="_blank" rel="noopener">{{ navigation.query.set_id || navigation.query.task_id ? '查看用例集' : '查看生成记录' }}</router-link>

      <details class="task-run-details">
        <summary>调用详情</summary>
        <section>
          <h4>参数</h4>
          <pre>{{ tool.display.arguments_preview ?? '尚未提供安全参数预览' }}</pre>
        </section>
        <section v-if="tool.event === 'tool.result'">
          <h4>结果</h4>
          <pre>{{ tool.display.result_preview === '' ? '（空输出）' : tool.display.result_preview ?? '未提供结果预览' }}</pre>
        </section>
      </details>

      <p v-if="tool.display.truncated" class="task-run-notice">预览已截断，未提供完整结果接口。</p>
      <p v-if="tool.display.unavailable_reason" class="task-run-notice">{{ tool.display.unavailable_reason }}</p>
      <ToolInteraction v-for="interaction in interactions.filter(item => item.kind === 'task_confirmation')" :key="interaction.key" :interaction="interaction" :task="task" :can-control="canControl" :online="online" @respond="(record, data) => emit('respond', record, data)" />
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { Data, InteractionRecord, LoopRecord, ToolRun } from '../../../api/agentLoopTypes'
import { taskActionLabels, taskCardSnapshot, taskNavigation, taskProgressPercent, taskStatusLabels } from '../../../agent/loop/taskPresentation'
import { statusLabels } from '../../../agent/loop/toolPresentation'
import ToolIcon from './ToolIcon.vue'
import ToolInteraction from './ToolInteraction.vue'

const props = defineProps<{
  tool: ToolRun
  task?: LoopRecord | null
  interactions: InteractionRecord[]
  canControl: boolean
  online: boolean
}>()
const emit = defineEmits<{ respond: [InteractionRecord, Data] }>()

/** 任务卡片用持久 Worker 事实刷新，不把一次工具调用的旧结果误认为最终状态。 */
const snapshot = computed(() => taskCardSnapshot(props.tool, props.task))
const percent = computed(() => taskProgressPercent(snapshot.value.progress))
const navigation = computed(() => taskNavigation(props.tool, props.task))
</script>

<style scoped>
.task-run-card {
  margin: 10px 0;
  overflow: hidden;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(20px) saturate(160%);
  backdrop-filter: blur(20px) saturate(160%);
  box-shadow: var(--glass-shadow);
  font-family: var(--font-body);
}

.task-run-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 13px 15px;
  border-bottom: 1px solid var(--border-subtle);
  background: color-mix(in srgb, var(--bg-elevated) 72%, transparent);
}

.task-run-icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-md);
  background: var(--t-success);
  color: var(--c-success);
}

.task-run-icon :deep(svg) {
  width: 18px;
  height: 18px;
}

.task-run-title {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.task-run-title strong {
  color: var(--text-primary);
  font-size: var(--font-size-base);
  font-weight: 680;
}

.task-run-title small {
  overflow: hidden;
  color: var(--text-tertiary);
  font: var(--font-size-sm) / 1.3 var(--font-mono);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-run-state {
  flex: 0 0 auto;
  padding: 4px 9px;
  border-radius: var(--radius-pill);
  background: var(--t-success);
  color: var(--c-success);
  font-size: var(--font-size-sm);
  font-weight: 650;
}

.is-queued .task-run-state {
  background: var(--bg-elevated);
  color: var(--text-secondary);
}

.is-running .task-run-state,
.is-running .task-run-icon {
  background: var(--t-info);
  color: var(--c-info);
}

.is-failed .task-run-state,
.is-cancelled .task-run-state {
  background: var(--t-error);
  color: var(--c-error);
}

.task-run-body { padding: 13px 15px 15px; }
.task-run-progress { margin-bottom: 12px; }

.task-run-progress-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  line-height: 1.45;
}

.task-run-progress-head strong {
  color: var(--c-success);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.task-run-progress-track {
  height: 6px;
  margin-top: 7px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
}

.task-run-progress-track i {
  display: block;
  min-width: 8px;
  height: 100%;
  border-radius: inherit;
  background: var(--accent-success);
  transition: width 0.42s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.task-run-meta {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 5px 10px;
  margin: 0;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
}

.task-run-meta dt { color: var(--text-tertiary); }

.task-run-meta dd {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

.task-run-id {
  color: var(--text-primary);
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
}

.task-run-report {
  display: inline-flex;
  margin-top: 12px;
  color: var(--accent-ai);
  font-size: var(--font-size-sm);
  font-weight: 650;
  text-decoration: none;
}

.task-run-report:hover { text-decoration: underline; }

.task-run-details {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border-subtle);
}

.task-run-details > summary {
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  cursor: pointer;
}

.task-run-details section { margin-top: 10px; }

.task-run-details h4 {
  margin: 0 0 5px;
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
}

.task-run-details pre {
  max-height: 280px;
  margin: 0;
  padding: 9px;
  overflow: auto;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  background: var(--code-bg);
  color: var(--code-text);
  font: var(--font-size-sm) / 1.6 var(--font-mono);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.task-run-notice {
  margin: 10px 0 0;
  color: var(--c-warning);
  font-size: var(--font-size-sm);
}

@media (prefers-reduced-motion: reduce) {
  .task-run-progress-track i { transition: none; }
}
</style>
