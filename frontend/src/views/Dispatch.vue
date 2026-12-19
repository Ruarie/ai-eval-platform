<template>
  <div ref="pageRef" class="dispatch-page" data-od-id="dispatch-page">
    <header class="dispatch-heading">
      <div>
        <h1 v-if="!inAppShell">调度中心</h1>
        <p>查看队列积压、Worker 心跳和当前领取设置。</p>
      </div>
      <button v-if="liveMode" type="button" class="btn btn-secondary" :disabled="refreshing" @click="refreshLive(true)">
        {{ refreshing ? '刷新中…' : '刷新数据' }}
      </button>
      <span v-else class="tag-soft">演示模式 · 模拟数据</span>
    </header>
    <p v-if="accessBlocked" class="dispatch-error" role="alert">无权读取调度数据。请确认当前账号权限后刷新。</p>

    <div class="dispatch-grid dispatch-overview">
      <section class="panel dispatch-panel dispatch-overview-workloads" aria-labelledby="dispatch-workloads-title">
        <h2 id="dispatch-workloads-title">Worker 作业队列</h2>
        <p v-if="overviewRead.error" class="dispatch-error" role="status">
          {{ overviewRead.at ? '队列刷新失败，保留上次数据：' : '队列读取失败：' }}{{ overviewRead.error }}
        </p>
        <div class="dispatch-table-scroll">
          <table class="dispatch-table">
            <thead><tr><th scope="col">工作类型</th><th scope="col">排队</th><th scope="col">运行中</th><th scope="col">待确认</th></tr></thead>
            <tbody>
              <tr><td>Agent 用例任务</td><td>{{ workloadCounts?.testcase.queued ?? '—' }}</td><td>{{ workloadCounts?.testcase.running ?? '—' }}</td><td>{{ workloadCounts?.testcase.awaiting_confirmation ?? '—' }}</td></tr>
              <tr><td>页面 AI 作业</td><td>{{ workloadCounts?.case_ai.queued ?? '—' }}</td><td>{{ workloadCounts?.case_ai.running ?? '—' }}</td><td>—</td></tr>
              <tr><td>数据集导入</td><td>{{ workloadCounts?.dataset_import.queued ?? '—' }}</td><td>{{ workloadCounts?.dataset_import.running ?? '—' }}</td><td>—</td></tr>
            </tbody>
          </table>
        </div>
        <p>页面 AI 作业包含生成、对比和评审；导入的下载、校验和解析计入运行中。</p>
        <p v-if="liveMode && overviewReady && !workloadCounts">当前接口未返回分队列统计。</p>
        <p v-if="overviewRead.at" class="dispatch-workload-updated">最近更新：{{ formatSnapshotTime(overviewRead.at) }}</p>
      </section>

      <section class="panel dispatch-panel" aria-labelledby="dispatch-controls-title">
        <h2 id="dispatch-controls-title">领取设置</h2>
        <p><strong>{{ kernelStateLabel }}</strong> · 设置在 Worker 下一次检查时生效，已领取的作业继续执行。</p>
        <n-popconfirm positive-text="确认" negative-text="取消" @positive-click="toggleScheduler">
          <template #trigger>
            <button type="button" class="btn btn-secondary" :disabled="!canConfigure">{{ isRunning ? '暂停领取' : '恢复领取' }}</button>
          </template>
          {{ isRunning ? '确认暂停三类作业的领取？' : '确认恢复领取作业？' }}
        </n-popconfirm>
        <form class="dispatch-capacity" @submit.prevent="handleCapacityChange">
          <label for="dispatch-capacity">用例并发阈值</label>
          <div class="dispatch-action-row">
            <input id="dispatch-capacity" v-model="capacityDraft" class="input" type="number" min="1" max="64" step="1" :disabled="!canConfigure" />
            <button type="submit" class="btn btn-sign" :disabled="!canConfigure || !capacityChanged">保存阈值</button>
          </div>
          <p>当前生效：{{ overviewReady ? capacity : '—' }}。作用于 Agent 用例任务和页面 AI 作业；数据集导入单独控制。Worker 在同一事务锁内检查并领取，多个 Worker 共享该上限，不会越过阈值。</p>
        </form>
        <p v-if="liveMode">旧策略「{{ overviewData?.strategy || '—' }}」仅作兼容记录；领取顺序按队列规则执行。</p>
        <p v-if="writeError" class="dispatch-error" role="status">{{ writeError }}</p>
      </section>
    </div>

    <section class="panel dispatch-panel" aria-labelledby="dispatch-workers-title">
      <div class="dispatch-section-heading">
        <div>
          <h2 id="dispatch-workers-title">Worker 节点</h2>
          <p v-if="liveMode && workersRead.at">有心跳：{{ heartbeatCount ?? '未知' }} / 已登记：{{ workerPool.length }} · 最近更新 {{ formatSnapshotTime(workersRead.at) }}</p>
          <p v-else-if="!liveMode">{{ workerPool.length }} 个模拟节点</p>
        </div>
        <button type="button" class="btn btn-secondary" :disabled="!canManageWorkers" @click="showRegisterModal = true">登记节点</button>
      </div>
      <p v-if="workersRead.error" class="dispatch-error" role="status">
        {{ workersRead.at ? '节点刷新失败，保留上次数据：' : '节点读取失败：' }}{{ workersRead.error }}
      </p>
      <p v-if="liveMode && !workersRead.at && !workersRead.error && !accessBlocked">正在读取节点…</p>
      <p v-else-if="(!liveMode || workersRead.at) && !workerPool.length">暂无已登记的节点。</p>
      <ul v-else-if="workerPool.length" class="dispatch-worker-list">
        <li v-for="w in workerPool" :key="w.id">
          <button type="button" class="dispatch-worker" @click="openWorkerModal(w)">
            <strong>{{ w.name }}</strong>
            <span class="dispatch-worker-state">{{ workerStateLabel(w) }}</span>
            <span class="dispatch-worker-meta">{{ w.id }} · {{ heartbeatLabel(w) }}</span>
            <span v-if="w.task" class="dispatch-worker-meta">{{ w.task }}</span>
          </button>
        </li>
      </ul>
    </section>

    <DispatchKpiBand v-if="!liveMode"
      :ready="overviewReady"
      :online="onlineDisplay"
      :total-workers="totalWorkers"
      :queue="queueDisplay"
      :running="runningDisplay"
      :cost="costDisplay"
      :assigned="assignedDisplay"
      :hist-queue="histQueue"
      :hist-running="histRunning"
      :hist-cost="histCost"
      :hist-assigned="histAssigned"
    />
    <!-- ═══ 2. 沉浸式大星图与悬浮控制坞 (Immersive Star Constellation & Floating Glass Docks) ═══ -->
    <div
      class="panel glow immersive-monitor-panel mb16"
      data-od-id="dispatch-canvas"
      style="--glow-c: var(--c-agent)"
    >
      <!-- 顶栏快速操作与视口控制条 -->
      <div class="row-between mb12" style="flex-wrap: wrap; gap: 8px">
        <div class="panel-title" style="margin: 0">
          用例任务星图
          <span class="small tertiary mono" style="font-weight: 400">Agent 用例任务与 Worker 的代表样本</span>
        </div>
        <div class="row" style="gap: 6px; align-items: center">
          <span class="zoom-ctrl">
            <button class="zoom-btn" title="缩小" @click="zoomBy(0.85)">−</button>
            <button class="zoom-btn mono" title="重置视图（双击画布同效）" @click="resetView">{{ Math.round(view.k * 100) }}%</button>
            <button class="zoom-btn" title="放大" @click="zoomBy(1.18)">+</button>
          </span>
          <button class="btn btn-secondary btn-sm" style="font-size: var(--font-size-xs)" @click="resetView">⊡ 居中</button>
        </div>
      </div>

      <p v-if="tasksRead.error" class="dispatch-error" role="status">
        {{ tasksRead.at ? '任务刷新失败，保留上次数据：' : '任务读取失败：' }}{{ tasksRead.error }}
      </p>
      <p v-if="liveMode && tasksRead.at" class="dispatch-snapshot-time">任务最近更新：{{ formatSnapshotTime(tasksRead.at) }}</p>
      <!-- 星图仅连接由有效心跳确认的执行节点。 -->
      <div ref="wrapRef" class="immersive-topo-wrap">
        <!-- SVG 大星图 -->
        <DispatchStarMap
          ref="starMap"
          :topo="topo"
          :cx="CX" :cy="CY" :r-skill="R_SKILL" :r-worker="R_WORKER"
          :view="view" :ripples="ripples" :live-mode="liveMode" :is-running="isRunning" :ready="overviewReady && !overviewRead.error"
          :focused-skill="focusedSkill" :flash-task-id="flashTaskId"
          :pinned-task-id="pinnedTask?.id || null"
          :kind-color="(k: string) => kindColor(k as TaskKind)" :status-label="(v: string) => statusLabel(v)" :truncate="(t: string, n: number) => trunc(t, n)"
          :on-node-click="onNodeClick"
          :on-pointer-down="onPointerDown" :on-pointer-move="onPointerMove"
          :on-pointer-up="onPointerUp" :on-bg-click="onBgClick" :on-reset-view="resetView"
          @task-hover="(e: MouseEvent, t: any) => showTaskTip(e, t as TaskNode)" @skill-hover="(e: MouseEvent, v: any) => showSkillTip(e, v)" @worker-hover="(e: MouseEvent, v: any) => showWorkerTip(e, v as WorkerNode)"
          @tip-leave="hideTip"
          @task-click="(t: any) => pinTask(t as TaskNode)" @skill-click="(k: string) => toggleFocus(k as TaskKind)" @worker-click="(v: any) => openWorkerModal(v as WorkerNode)"
        />
        <DispatchOverlays
          :tooltip="tooltip"
          :pinned-task="pinnedTask"
          :pinned-pos="pinnedPos"
          :kind-color="(k: string) => kindColor(k as TaskKind)"
          :status-label="(v: string) => statusLabel(v)"
          :task-worker-label="taskWorkerLabel"
          @unpin="unpinTask"
          @open-task="goToTaskDetail"
          @open-report="goToReport"
        />
      </div>

      <!-- 图例 -->
      <div class="row mt12" style="gap: 14px; font-size: var(--font-size-xs); flex-wrap: wrap">
        <span class="row" style="gap: 5px; align-items: center"><i class="legend-line" style="background: repeating-linear-gradient(90deg, var(--text-tertiary) 0 3px, transparent 3px 7px)"></i><span class="tertiary">内核编排链路</span></span>
        <span class="row" style="gap: 5px; align-items: center"><i class="legend-line" style="background: var(--accent-ai)"></i><span class="tertiary">执行分发链路</span></span>
        <span class="row" style="gap: 5px; align-items: center"><i class="legend-dot" style="background: var(--accent-ai)"></i><span class="tertiary">数据流粒子</span></span>
        <span class="row" style="gap: 5px; align-items: center"><i class="legend-dot" style="background: var(--accent-success)"></i><span class="tertiary">完成涟漪</span></span>
        <span class="tertiary" style="margin-left: auto">Shift + 滚轮缩放 · 拖拽平移 · 双击复位</span>
      </div>
      <div v-if="liveMode && tasksRead.at && (topo.queueOverflow || topo.runningOverflow || topo.awaitingOverflow)" class="mt8">
        星图仅展示代表任务；未显示：排队 {{ topo.queueOverflow }}、运行中 {{ topo.runningOverflow }}、待确认 {{ topo.awaitingOverflow }}。
      </div>
    </div>

    <div class="dispatch-grid dispatch-history">
      <DispatchAuditDock
        :categories="logCats" :category="logCat" :logs="filteredLogs"
        :ready="!liveMode || !!eventsRead.at" :error="eventsRead.error"
        :updated-at="liveMode && eventsRead.at ? formatSnapshotTime(eventsRead.at) : ''"
        @update:category="setLogCategory" @open-task="goToTaskDetail"
      />
      <DispatchGanttDrawer
        :collapsed="isBottomDockCollapsed" :rows="ganttRows" :legend="ganttLegend" :ticks="ganttTicks"
        :status-label="statusLabel" :fmt-time="fmtTime"
        :ready="!liveMode || !!recentRead.at" :error="recentRead.error"
        :updated-at="liveMode && recentRead.at ? formatSnapshotTime(recentRead.at) : ''"
        @update:collapsed="isBottomDockCollapsed = $event" @open-task="goToTaskDetail"
      />
    </div>

    <n-modal v-model:show="showWorkerModal" preset="card" title="Worker 节点详情"
      class="dispatch-modal" style="width: min(580px, calc(100vw - 32px))" :mask-closable="!schedulerBusy" :closable="!schedulerBusy" :close-on-esc="!schedulerBusy">
      <div v-if="selectedWorker" class="dispatch-modal-body">
        <strong>{{ selectedWorker.name }} · {{ selectedWorker.id }}</strong>
        <p v-if="selectedWorkerLive">最近读取：{{ workerStateLabel(selectedWorkerLive) }} · {{ heartbeatLabel(selectedWorkerLive) }}</p>
        <p v-if="selectedWorkerLive?.lastHeartbeat">最后心跳：{{ formatSnapshotTime(selectedWorkerLive.lastHeartbeat) }}</p>
        <p v-if="selectedWorkerLive?.task">活动用例任务：{{ selectedWorkerLive.task }}</p>
        <div class="field">
          <label for="dispatch-worker-state">调整领取状态</label>
          <select id="dispatch-worker-state" v-model="workerStateDraft" class="select" :disabled="!canManageWorkers">
            <option value="">保持当前设置</option>
            <option value="idle">允许领取</option>
            <option value="draining">排空（完成当前作业，停止领取）</option>
            <option value="offline">离线维护（停止领取）</option>
          </select>
        </div>
        <p>权重和能力标签仅作登记记录，当前 Worker 不按它们分流。</p>
        <div class="field">
          <label for="dispatch-worker-weight">登记权重</label>
          <input id="dispatch-worker-weight" v-model="workerWeightDraft" class="input num" type="number" min="1" max="1000" :disabled="!canManageWorkers" />
        </div>
        <div class="field">
          <label for="dispatch-worker-caps">能力标签</label>
          <input id="dispatch-worker-caps" v-model="capsInput" class="input" placeholder="用逗号分隔" :disabled="!canManageWorkers" />
        </div>
        <p v-if="writeError" class="dispatch-error" role="status">{{ writeError }}</p>
      </div>
      <template #footer>
        <div class="dispatch-action-row">
          <n-popconfirm positive-text="确认重启" negative-text="取消" @positive-click="handleRebootWorker">
            <template #trigger>
              <button type="button" class="btn btn-secondary" :disabled="!canRestartWorker">重启节点</button>
            </template>
            当前作业完成后进程退出，由容器重启策略拉起。确认请求重启？
          </n-popconfirm>
          <button type="button" class="btn btn-secondary" :disabled="schedulerBusy" @click="showWorkerModal = false">关闭</button>
          <button type="button" class="btn btn-sign" :disabled="!canManageWorkers || !Object.keys(workerPatch).length" @click="handleSaveWorker">保存节点配置</button>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="showRegisterModal" preset="card" title="登记 Worker 节点"
      class="dispatch-modal" style="width: min(460px, calc(100vw - 32px))" :mask-closable="!schedulerBusy" :closable="!schedulerBusy" :close-on-esc="!schedulerBusy">
      <form id="dispatch-register" class="dispatch-modal-body" @submit.prevent="handleRegisterWorker">
        <p>填写与 Worker 进程配置一致的节点 ID。登记后等进程首次上报心跳。</p>
        <div class="field">
          <label for="dispatch-register-id">节点 ID（必填）</label>
          <input id="dispatch-register-id" v-model="registerForm.id" class="input" maxlength="64" required :disabled="!canManageWorkers" />
        </div>
        <div class="field">
          <label for="dispatch-register-name">节点名称</label>
          <input id="dispatch-register-name" v-model="registerForm.name" class="input" maxlength="128" :disabled="!canManageWorkers" />
        </div>
        <div class="field">
          <label for="dispatch-register-caps">能力标签</label>
          <input id="dispatch-register-caps" v-model="registerForm.caps" class="input" placeholder="用逗号分隔" :disabled="!canManageWorkers" />
        </div>
        <p v-if="writeError" class="dispatch-error" role="status">{{ writeError }}</p>
      </form>
      <template #footer>
        <div class="dispatch-action-row">
          <button type="button" class="btn btn-secondary" :disabled="schedulerBusy" @click="showRegisterModal = false">取消</button>
          <button type="submit" form="dispatch-register" class="btn btn-sign" :disabled="!canManageWorkers">登记</button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import type { Ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useMessage } from 'naive-ui'
