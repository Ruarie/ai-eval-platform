<template>
  <div ref="pageRef" class="quality-page">
    <header class="page-head">
      <div>
        <h1 v-if="!inAppShell">用例质量看板</h1>
        <p class="page-sub">查看生成产出、入库情况与历史评审，找到需要跟进的运行。</p>
      </div>
      <div class="page-actions">
        <div class="range-switch" role="group" aria-label="统计时间范围">
          <button v-for="option in rangeOptions" :key="option.value" class="range-btn"
            :class="{ active: days === option.value }" :aria-pressed="days === option.value"
            @click="changeRange(option.value)">
            {{ option.label }}
          </button>
        </div>
        <button class="btn btn-secondary refresh-btn" :disabled="loading" @click="load">
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
    </header>

    <div class="scope-row">
      <p class="scope-note"><span class="scope-badge">全员生成任务</span>智能体 / API 发起；不含用例页直接生成、导入和手工新建。</p>
      <details class="scope-details">
        <summary>指标口径说明</summary>
        <div class="scope-body">
          <p>仅聚合用例生成任务（Task）及其关联集合，最多最近 1000 次运行；不统计需求数量或逐条候选来源。</p>
          <p>任务成功占比 = 成功任务 / 全部样本任务。排队、执行、待确认和取消均在分母内，不能据此给模型质量评级。</p>
          <p>入库/生成比 = 关联集合确认量 / 任务生成量，可能含人工增补，不是逐条 AI 采纳率；零分母不显示百分比，超过 100% 不裁剪。</p>
          <p>AI 分取每个关联集合最近一次历史评审，未核对当前修订；另计当前状态为已通过的集合，含直接入库。两者均不代表已执行测试或业务正确。</p>
          <p>按任务创建日（UTC 日界）归组，确认量为关联集合当前累计值，不是当天实际入库活动。最近记录筛选只作用本次返回的最多 50 条。</p>
        </div>
      </details>
    </div>

    <div v-if="loading && !data" class="panel empty-state" role="status">正在汇总质量数据…</div>
    <div v-if="error" class="notice notice-error" role="alert">
      <div>
        <strong>最近 {{ days }} 天的数据加载失败</strong>
        <p>{{ error }}<span v-if="data">；下方保留最近 {{ data.days }} 天的旧快照。</span></p>
      </div>
      <button class="btn btn-secondary" :disabled="loading" @click="load">重试</button>
    </div>

    <template v-if="data">
      <div v-if="loading" class="notice notice-loading" role="status">
        正在{{ days === data.days ? '刷新' : `加载最近 ${days} 天` }}，下方暂显示最近 {{ data.days }} 天的快照。
      </div>
      <div class="snapshot-meta">
        <span>当前快照 · 最近 {{ data.days }} 天 · {{ formatCount(data.total_runs) }} 次样本运行</span>
        <span>更新时间 {{ formatTime(data.generated_at) }}</span>
      </div>

      <div v-if="!data.total_runs" class="panel empty-state">
        <div class="empty-mark" aria-hidden="true">—</div>
        <h2>当前时间范围内没有用例生成任务</h2>
        <p>可切换时间范围，或到智能体发起用例生成。用例页直接生成不会计入此看板。</p>
        <div class="empty-actions">
          <router-link to="/agent" class="btn btn-primary">前往智能体</router-link>
          <router-link :to="taskRecordLocation()" class="btn btn-secondary">查看生成记录</router-link>
        </div>
      </div>

      <div v-else class="quality-content" :aria-busy="loading">
        <!-- 聚合上限提示始终可见，不把截断样本的比率当成时间窗全量。 -->
        <aside v-if="data.truncated" class="notice notice-warning" role="note">
          <div>
            <strong>当前指标为截断样本</strong>
            <p>时间窗内共 {{ formatCount(data.matched_runs) }} 次运行，超过聚合上限 {{ formatCount(data.sample_limit) }} 次；
              以下仅覆盖最近 {{ formatCount(data.total_runs) }} 次，比例分母不是全量。</p>
          </div>
        </aside>

        <section class="kpi-grid" aria-label="生成与入库概览">
          <div class="metric-card metric-primary" data-metric="runs">
            <div class="metric-label">生成运行<span class="metric-unit">次</span></div>
            <div class="metric-value">{{ formatCount(data.total_runs) }}</div>
            <div class="metric-hint">{{ formatCount(data.succeeded_runs) }} 成功 · {{ formatCount(data.failed_runs) }} 失败</div>
          </div>
          <div class="metric-card" data-metric="generated">
            <div class="metric-label">生成用例<span class="metric-unit">条</span></div>
            <div class="metric-value">{{ formatCount(data.total_generated) }}</div>
            <div class="metric-hint">任务已记录的生成数量</div>
          </div>
          <div class="metric-card" data-metric="confirmed">
            <div class="metric-label">确认入库<span class="metric-unit">条</span></div>
            <div class="metric-value">{{ formatCount(data.total_confirmed) }}</div>
            <div class="metric-hint">关联用例集的累计确认量</div>
          </div>
          <div class="metric-card" data-metric="adoption">
            <div class="metric-label">入库/生成比</div>
            <div class="metric-value">{{ formatMetricPercent(data.adoption_rate, data.total_generated) }}</div>
            <div class="metric-hint">{{ data.total_generated ? '可能含人工增补，非逐条采纳率' : '没有生成量，无法计算比值' }}</div>
          </div>
        </section>

        <div class="trend-review-grid">
          <section class="panel trend-panel">
            <div class="panel-head">
              <div><h2>生成与确认趋势</h2><p class="panel-note">两种数量独立展示，共用同一尺度。</p></div>
              <div class="trend-legend"><span><i class="legend-generated"></i>生成</span><span><i class="legend-confirmed"></i>确认</span></div>
            </div>
            <div v-if="!visibleSeries.length" class="empty-inline">当前范围没有每日数据。</div>
            <template v-else>
              <div v-if="!hasSeries" class="trend-empty">尚无生成或确认数量；每日运行数可在下方选日查看。</div>
              <div class="trend-chart">
                <div class="trend-axis" aria-hidden="true"><span>{{ formatCount(trendMaximum) }}</span><span>{{ formatCount(trendMaximum / 2) }}</span><span>0</span></div>
                <div ref="trendScroll" class="trend-scroll" role="group" aria-label="每日生成与确认趋势，左右方向键切换日期">
                  <div class="trend-days">
                    <button v-for="(point, index) in visibleSeries" :key="point.day" class="trend-day"
                      :class="{ selected: selectedDay === point.day }" :data-trend-day="point.day"
                      :tabindex="selectedDay === point.day ? 0 : -1" :aria-pressed="selectedDay === point.day"
                      :aria-label="pointDescription(point)" :title="pointDescription(point)"
                      @focus="selectedDay = point.day" @click="selectedDay = point.day" @keydown="handleTrendKeydown($event, index)">
                      <span class="trend-bars" aria-hidden="true">
                        <i class="trend-bar bar-generated" :style="{ height: metricBarHeight(point.generated, trendMaximum) }"></i>
                        <i class="trend-bar bar-confirmed" :style="{ height: metricBarHeight(point.confirmed, trendMaximum) }"></i>
                      </span>
                      <span class="trend-date" :class="{ 'date-visible': showDayLabel(index) }" aria-hidden="true">{{ point.day.slice(5) }}</span>
                    </button>
                  </div>
                </div>
              </div>
              <div v-if="selectedPoint" class="trend-selection" role="status" aria-live="polite">
                <strong>{{ selectedPoint.day }}</strong>
                <span>{{ formatCount(selectedPoint.runs) }} 次运行</span>
                <span>生成 <b>{{ formatCount(selectedPoint.generated) }}</b> 条</span>
                <span>确认 <b>{{ formatCount(selectedPoint.confirmed) }}</b> 条</span>
              </div>
              <p class="panel-note trend-help">完整 {{ visibleSeries.length }} 天，可左右滚动或用方向键选日。按任务创建日（UTC）归组，确认不是当天入库活动。</p>
            </template>
          </section>

          <section class="panel review-panel">
            <div class="panel-head"><h2>历史评审参考</h2><span class="reference-badge">非当前版本门禁</span></div>
            <div class="review-score" data-metric="ai-score">
              <div class="metric-label">历史 AI 平均分</div>
              <div class="review-score-value">{{ formatMetricScore(data.avg_ai_score) }}<span v-if="data.avg_ai_score != null"> / 100</span></div>
              <p class="panel-note">{{ formatCount(data.ai_scored_runs) }} 个关联用例集有评分</p>
            </div>
            <div class="human-review"><span>当前状态为已通过的集合</span><strong>{{ formatCount(data.review_approved) }}</strong></div>
            <p class="review-note">AI 分取每个集合最近一次历史评审，未核对当前修订。已通过状态含直接入库，不能用于推断人工评审通过数或独立复核率。</p>
          </section>
        </div>

        <div class="two-col">
          <section class="panel model-panel">
            <div class="panel-head"><div><h2>按模型 / 协议档</h2><p class="panel-note">按运行量排序，非模型质量排名；分数为历史参考。</p></div></div>
            <div v-if="!data.by_model.length" class="empty-inline">没有记录到模型信息。</div>
            <div v-else class="table-scroll" tabindex="0" role="region" aria-label="模型归因表，可横向滚动">
              <table class="ds-table model-table">
                <thead><tr><th scope="col">模型 / 协议档</th><th scope="col" class="number-cell">运行</th><th scope="col" class="number-cell">生成</th><th scope="col" class="number-cell">确认</th><th scope="col" class="number-cell">入库/生成比</th><th scope="col" class="number-cell">历史 AI 分</th></tr></thead>
                <tbody>
                  <tr v-for="model in data.by_model" :key="`${model.profile_id}-${model.model_name}`">
                    <td><div class="model-name">{{ model.model_name || '未记录' }}</div><div class="row-meta model-profile">{{ model.profile_id || '未记录协议档' }}</div></td>
                    <td class="number-cell">{{ formatCount(model.runs) }}</td>
                    <td class="number-cell">{{ formatCount(model.generated) }}</td>
                    <td class="number-cell">{{ formatCount(model.confirmed) }}</td>
                    <td class="number-cell">{{ formatMetricPercent(model.adoption_rate, model.generated) }}</td>
                    <td class="number-cell">{{ formatMetricScore(model.avg_ai_score) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section class="panel distribution-panel">
            <div class="panel-head"><h2>状态与模块分布</h2></div>
            <div class="success-summary" data-metric="success">
              <span>任务成功占比</span><strong>{{ formatMetricPercent(data.success_rate, data.total_runs) }}</strong>
              <p class="panel-note">{{ formatCount(data.succeeded_runs) }} 成功 / {{ formatCount(data.total_runs) }} 全部样本；含排队、执行和待确认。</p>
            </div>
            <div class="status-list">
              <div v-for="item in data.by_status" :key="item.status" class="status-row">
                <span><i class="status-dot" :class="casegenStatusTone(item.status)" aria-hidden="true"></i>{{ casegenStatusLabel(item.status) }}</span>
                <strong>{{ formatCount(item.count) }}</strong>
              </div>
              <div v-if="!data.by_status.length" class="empty-inline">暂无状态数据。</div>
            </div>
            <div class="module-section">
              <div class="module-heading"><h3>模块用例数</h3><span class="row-meta">Top {{ data.modules.length }} · 最多 20 个</span></div>
              <p class="panel-note">关联集合当前条数，不代表需求覆盖率。</p>
              <div v-if="data.modules.length" class="module-list" tabindex="0" role="region" aria-label="模块分布，可上下滚动">
                <div v-for="item in data.modules" :key="item.module" class="module-row">
                  <span class="module-name">{{ item.module }}</span>
                  <span class="module-bar" aria-hidden="true"><i :style="{ width: metricBarHeight(item.case_count, moduleMaximum) }"></i></span>
                  <span class="module-count">{{ formatCount(item.case_count) }}</span>
                </div>
              </div>
              <div v-else class="empty-inline">暂无用例模块数据。</div>
            </div>
          </section>
        </div>

        <section class="panel records-panel">
          <div class="panel-head">
            <div><h2>最近生成运行</h2><p class="panel-note">点击运行查看记录，已关联的用例集可继续查看与审核。</p></div>
            <router-link :to="taskRecordLocation()" class="btn btn-secondary">全部生成记录</router-link>
          </div>
          <div class="record-filters">
            <label class="search-field"><span class="visually-hidden">搜索最近运行</span><input v-model="recordQuery" class="input" type="search" placeholder="搜索名称、任务 ID 或模型"></label>
            <label class="status-field"><span class="visually-hidden">最近运行状态</span><select v-model="recordStatus" class="select">
              <option value="">全部状态</option><option v-for="option in recordStatusOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
            </select></label>
            <button v-if="recordQuery || recordStatus" class="btn btn-ghost" @click="clearRecordFilters">清除筛选</button>
            <span class="record-count">显示 {{ filteredRuns.length }} / {{ data.recent.length }} 条</span>
          </div>
          <p class="panel-note filter-scope">仅筛选本次返回的最近 {{ data.recent.length }} 条（最多 50 条），不影响上方汇总。查看完整记录请使用「全部生成记录」。</p>
          <div v-if="!data.recent.length" class="empty-inline">暂无运行明细。</div>
          <div v-else-if="!filteredRuns.length" class="empty-state records-empty"><p>没有匹配的最近运行</p><button class="btn btn-secondary" @click="clearRecordFilters">清除筛选条件</button></div>
          <div v-else class="table-scroll records-scroll" tabindex="0" role="region" aria-label="最近生成运行表，可横向滚动">
            <table class="ds-table records-table">
              <thead><tr><th scope="col">生成运行 / 时间</th><th scope="col">状态</th><th scope="col" class="number-cell">生成 / 上限</th><th scope="col" class="number-cell">确认</th><th scope="col" class="number-cell">入库/生成比</th><th scope="col" class="number-cell">历史 AI 分</th><th scope="col">模型 / 耗时</th><th scope="col">用例集</th></tr></thead>
              <tbody>
                <tr v-for="run in filteredRuns" :key="run.task_id" :data-run-id="run.task_id">
                  <td>
                    <router-link :to="taskRecordLocation(run.task_id)" class="run-link" :title="`查看运行 ${run.task_id}`">{{ run.name || '生成运行' }}</router-link>
                    <div class="row-meta run-id" :title="run.task_id">{{ shortTaskId(run.task_id) }}</div>
                    <div class="row-meta">{{ formatTime(run.created_at) }}</div>
                  </td>
                  <td><span class="status-pill" :class="casegenStatusTone(run.status)">{{ casegenStatusLabel(run.status) }}</span><div v-if="run.error_code" class="row-meta error-code">{{ run.error_code }}</div></td>
                  <td class="number-cell">{{ formatCount(run.generated_count) }} / {{ run.target_count ? formatCount(run.target_count) : '—' }}</td>
                  <td class="number-cell">{{ formatCount(run.confirmed_count) }}</td>
                  <td class="number-cell">{{ formatMetricPercent(run.adoption_rate, run.generated_count) }}</td>
                  <td class="number-cell">{{ formatMetricScore(run.ai_score) }}</td>
                  <td><div class="run-model">{{ run.model_name || '未记录' }}</div><div class="row-meta">{{ formatMetricDuration(run.duration_ms) }}</div></td>
                  <td><router-link v-if="run.case_set_id" :to="{ path: '/cases', query: { set_id: run.case_set_id } }" class="case-link">查看用例</router-link><span v-else class="row-meta">未关联</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

import { api } from '../api/http'
import type { CasegenMetrics, CasegenSeries } from '../api/types'
import { CASEGEN_STATUS_OPTIONS, casegenStatusLabel, casegenStatusTone, casegenTrendMaximum,
  filterCasegenRuns, formatMetricDuration, formatMetricPercent, formatMetricScore, metricBarHeight } from '../utils/casegenMetrics'
import { getErrorMessage } from '../utils/error'
import { formatTimestamp } from '../utils/format'
import { taskRecordLocation } from '../utils/generationRecords'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('用例质量看板')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.metric-card, .panel')

const rangeOptions = [{ value: 7, label: '7 天' }, { value: 30, label: '30 天' }, { value: 90, label: '90 天' }]
const days = ref(30)
const data = ref<CasegenMetrics | null>(null)
const loading = ref(false)
const error = ref('')
const recordQuery = ref('')
const recordStatus = ref('')
const selectedDay = ref('')
const trendScroll = ref<HTMLElement | null>(null)

// 90 天保留完整序列，不静默截成 30 天；零点也能选中查看真实运行数。
const visibleSeries = computed(() => data.value?.series || [])
const hasSeries = computed(() => visibleSeries.value.some(point => point.generated > 0 || point.confirmed > 0))
const trendMaximum = computed(() => casegenTrendMaximum(visibleSeries.value))
const selectedPoint = computed(() => visibleSeries.value.find(point => point.day === selectedDay.value))
const moduleMaximum = computed(() => Math.max(1, ...(data.value?.modules || []).map(item => item.case_count)))
const filteredRuns = computed(() => filterCasegenRuns(data.value?.recent || [], recordQuery.value, recordStatus.value))
// 历史未知状态也保留筛选入口，不擅自重新分类。
const recordStatusOptions = computed(() => [...CASEGEN_STATUS_OPTIONS,
  ...[...new Set((data.value?.recent || []).map(run => run.status))]
    .filter(status => !CASEGEN_STATUS_OPTIONS.some(option => option.value === status))
    .map(value => ({ value, label: casegenStatusLabel(value) })),
])

/** 数量与坐标使用同一格式；缺失的截断元信息保留占位，不假设为零。 */
const formatCount = (value?: number | null): string => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 1 })
/** 时间戳沿用公共展示，缺失或不可解析的值不伪造。 */
const formatTime = (value?: string | null): string => formatTimestamp(value)
/** 短 ID 仅用于展示，跳转与提示仍保留完整 ID。 */
const shortTaskId = (value: string): string => value.length > 18 ? `${value.slice(0, 18)}…` : value

