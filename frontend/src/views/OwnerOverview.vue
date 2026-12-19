<template>
  <div class="owner-page">
    <div class="row-between owner-head">
      <div>
        <h2 class="owner-title">团队概览</h2>
        <p class="owner-desc">查看待确认草稿、待处理评审与团队近 7/30 天生成、用量摘要。仅展示聚合数据，不含用例正文与私有会话内容。</p>
      </div>
      <div class="row owner-actions">
        <n-button :loading="loading" @click="loadAll">刷新</n-button>
        <n-button type="primary" @click="router.push('/owner/members')">成员管理</n-button>
      </div>
    </div>

    <n-alert v-if="error" type="error" :show-icon="false" class="owner-alert">
      {{ error }}
      <n-button text type="primary" @click="loadAll">重试</n-button>
    </n-alert>
    <n-alert v-if="overview?.truncated" type="warning" :show-icon="false" class="owner-alert">
      统计样本超过上限，下方数字只覆盖最近一段数据；请结合质量看板与用量中心查看完整说明。
    </n-alert>

    <div class="owner-kpis">
      <button
        class="owner-kpi owner-kpi-hero glass-panel glass-specular gem-field gem-field--emerald"
        type="button"
        @click="router.push('/cases')"
      >
        <span class="kpi-label">待确认草稿</span>
        <span class="kpi-value">{{ overview ? overview.pending_case_sets : '—' }}</span>
        <span class="kpi-sub">超时未确认 {{ overview ? overview.expired_case_sets : '—' }}</span>
      </button>
      <div class="owner-kpi glass-panel glass-specular">
        <span class="kpi-label">待决策评审</span>
        <span class="kpi-value">{{ overview ? overview.pending_reviews : '—' }}</span>
        <span class="kpi-sub">其中未指派 {{ overview ? overview.unassigned_reviews : '—' }} · 要求修改 {{ overview ? overview.outstanding_reviews : '—' }}</span>
      </div>
      <div class="owner-kpi glass-panel glass-specular">
        <span class="kpi-label">团队 Token 用量（近 7 天）</span>
        <span class="kpi-value">{{ overview ? overview.usage['7d'].total_tokens.toLocaleString() : '—' }}</span>
        <span class="kpi-sub">近 30 天 {{ overview ? overview.usage['30d'].total_tokens.toLocaleString() : '—' }}</span>
      </div>
      <div class="owner-kpi glass-panel glass-specular">
        <span class="kpi-label">团队成员</span>
        <span class="kpi-value">{{ overview ? overview.members.active : '—' }}</span>
        <span class="kpi-sub">已停用 {{ overview ? overview.members.disabled : '—' }} · 共 {{ overview ? overview.members.total : '—' }}</span>
      </div>
    </div>

    <div class="owner-panels">
      <section class="panel owner-panel glass-panel glass-specular">
        <div class="panel-title">近 7 / 30 天用例生成与入库</div>
        <div v-if="!overview && loading" class="small tertiary">正在读取统计…</div>
        <table v-else-if="overview" class="ds-table">
          <thead>
            <tr><th>时间窗</th><th>生成条数</th><th>确认入库</th><th>入库/生成比</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="key in (['7d', '30d'] as const)" :key="key">
              <td>{{ key === '7d' ? '近 7 天' : '近 30 天' }}</td>
              <td class="num">{{ overview.casegen[key].generated }}</td>
              <td class="num">{{ overview.casegen[key].confirmed }}</td>
              <td class="num">{{ overview.casegen[key].generated ? (overview.casegen[key].confirmed_ratio * 100).toFixed(1) + '%' : '—' }}</td>
              <td class="small tertiary">{{ overview.casegen[key].truncated ? '样本已截断' : '全量样本' }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel owner-panel glass-panel glass-specular">
        <div class="panel-title">待决策评审请求</div>
        <div v-if="reviewLoading" class="small tertiary">正在读取评审请求…</div>
        <div v-else-if="!reviewRows.length" class="small tertiary">当前没有待决策的评审请求。</div>
        <ul v-else class="owner-list">
          <li v-for="item in reviewRows" :key="item.id">
            <div class="owner-list-main">
              <strong>{{ item.case_set_name }}</strong>
              <span class="tag-soft">{{ item.assignee_id ? `评审人：${item.assignee_name || item.assignee_id}` : '未指派' }}</span>
            </div>
            <div class="small tertiary">
              发起人 {{ item.created_by_name }} · {{ formatTime(item.created_at) }}
              <button class="link-btn" type="button" @click="openCase(item.case_set_id)">去处理</button>
            </div>
          </li>
        </ul>
      </section>
    </div>

    <section class="panel owner-panel glass-panel glass-specular">
      <div class="panel-title owner-queue-title">
        <span>待确认入库队列</span>
        <div class="row owner-filters">
          <input v-model="filters.q" class="input" placeholder="搜索集合名称…" aria-label="搜索待确认用例集" @keyup.enter="applyFilters" />
          <select v-model="filters.reviewState" class="select" aria-label="评审状态筛选">
            <option value="">全部评审状态</option>
            <option value="draft">未发起评审</option>
            <option value="reviewing">评审中</option>
            <option value="changes_requested">要求修改</option>
            <option value="approved">已通过</option>
          </select>
          <label class="owner-check">
            <input v-model="filters.includeExpired" type="checkbox" @change="applyFilters" />
            含已超时
          </label>
          <n-button size="small" :loading="pendingLoading" @click="applyFilters">筛选</n-button>
        </div>
      </div>

      <n-alert v-if="pendingError" type="error" :show-icon="false" class="owner-alert">
        {{ pendingError }}
        <n-button text type="primary" @click="loadPending">重试</n-button>
      </n-alert>
      <div v-if="pendingLoading && !pending.items.length" class="small tertiary">正在读取待确认队列…</div>
      <div v-else-if="!pending.items.length" class="small tertiary">当前没有符合条件的待确认草稿。</div>
      <div v-else class="owner-table-wrap">
        <table class="ds-table owner-table">
          <thead>
            <tr>
              <th>用例集</th>
              <th>创建人</th>
              <th>用例数</th>
              <th>AI 评审</th>
              <th>人工评审</th>
              <th>确认期限</th>
              <th>入库门禁</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in pending.items" :key="row.id">
              <td>
                <div class="owner-name">{{ row.name }}</div>
                <div class="small tertiary">v{{ row.revision }} · {{ formatTime(row.updated_at) }}</div>
              </td>
              <td>{{ row.created_by_name }}</td>
              <td class="num">{{ row.case_count }}</td>
              <td>
                <span class="tag-soft">{{ aiStateLabel(row.ai_review.state) }}</span>
                <span v-if="row.ai_review.score !== null" class="small"> {{ row.ai_review.score }} 分</span>
                <div v-if="row.ai_review.revision !== null" class="small tertiary">修订 {{ row.ai_review.revision }}</div>
              </td>
              <td>
                {{ humanStateLabel(row.human_review_state) }}
                <div v-if="row.pending_review_requests || row.outstanding_requests" class="small tertiary">
                  待审 {{ row.pending_review_requests }} · 修改意见 {{ row.outstanding_requests }}
                </div>
              </td>
              <td>
                <span v-if="row.expired" class="owner-expired">确认已超时</span>
                <span v-else>{{ formatTime(row.expires_at) }}</span>
              </td>
              <td>
                <span v-if="row.gate.blocked" class="tag-soft owner-blocked">暂不可确认</span>
                <span v-else class="tag-soft owner-ready">可确认</span>
                <ul v-if="row.gate.reasons.length" class="owner-reasons">
                  <li v-for="reason in row.gate.reasons" :key="reason.code + reason.message">{{ reason.message }}</li>
                </ul>
              </td>
              <td>
                <button class="link-btn" type="button" @click="openCase(row.id, row.task_id)">查看 / 确认</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="pending.total > 0" class="row-between owner-pager">
        <span class="small tertiary">共 {{ pending.total }} 条 · 第 {{ page }} / {{ totalPages }} 页</span>
        <div class="row">
          <n-button size="small" :disabled="page <= 1 || pendingLoading" @click="goPage(page - 1)">上一页</n-button>
          <n-button size="small" :disabled="page >= totalPages || pendingLoading" @click="goPage(page + 1)">下一页</n-button>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import type { OwnerOverview, OwnerPendingPage, OwnerReviewRequestItem, OwnerPendingCaseSet } from '../api/types'
import { getErrorMessage } from '../utils/error'

const router = useRouter()
const overview = ref<OwnerOverview | null>(null)
const loading = ref(false)
const error = ref('')
const pending = ref<OwnerPendingPage>({ items: [], total: 0, offset: 0, limit: 20, truncated: false })
const pendingLoading = ref(false)
const pendingError = ref('')
const reviewRows = ref<OwnerReviewRequestItem[]>([])
const reviewLoading = ref(false)
const page = ref(1)
const pageSize = 20
const filters = reactive({ q: '', reviewState: '', includeExpired: true })
let overviewSeq = 0
let pendingSeq = 0
let reviewSeq = 0

const totalPages = computed(() => Math.max(1, Math.ceil(pending.value.total / pageSize)))

function formatTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function aiStateLabel(state: OwnerPendingCaseSet['ai_review']['state']): string {
  return { valid: '已评审', stale: '评审过期', missing: '未评审', in_progress: '评审中' }[state] || '未知'
}

function humanStateLabel(state: string): string {
  return {
    draft: '未发起',
    reviewing: '评审中',
    approved: '已通过',
    changes_requested: '要求修改',
  }[state] || (state || '未知')
}

async function loadOverview() {
  const seq = ++overviewSeq
  loading.value = true
  error.value = ''
  try {
    const data = await api.owner.overview()
    if (seq === overviewSeq) overview.value = data
  } catch (err: unknown) {
    if (seq === overviewSeq) error.value = getErrorMessage(err, '加载团队概览失败')
  } finally {
    if (seq === overviewSeq) loading.value = false
  }
}

async function loadPending() {
  const seq = ++pendingSeq
  pendingLoading.value = true
  pendingError.value = ''
  try {
    const data = await api.owner.pendingCaseSets({
      offset: (page.value - 1) * pageSize,
      limit: pageSize,
      q: filters.q.trim() || undefined,
      review_state: filters.reviewState || undefined,
      include_expired: filters.includeExpired,
    })
    if (seq === pendingSeq) pending.value = data
  } catch (err: unknown) {
    if (seq === pendingSeq) pendingError.value = getErrorMessage(err, '加载待确认队列失败')
  } finally {
    if (seq === pendingSeq) pendingLoading.value = false
  }
}

async function loadReviews() {
  const seq = ++reviewSeq
  reviewLoading.value = true
  try {
    const data = await api.owner.reviewRequests({ status: 'pending', limit: 10 })
    if (seq === reviewSeq) reviewRows.value = data.items || []
  } catch {
    if (seq === reviewSeq) reviewRows.value = []
  } finally {
    if (seq === reviewSeq) reviewLoading.value = false
  }
}

function applyFilters() {
  page.value = 1
  void loadPending()
}

function goPage(next: number) {
  page.value = Math.min(Math.max(1, next), totalPages.value)
  void loadPending()
}

function openCase(setId: string, taskId?: string | null) {
  const query: Record<string, string> = { set_id: setId }
  if (taskId) query.task_id = taskId
  void router.push({ path: '/cases', query })
}

function loadAll() {
  void loadOverview()
  void loadPending()
  void loadReviews()
}

onMounted(loadAll)
</script>

<style scoped>
.owner-page { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
.owner-head { align-items: flex-end; gap: 16px; flex-wrap: wrap; padding: 2px 2px 4px; }
.owner-title { margin: 0 0 8px; font-size: 24px; font-weight: 650; letter-spacing: -0.03em; }
.owner-desc { margin: 0; color: var(--text-secondary); font-size: 16px; line-height: 1.6; max-width: 760px; }
.owner-actions { gap: 8px; flex-wrap: wrap; }
.owner-alert { margin: 0; }
.owner-kpis { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 16px; }
.owner-kpi {
  grid-column: span 3;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 6px;
  min-width: 0;
  min-height: 128px;
  text-align: left;
  padding: 18px 20px;
  border-radius: 20px;
  color: var(--text-primary);
  transition: transform var(--motion-base) var(--ease-out), box-shadow var(--motion-base) var(--ease-out);
}
.owner-kpi:nth-child(1) { grid-column: span 5; }
.owner-kpi:nth-child(2) { grid-column: span 4; }
.owner-kpi:nth-child(3) { grid-column: span 3; }
.owner-kpi:nth-child(4) {
  grid-column: span 12;
  min-height: 92px;
  flex-direction: row;
  align-items: center;
  justify-content: flex-start;
  gap: 22px;
}
.owner-kpi:nth-child(4) .kpi-sub { margin-left: auto; }
button.owner-kpi { cursor: pointer; }
button.owner-kpi:hover { transform: translateY(-2px); box-shadow: var(--glass-shadow-float); }
.owner-kpi-hero { color: #ffffff; }
.owner-kpi-hero .kpi-label,
.owner-kpi-hero .kpi-sub { color: rgba(255, 255, 255, 0.84); }
.owner-kpi-hero .kpi-value { color: #ffffff; }
[data-theme='dark'] .owner-kpi-hero { color: var(--text-primary); }
[data-theme='dark'] .owner-kpi-hero .kpi-label,
[data-theme='dark'] .owner-kpi-hero .kpi-sub { color: var(--text-secondary); }
[data-theme='dark'] .owner-kpi-hero .kpi-value { color: var(--text-primary); }
.kpi-label { font-size: 16px; color: var(--text-secondary); }
.kpi-value { font-size: 32px; font-weight: 650; letter-spacing: -0.035em; font-family: var(--font-mono); font-variant-numeric: tabular-nums; line-height: 1.1; }
.owner-kpi-hero .kpi-value { font-size: 38px; }
.kpi-sub { font-size: 14px; color: var(--text-tertiary); }
.owner-panels { display: grid; grid-template-columns: minmax(0, 1.16fr) minmax(0, 0.84fr); gap: 16px; align-items: start; }
.owner-panel { min-width: 0; padding: 20px 22px; border-radius: 18px; }
.owner-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 10px; }
.owner-list li { display: flex; flex-direction: column; gap: 4px; padding: 10px 0; border-bottom: 1px solid var(--border-subtle); font-size: 16px; }
.owner-list li:last-child { border-bottom: none; }
.owner-list-main { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.owner-queue-title { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.owner-filters { gap: 8px; flex-wrap: wrap; align-items: center; }
.owner-filters .input { width: 200px; }
.owner-filters .select { width: 140px; }
.owner-check { display: inline-flex; align-items: center; gap: 6px; font-size: 16px; color: var(--text-secondary); }
.owner-table-wrap { overflow-x: auto; }
.owner-table { width: 100%; min-width: 920px; }
.owner-name { font-weight: 600; }
.owner-expired, .owner-blocked { color: var(--accent-error); }
.owner-ready { color: var(--accent-success, var(--c-agent)); }
.owner-reasons { margin: 6px 0 0; padding-left: 18px; font-size: 14px; color: var(--text-secondary); }
.owner-pager { margin-top: 12px; gap: 12px; flex-wrap: wrap; }
@media (max-width: 1100px) {
  .owner-kpis { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .owner-kpi:nth-child(n) { grid-column: span 3; min-height: 116px; }
  .owner-kpi:nth-child(4) { flex-direction: column; align-items: flex-start; gap: 6px; }
  .owner-kpi:nth-child(4) .kpi-sub { margin-left: 0; }
  .owner-panels { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .owner-kpis { grid-template-columns: 1fr; gap: 10px; }
  .owner-kpi:nth-child(n) { grid-column: 1; min-height: 98px; padding: 14px 16px; border-radius: 16px; }
  .owner-kpi-hero .kpi-value { font-size: 32px; }
  .kpi-value { font-size: 27px; }
}
@media (prefers-reduced-motion: reduce) {
  .owner-kpi { transition: none; }
  button.owner-kpi:hover { transform: none; }
}
</style>

<style scoped>
@keyframes owner-line-breathe {
  0%, 100% { opacity: 0.34; transform: scaleX(0.72); }
  50% { opacity: 0.95; transform: scaleX(1); }
}

.owner-kpi {
  position: relative;
  overflow: hidden;
}

.owner-kpi:not(.owner-kpi-hero)::after {
  content: '';
  position: absolute;
  top: 0;
  right: 18px;
  left: 18px;
  height: 1px;
  transform-origin: center;
  background: linear-gradient(
    90deg,
    transparent,
    color-mix(in srgb, var(--glass-rim-a) 92%, var(--beam-c2) 8%),
    transparent
  );
  animation: owner-line-breathe 4.2s ease-in-out infinite;
}

.owner-kpi:nth-child(2)::after { animation-delay: -1.4s; }
.owner-kpi:nth-child(3)::after { animation-delay: -2.2s; }
.owner-kpi:nth-child(4)::after { animation-delay: -3s; }

button.owner-kpi:hover {
  transform: translateY(-4px) scale(1.004);
  box-shadow: var(--glass-shadow-float), 0 0 32px -14px var(--beam-c2);
}

@media (prefers-reduced-motion: reduce) {
  .owner-kpi::after {
    animation: none !important;
  }
  button.owner-kpi:hover {
    transform: none !important;
  }
}
</style>
