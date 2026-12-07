<template>
  <section class="panel dispatch-timeline" aria-labelledby="dispatch-timeline-title">
    <div class="timeline-heading">
      <h2 id="dispatch-timeline-title">近期任务时间线</h2>
      <button type="button" class="btn btn-secondary" :aria-expanded="!collapsed" aria-controls="dispatch-timeline-body"
        @click="emit('update:collapsed', !collapsed)">{{ collapsed ? '展开' : '收起' }}</button>
    </div>
    <p>最近创建的 12 条平台任务，含停用类型的历史记录。横条为创建至最近更新的区间。</p>
    <p v-if="updatedAt">最近更新：{{ updatedAt }}</p>
    <div v-show="!collapsed" id="dispatch-timeline-body">
      <p v-if="error" class="dispatch-error" role="status">{{ ready ? '历史刷新失败，保留上次数据：' : '历史读取失败：' }}{{ error }}</p>
      <p v-else-if="!ready">正在等待任务记录。</p>
      <p v-else-if="!rows.length">暂无近期任务记录。</p>
      <div v-if="rows.length" class="timeline-scroll">
        <div class="timeline-chart">
          <div class="timeline-legend">
            <span v-for="item in legend" :key="item.label"><i :style="{ background: item.color }"></i>{{ item.label }}</span>
          </div>
          <div class="timeline-axis">
            <span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span>
          </div>
          <button v-for="row in rows" :key="row.id" type="button" class="timeline-row"
            :title="row.label" @click="emit('open-task', row.id)">
            <span class="timeline-task"><KindTag :kind="row.kind" /><strong>{{ row.shortId }}</strong></span>
            <span class="timeline-status">{{ statusLabel(row.status) }} · {{ fmtTime(row.start) }} → {{ fmtTime(row.end) }}</span>
            <span class="timeline-track" aria-hidden="true">
              <i :class="'timeline-' + row.status" :style="{ left: row.left + '%', width: row.width + '%' }"></i>
            </span>
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
interface GanttRow {
  id: string
  kind: string
  label: string
  status: string
  left: number
  width: number
  start: number
  end: number
  shortId?: string
}

defineProps<{
  collapsed: boolean
  rows: GanttRow[]
  legend: { label: string; color: string }[]
  ticks: string[]
  statusLabel: (status: string) => string
  fmtTime: (value: number) => string
  ready: boolean
  error: string
  updatedAt: string
}>()

const emit = defineEmits<{
  (event: 'update:collapsed', value: boolean): void
  (event: 'open-task', taskId: string): void
}>()
</script>

<style scoped>
.dispatch-timeline { min-width: 0; padding: 16px; font-size: 16px; }
.timeline-heading, .timeline-legend, .timeline-axis, .timeline-task { display: flex; align-items: center; gap: 8px; }
.timeline-heading, .timeline-axis { justify-content: space-between; }
.timeline-heading h2 { margin: 0; font-size: 18px; }
.timeline-heading button { font-size: inherit; }
.dispatch-timeline p { margin: 8px 0; color: var(--text-secondary); }
.timeline-legend { flex-wrap: wrap; }
.timeline-legend i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-inline-end: 5px; }
.timeline-scroll { max-height: 380px; overflow: auto; }
.timeline-chart { min-width: 360px; padding: 0 4px 4px 0; }
.timeline-axis { margin-block: 8px; gap: 12px; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.timeline-row { text-align: start; display: block; width: 100%; padding: 8px 4px; border: 0; border-top: 1px solid var(--border-subtle); color: var(--text-primary); background: none; font: inherit; cursor: pointer; }
.timeline-row:hover { background: var(--row-hover); }
.timeline-status { display: block; margin-block: 4px; color: var(--text-secondary); }
.timeline-track { display: block; height: 8px; border-radius: 4px; position: relative; overflow: hidden; background: var(--bg-elevated); }
.timeline-track i { display: block; position: absolute; height: 100%; background: #9ca3af; }
.timeline-track .timeline-running { background: var(--accent-ai); }
.timeline-track .timeline-awaiting_case_confirm { background: var(--accent-warning); }
.timeline-track .timeline-succeeded { background: var(--accent-success); }
.timeline-track .timeline-failed, .timeline-track .timeline-cancelled { background: var(--accent-error); }
.dispatch-timeline .dispatch-error { border-inline-start: 3px solid var(--accent-warning); padding-inline-start: 8px; color: var(--text-primary); }
</style>
