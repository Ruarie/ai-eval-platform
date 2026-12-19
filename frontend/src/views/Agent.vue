<template>
  <div class="agent-layout" :class="{ 'no-list': isListCollapsed }">
    <!-- 左侧会话列表轨 (264px) -->
    <aside id="session-list" class="session-list" :inert="isListCollapsed" @keydown.esc="closeMobileDrawers" data-od-id="session-list">
      <div class="session-list-head">
        <div class="session-list-top-row">
          <button class="btn btn-primary session-create-btn" aria-label="+ 新建会话" @click="handleCreateSession">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
            新建会话
          </button>
          <!-- 对话状态筛选下拉菜单 -->
          <n-dropdown
            trigger="click"
            :options="sessionStatusFilterOptions"
            @select="handleSelectSessionStatusFilter"
          >
            <button
              class="session-filter-btn"
              type="button"
              :class="{ active: sessionStatusFilter !== 'all' }"
              :title="`会话状态筛选：当前为 ${currentSessionStatusFilterLabel}`"
            >
              <i v-if="sessionStatusFilter !== 'all'" class="nav-dot" :class="sessionStatusFilter"></i>
              <svg v-else width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"></polygon>
              </svg>
              <span class="filter-label">{{ currentSessionStatusFilterLabel }}</span>
              <svg class="chevron-icon" width="9" height="9" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M3 4.5l3 3 3-3" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </n-dropdown>
          <button
            ref="sessionClose"
            class="session-drawer-close-btn mobile-only"
            title="关闭会话列表"
            aria-label="关闭会话列表"
            @click="closeMobileDrawers"
          >
            <GlyphIcon name="x" :size="16" />
          </button>
        </div>
        <div v-if="deletableSessionCount" class="session-batch-toolbar">
          <label class="session-select-all">
            <input
              type="checkbox"
              :checked="allDeletableSessionsSelected"
              @change="handleSelectAllChange"
            />
            <span>{{ selectedSessionIds.length ? `已选 ${selectedSessionIds.length} 个` : '选择会话' }}</span>
          </label>
          <button
            v-if="selectedSessionIds.length"
            class="session-batch-delete"
            type="button"
            @click="handleBatchDeleteSessions"
          >
            删除选中
          </button>
        </div>
      </div>

      <div class="session-items">
        <div
          v-for="s in filteredSessions"
          :key="s.id"
          class="session-item"
          :class="{ active: currentSessionId === s.id }"
          role="button"
          tabindex="0"
          :aria-current="currentSessionId === s.id ? 'true' : undefined"
          :aria-label="`打开会话：${displaySessionTitle(s)}`"
          @click="selectSession(s.id)"
          @keydown.enter.self.prevent="selectSession(s.id)"
          @keydown.space.self.prevent="selectSession(s.id)"
        >
          <div class="session-title">
            <input
              v-if="s.can_delete"
              class="session-select"
              type="checkbox"
              :checked="selectedSessionIds.includes(s.id)"
              :aria-label="`选择会话：${displaySessionTitle(s)}`"
              @click.stop
              @change="toggleSessionSelected(s.id)"
            />
            <span class="session-title-text" :title="displaySessionTitle(s)">{{ displaySessionTitle(s) }}</span>
            <div class="session-meta-right">
              <!-- D5 会话状态点多态：常驻显示 ready(就绪) / running(进行中) / succeeded(成功) / failed(失败) / offline(断线) -->
              <i class="nav-dot" :class="sessionDotClass(s)" :title="sessionDotTooltip(s)"></i>
              <button
                v-if="s.can_delete"
                class="session-del"
                title="软删除会话"
                @click.stop="handleDeleteSession(s.id)"
              >
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
                  <path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6" />
                </svg>
              </button>
            </div>
          </div>
          <div class="session-details">
            <span class="session-time">{{ formatSessionDate(s.created_at) }}</span>
            <span v-if="s.visibility === 'team'" class="session-team-badge">团队</span>
            <span
              v-if="s.workspace_id"
              class="session-ws-badge"
              :title="s.workspace_name ? '绑定工作区：' + s.workspace_name : '绑定工作区'"
              >{{ s.workspace_name || '工作区' }}</span
            >
          </div>
        </div>
        <div v-if="filteredSessions.length === 0" class="session-empty-filter">
          <span>{{ sessions.length ? '暂无匹配状态的会话' : '暂无历史会话' }}</span>
        </div>
      </div>
    </aside>

    <!-- 中间对话主区 -->
    <section class="chat-main" :inert="isMobileDrawerActive">
      <!-- 头部 -->
      <div class="chat-head" data-od-id="chat-head">
        <button
          ref="sessionToggle"
          class="composer-btn"
          title="折叠/展开会话列表"
          aria-label="折叠/展开会话列表"
          aria-controls="session-list"
          :aria-expanded="!isListCollapsed"
          style="width: 30px; height: 30px; flex-basis: 30px; border-radius: 8px"
          @click="toggleSessionList"
        >
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <path d="M4 6h16M4 12h10M4 18h16" />
          </svg>
        </button>
        <span class="chat-head-title" :title="displaySessionTitle(currentSession)">{{ displaySessionTitle(currentSession) }}</span>
        <span v-if="currentSession?.visibility === 'team'" class="chat-team-badge">团队共享</span>
        <span
          v-if="currentSession?.workspace_id && currentSession?.workspace_name"
          class="chat-ws-chip"
          :title="'会话绑定工作区：' + currentSession.workspace_name + '（模型的文件读写与 bash 均在此进行，创建后不可更改）'"
          >工作区 · {{ currentSession.workspace_name }}</span
        >
        <span class="grow"></span>
        <button
          v-if="currentSessionId"
          class="btn btn-sm btn-ghost"
          title="查看已持久化的历史回合轨迹"
          @click="traceOpen = true"
        >
          历史轨迹
        </button>
        <button
          v-if="currentSession?.can_manage"
          class="btn btn-sm btn-ghost"
          :title="currentSession.visibility === 'team' ? '收回团队共享' : '向团队共享此会话'"
          @click="toggleSessionSharing"
        >
          {{ currentSession.visibility === 'team' ? '仅自己' : '共享团队' }}
        </button>
      </div>

      <AgentWorkspace ref="workspace" :session-id="currentSessionId" :session="currentSession" :store="loopStore" :create-session="createLoopSession" @session-title="applySessionTitle" @session-tier="applySessionTier" />
    </section>

    <TraceHistoryDrawer
      v-model:show="traceOpen"
      :session-id="currentSessionId"
      :session-name="displaySessionTitle(currentSession)"
    />

    <!-- 移动端侧边栏抽屉遮罩层 (点击遮罩收起所有侧边栏) -->
    <div
      v-if="isMobileDrawerActive"
      class="agent-mobile-backdrop"
      @click="closeMobileDrawers"
    ></div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch, h } from 'vue'
