<template>
  <div ref="pageRef" class="notif-page">
    <header class="page-head">
      <div>
        <h1 v-if="!inAppShell">通知中心</h1>
        <p class="page-sub">任务终态、评审指派与结论的站内提醒；通知不代表任务最终状态，请以任务/用例页为准。</p>
      </div>
      <div class="page-actions">
        <div class="range-switch" role="group" aria-label="通知筛选">
          <button class="range-btn" :class="{ active: !unreadOnly }" @click="setFilter(false)">全部</button>
          <button class="range-btn" :class="{ active: unreadOnly }" @click="setFilter(true)">未读 {{ unread ? `(${unread})` : '' }}</button>
        </div>
        <button class="btn btn-secondary btn-sm" :disabled="loading" @click="load">刷新</button>
        <button class="btn btn-primary btn-sm" :disabled="!unread || markingAll" @click="markAll">
          {{ markingAll ? '处理中…' : '全部已读' }}
        </button>
      </div>
    </header>

    <section class="panel">
      <div v-if="loading" class="notif-state">正在读取通知…</div>
      <div v-else-if="error" class="notif-state">
        <p>{{ error }}</p>
        <button class="btn btn-secondary btn-sm" @click="load">重试</button>
      </div>
      <div v-else-if="!items.length" class="notif-state">
        {{ unreadOnly ? '没有未读通知。' : '暂无通知；任务完成或评审指派后会出现在这里。' }}
      </div>

      <template v-else>
        <button
          v-for="item in items"
          :key="item.id"
          class="notif-row"
          :class="{ unread: !item.read_at }"
          @click="openItem(item)"
        >
          <span class="notif-type" :data-type="item.type">{{ typeLabel(item.type) }}</span>
          <span class="notif-main">
            <span class="notif-title">{{ item.title }}</span>
            <span v-if="item.body" class="notif-body">{{ item.body }}</span>
            <span class="notif-time">{{ formatTime(item.created_at) }}</span>
          </span>
          <span v-if="!item.read_at" class="notif-unread-tag" aria-label="未读">未读</span>
        </button>

        <div class="notif-pager">
          <span class="small tertiary">共 {{ total }} 条</span>
          <button class="btn btn-secondary btn-sm" :disabled="offset === 0 || loading" @click="changePage(-1)">上一页</button>
          <span class="small">{{ Math.floor(offset / limit) + 1 }} / {{ Math.max(1, Math.ceil(total / limit)) }}</span>
          <button class="btn btn-secondary btn-sm" :disabled="offset + limit >= total || loading" @click="changePage(1)">下一页</button>
        </div>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'

import { api } from '../api/http'
import type { NotificationItem } from '../api/types'
import { getErrorMessage } from '../utils/error'
import { formatTimestamp } from '../utils/format'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('通知中心')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.notif-row')

const router = useRouter()
const message = useMessage()

const items = ref<NotificationItem[]>([])
const total = ref(0)
const unread = ref(0)
const offset = ref(0)
const limit = 20
const unreadOnly = ref(false)
const loading = ref(false)
const error = ref('')
const markingAll = ref(false)

// 「全部 / 未读」可以连续切换：只采纳最后一次请求，避免旧响应让列表与按钮不一致。
let loadRequestId = 0
async function load(): Promise<void> {
  const requestId = ++loadRequestId
  loading.value = true
  error.value = ''
  try {
    const result = await api.notifications.list({
      unread: unreadOnly.value,
      offset: offset.value,
      limit,
    })
    if (requestId !== loadRequestId) return
    items.value = result.items
    total.value = result.total
    unread.value = result.unread
  } catch (err: unknown) {
    if (requestId !== loadRequestId) return
    items.value = []
    total.value = 0
    error.value = getErrorMessage(err, '加载通知失败')
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

function setFilter(value: boolean): void {
  if (unreadOnly.value === value) return
  unreadOnly.value = value
  offset.value = 0
  void load()
}

function changePage(direction: number): void {
  offset.value = Math.max(0, offset.value + direction * limit)
  void load()
}

async function openItem(item: NotificationItem): Promise<void> {
  if (!item.read_at) {
    try {
      unread.value = await api.notifications.markRead(item.id)
      item.read_at = new Date().toISOString()
    } catch {
      // 已读失败不阻止跳转。
    }
  }
  if (item.link) router.push(item.link)
}

async function markAll(): Promise<void> {
  markingAll.value = true
  try {
    unread.value = await api.notifications.markAllRead()
    items.value = items.value.map((item) => ({ ...item, read_at: item.read_at || new Date().toISOString() }))
    message.success('已全部标为已读')
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '操作失败'))
  } finally {
    markingAll.value = false
  }
}

