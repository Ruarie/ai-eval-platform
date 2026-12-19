<template>
  <div ref="pageRef" class="usage-page">
    <header class="page-head">
      <div>
        <h1 v-if="!inAppShell">用量中心</h1>
        <p class="page-sub">按每次模型回复的上游 token 用量聚合；参考费用按 models.dev 与当前协议档端点匹配的公开单价估算（USD），未命中或未同步时留空，实际账单以供应商为准。</p>
      </div>
      <div class="page-actions">
        <div class="range-switch" role="group" aria-label="统计时间范围">
          <button v-for="option in ranges" :key="option.value" class="range-btn" :class="{ active: days === option.value }" @click="changeRange(option.value)">
            {{ option.label }}
          </button>
        </div>
        <button class="btn btn-secondary btn-sm" :disabled="syncingPricing" @click="syncPricing">
          {{ syncingPricing ? '同步中…' : '同步价格目录' }}
        </button>
        <button class="btn btn-secondary btn-sm" :disabled="loading" @click="load">刷新</button>
      </div>
    </header>

    <div v-if="loading && !data" class="panel usage-state">正在聚合用量…</div>
    <div v-else-if="error" class="panel usage-state">
      <p>{{ error }}</p>
      <button class="btn btn-secondary btn-sm" @click="load">重试</button>
    </div>

    <template v-else-if="data">
      <div v-if="data.scope" class="panel" style="padding: 10px 14px; margin-bottom: 12px">
        <span class="small tertiary">统计范围：{{ scopeLabel(data.scope) }}</span>
      </div>
      <div v-if="!data.calls" class="panel usage-state">
        当前时间范围内没有可统计的模型调用。发送几轮 Agent 对话后再回来查看。
      </div>

      <template v-else>
        <!-- 聚合上限提示：数字只覆盖最近 N 条消息，不能当全量用量 -->
        <div v-if="data.truncated" class="panel" style="padding: 10px 14px; margin-bottom: 12px; border-color: var(--accent-warning)">
          <span class="small" style="color: var(--accent-warning)">
            当前时间窗内匹配消息超过聚合上限，以下数字只统计最近 {{ data.scanned_messages ?? data.sample_limit }} 条
            消息（上限 {{ data.sample_limit }} 条），不代表全量用量。请缩小时间范围后查看。
          </span>
        </div>
        <section class="kpi-grid">
          <div class="kpi"><b>{{ data.calls }}</b><span>模型调用</span></div>
          <div class="kpi"><b>{{ data.sessions }}</b><span>会话数</span></div>
          <div v-if="data.scope !== 'self' && data.scope !== 'none'" class="kpi"><b>{{ data.users }}</b><span>成员数</span></div>
          <div class="kpi"><b>{{ formatTokens(data.total_tokens) }}</b><span>总 token</span></div>
          <div class="kpi"><b>{{ formatTokens(data.prompt_tokens) }}</b><span>输入 token</span></div>
          <div class="kpi"><b>{{ formatTokens(data.completion_tokens) }}</b><span>输出 token</span></div>
        </section>

        <div v-if="hasPricingPanel" class="panel pricing-strip">
          <div class="pricing-main">
            <span class="pricing-label">参考费用</span>
            <b>{{ data.estimated_cost_usd != null ? formatUsd(data.estimated_cost_usd) : '—' }}</b>
          </div>
          <div class="pricing-detail">
            <span class="small tertiary">
              已定价 token {{ formatTokens(data.priced_tokens || 0) }}，未定价 {{ formatTokens(data.unpriced_tokens || 0) }}
              <template v-if="data.pricing_synced_at"> · 目录同步于 {{ formatTime(data.pricing_synced_at) }}</template>
            </span>
            <span class="small tertiary">来源：models.dev 公开单价，仅作成本参考，不含套餐折扣、缓存计费差异或实际账单。</span>
          </div>
        </div>

        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>每日 token</h3>
              <p class="small tertiary">柱高按当日总 token 归一；悬停查看调用数与输入/输出。</p>
            </div>
            <span class="small tertiary">最近 {{ data.days }} 天</span>
          </div>
          <div v-if="!hasSeries" class="empty-inline">当前范围没有每日数据。</div>
          <div v-else class="trend">
            <div v-for="point in data.series" :key="point.day" class="trend-col" :title="`${point.day}：${point.calls} 次 / ${point.total_tokens} tokens`">
              <div class="trend-bar" :style="{ height: barHeight(point.total_tokens) }"></div>
              <span class="trend-label">{{ point.day.slice(5) }}</span>
            </div>
          </div>
        </section>

        <div class="two-col">
          <section class="panel">
            <div class="panel-head"><h3>按模型 / 协议档</h3></div>
            <table class="ds-table">
              <thead><tr><th>模型</th><th>调用</th><th>会话</th><th>输入</th><th>输出</th><th>总 token</th><th>参考费用</th><th>占比</th></tr></thead>
              <tbody>
                <tr v-for="item in data.by_model" :key="`${item.profile_id}-${item.model_name}`">
                  <td>
                    <div class="model-name">{{ item.model_name }}</div>
                    <div class="small tertiary">{{ item.profile_id || '未记录协议档' }}</div>
                  </td>
                  <td>{{ item.calls }}</td>
                  <td>{{ item.sessions }}</td>
                  <td>{{ formatTokens(item.prompt_tokens) }}</td>
                  <td>{{ formatTokens(item.completion_tokens) }}</td>
                  <td>{{ formatTokens(item.total_tokens) }}</td>
                  <td>{{ item.estimated_cost_usd != null ? formatUsd(item.estimated_cost_usd) : '—' }}</td>
                  <td>{{ share(item.total_tokens) }}</td>
                </tr>
              </tbody>
            </table>
          </section>

          <section v-if="data.scope !== 'self' && data.scope !== 'none'" class="panel">
            <div class="panel-head"><h3>按成员</h3></div>
            <div v-if="!data.by_user.length" class="empty-inline">暂无成员用量。</div>
            <div v-for="item in data.by_user" :key="item.user_id" class="user-row">
              <span class="user-name">{{ item.username }}</span>
              <span class="user-meta">{{ item.calls }} 次 · {{ formatTokens(item.total_tokens) }}</span>
              <span class="user-bar"><i :style="{ width: userWidth(item.total_tokens) }"></i></span>
            </div>
          </section>
        </div>

        <section class="panel">
          <div class="panel-head">
            <h3>最近调用</h3>
            <span class="small tertiary">最多 50 条；不展示消息正文</span>
          </div>
          <table class="ds-table">
            <thead><tr><th>时间</th><th>会话</th><th>模型</th><th>输入</th><th>输出</th><th>总 token</th></tr></thead>
            <tbody>
              <tr v-for="(item, index) in data.recent" :key="`${item.session_id}-${index}`">
                <td class="small mono">{{ formatTime(item.created_at) }}</td>
                <td>
                  <router-link :to="`/agent?session_id=${item.session_id}`" class="link">{{ item.session_title }}</router-link>
                </td>
                <td class="small">{{ item.model_name || '未记录' }}</td>
                <td>{{ formatTokens(item.prompt_tokens) }}</td>
                <td>{{ formatTokens(item.completion_tokens) }}</td>
                <td>{{ formatTokens(item.total_tokens) }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'

import { api } from '../api/http'
import type { UsageSummary } from '../api/types'
import { getErrorMessage } from '../utils/error'
import { formatTimestamp } from '../utils/format'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('用量中心')
const message = useMessage()
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.kpi, .panel')

const ranges = [
  { value: 7, label: '7 天' },
  { value: 30, label: '30 天' },
  { value: 90, label: '90 天' },
]
const days = ref(30)
const data = ref<UsageSummary | null>(null)
const loading = ref(false)
const error = ref('')
const syncingPricing = ref(false)
let loadSeq = 0

function scopeLabel(scope: string): string {
  return {
    self: '仅本人创建的会话',
    team: '团队活跃成员聚合（不含他人私有会话标题与正文）',
    all: '全部账号聚合（不含他人私有会话标题与正文）',
    none: '当前角色不在允许范围，未展示用量',
  }[scope] || '未知范围'
}

const hasSeries = computed(() => (data.value?.series || []).some((item) => item.total_tokens > 0))
const maxTokens = computed(() => Math.max(1, ...(data.value?.series || []).map((item) => item.total_tokens)))
const hasPricingPanel = computed(() => Boolean(data.value?.pricing_source) || data.value?.estimated_cost_usd != null)

const formatUsd = (value: number): string => `$${value < 0.01 ? value.toFixed(4) : value.toFixed(2)}`

async function syncPricing(): Promise<void> {
  if (syncingPricing.value) return
  syncingPricing.value = true
  try {
    const result = await api.usage.syncPricing()
    message.success(`价格目录已同步：${result.provider_count} 个供应商、${result.model_count} 个模型`)
    await load()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '价格目录同步失败，请稍后重试'))
  } finally {
    syncingPricing.value = false
  }
}

