<template>
  <section class="panel dispatch-audit" aria-labelledby="dispatch-events-title">
    <h2 id="dispatch-events-title">最近调度事件</h2>
    <p>最多显示最近 50 条服务端记录。事件流不代表所有作业的完整执行日志。</p>
    <p v-if="updatedAt">最近更新：{{ updatedAt }}</p>
    <div class="dispatch-filters" aria-label="事件筛选">
      <button v-for="c in categories" :key="c.key" type="button" class="btn btn-secondary"
        :aria-pressed="category === c.key" @click="emit('update:category', c.key)">{{ c.label }}</button>
    </div>
    <p v-if="error" class="dispatch-error" role="status">{{ ready ? '事件刷新失败，保留上次数据：' : '事件读取失败：' }}{{ error }}</p>
    <p v-else-if="!ready">正在等待事件数据。</p>
    <p v-else-if="!logs.length">{{ category === 'all' ? '暂无调度事件。' : '最近记录中没有此类事件。' }}</p>
    <ol v-if="logs.length" class="dispatch-event-list">
      <li v-for="(log, idx) in logs" :key="log.id ?? idx">
        <div class="dispatch-event-meta">
          <strong>{{ log.kind }}</strong>
          <span>{{ log.time }}</span>
          <span v-if="log.workerId">节点 {{ log.workerId }}</span>
        </div>
        <!-- eslint-disable-next-line vue/no-v-html -- 调度消息先转义，演示片段和真实消息再经 DOMPurify 消毒 -->
        <div v-html="sanitizeHtml(log.html)"></div>
        <button v-if="log.tid" type="button" class="link-btn" @click="emit('open-task', log.tid)">查看任务 {{ log.tid.slice(0, 8) }}</button>
      </li>
    </ol>
  </section>
</template>

<script setup lang="ts">
import { sanitizeHtml } from '../../utils/sanitizeHtml'

interface AuditLogEntry {
  id?: number
  kind: string
  time: string
  tid?: string
  workerId?: string
  html: string
}

defineProps<{
  categories: { key: string; label: string }[]
  category: string
  logs: AuditLogEntry[]
  ready: boolean
  error: string
  updatedAt: string
}>()

const emit = defineEmits<{
  (event: 'update:category', value: string): void
  (event: 'open-task', taskId: string): void
}>()
</script>

<style scoped>
.dispatch-audit { min-width: 0; padding: 16px; font-size: 16px; }
h2 { margin: 0 0 8px; font-size: 18px; }
p { margin: 8px 0; color: var(--text-secondary); }
.dispatch-filters, .dispatch-event-meta { display: flex; flex-wrap: wrap; gap: 8px; }
.dispatch-filters .btn { font-size: inherit; }
.dispatch-filters .btn[aria-pressed="true"] { background: var(--bg-elevated); border-color: var(--text-secondary); font-weight: 650; }
.dispatch-event-list { padding: 0 4px 0 0; margin: 12px 0 0; max-height: 360px; list-style: none; overflow: auto; }
.dispatch-event-list li { border-top: 1px solid var(--border-subtle); padding: 10px 0; overflow-wrap: anywhere; }
.dispatch-event-meta { margin-bottom: 4px; color: var(--text-secondary); }
.dispatch-event-meta strong { color: var(--text-primary); }
.dispatch-event-list .link-btn { font-size: inherit; }
.dispatch-error { border-inline-start: 3px solid var(--accent-warning); padding-inline-start: 8px; color: var(--text-primary); }
</style>
