<template>
  <n-drawer :show="show" :width="drawerWidth" @update:show="$emit('update:show', $event)">
    <n-drawer-content title="任务详情" closable>
      <div v-if="task" class="task-detail">
        <!-- 头部概览 -->
        <div class="td-header">
          <div class="row">
            <KindTag :kind="task.kind" />
            <StatusBadge :status="task.status" />
          </div>
          <div class="td-meta mono">
            ID: {{ task.id }} · 创建者: {{ creatorDisplayName(task) }} · {{ formatDateTime(task.created_at) }}
          </div>
          <div v-if="task.parent_task_id" class="td-parent mono">
            ↳ 继承自父任务: {{ task.parent_task_id }}
          </div>
        </div>

        <!-- 进度信息 -->
        <div v-if="task.progress" class="panel" style="margin-top: 14px">
          <div class="panel-title">当前进度</div>
          <div class="row-between mb8">
            <span v-if="task.progress.done !== undefined && task.progress.total !== undefined" class="mono" style="font-size: var(--font-size-md)">{{ task.progress.done }}/{{ task.progress.total }}</span>
            <span style="font-size: var(--font-size-sm); color: var(--text-secondary)">{{ task.progress.message }}</span>
          </div>
          <div v-if="progressPercent !== null" class="progress-bar">
            <i :style="{ width: `${progressPercent}%` }"></i>
          </div>
        </div>

        <!-- 配置快照 -->
        <div class="panel" style="margin-top: 14px">
          <div class="panel-title" @click="showConfig = !showConfig" style="cursor: pointer">
            <span>配置快照</span>
            <span style="font-size: var(--font-size-sm); color: var(--text-tertiary)">{{ showConfig ? '折叠' : '展开' }}</span>
          </div>
          <pre v-if="showConfig" class="code" style="max-height: 200px; font-size: var(--font-size-xs)">{{ JSON.stringify(task.config || {}, null, 2) }}</pre>
        </div>

        <!-- 事件时间线 -->
        <div class="panel" style="margin-top: 14px">
          <div class="panel-title">执行时间线</div>
          <div v-if="events && events.length" class="timeline">
            <div
              v-for="ev in events"
              :key="ev.id || ev.ts"
              class="tl-item"
              :class="ev.level === 'error' ? 'err' : ev.level === 'ok' || ev.event === 'finish' ? 'ok' : 'info'"
            >
              <div class="tl-time">{{ ev.ts }}</div>
              <div style="font-weight: 500; font-size: var(--font-size-md)">{{ ev.message }}</div>
            </div>
          </div>
          <div v-else-if="detailError" class="small danger-text" role="alert">{{ detailError }}</div>
          <div v-else style="font-size: var(--font-size-sm); color: var(--text-tertiary); text-align: center; padding: 12px">
            暂无事件记录
          </div>
        </div>
      </div>

      <template #footer>
        <div style="display: flex; gap: 8px; justify-content: flex-end">
          <span v-if="readonly" class="small tertiary">历史任务只读，评测与压测已停用</span>
          <router-link
            v-if="task?.report_id"
            :to="`/reports/${task.report_id}`"
            class="btn btn-primary btn-sm"
          >
            查看报告
          </router-link>
          <button
            v-if="task && canCancel && !readonly"
            class="btn btn-secondary btn-sm danger-text"
            @click="$emit('cancel', task)"
          >
            取消任务
          </button>
          <span
            v-else-if="task && !readonly && ['queued', 'running', 'awaiting_case_confirm'].includes(task.status)"
            class="small tertiary"
            title="任务取消限创建者、团队负责人或管理员"
          >
            当前账号不可取消
          </span>
          <button
            v-if="task && canRerun && !readonly"
            class="btn btn-secondary btn-sm"
            @click="$emit('rerun', task)"
          >
            复制为新任务
          </button>
          <span
            v-else-if="task && !readonly && ['succeeded', 'failed', 'cancelled'].includes(task.status)"
            class="small tertiary"
            title="任务重跑仅限创建者本人"
          >
            仅创建者可重跑
          </span>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { ref, computed, watch, onUnmounted } from 'vue'
import type { Task, TaskEvent } from '../../api/types'
import { api } from '../../api/http'
import StatusBadge from '../common/StatusBadge.vue'
import KindTag from '../common/KindTag.vue'
import { creatorDisplayName, formatDateTime } from '../../utils/format'
import { generationProgress } from '../../utils/generationRecords'
import { getErrorMessage } from '../../utils/error'

const props = defineProps<{
  show: boolean
  task?: Task | null
  /** 任务写操作由父页按当前登录成员权限判定。 */
  canCancel?: boolean
  /** 重跑同样属于任务写操作，需与服务端创建者权限一致。 */
  canRerun?: boolean
  /** 已停用类型仅保留历史过程和报告，不能给出可写操作提示。 */
  readonly?: boolean
}>()

defineEmits<{
  (e: 'update:show', val: boolean): void
  (e: 'cancel', task: Task): void
  (e: 'rerun', task: Task): void
}>()

const showConfig = ref(false)
const events = ref<TaskEvent[]>([])
const detailError = ref('')
let detailRequest = 0

/** 移动端自适应抽屉宽度 */
const drawerWidth = computed(() => {
  if (typeof window !== 'undefined' && window.innerWidth <= 640) {
    return '100%'
  }
  return 520
})

const progressPercent = computed(() => generationProgress({ progress: props.task?.progress || null }))

async function loadDetail() {
  const request = ++detailRequest
  events.value = props.task?.events || []
  detailError.value = ''
  if (!props.show || !props.task?.id) return
  const id = props.task.id
  try {
    const full = await api.tasks.get(id)
    if (request === detailRequest && props.show && props.task?.id === id) events.value = full.events || props.task.events || []
  } catch (err) {
    if (request === detailRequest && props.show) detailError.value = getErrorMessage(err, '执行时间线加载失败，请重新打开详情')
  }
}

watch(() => [props.show, props.task?.id], () => { void loadDetail() }, { immediate: true })
onUnmounted(() => { ++detailRequest })
</script>

<style scoped>
.td-header {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-subtle);
}
.td-meta {
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  margin-top: 6px;
}
.td-parent {
  font-size: var(--font-size-xs);
  color: var(--c-tasks);
  margin-top: 4px;
}
/* 任务进度条：原全局 base.css 规则随视觉重构迁入组件 scoped 样式。 */
.progress-bar {
  flex: 1;
  min-width: 80px;
  height: 5px;
  border-radius: 999px;
  background: var(--bg-elevated);
  overflow: hidden;
}
.progress-bar > i {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--accent-ai);
  transition: width .4s ease;
}

.timeline {
  position: relative;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 6px;
}
.timeline::before {
  content: '';
  position: absolute;
  left: 4px;
  top: 6px;
  bottom: 6px;
  width: 1px;
  background: var(--border-subtle);
}
.tl-item {
  position: relative;
  font-size: var(--font-size-md);
}
.tl-item::before {
  content: '';
  position: absolute;
  left: -20px;
  top: 5px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--bg-main);
  border: 2px solid var(--text-tertiary);
}
.tl-item.ok::before {
  border-color: var(--accent-success);
}
.tl-item.err::before {
  border-color: var(--accent-error);
}
.tl-item.info::before {
  border-color: var(--accent-info);
}
.tl-time {
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  margin-bottom: 2px;
}
</style>