async function load(): Promise<void> {
  const seq = ++loadSeq
  const range = days.value
  loading.value = true
  error.value = ''
  try {
    const result = await api.usage.summary(range)
    if (seq !== loadSeq) return
    data.value = result
  } catch (err: unknown) {
    if (seq !== loadSeq) return
    error.value = getErrorMessage(err, '加载用量数据失败')
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function changeRange(value: number): void {
  if (days.value === value) return
  days.value = value
  void load()
}

function barHeight(value: number): string {
  if (!value) return '2px'
  return `${Math.max(4, Math.round((value / maxTokens.value) * 100))}%`
}

function userWidth(value: number): string {
  const max = Math.max(1, ...(data.value?.by_user || []).map((item) => item.total_tokens))
  return `${Math.max(4, Math.round((value / max) * 100))}%`
}

function share(value: number): string {
  const total = data.value?.total_tokens || 0
  return total ? `${((value / total) * 100).toFixed(1)}%` : '—'
}

function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`
  return String(value || 0)
}

/** 时间戳展示统一走 utils/format，空值显示「—」，无法解析时原样展示。 */
const formatTime = (value?: string | null) => formatTimestamp(value)

onMounted(load)
</script>

<style scoped>
.usage-page { display: flex; flex-direction: column; gap: 16px; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.page-head h1 { margin: 0; font-size: 22px; }
.page-sub { margin: 4px 0 0; color: var(--text-secondary); font-size: var(--font-size-sm); line-height: 1.6; }
.page-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.range-switch { display: inline-flex; padding: 3px; border: 1px solid var(--border-subtle); border-radius: var(--radius-pill); background: var(--bg-elevated); }
.range-btn { border: none; background: transparent; color: var(--text-secondary); padding: 5px 12px; border-radius: var(--radius-pill); font-size: var(--font-size-sm); cursor: pointer; transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out); }
.range-btn.active { background: var(--bg-surface); color: var(--accent-ai); font-weight: 600; box-shadow: var(--shadow-sm); }
.kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; }
.kpi { border: 1px solid var(--border-subtle); border-radius: 14px; background: var(--glass-bg); -webkit-backdrop-filter: blur(18px) saturate(150%); backdrop-filter: blur(18px) saturate(150%); box-shadow: var(--shadow-glass); padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }
.kpi b { font-family: var(--font-mono); font-size: 22px; line-height: 1.15; color: var(--text-primary); }
.kpi span { font-size: var(--font-size-sm); color: var(--text-secondary); }
.panel { border: 1px solid var(--border-subtle); border-radius: 16px; background: var(--glass-bg); -webkit-backdrop-filter: blur(18px) saturate(150%); backdrop-filter: blur(18px) saturate(150%); box-shadow: var(--shadow-glass); padding: 16px 18px; }
.panel-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.panel-head h3 { margin: 0; font-size: var(--font-size-base); }
.panel-head p { margin: 4px 0 0; }
.usage-state { padding: 48px 20px; text-align: center; color: var(--text-tertiary); font-size: var(--font-size-md); }
.pricing-strip { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.pricing-main { display: flex; align-items: baseline; gap: 10px; }
.pricing-label { font-size: var(--font-size-sm); color: var(--text-secondary); }
.pricing-main b { font-family: var(--font-mono); font-size: 22px; color: var(--text-primary); }
.pricing-detail { display: flex; flex-direction: column; gap: 2px; align-items: flex-end; text-align: right; }
.empty-inline { padding: 18px 4px; color: var(--text-tertiary); font-size: var(--font-size-sm); }
.trend { display: flex; align-items: flex-end; gap: 6px; height: 170px; padding: 8px 2px 4px; overflow-x: auto; }
.trend-col { flex: 1; min-width: 36px; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 6px; }
.trend-bar { width: 100%; max-width: 24px; min-height: 2px; border-radius: 4px 4px 0 0; background: color-mix(in srgb, var(--accent-ai) 74%, transparent); }
.trend-label { font-family: var(--font-mono); font-size: var(--font-size-xs); color: var(--text-tertiary); white-space: nowrap; }
.two-col { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 16px; }
.model-name { font-size: var(--font-size-sm); font-weight: 600; }
.user-row { display: grid; grid-template-columns: 110px minmax(0, 1fr) 130px; gap: 8px; align-items: center; padding: 8px 4px; border-bottom: 1px solid var(--border-subtle); font-size: var(--font-size-sm); }
.user-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.user-meta { color: var(--text-tertiary); font-size: var(--font-size-xs); }
.user-bar { height: 6px; border-radius: 999px; background: var(--bg-elevated); overflow: hidden; }
.user-bar i { display: block; height: 100%; border-radius: 999px; background: color-mix(in srgb, var(--accent-ai) 74%, transparent); }
.link { color: var(--accent-ai); font-size: var(--font-size-sm); }
@media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } .two-col { grid-template-columns: 1fr; } }
@media (max-width: 700px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .trend { height: 140px; } .trend-label { font-size: 11px; } }
@media (max-width: 700px) { .pricing-detail { align-items: flex-start; text-align: left; } }
</style>