import { ApiError, api } from '../api/http'
import { useAuthStore } from '../stores/auth'
import { usePollingLoop } from '../composables/usePollingLoop'
import { buildGanttRows, buildGanttTicks } from '../utils/dispatchGantt'
import {
  applyAssignLoad,
  applyReleaseLoad,
  computeProgress,
  createMockTask,
  isIdleLoad,
  pickTemplate,
} from '../utils/dispatchSimulation'
import {
  buildLogEntry,
  eventCategory,
  mapWorkerRow,
  mergeActiveTasks,
  pushBoundedHistory,
} from '../utils/dispatchFeed'
import { truncate } from '../utils/dispatchLayout'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('调度中心')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.dispatch-panel, .immersive-monitor-panel')
import { escapeHtml } from '../utils/render'
import { buildTopo } from '../utils/dispatchTopo'
import DispatchKpiBand from '../components/dispatch/DispatchKpiBand.vue'
import DispatchOverlays from '../components/dispatch/DispatchOverlays.vue'
import DispatchAuditDock from '../components/dispatch/DispatchAuditDock.vue'
import DispatchStarMap from '../components/dispatch/DispatchStarMap.vue'
import type { DispatchConfig, DispatchOverview, DispatchWorker, Task, TaskKind, TaskStatus } from '../api/types'
import { getErrorMessage } from '../utils/error'
import { roleHasAccess } from '../utils/roleAccess'
import { taskRecordLocation } from '../utils/generationRecords'

const message = useMessage()
const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
// live 模式接真实调度 API（§3.13）；仅允许 mock 的构建才保留本地仿真演示。
// 生产构建 __MOCK_ENABLED__ 为 false，使 mock 数据与仿真分支可被静态剔除。
const liveMode = __MOCK_ENABLED__ ? !api.isMock() : true

// 沉浸式大星图悬浮控制坞展开/收折状态；移动端默认收折左右浮坞，避免遮住星图
const isMobileViewport = typeof window !== 'undefined' && window.innerWidth <= 700
const isBottomDockCollapsed = ref(isMobileViewport)

