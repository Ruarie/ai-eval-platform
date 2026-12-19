<template>
  <div ref="pageRef" class="ao-page">
    <header class="ao-head">
      <div>
        <h1 v-if="!inAppShell">平台概览</h1>
        <p>查看成员活跃情况、任务进度和近期操作。</p>
      </div>
      <div class="ao-head-actions">
        <n-button :loading="loading" @click="load">刷新</n-button>
        <n-button @click="$router.push('/admin/audit')">审计日志</n-button>
      </div>
    </header>

    <n-alert v-if="error" type="error" :show-icon="false">{{ error }}</n-alert>

    <n-spin :show="loading">
      <section class="ao-cards motion-stagger">
        <article
          v-for="(card, index) in cards"
          :key="card.key"
          class="ao-card glass-panel glass-specular"
          :class="{ 'ao-card-hero gem-field gem-field--emerald': index === 0 }"
          :style="{ '--c': card.color }"
        >
          <div class="ao-card-top">
            <span>{{ card.label }}</span>
          </div>
          <b>{{ card.value }}</b>
          <small>{{ card.sub }}</small>
        </article>
      </section>

      <div class="ao-grid motion-stagger">
        <section class="ao-panel glass-panel glass-specular">
          <div class="ao-panel-head">
            <h2>任务状态</h2>
            <span>近 7 天 {{ data?.tasks.total_7d ?? '—' }} 个</span>
          </div>
          <div v-if="taskBars.length" class="ao-bars">
            <div v-for="bar in taskBars" :key="bar.key" class="ao-bar">
              <span class="ao-bar-label">{{ bar.label }}</span>
              <div class="ao-bar-track">
                <div class="ao-bar-fill" :style="{ width: bar.width + '%', background: bar.color }"></div>
              </div>
              <span class="ao-bar-value">{{ bar.value }}</span>
            </div>
          </div>
          <n-empty v-else description="近 7 天没有任务" size="small" />
        </section>

        <section class="ao-panel glass-panel glass-specular">
          <div class="ao-panel-head">
            <h2>审计热点</h2>
            <span>近 24 小时 {{ data?.audit_24h ?? '—' }} 条</span>
          </div>
          <ul v-if="topActions.length" class="ao-rank">
            <li v-for="(item, index) in topActions" :key="item.action">
              <span class="ao-no">{{ index + 1 }}</span>
              <span class="ao-rank-name">{{ auditActionLabel(item.action) }}</span>
              <code>{{ item.action }}</code>
              <span class="ao-rank-value">{{ item.count }}</span>
            </li>
          </ul>
          <n-empty v-else description="近 24 小时没有审计事件" size="small" />
        </section>

        <section class="ao-panel ao-panel-wide glass-panel glass-specular">
          <div class="ao-panel-head">
            <h2>角色分布</h2>
            <span>启用 / 停用分列</span>
          </div>
          <div v-if="roleRows.length" class="ao-role-list">
            <div v-for="row in roleRows" :key="row.key" class="ao-role-item">
              <span>{{ row.label }}</span>
              <b>{{ row.enabled + row.disabled }}</b>
              <small>启用 {{ row.enabled }} · 停用 {{ row.disabled }}</small>
            </div>
          </div>
          <n-empty v-else description="暂无角色分布数据" size="small" />
        </section>

        <section class="ao-panel ao-panel-wide glass-panel glass-specular">
          <div class="ao-panel-head">
            <h2>最近操作</h2>
            <router-link class="ao-more" to="/admin/audit">查看全部 →</router-link>
          </div>
          <div v-if="recent.length" class="ao-table-scroll" tabindex="0" role="region" aria-label="最近操作明细">
            <table class="ao-table">
              <thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>IP</th></tr></thead>
              <tbody>
                <tr v-for="row in recent" :key="row.id">
                  <td class="ao-time">{{ fmtTime(row.ts) }}</td>
                  <td>{{ row.user_name || '—' }}</td>
                  <td><code>{{ row.action }}</code></td>
                  <td class="ao-target">{{ row.target_type || '—' }}<span v-if="row.target_id"> · {{ row.target_id.slice(0, 8) }}</span></td>
                  <td class="ao-ip">{{ row.ip || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <n-empty v-else description="还没有审计记录" size="small" />
        </section>
      </div>

      <p class="ao-foot">统计生成于 {{ fmtTime(data?.generated_at) }}</p>
    </n-spin>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { adminConsole, type AdminOverview } from '../api/adminConsole'
import { auditActionLabel } from '../utils/auditActions'
import { roleLabel } from '../utils/roleAccess'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('平台概览')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.ao-card, .ao-panel')

const data = ref<AdminOverview | null>(null)
const loading = ref(false)
const error = ref('')

const STATUS_META: Record<string, { label: string; color: string }> = {
  queued: { label: '排队中', color: 'var(--c-reports)' },
  running: { label: '执行中', color: 'var(--accent-info)' },
  succeeded: { label: '成功', color: 'var(--accent-success)' },
  failed: { label: '失败', color: 'var(--accent-error)' },
  cancelled: { label: '已取消', color: 'var(--text-tertiary)' },
  awaiting_case_confirm: { label: '待确认', color: 'var(--accent-warning)' },
}

interface OverviewCard { key: string; label: string; value: string | number; sub: string; color: string }

/** 文件体量按 KB / MB 自适应，避免小文件一律显示 0.0 MB。 */
function formatBytes(bytes?: number): string {
  if (bytes === undefined || bytes === null) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

const cards = computed<OverviewCard[]>(() => {
  const d = data.value
  const size = formatBytes(d?.storage.bytes)
  return [
    { key: 'users', label: '成员', value: d?.users.total ?? '—', sub: `近 7 天活跃 ${d?.users.active_7d ?? '—'} · 停用 ${d?.users.disabled ?? '—'}`, color: 'var(--c-users)' },
    { key: 'sessions', label: '会话', value: d?.sessions.total ?? '—', sub: `近 7 天新增 ${d?.sessions.new_7d ?? '—'} · 共享 ${d?.sessions.shared ?? '—'}`, color: 'var(--c-agent)' },
    { key: 'tasks', label: '任务（7 天）', value: d?.tasks.total_7d ?? '—', sub: `成功 ${d?.tasks.by_status.succeeded ?? 0} · 失败 ${d?.tasks.by_status.failed ?? 0}`, color: 'var(--c-tasks)' },
    { key: 'storage', label: '文件存储', value: size, sub: `${d?.storage.files ?? '—'} 个文件 · 知识库 ${d?.storage.kb_count ?? '—'} 个`, color: 'var(--c-kb)' },
    { key: 'audit', label: '审计（24h）', value: d?.audit_24h ?? '—', sub: '写操作全量留痕', color: 'var(--c-profiles)' },
  ]
})

const roleRows = computed(() => {
  const byRole = data.value?.users.by_role
  if (!byRole) return []
  return (['admin', 'owner', 'member', 'unknown'] as const)
    .map(role => ({
      key: role,
      label: roleLabel(role),
      enabled: byRole[role]?.enabled ?? 0,
      disabled: byRole[role]?.disabled ?? 0,
    }))
    .filter(row => row.key !== 'unknown' || row.enabled + row.disabled > 0)
})

const taskBars = computed(() => {
  const byStatus = data.value?.tasks.by_status || {}
  const entries = Object.entries(byStatus)
  const max = Math.max(1, ...entries.map(([, v]) => v))
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([key, value]) => ({
      key,
      label: STATUS_META[key]?.label || key,
      color: STATUS_META[key]?.color || 'var(--accent-ai)',
      value,
      width: (value / max) * 100,
    }))
})

const topActions = computed(() =>
  Object.entries(data.value?.top_actions || {})
    .map(([action, count]) => ({ action, count }))
    .sort((a, b) => b.count - a.count),
)

const recent = computed(() => data.value?.recent_audit || [])

function fmtTime(value?: string): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    data.value = await adminConsole.overview()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载概览失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.ao-page { display: flex; flex-direction: column; gap: 16px; }
.ao-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; padding: 2px 2px 4px; }
.ao-head h1 { margin: 4px 0; font-size: 22px; }
.ao-head p { color: var(--text-secondary); max-width: 720px; }
.ao-head-actions { display: flex; gap: 8px; }

.ao-cards { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 16px; margin-bottom: 16px; }
.ao-card {
  grid-column: span 3;
  min-height: 128px;
  overflow-wrap: anywhere;
  padding: 18px 20px;
  border-radius: 20px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  transition: transform var(--motion-base) var(--ease-out), box-shadow var(--motion-base) var(--ease-out);
}
.ao-card:nth-child(1) { grid-column: span 5; }
.ao-card:nth-child(2) { grid-column: span 4; }
.ao-card:nth-child(3) { grid-column: span 3; }
.ao-card:nth-child(4) { grid-column: span 5; }
.ao-card:nth-child(5) { grid-column: span 7; }
.ao-card-hero {
  color: #ffffff;
}
.ao-card-top { display: flex; align-items: center; gap: 7px; font-size: var(--font-size-md); color: var(--text-secondary); }
.ao-card-top::before { content: ''; height: 14px; width: 3px; border-radius: 2px; background: var(--c); box-shadow: 0 0 10px color-mix(in srgb, var(--c) 45%, transparent); }
.ao-card b { font-family: var(--font-mono); font-size: 30px; font-weight: 650; letter-spacing: -0.035em; line-height: 1.1; font-variant-numeric: tabular-nums; color: var(--text-primary); }
.ao-card-hero b { font-size: 36px; }
.ao-card small { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.ao-card.ao-card-hero .ao-card-top,
.ao-card.ao-card-hero small {
  color: rgba(255, 255, 255, 0.88);
}
.ao-card.ao-card-hero .ao-card-top::before {
  background: rgba(255, 255, 255, 0.90);
}
.ao-card.ao-card-hero b {
  color: #ffffff;
}
[data-theme='dark'] .ao-card.ao-card-hero {
  color: var(--text-primary);
}
[data-theme='dark'] .ao-card.ao-card-hero .ao-card-top,
[data-theme='dark'] .ao-card.ao-card-hero small {
  color: var(--text-secondary);
}
[data-theme='dark'] .ao-card.ao-card-hero .ao-card-top::before {
  background: var(--beam-c2);
}
[data-theme='dark'] .ao-card.ao-card-hero b {
  color: var(--text-primary);
}
.ao-hint { font-size: var(--font-size-xs); }

.ao-grid { display: grid; grid-template-columns: minmax(0, 1.18fr) minmax(0, 0.82fr); gap: 16px; align-items: start; }
.ao-panel { min-width: 0; border-radius: 18px; padding: 20px 22px; }
.ao-panel-wide { grid-column: 1 / -1; }
.ao-panel-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; margin-bottom: 10px; }
.ao-panel-head h2 { font-size: var(--font-size-lg); }
.ao-panel-head span { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.ao-more { font-size: var(--font-size-sm); color: var(--accent-ai); }

.ao-bars { display: flex; flex-direction: column; gap: 8px; }
.ao-role-list { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; }
.ao-role-item { display: flex; flex-direction: column; gap: 4px; padding: 2px 16px; border-left: 1px solid var(--border-subtle); min-width: 0; }
.ao-role-item:first-child { border-left: 0; padding-left: 0; }
.ao-role-item span { color: var(--text-secondary); font-size: var(--font-size-sm); }
.ao-role-item b { font-family: var(--font-mono); font-size: 22px; color: var(--text-primary); font-variant-numeric: tabular-nums; }
.ao-role-item small { color: var(--text-tertiary); font-size: var(--font-size-xs); }
.ao-bar { display: grid; grid-template-columns: 70px minmax(0, 1fr) 42px; align-items: center; gap: 8px; }
.ao-bar-label { font-size: var(--font-size-sm); color: var(--text-secondary); }
.ao-bar-track { height: 8px; border-radius: 999px; background: var(--bg-elevated); overflow: hidden; }
.ao-bar-fill { height: 100%; border-radius: 999px; }
.ao-bar-value { font-size: var(--font-size-sm); text-align: right; font-variant-numeric: tabular-nums; color: var(--text-secondary); }

.ao-rank { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ao-rank li { display: flex; align-items: center; gap: 8px; font-size: var(--font-size-sm); }
.ao-no { width: 16px; color: var(--text-tertiary); font-variant-numeric: tabular-nums; }
.ao-rank-name { flex: 0 0 auto; }
.ao-rank code { font-size: var(--font-size-xs); color: var(--text-tertiary); flex: 1 1 auto; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ao-rank-value { font-variant-numeric: tabular-nums; color: var(--text-secondary); }

.ao-table-scroll { overflow-x: auto; }
.ao-table { width: 100%; min-width: 580px; border-collapse: collapse; font-size: var(--font-size-base); }
.ao-table th { text-align: left; color: var(--text-tertiary); font-weight: 600; font-size: var(--font-size-xs); padding: 9px 12px; background: var(--glass-bg); border-bottom: 1px solid var(--border-subtle); }
.ao-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-subtle); }
.ao-table tr:last-child td { border-bottom: 0; }
.ao-table code { font-size: var(--font-size-xs); }
.ao-time { color: var(--text-secondary); font-variant-numeric: tabular-nums; white-space: nowrap; }
.ao-target, .ao-ip { color: var(--text-tertiary); font-size: var(--font-size-xs); }
.ao-foot { margin: 12px 0 0; font-size: var(--font-size-xs); color: var(--text-tertiary); }

@media (max-width: 960px) {
  .ao-cards { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .ao-card:nth-child(1),
  .ao-card:nth-child(2) { grid-column: span 3; }
  .ao-card:nth-child(3),
  .ao-card:nth-child(4),
  .ao-card:nth-child(5) { grid-column: span 2; }
  .ao-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 720px) {
  .ao-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .ao-card:nth-child(n) { grid-column: auto; min-height: 112px; }
  .ao-card:nth-child(5) { grid-column: 1 / -1; }
}
@media (max-width: 580px) {
  .ao-card { padding: 13px 14px; gap: 5px; border-radius: 16px; }
  .ao-card b { font-size: 26px; }
  .ao-card-hero b { font-size: 30px; }
  .ao-card:last-child { flex-direction: row; align-items: center; justify-content: space-between; }
  .ao-panel { padding: 14px; }
  .ao-role-list { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 14px; }
  .ao-role-item:nth-child(odd) { border-left: 0; padding-left: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .ao-card { transition: none; }
}
</style>

<style scoped>
@keyframes ao-marker-pulse {
  from { box-shadow: 0 0 8px color-mix(in srgb, var(--c) 34%, transparent); opacity: 0.78; }
  to { box-shadow: 0 0 20px color-mix(in srgb, var(--c) 78%, transparent), 0 0 34px color-mix(in srgb, var(--c) 34%, transparent); opacity: 1; }
}

@keyframes ao-bar-reveal {
  from { clip-path: inset(0 100% 0 0 round 999px); opacity: 0.35; }
  to { clip-path: inset(0 0 0 0 round 999px); opacity: 1; }
}

.ao-card-top::before {
  animation: ao-marker-pulse 3.2s ease-in-out infinite alternate;
}
.ao-card:nth-child(2) .ao-card-top::before { animation-delay: -0.7s; }
.ao-card:nth-child(3) .ao-card-top::before { animation-delay: -1.3s; }
.ao-card:nth-child(4) .ao-card-top::before { animation-delay: -1.9s; }
.ao-card:nth-child(5) .ao-card-top::before { animation-delay: -2.4s; }

.ao-bar-fill {
  animation: ao-bar-reveal 900ms var(--ease-out) both;
  transform-origin: left center;
}
.ao-bars .ao-bar:nth-child(2) .ao-bar-fill { animation-delay: 80ms; }
.ao-bars .ao-bar:nth-child(3) .ao-bar-fill { animation-delay: 160ms; }
.ao-bars .ao-bar:nth-child(4) .ao-bar-fill { animation-delay: 240ms; }
.ao-bars .ao-bar:nth-child(5) .ao-bar-fill { animation-delay: 320ms; }
.ao-bars .ao-bar:nth-child(6) .ao-bar-fill { animation-delay: 400ms; }

@media (prefers-reduced-motion: reduce) {
  .ao-card-top::before,
  .ao-bar-fill {
    animation: none !important;
  }
}
</style>