function typeLabel(type: string): string {
  const labels: Record<string, string> = {
    task_ready: '待确认',
    task_failed: '失败',
    review_requested: '待评审',
    review_closed: '评审已关闭',
    review_approved: '评审通过',
    review_changes: '要求修改',
    role_changed: '角色变更',
    pending_case_confirm: '待确认入库',
    review_unassigned: '待指派评审',
    case_set_confirmed: '已入库',
    case_set_cancelled: '已废弃',
    case_set_deleted: '已删除',
  }
  return labels[type] || '通知'
}

/** 时间戳展示统一走 utils/format；通知列表空值不显示占位。 */
const formatTime = (value?: string | null) => formatTimestamp(value, '')

onMounted(load)
</script>

<style scoped>
.notif-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.page-head h1 {
  margin: 0;
  font-size: 22px;
}

.page-sub {
  margin: 6px 0 0;
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
}

.page-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.range-switch {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
}

.range-btn {
  border: none;
  background: transparent;
  color: var(--text-secondary);
  padding: 5px 12px;
  border-radius: var(--radius-pill);
  font-size: var(--font-size-sm);
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}

.range-btn.active {
  background: var(--bg-surface);
  color: var(--accent-ai);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

.panel {
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  padding: 0;
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}

.notif-state {
  padding: 48px 16px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-size-md);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  background: var(--glass-bg);
}

/* L1 液态悬浮独立行列表 */
.notif-row {
  width: 100%;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px 16px;
  margin-bottom: 8px;
  border: 1px solid var(--border-subtle);
  border-radius: 14px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(16px) saturate(150%);
  backdrop-filter: blur(16px) saturate(150%);
  text-align: left;
  cursor: pointer;
  box-shadow: var(--shadow-glass);
  transition: transform var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), background-color var(--t-fast) var(--ease-out);
}

.notif-row:hover {
  background: var(--glass-bg-strong);
  border-color: var(--border-strong);
  transform: translateX(2px);
}

.notif-row.unread {
  background: var(--primary-weak);
  border-color: var(--primary-border);
}

.notif-type {
  flex-shrink: 0;
  margin-top: 1px;
  border-radius: var(--radius-pill);
  padding: 2px 9px;
  font-size: var(--font-size-xs);
  font-weight: 550;
  color: var(--text-secondary);
  background: var(--bg-elevated);
}

.notif-type[data-type='task_failed'] { color: var(--c-danger); background: var(--t-danger); }
.notif-type[data-type='task_ready'] { color: var(--c-warning); background: var(--t-warning); }
.notif-type[data-type='review_requested'] { color: var(--accent-ai); background: var(--primary-weak); }
.notif-type[data-type='review_approved'] { color: var(--c-success); background: var(--t-success); }
.notif-type[data-type='review_changes'] { color: var(--c-danger); background: var(--t-danger); }
.notif-type[data-type='role_changed'] { color: var(--accent-ai); background: var(--primary-weak); }
.notif-type[data-type='pending_case_confirm'] { color: var(--c-warning); background: var(--t-warning); }
.notif-type[data-type='review_unassigned'] { color: var(--accent-ai); background: var(--primary-weak); }
.notif-type[data-type='case_set_confirmed'] { color: var(--c-success); background: var(--t-success); }
.notif-type[data-type='case_set_cancelled'], .notif-type[data-type='case_set_deleted'] { color: var(--c-danger); background: var(--t-danger); }

.notif-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.notif-title {
  font-size: var(--font-size-md);
  font-weight: 600;
  color: var(--text-primary);
}

.notif-body {
  font-size: var(--font-size-sm);
  line-height: 1.6;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
}

.notif-time {
  margin-top: 2px;
  font-size: var(--font-size-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-tertiary);
}

.notif-row:not(.unread) .notif-title {
  font-weight: 500;
  color: var(--text-secondary);
}

.notif-unread-tag {
  flex-shrink: 0;
  margin-top: 1px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  font-size: var(--font-size-xs);
  font-weight: 600;
  line-height: 1.5;
}

.notif-pager {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

@media (max-width: 700px) {
  .page-actions {
    width: 100%;
    justify-content: space-between;
  }
}
</style>