const isRunning = ref(!liveMode)
const schedulerBusy = ref(false)
const strategy = ref('负载均衡')
const capacity = ref(4)
const capacityDraft = ref<number | string>(liveMode ? '' : 4)
const capacityChanged = computed(() => capacityDraft.value !== capacity.value)
// mock 演示计数只在演示模式预置；live 模式等 overview 返回后再展示。
const assignedToday = ref(liveMode ? 0 : 126)
const assignCosts = ref([72, 85, 94, 68, 88])
// live 模式大盘快照：KPI 与策略/容量以服务端返回为准
const overviewData = ref<DispatchOverview | null>(null)
const avgDispatchCost = computed(() => {
  if (liveMode) return overviewData.value?.avg_dispatch_cost_ms ?? 0
  if (!assignCosts.value.length) return 81
  return Math.round(assignCosts.value.reduce((a, b) => a + b, 0) / assignCosts.value.length)
})

/* ─── KPI 数字滚动（count-up）与迷你趋势线 ─── */
function useCountUp(source: Readonly<Ref<number>>): Readonly<Ref<number>> {
  if (liveMode) return source
  const display = ref(source.value)
  let raf = 0
  watch(
    () => source.value,
    (to) => {
      const from = display.value
      const t0 = performance.now()
      cancelAnimationFrame(raf)
      const step = (t: number) => {
        const p = Math.min(1, (t - t0) / 350)
        display.value = Math.round(from + (to - from) * (1 - Math.pow(1 - p, 3)))
        if (p < 1) raf = requestAnimationFrame(step)
      }
      raf = requestAnimationFrame(step)
    },
  )
  // 组件卸载时取消未完成的滚动动画，避免回调写入已销毁组件的 ref。
  onBeforeUnmount(() => cancelAnimationFrame(raf))
  return display
}

// 各 KPI 历史序列（每次全量刷新追加，保留最近 24 点）
const histQueue = ref<number[]>([])
const histRunning = ref<number[]>([])
const histCost = ref<number[]>([])
const histAssigned = ref<number[]>([])

function pushHist(hist: number[], v: number) {
  pushBoundedHistory(hist, v)
}

/* ─── 星图数据模型 ─── */
interface WorkerNode {
  id: string
  name: string
  caps: string[]
  state: 'idle' | 'busy' | 'offline' | 'draining' | 'restarting'
  load: number
  ram: string
  task: string | null
  weight: number
  heartbeatAlive?: boolean
  lastHeartbeat?: string | null
  governance?: DispatchWorker['governance_state']
  taskId?: string | null
}

// 演示节点只在 mock 模式作为初值；live 模式必须等 /api/dispatch/workers 返回，
// 避免接口失败时把 10 个虚构节点与负载当成在线集群。
const MOCK_WORKERS: WorkerNode[] = [
  { id: 'worker-01', name: 'GPU-Node-A1', caps: ['benchmark', 'judge'], state: 'busy', load: 62, ram: '4.8GB/16GB', task: 'a1f3c2 · smoke-20 v3 (shard 2/5)', weight: 100 },
  { id: 'worker-02', name: 'Vec-Node-V1', caps: ['rag', 'vector'], state: 'idle', load: 8, ram: '2.1GB/16GB', task: null, weight: 100 },
  { id: 'worker-03', name: 'Gen-Node-G1', caps: ['testcase', 'prd'], state: 'busy', load: 45, ram: '3.4GB/16GB', task: 'd4c1a9 · PRD-支付 生成用例', weight: 80 },
  { id: 'worker-04', name: 'Stress-Node-S1', caps: ['stress', 'load'], state: 'idle', load: 12, ram: '1.8GB/16GB', task: null, weight: 120 },
  { id: 'worker-05', name: 'Judge-Node-J1', caps: ['benchmark', 'prompt'], state: 'offline', load: 0, ram: '0GB/16GB', task: null, weight: 100 },
  { id: 'worker-06', name: 'Chunk-Node-C1', caps: ['rag', 'chunking'], state: 'idle', load: 5, ram: '1.2GB/16GB', task: null, weight: 80 },
  { id: 'worker-07', name: 'Stress-Node-S2', caps: ['stress', 'sse'], state: 'busy', load: 88, ram: '7.2GB/16GB', task: 'g7b3d5 · 118 QPS 流式发压', weight: 150 },
  { id: 'worker-08', name: 'Eval-Node-E1', caps: ['benchmark', 'judge'], state: 'idle', load: 18, ram: '2.6GB/16GB', task: null, weight: 100 },
  { id: 'worker-09', name: 'RAG-Node-R1', caps: ['rag', 'lightrag'], state: 'offline', load: 0, ram: '0GB/16GB', task: null, weight: 100 },
  { id: 'worker-10', name: 'Case-Node-C2', caps: ['testcase', 'openapi'], state: 'idle', load: 9, ram: '1.5GB/16GB', task: null, weight: 90 },
]
const workerPool = ref<WorkerNode[]>(liveMode ? [] : MOCK_WORKERS.map(w => ({ ...w })))
const heartbeatCount = computed(() => workerPool.value.some(w => w.heartbeatAlive === undefined)
  ? null : workerPool.value.filter(w => w.heartbeatAlive).length)

// 任务工单：统一 mock 仿真项与 live 任务的星图展示模型
interface TaskNode {
  id: string
  shortId: string
  kind: TaskKind
  label: string
  status: TaskStatus
  progress: number | null
  workerId: string | null
  parentId: string | null
}

// mock 队列项扩展：分配后携带 workerId / 进度 / 开始时间，驱动飞行连线与甘特
interface QueueItem {
  qid: string
  kind: TaskKind
  label: string
  prio: string
  workerId?: string | null
  progress?: number
  startedAt?: number
  parentId?: string | null
}

// live 模式队列由 /api/tasks 分页结果驱动，初始不得预置演示工单。
const MOCK_QUEUE: QueueItem[] = [
  { qid: 'q-101', kind: 'benchmark', label: '2 模型 × 数据集 smoke-20 v3 · shard 3/5', prio: 'P0' },
  { qid: 'q-102', kind: 'rag', label: '知识库 default · 黄金 QA qa-v1 · hybrid 回归', prio: 'P1' },
  { qid: 'q-103', kind: 'stress', label: '派生压测 · env=test · 10 QPS', prio: 'P2', parentId: 'q-101' },
]
const queue = ref<QueueItem[]>(liveMode ? [] : MOCK_QUEUE.map(q => ({ ...q })))

// live 模式：活跃任务（queued/running/awaiting_case_confirm）与近期任务（甘特）
const liveActiveTasks = ref<Task[]>([])
const liveRecentTasks = ref<Task[]>([])
const liveRunningTotal = ref(0)
const liveAwaitingTotal = ref(0)
const liveQueuedTotal = ref(0)

/** 任务业务上下文标签：基准=模型×数据集；RAG=知识库×黄金QA×模式；用例=PRD 来源；压测=父任务+env/QPS */
function taskLabel(t: Task): string {
  const cfg = t.config || {}
  if (t.kind === 'benchmark') {
    const models = cfg.profile_ids?.length ? `${cfg.profile_ids.length} 模型` : ''
    const ds = cfg.dataset_id ? `数据集 ${cfg.dataset_id}` : ''
    return [models, ds].filter(Boolean).join(' × ') || 'Benchmark 基准评测'
  }
  if (t.kind === 'rag') {
    const kb = cfg.kb_id ? `知识库 ${cfg.kb_id}` : 'RAG 质量评测'
    const qa = cfg.gold_qa_id ? `黄金 QA ${cfg.gold_qa_id}` : ''
    const modes = cfg.rag_mode?.length ? cfg.rag_mode.join('/') : ''
    return [kb, qa, modes].filter(Boolean).join(' · ')
  }
  if (t.kind === 'testcase') {
    if (cfg.case_source?.text) return 'PRD 文本生成用例（6 大策略配比）'
    if (cfg.case_source?.file_id) return `文件 ${cfg.case_source.file_id} 生成用例`
    return 'PRD 用例生成'
  }
  const parent = cfg.parent_task_id || t.parent_task_id ? `派生自 ${String(cfg.parent_task_id || t.parent_task_id).substring(0, 8)}` : ''
  const env = cfg.stress?.env ? `env=${cfg.stress.env}` : ''
  const qps = cfg.stress?.qps ? `${cfg.stress.qps} QPS` : ''
  return [parent, env, qps].filter(Boolean).join(' · ') || '共享压测'
}

/** 仅用有效心跳投影的完整 ID 连线，历史事件与任务短号都不作为证据。 */
function mapLiveTask(t: Task): TaskNode {
  const workerId = t.status === 'running' && !workersRead.error
    ? workerPool.value.find(w => w.taskId === t.id && w.heartbeatAlive === true)?.id ?? null
    : null
  const rawPct = t.progress?.percent ?? (t.progress?.total ? (t.progress.done / t.progress.total) * 100 : null)
  const pct = typeof rawPct === 'number' && Number.isFinite(rawPct)
    ? Math.max(0, Math.min(100, Math.round(rawPct))) : null
  return {
    id: t.id,
    shortId: t.id.substring(0, 8),
    kind: t.kind,
    label: taskLabel(t),
    status: t.status,
    progress: pct,
    workerId,
    parentId: t.parent_task_id || t.config?.parent_task_id || null,
  }
}