// 连续切时间窗只采纳最后请求；同区间刷新在 Vue 禁用按钮前也保持单飞。
let loadRequestId = 0
let activeRequestDays: number | null = null
async function load(): Promise<void> {
  const requestedDays = days.value
  if (loading.value && activeRequestDays === requestedDays) return
  const requestId = ++loadRequestId
  activeRequestDays = requestedDays
  loading.value = true
  error.value = ''
  try {
    const result = await api.metrics.casegen(requestedDays)
    if (requestId !== loadRequestId) return
    const changedRange = !data.value || data.value.days !== result.days
    data.value = result
    if (!result.series.some(point => point.day === selectedDay.value)) selectedDay.value = result.series[result.series.length - 1]?.day || ''
    await nextTick()
    if (requestId !== loadRequestId) return
    // 只在首次或新区间展示时定位最新日期，不抢焦点或重置手动刷新前的滚动位置。
    if (changedRange && trendScroll.value) trendScroll.value.scrollLeft = trendScroll.value.scrollWidth
  } catch (err: unknown) {
    if (requestId !== loadRequestId) return
    error.value = getErrorMessage(err, '加载质量数据失败')
  } finally {
    if (requestId === loadRequestId) {
      loading.value = false
      activeRequestDays = null
    }
  }
}