import { useRoute } from 'vue-router'
import { useMessage, useDialog, NDropdown, type DropdownOption } from 'naive-ui'
import { api } from '../api/http'
import type { AgentSession } from '../api/types'
import { useAuthStore } from '../stores/auth'
import AgentWorkspace from '../components/agent/loop/AgentWorkspace.vue'
import GlyphIcon from '../components/common/GlyphIcon.vue'
import TraceHistoryDrawer from '../components/drawers/TraceHistoryDrawer.vue'
import { createLoopStore, type LoopDraft } from '../agent/loop/store.ts'
import { filterSessionsByStatus, loopSessionDot, loopSessionTooltip, sessionStatusFilterLabel } from '../agent/sessionList'
import { getErrorMessage } from '../utils/error'

const message = useMessage()
const dialog = useDialog()
const route = useRoute()
const authStore = useAuthStore()

const phone = window.matchMedia('(max-width: 768px)')
const isPhone = ref(phone.matches)
const isListCollapsed = ref(isPhone.value)
const sessionToggle = ref<HTMLButtonElement>()
const sessionClose = ref<HTMLButtonElement>()
const isMobileDrawerActive = computed(() => isPhone.value && !isListCollapsed.value)

// 跨越断点时关闭抽屉，避免桌面会话列表遮住手机输入框。
function syncSessionList() {
  isPhone.value = phone.matches
  isListCollapsed.value = phone.matches
}
phone.addEventListener('change', syncSessionList)
onBeforeUnmount(() => phone.removeEventListener('change', syncSessionList))