// 统一任务工单：live 取服务端活跃任务；mock 由仿真队列合成
const taskNodes = computed<TaskNode[]>(() => {
  if (liveMode) return liveActiveTasks.value.map(mapLiveTask)
  return queue.value.map(q => ({
    id: q.qid,
    shortId: q.qid,
    kind: q.kind,
    label: q.label,
    status: q.workerId ? 'running' as TaskStatus : 'queued' as TaskStatus,
    progress: q.workerId ? Math.round(q.progress ?? 0) : null,
    workerId: q.workerId || null,
    parentId: q.parentId || null,
  }))
})

/* ─── 星图几何：中心内核 + 技能内环 + Worker 业务扇区外环 ─── */
const VB_W = 1200
const VB_H = 760
const CX = 600
const CY = 330
const R_QUEUE = 96    // 排队工单环绕内核的轨道半径
const R_SKILL = 152   // 技能 Agent 内环半径
const R_WORKER = 258  // Worker 外环半径
const MAX_QUEUE_CHIPS = 8 // 队列轨道最多平铺的工单数，溢出以 +N 提示

// 仅展示当前可执行的用例技能（PRD §5.5.2）；停用任务仍可在历史列表中追溯。
const SKILL_DEFS = [
  { kind: 'testcase' as TaskKind, name: 'Testcase', fullName: '用例生成', icon: 'list-check', color: 'var(--c-cases)', angle: -90, desc: '需求与分支覆盖 · 6 大策略 · 草稿审核' },
]

/** 历史任务类型的标识色仍保留，但不把它们显示为当前可执行的 Skill。 */
function kindColor(kind: TaskKind): string {
  return ({ benchmark: 'var(--c-datasets)', rag: 'var(--c-kb)', stress: 'var(--c-stress)', testcase: 'var(--c-cases)' })[kind] || 'var(--text-tertiary)'
}

/** 文本截断：星图芯片宽度有限，超长标签省略号收尾。 */
function trunc(s: string, n: number): string {
  return truncate(s, n)
}

// 星图布局：技能节点坐标 / Worker 扇区坐标 / 工单芯片坐标 / 执行链路路径，全部由数据驱动
const topo = computed(() => buildTopo<(typeof SKILL_DEFS)[number], WorkerNode, TaskNode>(
  {
    skills: SKILL_DEFS,
    workers: workerPool.value,
    tasks: taskNodes.value,
    liveMode,
    maxQueueChips: MAX_QUEUE_CHIPS,
    geometry: { cx: CX, cy: CY, rSkill: R_SKILL, rWorker: R_WORKER, rQueue: R_QUEUE },
  },
  {
    queue: queueDepth.value,
    running: liveRunningTotal.value,
    awaiting: liveAwaitingTotal.value,
  },
))

const onlineCount = computed(() =>
  liveMode && overviewData.value
    ? overviewData.value.online_workers
    : workerPool.value.filter(w => w.state !== 'offline').length,
)
const totalWorkers = computed(() =>
  liveMode && overviewData.value ? overviewData.value.total_workers : workerPool.value.length,
)
const queueDepth = computed(() =>
  liveMode ? liveQueuedTotal.value : queue.value.filter(q => !q.workerId).length,
)
const runningCount = computed(() => liveMode ? liveRunningTotal.value : taskNodes.value.filter(t => t.status === 'running').length)
const assignedTodayNum = computed(() =>
  liveMode && overviewData.value ? overviewData.value.assigned_today : assignedToday.value,
)
// live 模式在 overview 首次返回前没有任何真实大盘数据，KPI 必须显示占位符而不是 0/演示值。
const overviewReady = computed(() => !liveMode || overviewData.value !== null)
const kernelStateLabel = computed(() => !overviewReady.value ? '领取状态未读取'
  : isRunning.value ? '允许领取' : '已暂停领取')
const workloadCounts = computed<DispatchOverview['workloads']>(() => liveMode
  ? overviewData.value?.workloads
  : { testcase: { queued: queueDepth.value, running: runningCount.value, awaiting_confirmation: 0 },
    case_ai: { queued: 0, running: 0 }, dataset_import: { queued: 0, running: 0 } })

// KPI 数字滚动显示值
const onlineDisplay = useCountUp(onlineCount)
const queueDisplay = useCountUp(queueDepth)
const runningDisplay = useCountUp(runningCount)
const costDisplay = useCountUp(avgDispatchCost)
const assignedDisplay = useCountUp(assignedTodayNum)

/* ─── 星图视图变换：滚轮缩放（以光标为中心）+ 拖拽平移 + 双击复位 ─── */
const starMap = ref<{ el: SVGSVGElement | null } | null>(null)
/** 星图 svg 元素由子组件暴露，滚轮缩放仍挂在真实节点上。 */
const svgRef = computed(() => starMap.value?.el ?? null)
const wrapRef = ref<HTMLDivElement | null>(null)
const view = ref({ x: 0, y: 0, k: 1 })

/** 屏幕坐标 → viewBox 坐标换算（依赖容器实际渲染尺寸） */
function toViewBox(e: { clientX: number; clientY: number }): { x: number; y: number } {
  const matrix = svgRef.value?.getScreenCTM()
  if (!matrix) return { x: 0, y: 0 }
  const position = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
  return { x: position.x, y: position.y }
}

function onWheel(e: WheelEvent) {
  if (!e.shiftKey) return
  e.preventDefault()
  const s = toViewBox(e)
  const k0 = view.value.k
  const k1 = Math.min(2.2, Math.max(0.55, k0 * (e.deltaY < 0 ? 1.12 : 0.89)))
  // 保持光标下的内容点不动：p = (s - view) / k0，缩放后 view' = s - k1 * p
  const px = (s.x - view.value.x) / k0
  const py = (s.y - view.value.y) / k0
  view.value = { k: k1, x: s.x - k1 * px, y: s.y - k1 * py }
}

/** 按钮缩放：以画布中心为基准点 */
function zoomBy(factor: number) {
  const k1 = Math.min(2.2, Math.max(0.55, view.value.k * factor))
  const px = (VB_W / 2 - view.value.x) / view.value.k
  const py = (VB_H / 2 - view.value.y) / view.value.k
  view.value = { k: k1, x: VB_W / 2 - k1 * px, y: VB_H / 2 - k1 * py }
}

/** 复位视图并清除扇区聚焦 */
function resetView() {
  view.value = { x: 0, y: 0, k: 1 }
  focusedSkill.value = null
}

// 拖拽平移：位移超过 4px 判定为平移，抑制节点 click 触发
let panning = false
let panMoved = false
let panStart = { x: 0, y: 0 }
let viewStart = { x: 0, y: 0, k: 1 }

function onPointerDown(e: PointerEvent) {
  if (e.button !== 0) return
  panning = true
  panMoved = false
  panStart = { x: e.clientX, y: e.clientY }
  viewStart = { ...view.value }
  hideTip()
}

function onPointerMove(e: PointerEvent) {
  if (!panning) return
  const dx = e.clientX - panStart.x
  const dy = e.clientY - panStart.y
  if (Math.abs(dx) + Math.abs(dy) > 4) panMoved = true
  const rect = svgRef.value?.getBoundingClientRect()
  if (!rect) return
  view.value = {
    k: viewStart.k,
    x: viewStart.x + dx * (VB_W / rect.width),
    y: viewStart.y + dy * (VB_H / rect.height),
  }
}

function onPointerUp() {
  panning = false
}

/** 节点点击守卫：拖拽平移后的抬起不触发节点动作 */
function onNodeClick(fn: () => void) {
  if (panMoved) return
  fn()
}

/* ─── 扇区聚焦：点击技能节点锁定查看本业务域，其余元素淡化为背景 ─── */
const focusedSkill = ref<string | null>(null)
function toggleFocus(kind: string) {
  focusedSkill.value = focusedSkill.value === kind ? null : kind
}

/* ─── 悬停 tooltip：Worker / 技能 / 工单 三类节点详情 ─── */
const tooltip = ref<{ x: number; y: number; title: string; lines: [string, string][] } | null>(null)

function placeTip(e: MouseEvent, title: string, lines: [string, string][]) {
  const wrap = wrapRef.value
  if (!wrap) return
  const r = wrap.getBoundingClientRect()
  tooltip.value = {
    x: Math.min(e.clientX - r.left + 14, r.width - 250),
    y: Math.max(e.clientY - r.top + 12, 8),
    title,
    lines,
  }
}

function hideTip() {
  tooltip.value = null
}

function workerStateLabel(w: WorkerNode) {
  if (w.governance === 'offline') return '离线维护'
  if (w.state === 'draining') return '排空中'
  if (w.state === 'restarting') return '已请求重启'
  if (w.state === 'idle') return '空闲'
  if (w.state === 'busy') return '执行中'
  return w.state === 'offline' ? '未在线' : w.state
}

function heartbeatLabel(w: WorkerNode) {
  if (!liveMode) return '模拟节点'
  if (w.heartbeatAlive === true) return '心跳正常'
  if (w.heartbeatAlive === false) return w.lastHeartbeat ? '心跳超时' : '尚无心跳'
  return '心跳状态未知'
}

function formatSnapshotTime(at: number | string) {
  const value = new Date(at)
  return Number.isFinite(value.getTime()) ? value.toLocaleString() : '—'
}

function showWorkerTip(e: MouseEvent, w: WorkerNode) {
  placeTip(e, `${w.id} · ${w.name}`, [
    ['状态', workerStateLabel(w)],
    ['心跳', heartbeatLabel(w)],
    ['登记能力', w.caps.join(', ') || '—'],
    ['活动用例任务', w.task || '—'],
  ])
}