/** 相同时间窗不重复请求；其它选项允许连续点击以支持最后请求优先。 */
function changeRange(value: number): void {
  if (days.value === value) return
  days.value = value
  void load()
}

/** 筛选只影响最近记录，不触发 API、模型或上方统计变更。 */
function clearRecordFilters(): void {
  recordQuery.value = ''
  recordStatus.value = ''
}

/** 坐标日期适量标注，手机仍保留标签；每个日期可通过键盘和详细数值访问。 */
function showDayLabel(index: number): boolean {
  return index === visibleSeries.value.length - 1 || index % Math.ceil(visibleSeries.value.length / 6) === 0
}

/** 两根柱的完整事实同时供鼠标提示和无障碍名称使用。 */
function pointDescription(point: CasegenSeries): string {
  return `${point.day}（UTC 任务创建日）：${point.runs} 次运行，生成 ${point.generated} 条，确认 ${point.confirmed} 条`
}

/** 趋势使用单个 Tab 入口，方向键/Home/End 浏览全部日期，不接管其它控件按键。 */
async function handleTrendKeydown(event: KeyboardEvent, index: number): Promise<void> {
  const next = event.key === 'ArrowLeft' ? index - 1 : event.key === 'ArrowRight' ? index + 1
    : event.key === 'Home' ? 0 : event.key === 'End' ? visibleSeries.value.length - 1 : null
  if (next == null) return
  event.preventDefault()
  const target = Math.max(0, Math.min(visibleSeries.value.length - 1, next))
  selectedDay.value = visibleSeries.value[target].day
  await nextTick()
  const button = trendScroll.value?.querySelectorAll<HTMLButtonElement>('[data-trend-day]')[target]
  button?.focus({ preventScroll: true })
  button?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

onMounted(load)
// 卸载后迟到成功、错误和 finally 都不能再修改当前组件。
onBeforeUnmount(() => { loadRequestId += 1 })
</script>

<style scoped src="../styles/views/casegen-quality.css"></style>