function closeMobileDrawers() {
  if (!isMobileDrawerActive.value) return
  isListCollapsed.value = true
  void nextTick(() => sessionToggle.value?.focus({ preventScroll: true }))
}

function toggleSessionList() {
  isListCollapsed.value = !isListCollapsed.value
  if (isMobileDrawerActive.value) void nextTick(() => sessionClose.value?.focus({ preventScroll: true }))
}


const sessions = ref<AgentSession[]>([])
/** 会话状态筛选当前选项：all | running | ready | succeeded | failed */
const sessionStatusFilter = ref<string>('all')

/** 会话状态筛选下拉菜单配置项 */
const sessionStatusFilterOptions = computed<DropdownOption[]>(() => [
  { label: '全部状态', key: 'all' },
  {
    label: '进行中 (running)',
    key: 'running',
    icon: () => h('i', { class: 'nav-dot running', style: { display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%' } }),
  },
  {
    label: '就绪待命 (ready)',
    key: 'ready',
    icon: () => h('i', { class: 'nav-dot ready', style: { display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%' } }),
  },
  {
    label: '评测成功 (succeeded)',
    key: 'succeeded',
    icon: () => h('i', { class: 'nav-dot succeeded', style: { display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%' } }),
  },
  {
    label: '评测失败 (failed)',
    key: 'failed',
    icon: () => h('i', { class: 'nav-dot failed', style: { display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%' } }),
  },
])

/** 当前选中的状态筛选展示文案 */
const currentSessionStatusFilterLabel = computed(() => sessionStatusFilterLabel(sessionStatusFilter.value))

/** 切换会话状态筛选 */
function handleSelectSessionStatusFilter(key: string) {
  sessionStatusFilter.value = key
}

/** 按状态筛选后的会话列表 */
const filteredSessions = computed(() => filterSessionsByStatus(sessions.value, sessionStatusFilter.value, sessionDotClass))

const selectedSessionIds = ref<string[]>([])
const deletingSessionIds = new Set<string>()
const currentSessionId = ref<string>('')
const workspace = ref<InstanceType<typeof AgentWorkspace>>()
let draftDialog: ReturnType<typeof dialog.warning> | undefined
const traceOpen = ref(false)
// 未绑定服务端会话时保持草稿态，不得用列表首项冒充当前会话。
const currentSession = computed(() => sessions.value.find(s => s.id === currentSessionId.value) || null)
const loopStore = createLoopStore(id => removeInaccessibleSession(id))
let pageGeneration = 0
watch(() => authStore.user?.id, (id, previous) => {
  if (!previous || id === previous) return
  pageGeneration++
  draftDialog?.destroy()
  loopStore.close()
  sessions.value = []
  selectedSessionIds.value = []
  resetToDraftSession()
}, { flush: 'sync' })
watch(() => Object.values(loopStore.sessions).map(s => [s.sessionId, s.title]), () => {
  for (const value of Object.values(loopStore.sessions)) { const session = sessions.value.find(s => s.id === value.sessionId); if (session && value.title) session.title = value.title }
})

/** 子组件根据首条消息推导出标题后回写会话列表（列表由本页持有）。 */
function applySessionTitle(sessionId: string, title: string) {
  const session = sessions.value.find(s => s.id === sessionId)
  if (session) session.title = title
}

/** 权限档位保存成功后同步父页面会话对象，切走再回来不显示旧值。 */
function applySessionTier(sessionId: string, tier: string | null) {
  const session = sessions.value.find(s => s.id === sessionId)
  if (session) session.permission_tier = (tier || null) as AgentSession['permission_tier']
}

function displaySessionTitle(session?: AgentSession | null): string {
  if (!session) return '新会话'
  const title = (session.title || '').trim()
  if (title && title !== '新会话') return title
  const loopState = loopStore.sessions[session.id]
  if (loopState?.title && loopState.title !== '新会话') {
    return loopState.title
  }
  return '新会话'
}

/** 创建时固化 v2、工作区与权限档位，后续只使用独立 transport。 */
async function createLoopSession(
  source: LoopDraft, workspaceId?: string, preparedTicket?: Promise<string>, permissionTier?: string, initialTitle?: string
): Promise<string> {
  const owner = authStore.user?.id
  const generation = pageGeneration
  if (!owner || currentSessionId.value || loopStore.drafts.draft !== source) throw new Error('原草稿已失效')
  const title = initialTitle || '新会话'
  const session = await api.sessions.create(title, {
    workspaceId,
    permissionTier: permissionTier as NonNullable<AgentSession['permission_tier']> | undefined,
  })
  // 先核对创建者与原稿，再迁移并订阅。退出、卸载或同名槽位已被替换后不得重新开连接。
  if (pageGeneration !== generation || authStore.user?.id !== owner || session.owner_id !== owner
    || session.engine_version !== 'agent_loop_v2' || !source.submitting || !loopStore.adoptDraft('draft', session.id, source)) {
    throw new Error('会话或原草稿已失效')
  }
  if (!sessions.value.some(item => item.id === session.id)) sessions.value.unshift(session)
  // 在切换 prop 触发子组件 watch 前先建立连接，确保首次连接实际复用并行领取的短票。
  loopStore.open(session.id, preparedTicket)
  if (!currentSessionId.value) currentSessionId.value = session.id
  return session.id
}
const deletableSessionCount = computed(() => filteredSessions.value.filter((session) => session.can_delete).length)
const allDeletableSessionsSelected = computed(() => {
  const deletableIds = filteredSessions.value.filter((session) => session.can_delete).map((session) => session.id)
  return deletableIds.length > 0 && deletableIds.every((id) => selectedSessionIds.value.includes(id))
})
/** 会话列表仅展示 AgentLoop，会话和 Worker 状态均来自 v2 投影。 */
function sessionDotClass(s: AgentSession): string {
  return loopSessionDot(loopStore.sessions[s.id], s.active_task?.status)
}

/** 会话状态提示语与 v2 连接状态保持一致。 */
function sessionDotTooltip(s: AgentSession): string {
  return loopSessionTooltip(loopStore.sessions[s.id])
}

// 页面只保留后台空闲连接清理计时器，不改变活动 WS 的收发频率。
const idleTimer = window.setInterval(() => loopStore.releaseIdle(), 15000)

/** 切回本地草稿，已建会话的后台运行与草稿由 store 保留。 */
function resetToDraftSession() {
  currentSessionId.value = ''
}

async function loadSessions(generation: number) {
  try {
    const list = await api.sessions.list()
    if (generation !== pageGeneration) return
    // 初始化期间可能已创建会话。保留本地最新项，不让旧目录覆盖它或重复列出。
    const known = new Set(sessions.value.map(session => session.id))
    sessions.value.push(...(list || []).filter(session => session.engine_version === 'agent_loop_v2' && !known.has(session.id)))
  } catch {
    if (generation !== pageGeneration) return
    // 加载失败不能表现成「没有任何会话」：保留原有列表并提示，避免用户误以为数据丢失。
    message.error('会话列表加载失败，请稍后重试')
  }
}

/** 选中可见的 v2 会话并建立或复用连接。 */
function selectSession(sid: string) {
  if (deletingSessionIds.has(sid)) return
  const selected = sessions.value.find((session) => session.id === sid)
  // 列表已过滤历史会话；双重守卫确保任何残留点击也不会落到旧 WS transport。
  if (!selected || selected.engine_version !== 'agent_loop_v2') return
  // 移动端会话列表是覆盖式抽屉，选中会话后自动收起让出对话区。
  closeMobileDrawers()
  currentSessionId.value = sid
  loopStore.open(sid)
}

/** 新建只处理未绑定的草稿。已建会话各自保留输入、附件与回执。 */
function handleCreateSession() {
  closeMobileDrawers()
  if (draftDialog) return
  const local = loopStore.drafts.draft
  if (local?.submitting || local?.pending) {
    message.info('正在创建会话，请稍后再新建')
    return
  }
  const showDraft = () => {
    sessionStatusFilter.value = 'all'
    resetToDraftSession()
  }
  if (!local || (!local.content && !local.files.length)) {
    loopStore.remove('draft')
    showDraft()
    void nextTick(() => workspace.value?.focus())
    return
  }
  const sid = currentSessionId.value
  const { content } = local
  const files = local.files.slice()
  const stillCurrent = () => loopStore.drafts.draft === local && currentSessionId.value === sid
  draftDialog = dialog.warning({
    title: '新建会话？',
    content: '新建将清空未发送的文字和附件',
    closable: false,
    negativeText: '保留原稿',
    positiveText: '清空并新建',
    positiveButtonProps: { type: 'error' },
    onNegativeClick: () => { if (stillCurrent()) showDraft() },
    onPositiveClick: () => {
      if (!stillCurrent()) return
      if (local.submitting || local.pending || local.content !== content
        || local.files.length !== files.length || files.some((file, i) => local.files[i] !== file)) {
        message.info('草稿已变化，已保留最新内容')
        return
      }
      loopStore.remove('draft')
      showDraft()
    },
    onAfterLeave: () => {
      draftDialog = undefined
      if (!currentSessionId.value) workspace.value?.focus()
    },
  })
}

/** 仅 owner 可切换会话私有/团队共享范围，服务端为最终权限裁决。 */
async function toggleSessionSharing() {
  const session = currentSession.value
  if (!session?.can_manage) return
  const visibility = session.visibility === 'team' ? 'private' : 'team'
  try {
    const updated = await api.sessions.updateSharing(session.id, visibility)
    const target = sessions.value.find((item) => item.id === session.id)
    if (target) Object.assign(target, updated)
    message.success(visibility === 'team' ? '已向团队共享此会话' : '已收回团队共享')
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '更新会话共享设置失败'))
  }
}

/** 软删除空闲会话；成功后关闭旧连接并切换到下一个可见会话。 */
function handleDeleteSession(sid: string) {
  const target = sessions.value.find((item) => item.id === sid)
  if (!target?.can_delete) {
    message.error('仅会话创建者可以删除会话')
    return
  }
  dialog.warning({
    title: '删除会话？',
    content: '对话将在列表中隐藏，但消息、任务和报告会保留用于审计回溯。正在生成或执行中的任务需先处理。',
    positiveText: '删除会话',
    negativeText: '保留',
    positiveButtonProps: { type: 'error' },
    onPositiveClick: async () => {
      try {
        await api.sessions.remove(sid)
        removeInaccessibleSession(sid)
        message.success('会话已删除，对话与任务记录仍保留审计')
      } catch (err: unknown) {
        message.error(getErrorMessage(err, '删除会话失败'))
      }
    },
  })
}

/** 批量软删除 owner 会话；每个请求仍由服务端独立校验活动任务与权限。 */
function handleBatchDeleteSessions() {
  const ids = selectedSessionIds.value.filter((sid) => sessions.value.some((session) => session.id === sid && session.can_delete))
  if (!ids.length) {
    selectedSessionIds.value = []
    return
  }
  dialog.warning({
    title: '批量删除会话？',
    content: `将删除选中的 ${ids.length} 个会话。消息、任务和报告仍会保留用于审计回溯；包含生成中或执行中任务的会话会单独失败。`,
    positiveText: '删除选中',
    negativeText: '保留',
    positiveButtonProps: { type: 'error' },
    onPositiveClick: async () => {
      ids.forEach((sid) => deletingSessionIds.add(sid))
      const results = await Promise.allSettled(ids.map((sid) => api.sessions.remove(sid)))
      const succeeded = ids.filter((_sid, index) => results[index]?.status === 'fulfilled')
      const failed = results.filter((result) => result.status === 'rejected')
      ids.forEach((sid) => deletingSessionIds.delete(sid))
      removeInaccessibleSessions(succeeded)
      if (!failed.length) {
        message.success(`已删除 ${succeeded.length} 个会话，对话与任务记录仍保留审计`)
        return
      }
      const firstFailure = failed[0]
      const reason = firstFailure?.status === 'rejected' && firstFailure.reason?.message
        ? `（${firstFailure.reason.message}）`
        : ''
      if (succeeded.length) {
        message.warning(`已删除 ${succeeded.length} 个会话，${failed.length} 个未删除${reason}`)
      } else {
        message.error(`批量删除失败：${failed.length} 个会话均未删除${reason}`)
      }
    },
  })
}


/** 列表按本地时区展示会话创建日期。 */
function formatSessionDate(dateStr?: string) {
  if (!dateStr) return '—'
  const date = new Date(dateStr)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' })
}

/** 服务端以 4404 收回会话后同步移除本地缓存，避免列表留下无法重连的幽灵项。 */
function removeInaccessibleSession(sid: string, navigate = true) {
  if (loopStore.sessions[sid] || loopStore.drafts[sid]) loopStore.remove(sid)
  const index = sessions.value.findIndex((session) => session.id === sid)
  const wasCurrent = currentSessionId.value === sid
  selectedSessionIds.value = selectedSessionIds.value.filter((id) => id !== sid)
  if (index < 0) return

  sessions.value.splice(index, 1)
  if (!wasCurrent || !navigate) return
  const next = sessions.value[index] || sessions.value[index - 1]
  if (next) {
    void selectSession(next.id)
  } else {
    resetToDraftSession()
  }
}

/** 批量清理已删除会话后只导航一次，避免依次跳转到同批次的已删除会话。 */
function removeInaccessibleSessions(sids: string[]) {
  const wasCurrent = sids.includes(currentSessionId.value)
  sids.forEach((sid) => removeInaccessibleSession(sid, false))
  if (!wasCurrent) return
  const next = sessions.value[0]
  if (next) {
    void selectSession(next.id)
  } else {
    resetToDraftSession()
  }
}

/** 切换单个 owner 会话的批量选择状态。 */
function toggleSessionSelected(sid: string) {
  if (selectedSessionIds.value.includes(sid)) {
    selectedSessionIds.value = selectedSessionIds.value.filter((id) => id !== sid)
  } else {
    selectedSessionIds.value = [...selectedSessionIds.value, sid]
  }
}

/** 全选或清空当前列表中可由本人删除的会话。 */
function handleSelectAllChange(event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  selectedSessionIds.value = checked
    ? filteredSessions.value.filter((session) => session.can_delete).map((session) => session.id)
    : []
}

onMounted(async () => {
  const generation = pageGeneration
  const canPrefill = loopStore.guardEmptyDraft()
  await loadSessions(generation)
  if (generation !== pageGeneration) return
  // 只处理最新导航。列表返回前如果已经操作过草稿，就不再自动换会话或恢复旧文字。
  const targetSessionId = String(route.query.session_id || '')
  const interpretId = String(route.query.interpret || route.query.report_id || '')
  if (!targetSessionId && !interpretId) return
  if (currentSessionId.value || !canPrefill()) {
    message.info('已保留当前输入，未自动切换会话或填入报告')
    return
  }
  if (targetSessionId) {
    selectSession(targetSessionId)
    if (currentSessionId.value !== targetSessionId) {
      message.info('目标会话不可用，已保留当前草稿')
      return
    }
  }
  if (interpretId) handleInterpretReport(interpretId)
})

// 同一页面内再次从搜索面板跳转时，onMounted 不会重跑，需要响应查询参数。
watch(() => route.query.session_id, (sid) => {
  const target = String(sid || '')
  if (target && sessions.value.some((session) => session.id === target)) {
    selectSession(target)
  }
})

onBeforeUnmount(() => {
  pageGeneration++
  draftDialog?.destroy()
  loopStore.close()
  window.clearInterval(idleTimer)
})

/** 报告解读入口：AgentLoop 只写入草稿，避免 v2 会话被旧 WebSocket 入口误发。 */
function handleInterpretReport(reportId: string) {
  const draft = loopStore.draft(currentSessionId.value || 'draft')
  if (draft.content || draft.files.length || draft.submitting || draft.pending) {
    message.info('已保留当前输入，未自动填入报告')
    return
  }
  draft.content = `请解读报告 #${reportId}`
  message.info('已将报告解读请求填入 AgentLoop 输入框')
}
</script>

<style scoped>
.agent-layout {
  /* 由 flush 内容区提供可用高度，避免紧凑输入栏落到视口外。 */
  height: 100%;
  min-height: 0;
}

.session-details {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 4px 0 0;
}
.session-title:has(.session-select) + .session-details { padding-left: 22px; }
.session-details .session-time { flex: none; margin: 0 auto 0 0; }

/* 团队共享会话的轻量状态标识，避免把私有/共享混在同一种列表视觉中。 */
.session-team-badge,
.chat-team-badge {
  display: inline-flex;
  align-items: center;
  border-radius: var(--radius-pill);
  color: var(--accent-ai);
  background: var(--primary-weak);
  border: 1px solid var(--primary-border);
  font-size: var(--font-size-xs);
  font-weight: 600;
  line-height: 1;
  padding: 3px 8px;
  white-space: nowrap;
}

/* F3/G5：会话绑定工作区标识（列表 badge / 顶栏 chip / 草稿选择面板）。 */
.session-ws-badge {
  display: block;
  min-width: 0;
  align-items: center;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border-radius: var(--radius-pill);
  color: var(--c-success);
  background: var(--t-success);
  font-size: var(--font-size-xs);
  font-weight: 600;
  line-height: 1;
  padding: 3px 8px;
}

.chat-ws-chip {
  display: block;
  max-width: 32%;
  overflow: hidden;
  text-overflow: ellipsis;
  align-items: center;
  gap: 4px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-subtle);
  background: var(--glass-bg);
  color: var(--text-secondary);
  font-size: var(--font-size-xs);
  font-weight: 500;
  line-height: 1;
  padding: 4px 10px;
  white-space: nowrap;
}

.session-meta-right .nav-dot {
  position: static;
  margin: 0;
  display: inline-block;
  flex: 0 0 7px;
  width: 7px;
  height: 7px;
  min-width: 7px;
  min-height: 7px;
  border-radius: 50%;
}

/* 移动端：顶栏 var(--topbar-h) 且无外边距，对话区高度改用 dvh；头部操作收紧与安全区适配 */
@media (max-width: 768px) {
  .agent-layout {
    height: calc(100dvh - var(--topbar-h));
  }
  .chat-head { flex-wrap: wrap; height: auto; flex-basis: auto; padding-block: 6px; min-height: 46px; }
  .chat-head-title { max-width: calc(100% - 42px); }
  .chat-head .btn { padding-inline: 6px; font-size: var(--font-size-sm); }
  .chat-ws-chip { max-width: 44%; }
  .session-item {
    min-height: 42px;
    padding: 8px 10px;
  }
  .session-title {
    font-size: var(--font-size-md);
  }
}
</style>