function showSkillTip(e: MouseEvent, s: { fullName: string; desc: string; runningCount: number; activeCount: number }) {
  placeTip(e, s.fullName, [
    ['职责', s.desc],
    [liveMode ? '可见运行中' : '运行中', `${s.runningCount} 个任务`],
    [liveMode ? '可见工单' : '活跃工单', `${s.activeCount} 个`],
    ['操作', '点击聚焦 / 取消聚焦本业务扇区'],
  ])
}

function taskWorkerLabel(task: { status: string; workerId?: string | null }) {
  if (task.workerId) return task.workerId
  if (task.status === 'queued') return '排队待领取'
  return task.status === 'running' ? '未知' : '—'
}

function showTaskTip(e: MouseEvent, t: TaskNode) {
  placeTip(e, `工单 ${t.shortId}`, [
    ['业务', t.label],
    ['状态', statusLabel(t.status) + (t.progress != null ? ` · ${t.progress}%` : '')],
    ['执行节点', taskWorkerLabel(t)],
    ['操作', '点击锁定详情卡'],
  ])
}

/* ─── 工单锁定详情卡：点击芯片驻留，跟随视图变换，Esc / 点击空白解锁 ─── */
const pinnedTask = ref<TaskNode | null>(null)
// 容器渲染尺寸：SVG 坐标 → 屏幕像素换算依赖实际宽高，随窗口 resize 更新
const wrapSize = ref({ w: 0, h: 0 })

function pinTask(t: TaskNode) {
  pinnedTask.value = t
  hideTip()
}

function unpinTask() {
  pinnedTask.value = null
}

/** 背景点击解锁：仅在命中网格背景（非任何节点）且非拖拽平移后触发 */
function onBgClick(e: MouseEvent) {
  if (panMoved) return
  if ((e.target as Element)?.classList?.contains('topo-bg')) unpinTask()
}

// 锁定卡屏幕坐标：星图 SVG 坐标经 view 变换后按容器比例换算，锚定在芯片右下方
const pinnedPos = computed(() => {
  const t = pinnedTask.value
  if (!t || !wrapSize.value.w) return null
  const p = topo.value.tasks.find(x => x.t.id === t.id)
  if (!p) return null
  const sx = (view.value.x + view.value.k * p.x) * (wrapSize.value.w / VB_W)
  const sy = (view.value.y + view.value.k * p.y) * (wrapSize.value.h / VB_H)
  return {
    x: Math.max(8, Math.min(sx + 88 * view.value.k, wrapSize.value.w - 240)),
    y: Math.max(8, Math.min(sy - 10, wrapSize.value.h - 190)),
  }
})

// 锁定的工单完成/消失（离开活跃列表）时自动解锁
watch(taskNodes, (list) => {
  if (!pinnedTask.value) return
  const current = list.find(t => t.id === pinnedTask.value!.id)
  if (current) pinnedTask.value = current
  else unpinTask()
})

/** Esc 解锁锁定卡 */
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') unpinTask()
}

/* ─── 调度事件流（分类过滤 + 点击定位星图工单） ─── */
interface LogItem {
  time: string
  kind: string
  cat: 'assign' | 'done' | 'error' | 'node'
  html: string
  tid?: string
  id?: number
  workerId?: string
}

// 演示日志只在 mock 模式出现；live 模式日志只允许来自 /api/dispatch/events。
const MOCK_LOGS: LogItem[] = [
  { time: new Date().toTimeString().slice(0, 8), kind: 'ENQUEUE', cat: 'assign', html: '<span class="la">q-101</span> 2 模型 × smoke-20 v3 · shard 3/5 (P0)', tid: 'q-101' },
  { time: new Date().toTimeString().slice(0, 8), kind: 'ASSIGN', cat: 'assign', html: '<span class="la">q-100</span> → worker-01 · 耗时 82ms', tid: 'q-100' },
]
const logs = ref<LogItem[]>(liveMode ? [] : MOCK_LOGS.map(l => ({ ...l })))

const logCat = ref<'all' | LogItem['cat']>('all')
const logCats = [
  { key: 'all' as const, label: '全部' },
  { key: 'assign' as const, label: '分配' },
  { key: 'done' as const, label: '完成' },
  { key: 'error' as const, label: '异常' },
  { key: 'node' as const, label: '节点' },
]
const filteredLogs = computed(() => (logCat.value === 'all' ? logs.value : logs.value.filter(l => l.cat === logCat.value)))

/** 事件类型归一化为展示分类 */
function eventCat(kind: string): LogItem['cat'] {
  return eventCategory(kind)
}

/** 统一日志入口：prepend 并截断至 50 条，与原型 log() 语义一致。 */
function addLog(kind: string, html: string, tid?: string) {
  logs.value.unshift(buildLogEntry(kind, html, tid))
  if (logs.value.length > 50) logs.value.pop()
}

// 点击日志定位：闪烁星图中对应任务工单
const flashTaskId = ref('')
let flashTimer = 0
/** 审计坞上报的筛选 key 是字符串，这里收敛回页面的联合类型。 */
function setLogCategory(value: string) {
  logCat.value = value as typeof logCat.value
}

function flashTask(tid: string) {
  flashTaskId.value = tid
  window.clearTimeout(flashTimer)
  flashTimer = window.setTimeout(() => { flashTaskId.value = '' }, 1600)
}

/** 前往用例生成记录并打开指定任务详情，历史任务仍可只读查看。 */
function goToTaskDetail(taskId?: string) {
  router.push(taskRecordLocation(taskId))
}

/** 前往报告中心查看评测结果 */
function goToReport(taskId?: string) {
  if (!taskId) {
    router.push('/reports')
    return
  }
  const fullTask = liveRecentTasks.value.find(t => t.id === taskId) || liveActiveTasks.value.find(t => t.id === taskId)
  if (fullTask?.report_id) {
    router.push(`/reports/${fullTask.report_id}`)
  } else {
    // 若尚未生成 report_id，先前往任务详情抽屉查看实时进展
    router.push(taskRecordLocation(taskId))
  }
}

/** 处理从记录或通知传入的任务高亮聚焦参数。 */
function handleRouteTaskFocus() {
  const tid = (route.query.task_id || route.query.highlight_task) as string | undefined
  if (typeof tid === 'string' && tid) {
    const match = taskNodes.value.find(t => t.id === tid || t.shortId === tid || t.id.startsWith(tid))
    if (match) {
      pinTask(match)
      flashTask(match.id)
      focusedSkill.value = match.kind
    } else {
      flashTask(tid)
    }
  }
}

const showWorkerModal = ref(false)
const selectedWorker = ref<WorkerNode | null>(null)
const selectedWorkerLive = computed(() => workerPool.value.find(w => w.id === selectedWorker.value?.id) ?? null)
const workerStateDraft = ref('')
const workerWeightDraft = ref<number | string>('')
const capsInput = ref('')
const writeError = ref('')
const writeUncertain = ref(false)
const showRegisterModal = ref(false)
const registerForm = ref({ id: '', name: '', caps: '' })

const workerPatch = computed(() => {
  const node = selectedWorker.value
  const patch: { state?: string; weight?: number; caps?: string[] } = {}
  if (!node) return patch
  const capsEdited = capsInput.value !== node.caps.join(', ')
  if (workerStateDraft.value) patch.state = workerStateDraft.value
  if (workerWeightDraft.value !== node.weight) patch.weight = Number(workerWeightDraft.value)
  if (capsEdited) patch.caps = parseCaps(capsInput.value)
  return patch
})

function parseCaps(value: string) {
  return [...new Set(value.split(',').map(s => s.trim()).filter(Boolean))]
}

function openWorkerModal(w: WorkerNode) {
  if (schedulerBusy.value || accessBlocked.value) return
  selectedWorker.value = { ...w }
  workerStateDraft.value = ''
  workerWeightDraft.value = w.weight
  capsInput.value = w.caps.join(', ')
  if (!writeUncertain.value) writeError.value = ''
  showWorkerModal.value = true
}

function replaceWorker(row: DispatchWorker | null, targetId: string) {
  if (!row || row.id !== targetId || typeof row.state !== 'string') throw new Error('节点响应无法确认操作结果')
  cancelRead(workersRead)
  const worker = mapWorker(row)
  const pool = workerPool.value.filter(w => w.id !== worker.id)
  workerPool.value = [...pool, worker].sort((a, b) => a.id.localeCompare(b.id))
}

async function handleRebootWorker() {
  const node = selectedWorker.value
  if (!node || !canRestartWorker.value) return
  await runWrite(async (scope) => {
    if (liveMode) {
      const row = await api.dispatch.restartWorker(node.id)
      if (scope !== identityGeneration) return
      replaceWorker(row, node.id)
    } else {
      const target = workerPool.value.find(w => w.id === node.id)
      if (target) Object.assign(target, { state: 'idle', load: 4, task: null })
    }
    showWorkerModal.value = false
    message.success(liveMode ? '已请求重启，完成情况请查看后续心跳。' : '演示节点已重启')
  }, '重启请求失败')
}

async function handleSaveWorker() {
  const node = selectedWorker.value
  const patch = workerPatch.value
  if (!node || !canManageWorkers.value || !Object.keys(patch).length) return
  if (patch.weight !== undefined && (!Number.isInteger(patch.weight) || patch.weight < 1 || patch.weight > 1000)) {
    writeError.value = '登记权重需为 1–1000 的整数。'
    return
  }
  await runWrite(async (scope) => {
    if (liveMode) {
      const row = await api.dispatch.updateWorker(node.id, patch)
      if (scope !== identityGeneration) return
      replaceWorker(row, node.id)
    } else {
      const target = workerPool.value.find(w => w.id === node.id)
      if (target) Object.assign(target, patch)
    }
    showWorkerModal.value = false
    message.success('节点配置已保存')
  }, '节点配置保存失败')
}

/* ─── 完成涟漪：任务终态时在 Worker 节点位置扩散一圈（SVG 坐标系直取布局坐标） ─── */
const ripples = ref<{ id: number; x: number; y: number }[]>([])
let rippleSeq = 0
function addRippleAtWorker(workerId: string | null | undefined) {
  if (!workerId) return
  const pw = topo.value.workers.find(x => x.w.id === workerId)
  if (!pw) return
  const id = ++rippleSeq
  ripples.value.push({ id, x: pw.x, y: pw.y })
  // 涟漪句柄统一登记，组件卸载时清理，避免定时器继续修改已销毁状态。
  const timer = window.setTimeout(() => {
    assignTimers.delete(timer)
    ripples.value = ripples.value.filter(p => p.id !== id)
  }, 1200)
  assignTimers.add(timer)
}

/* ─── mock 调度分发循环：按策略选节点 → 工单飞向节点 → 进度推进 → 完成涟漪 + 甘特沉淀 ─── */
let enqueueSeq = 200
// 生产构建下 __MOCK_ENABLED__ 为 false，使演示工单文案不进入静态产物。
const QUEUE_TPL: { kind: TaskKind; label: string; prio: string; parentId?: string }[] = __MOCK_ENABLED__ ? [
  { kind: 'benchmark', label: '2 模型 × 数据集 smoke-20 v3 · 规则评分', prio: 'P1' },
  { kind: 'rag', label: '知识库 default · 黄金 QA qa-v1 · naive/local 对比', prio: 'P1' },
  { kind: 'testcase', label: 'PRD-支付链路 用例生成（40/25/15/10/5/5）', prio: 'P2' },
  { kind: 'stress', label: '派生压测 · env=test · 10 QPS', prio: 'P2', parentId: 'q-101' },
] : []

// mock 甘特历史：完成的编排段沉淀于此（最近 12 条）
interface GanttRow {
  id: string
  shortId: string
  kind: TaskKind
  label: string
  status: TaskStatus
  start: number
  end: number
  parentId: string | null
  isChild: boolean
  left: number
  width: number
}
const mockGanttDone = ref<GanttRow[]>([])
// 甘特「当前时刻」游标：运行中条形随时间延展
const nowTs = ref(Date.now())

/** 按当前策略挑选可接单节点：离线/排空节点与满载（≥92%）节点不参与。 */
function pickAgent(): WorkerNode | null {
  const candidates = workerPool.value.filter(w => w.state !== 'offline' && w.state !== 'draining' && w.state !== 'restarting' && w.state !== 'busy' && w.load < 92)
  if (!candidates.length) return null
  if (strategy.value === '负载均衡') return candidates.sort((x, y) => x.load - y.load)[0]
  if (strategy.value === '优先级抢占') return candidates[Math.floor(Math.random() * candidates.length)]
  return candidates.sort((x, y) => (y.caps.length - x.caps.length) || (x.load - y.load))[0] // 亲和性
}

function enqueueMockTask() {
  const tpl = pickTemplate(QUEUE_TPL, Math.random())
  const q: QueueItem = createMockTask(enqueueSeq++, tpl) as unknown as QueueItem
  queue.value.push(q)
  addLog('ENQUEUE', `<span class="la">${q.qid}</span> ${tpl.label} (${q.prio})`, q.qid)
  const t = window.setTimeout(() => {
    assignTimers.delete(t)
    tryAssign()
  }, 600)
  assignTimers.add(t)
}

function tryAssign() {
  const waiting = queue.value.filter(q => !q.workerId)
  if (!waiting.length) return
  const busyCount = workerPool.value.filter(w => w.state === 'busy').length
  if (busyCount >= capacity.value) {
    if (Math.random() < 0.3) addLog('HOLD', `并发已满（${busyCount}/${capacity.value}），<span class="la">${waiting[0].qid}</span> 保持排队`, waiting[0].qid)
    return
  }
  const q = waiting[0]
  const agent = pickAgent()
  if (!agent) return
  const cost = 55 + Math.round(Math.random() * 70)
  assignCosts.value.push(cost)
  if (assignCosts.value.length > 12) assignCosts.value.shift()
  // 工单状态置为运行并绑定节点：星图位置由 computed 驱动，CSS transition 自动播放飞行动效
  q.workerId = agent.id
  q.progress = 0
  q.startedAt = Date.now()
  agent.state = 'busy'
  agent.load = applyAssignLoad(agent.load, Math.random())
  agent.task = q.qid + ' · ' + q.label
  assignedToday.value++
  addLog('ASSIGN', `<span class="la">${q.qid}</span> → ${agent.id} · 策略=${strategy.value} · 耗时 ${cost}ms`, q.qid)

  // 执行 4~8.5s：期间按节拍推进进度，完成后释放槽位、触发涟漪并沉淀甘特历史
  const duration = 4000 + Math.random() * 4500
  const progressTimer = window.setInterval(() => {
    if (q.startedAt) q.progress = computeProgress(q.startedAt, Date.now(), duration)
  }, 400)
  assignTimers.add(progressTimer)
  const doneTimer = window.setTimeout(() => {
    assignTimers.delete(doneTimer)
    window.clearInterval(progressTimer)
    assignTimers.delete(progressTimer)
    queue.value = queue.value.filter(x => x.qid !== q.qid)
    agent.load = applyReleaseLoad(agent.load, Math.random())
    if (isIdleLoad(agent.load)) {
      agent.state = 'idle'
      agent.task = null
    }
    addRippleAtWorker(agent.id)
    mockGanttDone.value.unshift({
      id: q.qid, shortId: q.qid, kind: q.kind, label: q.label, status: 'succeeded',
      start: q.startedAt || Date.now() - duration, end: Date.now(),
      parentId: q.parentId || null, isChild: !!q.parentId, left: 0, width: 0,
    })
    if (mockGanttDone.value.length > 12) mockGanttDone.value.pop()
    addLog('DONE', `${agent.id} 执行完成 <span class="la">${q.qid}</span>，释放并发槽位 · 负载回落至 ${agent.load}%`, q.qid)
  }, duration)
  assignTimers.add(doneTimer)
}

/** 调度主循环节拍：45% 概率自动入队新任务，其余时间尝试分发。 */
function dispatchTick() {
  if (!isRunning.value) return
  nowTs.value = Date.now()
  pushHist(histQueue.value, queueDepth.value)
  pushHist(histRunning.value, runningCount.value)
  pushHist(histCost.value, avgDispatchCost.value)
  pushHist(histAssigned.value, assignedTodayNum.value)
  const r = Math.random()
  if (r < 0.45 && queue.value.length < 5) {
    enqueueMockTask()
  } else {
    tryAssign()
  }
}

async function toggleScheduler() {
  if (!canConfigure.value) return
  const paused = isRunning.value
  await saveConfig({ paused }, paused ? '已暂停领取新作业' : '已恢复领取新作业')
}

async function handleCapacityChange() {
  if (!canConfigure.value || !capacityChanged.value) return
  const parsed = Number(capacityDraft.value)
  if (!Number.isInteger(parsed) || parsed < 1 || parsed > 64) {
    writeError.value = '用例并发阈值需为 1–64 的整数。'
    return
  }
  await saveConfig({ max_running_tasks: parsed }, '用例并发阈值已保存')
}

async function saveConfig(payload: Partial<DispatchConfig>, success: string) {
  await runWrite(async (scope) => {
    if (liveMode) {
      const config = await api.dispatch.updateConfig(payload)
      if (scope !== identityGeneration) return
      if (!config || !overviewData.value || !Number.isInteger(config.max_running_tasks)
        || typeof config.paused !== 'boolean') throw new Error('配置响应无法确认操作结果')
      cancelRead(overviewRead)
      applyOverview({ ...overviewData.value, ...config }, payload.max_running_tasks !== undefined)
    } else {
      if (payload.paused !== undefined) isRunning.value = !payload.paused
      if (payload.max_running_tasks !== undefined) {
        capacity.value = payload.max_running_tasks
        capacityDraft.value = payload.max_running_tasks
      }
    }
    message.success(success)
  }, '领取设置保存失败')
}

async function handleRegisterWorker() {
  if (!canManageWorkers.value) return
  const id = registerForm.value.id.trim()
  if (!id) return
  const name = registerForm.value.name.trim() || id
  const caps = parseCaps(registerForm.value.caps)
  await runWrite(async (scope) => {
    if (liveMode) {
      const row = await api.dispatch.createWorker({ id, name, caps })
      if (scope !== identityGeneration) return
      replaceWorker(row, id)
    } else {
      if (workerPool.value.some(w => w.id === id)) throw new ApiError('节点 ID 已登记', undefined, 400)
      workerPool.value.push({ id, name, caps, state: 'idle', load: 2, ram: '—', task: null, weight: 100 })
    }
    registerForm.value = { id: '', name: '', caps: '' }
    showRegisterModal.value = false
    message.success(liveMode ? '节点已登记，等待首次心跳上报' : '演示节点已登记')
  }, '节点登记失败')
}

interface DispatchRead {
  at: number | null
  error: string
  controller: AbortController | null
  pending: Promise<boolean> | null
}

function makeRead() {
  return reactive<DispatchRead>({ at: null, error: '', controller: null, pending: null })
}

const overviewRead = makeRead()
const workersRead = makeRead()
const tasksRead = makeRead()
const recentRead = makeRead()
const eventsRead = makeRead()
const reads = [overviewRead, workersRead, tasksRead, recentRead, eventsRead]
const refreshing = computed(() => reads.some(read => read.pending))
const accessBlocked = ref(false)
const validIdentity = computed(() => !liveMode || !!auth.user && !auth.user.disabled)
// 调度写接口在三端目标中仅 Admin 可用；Owner 只读、User 不可见（后端由 ROLE_ENFORCEMENT_MODE 灰度执行）。
const isAdmin = computed(() => roleHasAccess(auth.user?.role, ['admin']))
const canConfigure = computed(() => isAdmin.value && validIdentity.value && overviewReady.value && !accessBlocked.value
  && !schedulerBusy.value && !overviewRead.error && !writeUncertain.value)
const canManageWorkers = computed(() => isAdmin.value && validIdentity.value && (!liveMode || !!workersRead.at)
  && !accessBlocked.value && !workersRead.error && !schedulerBusy.value && !writeUncertain.value)
const canRestartWorker = computed(() => {
  const current = workerPool.value.find(w => w.id === selectedWorker.value?.id)
  return canManageWorkers.value && !!current && current.state !== 'restarting'
    && (!liveMode || current.heartbeatAlive === true)
})
let identityGeneration = 0
let disposed = false
let lastEventId: number | undefined
let pollRound = 0

function mapWorker(w: DispatchWorker): WorkerNode {
  return {
    ...mapWorkerRow(w), state: w.state, weight: w.weight, heartbeatAlive: w.heartbeat_alive,
    lastHeartbeat: w.last_heartbeat_at, governance: w.governance_state, taskId: w.current_task_id,
  }
}

function cancelRead(read: DispatchRead) {
  read.controller?.abort()
  read.controller = null
  read.pending = null
}

function resetSnapshots() {
  identityGeneration++
  for (const read of reads) {
    cancelRead(read)
    read.at = null
    read.error = ''
  }
  overviewData.value = null
  capacityDraft.value = ''
  isRunning.value = false
  workerPool.value = []
  liveActiveTasks.value = []
  liveRecentTasks.value = []
  liveQueuedTotal.value = liveRunningTotal.value = liveAwaitingTotal.value = 0
  logs.value = []
  lastEventId = undefined
  pollRound = 0
  writeError.value = ''
  writeUncertain.value = false
  schedulerBusy.value = false
  selectedWorker.value = null
  showWorkerModal.value = showRegisterModal.value = false
  registerForm.value = { id: '', name: '', caps: '' }
  ripples.value = []
  hideTip()
  unpinTask()
}

function handleReadAccess(err: unknown) {
  if (!(err instanceof ApiError) || (err.status !== 401 && err.status !== 403)) return false
  accessBlocked.value = true
  resetSnapshots()
  return true
}

function readSnapshot<T>(
  read: DispatchRead, fetch: (signal: AbortSignal) => Promise<T>, apply: (data: T) => void,
) {
  if (read.pending) return read.pending
  if (disposed || accessBlocked.value || !validIdentity.value) return Promise.resolve(false)
  const controller = new AbortController()
  const scope = identityGeneration
  read.controller = controller
  const current = () => !disposed && scope === identityGeneration && read.controller === controller
  read.pending = Promise.resolve().then(async () => {
    try {
      const result = await fetch(controller.signal)
      if (!current()) return false
      apply(result)
      read.at = Date.now()
      read.error = ''
      return true
    } catch (err: unknown) {
      if (current() && !handleReadAccess(err)) read.error = getErrorMessage(err, '服务暂不可用')
      return false
    } finally {
      if (current()) {
        read.pending = null
        read.controller = null
      }
    }
  })
  return read.pending
}

async function runWrite(action: (scope: number) => Promise<void>, fallback: string) {
  if (schedulerBusy.value || accessBlocked.value || writeUncertain.value || !validIdentity.value) return
  schedulerBusy.value = true
  writeError.value = ''
  const scope = identityGeneration
  try {
    await action(scope)
  } catch (err: unknown) {
    if (scope !== identityGeneration || handleReadAccess(err)) return
    const status = err instanceof ApiError ? err.status : undefined
    writeUncertain.value = liveMode && (status === undefined || status >= 500 || status === 408)
    writeError.value = writeUncertain.value
      ? '操作结果待确认。请刷新数据核对现状，再决定是否重新提交。'
      : getErrorMessage(err, fallback)
  } finally {
    if (scope === identityGeneration) schedulerBusy.value = false
  }
}

function applyOverview(ov: DispatchOverview, forceDraft = false) {
  if (!overviewData.value || !capacityChanged.value || forceDraft) capacityDraft.value = ov.max_running_tasks
  overviewData.value = ov
  strategy.value = ov.strategy
  capacity.value = ov.max_running_tasks
  isRunning.value = ov.paused !== true
}

function readOverview() {
  if (schedulerBusy.value) return Promise.resolve(false)
  return readSnapshot(overviewRead, api.dispatch.overview, ov => {
    if (!ov || typeof ov.paused !== 'boolean' || !Number.isInteger(ov.max_running_tasks)) {
      throw new Error('领取设置响应格式不正确')
    }
    const counts = ov.workloads
    if (counts && [
      counts.testcase?.queued, counts.testcase?.running, counts.testcase?.awaiting_confirmation,
      counts.case_ai?.queued, counts.case_ai?.running, counts.dataset_import?.queued, counts.dataset_import?.running,
    ].some(value => value === undefined || !Number.isSafeInteger(value) || value < 0)) {
      throw new Error('队列统计响应格式不正确')
    }
    applyOverview(ov)
  })
}

function readWorkers() {
  if (schedulerBusy.value) return Promise.resolve(false)
  return readSnapshot(workersRead, api.dispatch.workers, workers => {
    if (!workers || workers.some(w => !w || typeof w.id !== 'string' || typeof w.name !== 'string'
      || typeof w.state !== 'string' || !Array.isArray(w.caps) || !Number.isInteger(w.weight))) {
      throw new Error('节点响应格式不正确')
    }
    workerPool.value = workers.map(mapWorker)
  })
}

async function readTaskPage(params: Parameters<typeof api.tasks.listPage>[0], signal: AbortSignal) {
  const result = await api.tasks.listPage(params, signal)
  if (!Array.isArray(result.items) || !Number.isSafeInteger(result.total) || result.total < 0) {
    throw new Error('任务响应格式不正确')
  }
  return result
}

function readActiveTasks() {
  return readSnapshot(tasksRead, signal => Promise.all([
    readTaskPage({ kind: 'testcase', status: 'queued', limit: 8, offset: 0 }, signal),
    readTaskPage({ kind: 'testcase', status: 'running', limit: 64, offset: 0 }, signal),
    readTaskPage({ kind: 'testcase', status: 'awaiting_case_confirm', limit: 8, offset: 0 }, signal),
  ]), ([queued, running, awaiting]) => {
    liveQueuedTotal.value = queued.total
    liveRunningTotal.value = running.total
    liveAwaitingTotal.value = awaiting.total
    liveActiveTasks.value = mergeActiveTasks(queued.items, running.items, awaiting.items)
    if (!pinnedTask.value) handleRouteTaskFocus()
  })
}

function readRecentTasks() {
  return readSnapshot(recentRead, signal => readTaskPage({ limit: 12, offset: 0 }, signal), page => {
    liveRecentTasks.value = page.items
  })
}

function pollLiveEvents() {
  return readSnapshot(eventsRead, signal => api.dispatch.events(lastEventId, 50, signal), page => {
    if (!page || !Array.isArray(page.items) || !Number.isSafeInteger(page.next_after_id)
      || page.next_after_id < (lastEventId ?? 0) || page.items.some(e =>
        !e || !Number.isSafeInteger(e.id) || e.id > page.next_after_id || typeof e.event !== 'string'
        || typeof e.ts !== 'string' || typeof e.message !== 'string')) {
      throw new Error('调度事件响应格式不正确')
    }
    const cursor = lastEventId
    const rows = new Map(page.items.filter(e => e.id > (cursor ?? 0)).map(e => [e.id, e]))
    const mapped = [...rows.values()].sort((a, b) => b.id - a.id).map(e => {
      if (cursor !== undefined && ['succeeded', 'failed', 'cancelled'].includes(e.event) && e.worker_id) {
        addRippleAtWorker(e.worker_id)
      }
      return {
        id: e.id, time: formatSnapshotTime(e.ts), kind: e.event, cat: eventCat(e.event),
        html: escapeHtml(e.message), tid: e.task_id || undefined, workerId: e.worker_id || undefined,
      }
    })
    logs.value = [...mapped, ...logs.value].slice(0, 50)
    lastEventId = page.next_after_id
  })
}

async function refreshLive(manual = false) {
  if (!liveMode || !validIdentity.value) return
  if (manual) accessBlocked.value = false
  const scope = identityGeneration
  const [overviewOk, workersOk] = await Promise.all([
    readOverview(), readWorkers(), readActiveTasks(), readRecentTasks(), pollLiveEvents(),
  ])
  if (manual && scope === identityGeneration && overviewOk && workersOk && writeUncertain.value) {
    writeUncertain.value = false
    writeError.value = '已刷新当前状态，请核对后再操作。'
  }
}

async function liveTick() {
  pollRound++
  if (pollRound % 2 === 0) await refreshLive()
  else await pollLiveEvents()
}

/* ─── 任务编排时间线（甘特）：先评后压父子关联、运行中条形随时间延展 ─── */
const ganttLegend = [
  { label: '排队', color: '#9CA3AF' },
  { label: '运行中', color: 'var(--accent-ai)' },
  { label: '待确认', color: 'var(--accent-warning)' },
  { label: '成功', color: 'var(--accent-success)' },
  { label: '失败/取消', color: 'var(--accent-error)' },
]

// 甘特行：live 取近期任务；mock 取运行中队列项 + 已完成历史
const ganttBase = computed<Omit<GanttRow, 'left' | 'width'>[]>(() => {
  if (liveMode) {
    return liveRecentTasks.value.map(t => {
      return {
        id: t.id,
        shortId: t.id.substring(0, 8),
        kind: t.kind,
        label: taskLabel(t),
        status: t.status,
        start: +new Date(t.created_at),
        end: +new Date(t.updated_at || t.created_at),
        parentId: t.parent_task_id || t.config?.parent_task_id || null,
        isChild: !!(t.parent_task_id || t.config?.parent_task_id),
      }
    })
  }
  const running: Omit<GanttRow, 'left' | 'width'>[] = queue.value
    .filter(q => q.workerId && q.startedAt)
    .map(q => ({
      id: q.qid, shortId: q.qid, kind: q.kind, label: q.label, status: 'running' as TaskStatus,
      start: q.startedAt!, end: nowTs.value, parentId: q.parentId || null, isChild: !!q.parentId,
    }))
  return [...running, ...mockGanttDone.value].slice(0, 12)
})

// 父子分组排序：父任务在前，派生压测紧随其后
const ganttRows = computed<GanttRow[]>(() =>
  buildGanttRows(ganttBase.value, nowTs.value) as unknown as GanttRow[],
)

// 时间轴刻度（起止 + 两个中间点）
const ganttTicks = computed(() =>
  buildGanttTicks(ganttBase.value, nowTs.value, fmtTime),
)

function fmtTime(ts: number): string {
  const d = new Date(ts)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}

function statusLabel(s: string): string {
  const map: Record<string, string> = {
    queued: '排队',
    running: '运行中',
    awaiting_case_confirm: '待确认',
    succeeded: '已成功',
    failed: '已失败',
    cancelled: '已取消',
  }
  return map[s] || s
}

// 调度心跳
// 轮询循环：可见性暂停 + 在飞去重 + 卸载清理统一交给 usePollingLoop
const nowPoll = usePollingLoop({ intervalMs: 1000, run: () => { nowTs.value = Date.now() } })
const simLoadPoll = usePollingLoop({
  intervalMs: 2000,
  enabled: () => isRunning.value,
  run: () => {
    workerPool.value.forEach(w => {
      if (w.state === 'busy') {
        w.load = Math.max(10, Math.min(96, w.load + (Math.random() < 0.5 ? -2 : 2)))
      }
    })
  },
})
const simDispatchPoll = usePollingLoop({ intervalMs: 2600, run: () => dispatchTick() })
const livePoll = usePollingLoop({ intervalMs: 3000, run: () => liveTick() })

/** 分发模拟的延时句柄登记：组件卸载时统一清理，避免回调写入已销毁状态 */
const assignTimers = new Set<number>()
/** 刷新容器尺寸缓存：锁定卡定位换算依据 */
function syncWrapSize() {
  const el = wrapRef.value
  if (el) wrapSize.value = { w: el.clientWidth, h: el.clientHeight }
}

onMounted(() => {
  svgRef.value?.addEventListener('wheel', onWheel, { passive: false })
  window.addEventListener('resize', syncWrapSize)
  window.addEventListener('keydown', onKeydown)
  syncWrapSize()
  document.addEventListener('visibilitychange', onVisibilityChange)
  nowPoll.start()
  if (liveMode) {
    if (!document.hidden) void refreshLive()
    livePoll.start()
  } else {
    handleRouteTaskFocus()
    simLoadPoll.start()
    simDispatchPoll.start()
  }
})

function onVisibilityChange() {
  if (document.hidden) return
  nowTs.value = Date.now()
  if (liveMode) void refreshLive()
}

watch(() => JSON.stringify([auth.user?.id, auth.user?.role, auth.user?.disabled]), () => {
  if (!liveMode) return
  accessBlocked.value = false
  resetSnapshots()
  if (!document.hidden) void refreshLive()
}, { flush: 'sync' })

// 监听路由参数变化（如由生成记录跳转过来时）
watch(() => route.query.task_id || route.query.highlight_task, () => {
  handleRouteTaskFocus()
})

onBeforeUnmount(() => {
  disposed = true
  identityGeneration++
  reads.forEach(cancelRead)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  nowPoll.stop()
  simLoadPoll.stop()
  simDispatchPoll.stop()
  livePoll.stop()
  assignTimers.forEach(id => { window.clearTimeout(id); window.clearInterval(id) })
  assignTimers.clear()
  window.clearTimeout(flashTimer)
  svgRef.value?.removeEventListener('wheel', onWheel)
  window.removeEventListener('resize', syncWrapSize)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.dispatch-page {
  min-width: 0;
  display: grid;
  align-content: start;
  gap: 16px;
  font-size: 16px;
}
.dispatch-heading, .dispatch-section-heading, .dispatch-action-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px 12px;
}
.dispatch-heading h1 { margin: 0; font-size: 24px; }
.dispatch-panel h2 { margin: 0 0 8px; font-size: 18px; }
.dispatch-heading p, .dispatch-panel p, .dispatch-modal-body p { margin: 6px 0; color: var(--text-secondary); }
.dispatch-snapshot-time { margin: 6px 0; color: var(--text-secondary); }
.dispatch-grid { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); align-items: start; gap: 16px; }
.dispatch-overview { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: stretch; }
.dispatch-overview > .dispatch-panel { margin-top: 0; }
.dispatch-overview-workloads { display: flex; flex-direction: column; }
.dispatch-overview-workloads .dispatch-workload-updated { margin-top: auto; padding-top: 8px; }
.dispatch-panel { min-width: 0; padding: 16px; overflow-wrap: anywhere; }
.dispatch-page .btn, .dispatch-page .input, .dispatch-modal :is(.btn, .input, .select, label, p, strong) { font-size: 16px; }
.dispatch-table-scroll { overflow: auto; }
.dispatch-table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.dispatch-table :is(td, th) { text-align: end; padding: 7px 5px; border-bottom: 1px solid var(--border-subtle); }
.dispatch-table :is(th, td):first-child { text-align: start; }
.dispatch-table th { color: var(--text-secondary); }
.dispatch-capacity { display: grid; gap: 6px; margin-top: 12px; }
.dispatch-capacity .dispatch-action-row { justify-content: start; }
.dispatch-capacity input { width: 96px; }
.dispatch-panel .dispatch-error, .dispatch-error { border-inline-start: 3px solid var(--accent-warning); color: var(--text-primary); padding-inline-start: 8px; }
.dispatch-worker-list {
  margin: 10px 0 0; padding: 2px; list-style: none;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 240px), 1fr)); gap: 8px;
  max-height: 280px; overflow: auto;
}
.dispatch-worker {
  width: 100%; height: 100%; display: grid; grid-template-columns: minmax(0, 1fr) auto;
  gap: 3px 8px; padding: 11px 12px; text-align: start; font: inherit; cursor: pointer; overflow-wrap: anywhere;
  border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--glass-bg); color: var(--text-primary);
  transition: transform var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), background-color var(--t-fast) var(--ease-out);
}
.dispatch-worker:hover { background: var(--bg-hover); border-color: var(--primary-border); transform: translateY(-1px); }
.dispatch-worker-meta { grid-column: 1 / -1; color: var(--text-secondary); }
.dispatch-worker-state { font-weight: 600; }
.dispatch-modal-body { display: grid; gap: 8px; overflow-wrap: anywhere; }
.dispatch-modal-body .field { display: grid; gap: 4px; margin: 0; }
.immersive-monitor-panel { min-width: 0; padding: 16px; margin-bottom: 0; }
.immersive-topo-wrap {
  position: relative; height: clamp(330px, 52vw, 610px); overflow: hidden;
  border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-elevated);
}
.legend-line, .legend-dot { display: inline-block; border-radius: 4px; }
.legend-line { width: 18px; height: 2px; }
.legend-dot { width: 7px; height: 7px; }
.zoom-ctrl { display: inline-flex; border: 1px solid var(--border-subtle); border-radius: var(--radius-pill); background: var(--glass-bg); overflow: hidden; }
.zoom-btn { color: var(--text-primary); background: none; border: none; padding: 6px 8px; font: inherit; cursor: pointer; }
.zoom-btn:hover { background: var(--row-hover); }
@media (max-width: 980px) {
  .dispatch-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 640px) {
  .immersive-topo-wrap { height: 360px; }
  .immersive-topo-wrap :deep(.topo-svg) { touch-action: pan-y; }
  .dispatch-panel, .immersive-monitor-panel { padding: 12px; }
}
</style>
