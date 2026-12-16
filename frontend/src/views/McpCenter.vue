<template>
  <div v-if="!authorized" class="mc-access" role="alert">MCP 中心仅供管理员查看。</div>
  <div v-else ref="pageRef" class="mc-page">
    <header class="mc-head">
      <div>
        <div class="mc-eyebrow">管理后台 · 工具与连接</div>
        <h1 v-if="!inAppShell">MCP 中心</h1>
        <p>查看平台登记的工具、通道检查和调用观察，定位智能体能力边界。</p>
      </div>
      <div class="mc-actions">
        <n-button :loading="catalogLoading" :disabled="catalogLoading" @click="loadCatalog">刷新目录</n-button>
        <n-button type="primary" :loading="checking" :disabled="checking" @click="runCheck">健康检查</n-button>
      </div>
    </header>

    <div class="mc-boundary">
      <span class="mc-badge tone-neutral">只读观察</span>
      <p>目录登记不等于当前会话授权，也不等于工具执行成功。检查不会生成用例、图片或视频。</p>
      <router-link to="/admin/profiles?tab=mcp">媒体 MCP 配置</router-link>
    </div>

    <section class="mc-overview" aria-label="工具目录概览" :aria-busy="catalogLoading">
      <article class="mc-stat mc-stat-primary"><span>目录工具总数</span><strong>{{ mcpNumber(catalog?.total) }}</strong><p>来自本次全量目录</p></article>
      <article v-for="channel in MCP_CHANNELS" :key="channel.key" class="mc-stat">
        <span>{{ channel.title }}</span><strong>{{ catalog ? mcpNumber(channelCount(channel.key)) : '—' }}</strong>
        <p>{{ channel.key === 'media' ? '已登记工具，不是已连接服务数' : '按目录通道字段计数' }}</p>
      </article>
    </section>

    <section class="mc-section" aria-labelledby="mc-channels-title" :aria-busy="checking">
      <div class="mc-section-head">
        <div><h2 id="mc-channels-title">通道状态</h2><p>注册检查与远程目录发现分别展示，不以绿点代替执行验证。</p></div>
        <span class="mc-snapshot">{{ health ? `检查时间：${healthTime}` : '尚未发起健康检查' }}</span>
      </div>
      <div v-if="checking" class="mc-notice" role="status">
        正在检查注册项与已启用媒体目录…{{ health ? '下方保留上次检查快照。' : '尚无检查结论。' }}
      </div>
      <div v-if="healthError" class="mc-notice tone-error" role="alert">
        <div><strong>本次健康检查未完成</strong><p>{{ healthError }}</p><p>{{ health ? '下方是上次检查快照，不代表本次通过。' : '不能据此判断工具是否可调用。' }}</p></div>
        <n-button :disabled="checking" @click="runCheck">重试健康检查</n-button>
      </div>
      <div class="mc-channels">
        <article v-for="channel in MCP_CHANNELS" :key="channel.key" class="mc-channel-card" :data-channel="channel.key">
          <div class="mc-channel-heading">
            <div><h3>{{ channel.title }}</h3><span class="mc-secondary">{{ channel.subtitle }}</span></div>
            <span class="mc-badge" :class="`tone-${channelState(channel.key).tone}`">{{ channelState(channel.key).label }}</span>
          </div>
          <p class="mc-purpose">{{ channel.purpose }}</p>
          <dl class="mc-channel-numbers">
            <div><dt>目录登记</dt><dd>{{ catalog ? mcpNumber(channelCount(channel.key), ' 个') : '—' }}</dd></div>
            <div><dt>{{ channel.key === 'media' ? '检查发现' : '检查注册项' }}</dt><dd>{{ mcpNumber(channelResult(channel.key)?.tools_count, ' 个') }}</dd></div>
            <div><dt>检查耗时</dt><dd>{{ mcpNumber(channelResult(channel.key)?.latency_ms, ' ms') }}</dd></div>
          </dl>
          <p class="mc-evidence">{{ channel.evidence }}</p>
          <p v-if="channel.key === 'media' && channelState('media').tone === 'error'" class="mc-channel-advice">请核对媒体设置和服务日志；页面无法区分连接失败与目录不完整。</p>
          <button class="mc-link-button" :disabled="!catalog" @click="showChannel(channel.key)">只看{{ channel.title }}{{ channel.key === 'native' ? '' : '工具' }}</button>
        </article>
      </div>
      <p v-if="health" class="mc-check-summary"><strong>{{ healthSummary }}</strong> · 总检查耗时 {{ mcpNumber(health.total_latency_ms, ' ms') }}。结果仅为上述检查范围的快照。</p>
    </section>

    <section class="mc-section" aria-labelledby="mc-tools-title" :aria-busy="catalogLoading">
      <div class="mc-section-head">
        <div><h2 id="mc-tools-title" ref="toolsHeading" tabindex="-1">工具清单</h2><p>先按用途搜索，再查看输入输出契约与权限声明；这里不能执行工具。</p></div>
        <span class="mc-snapshot">{{ catalogAt ? `目录读取：${formatTimestamp(catalogAt)}` : '尚未取得目录' }}</span>
      </div>
      <div v-if="catalogLoading" class="mc-notice" role="status">{{ catalog ? '正在刷新，保留上次目录快照和筛选条件。' : '正在读取全量工具目录…' }}</div>
      <div v-if="catalogError" class="mc-notice tone-error" role="alert">
        <div><strong>本次目录读取失败</strong><p>{{ catalogError }}</p><p v-if="catalog">下方为上次目录快照，不是本次结果。</p></div>
        <n-button :disabled="catalogLoading" @click="loadCatalog">重试目录</n-button>
      </div>
      <template v-if="catalog">
        <p v-if="catalog.total !== catalog.items.length" class="mc-notice tone-warning">接口报告 {{ mcpNumber(catalog.total) }} 个工具，本次返回 {{ catalog.items.length }} 条；以下只统计和筛选已返回条目。</p>
        <div class="mc-filters">
          <label class="mc-search"><span>搜索工具</span><input v-model="keyword" type="search" aria-label="搜索工具" placeholder="工具名、说明或服务标识" maxlength="300"></label>
          <label><span>工具通道</span><select v-model="channelFilter" aria-label="工具通道"><option value="">全部通道</option><option v-for="option in channelOptions" :key="option.key" :value="option.key">{{ option.title }}（{{ option.count }}）</option></select></label>
          <label><span>权限标识</span><select v-model="permissionFilter" aria-label="权限标识"><option value="">全部权限</option><option v-for="option in permissionOptions" :key="option" :value="option">{{ mcpPermissionLabel(option === '__unknown' ? undefined : option) }}</option></select></label>
          <label><span>登记状态</span><select v-model="registrationFilter" aria-label="登记状态"><option value="">全部状态</option><option value="enabled">已登记</option><option value="disabled">已禁用</option><option value="unknown">未标注</option></select></label>
        </div>
        <div class="mc-filter-summary" aria-live="polite"><span>显示 {{ filteredTools.length }} / {{ catalog.items.length }} 条已返回工具 · 筛选不改变检查结果与调用统计</span><button v-if="hasFilters" class="mc-link-button" @click="clearFilters">清除筛选</button></div>
        <div v-if="!catalog.items.length" class="mc-empty"><h3>本次目录没有登记工具</h3><p>这是目录返回的空清单，不是健康或执行成功结论。请核对部署注册配置后刷新。</p></div>
        <div v-else-if="!filteredTools.length" class="mc-empty"><h3>没有匹配的工具</h3><p>可清除筛选或换一个关键词；不会新增或删除工具。</p><n-button @click="clearFilters">清除筛选</n-button></div>
        <template v-else>
          <div class="mc-list-columns" aria-hidden="true"><span>工具与用途</span><span>通道</span><span>权限与风险</span><span>登记 / 超时</span><span>MCP 调用观察</span><span>详情</span></div>
          <ul class="mc-tool-list" aria-label="已登记工具">
            <li v-for="tool in filteredTools" :key="tool.name" class="mc-tool-row" :data-tool="tool.name">
              <div class="mc-tool-info"><div class="mc-tool-heading"><span class="mc-tool-icon"><ToolIcon :name="tool.short_name || tool.name" :size="22" /></span><h3>{{ tool.display_name || tool.name }}</h3></div><code class="mc-tool-id">{{ tool.name }}</code><p class="mc-description">{{ tool.desc || '接口未返回工具说明' }}</p></div>
              <div class="mc-tool-field"><span class="mc-field-label">通道</span><span>{{ mcpChannelLabel(mcpToolChannel(tool)) }}</span><code class="mc-server-id">{{ tool.server_id || '未标注服务' }}</code></div>
              <div class="mc-tool-field"><span class="mc-field-label">权限与风险</span><span class="mc-badge tone-neutral">{{ mcpPermissionLabel(tool.permission) }}</span><span>{{ mcpRiskLabel(tool.risk_level) }}</span><span class="mc-secondary">{{ mcpConfirmationLabel(tool.requires_confirmation) }}</span></div>
              <div class="mc-tool-field"><span class="mc-field-label">登记 / 超时</span><span class="mc-badge" :class="tool.enabled === false ? 'tone-warning' : 'tone-neutral'">{{ mcpRegistrationLabel(tool.enabled) }}</span><span>{{ mcpNumber(tool.timeout_s, ' s') }}</span></div>
              <div class="mc-tool-field mc-tool-observation"><span class="mc-field-label">MCP 调用观察</span><span>{{ toolObservation(tool) }}</span><span v-if="metricFor(tool)" class="mc-secondary">{{ mcpNumber(metricFor(tool)?.failure) }} 次失败</span></div>
              <div class="mc-tool-action"><n-button :aria-label="`查看${tool.display_name || tool.name}的工具契约`" @click="openTool(tool)">契约详情</n-button></div>
            </li>
          </ul>
        </template>
      </template>
    </section>

    <section class="mc-section" aria-labelledby="mc-observation-title" :aria-busy="metricsLoading">
      <div class="mc-section-head"><div><h2 id="mc-observation-title">MCP 调用观察</h2><p>复用 MCP Host 记录，不把登记数量或检查结果当作使用量。</p></div><n-button :disabled="metricsLoading" :loading="metricsLoading" @click="loadMetrics">刷新调用观察</n-button></div>
      <p class="mc-observation-scope">仅当前 API 进程内的 MCP Host 快照，不含原生工具；重启清空，多副本不合并。没有记录不代表未接入智能体，也不能用于判断模型或用例质量。</p>
      <div v-if="metricsLoading" class="mc-notice" role="status">{{ metrics ? '正在刷新，保留上次调用快照。' : '正在读取调用观察…' }}</div>
      <div v-if="metricsError" class="mc-notice tone-error" role="alert"><div><strong>本次调用观察读取失败</strong><p>{{ metricsError }}</p><p>{{ metrics ? '下方为上次调用快照。' : '统计保持未知，不按零次展示。' }}</p></div><n-button :disabled="metricsLoading" @click="loadMetrics">重试调用观察</n-button></div>
      <div class="mc-observation-stats"><div><span>记录调用</span><strong>{{ mcpNumber(metrics?.summary.total_calls) }}</strong></div><div><span>记录失败</span><strong>{{ mcpNumber(metrics?.summary.total_failures) }}</strong></div><div><span>记录超时</span><strong>{{ mcpNumber(metrics?.summary.total_timeouts) }}</strong></div></div>
      <template v-if="metrics">
        <p class="mc-snapshot">快照读取：{{ formatTimestamp(metricsAt) }}{{ metricsError || metricsLoading ? ' · 上次快照' : '' }}</p>
        <div v-if="metrics.circuits.length" class="mc-circuits">
          <div v-for="circuit in metrics.circuits" :key="circuit.server_id" class="mc-circuit"><code>{{ circuit.server_id }}</code><span class="mc-badge" :class="circuit.state === 'open' ? 'tone-error' : 'tone-neutral'">{{ circuit.state === 'open' ? '快照中已熔断' : circuit.state === 'closed' ? '快照中未熔断' : '未标注状态' }}</span><span>连续基础设施失败 {{ mcpNumber(circuit.consecutive_failures) }} / 阈值 {{ mcpNumber(circuit.failure_threshold) }}</span><span>服务端冷却规则 {{ mcpNumber(circuit.cooldown_s, ' s') }}，刷新后核对当前状态</span></div>
        </div>
        <p v-else class="mc-secondary">本进程暂无已观测服务器状态。</p>
        <div v-if="metrics.tools.length" class="mc-metrics-scroll" tabindex="0" role="region" aria-label="MCP Host 调用快照表">
          <table class="mc-metrics-table"><thead><tr><th>记录工具 ID</th><th>调用</th><th>失败</th><th>超时</th><th>平均耗时</th><th>最近错误码</th></tr></thead><tbody><tr v-for="metric in metrics.tools" :key="metric.tool_id"><td><code>{{ metric.tool_id }}</code></td><td>{{ mcpNumber(metric.total) }}</td><td>{{ mcpNumber(metric.failure) }}</td><td>{{ mcpNumber(metric.timeout) }}</td><td>{{ metric.total > 0 ? mcpNumber(metric.avg_latency_ms, ' ms') : '—' }}</td><td>{{ metric.last_error_code || '未记录' }}</td></tr></tbody></table>
        </div>
        <p v-else class="mc-secondary">本进程暂无 MCP 调用记录。实际回合的工具调用请在智能体历史轨迹中核对。</p>
      </template>
    </section>

    <details class="mc-help"><summary>如何判断工具是否真的用到了智能体里？</summary><div><p>目录只列平台默认注册项，不是某一会话的完整工具清单。运行时还会按专家、主/子运行、能力开关和权限档位裁剪或补充工具。</p><p>原生工具直接走原生执行边界；内部 MCP 走受控任务桥；媒体 MCP 启用后才通过固定私网服务注入。是否实际调用，应以具体回合的历史轨迹和结果为准。</p><p>浏览器不能登记任意第三方 MCP 地址或执行业务工具。媒体模型与密钥只在现有设置页维护，检查通过不自动启用或授权工具。</p><router-link to="/agent" target="_blank" rel="noopener noreferrer">打开智能体查看历史轨迹</router-link></div></details>

    <McpToolDetailsDrawer v-model:show="detailOpen" :tool="selectedTool" :catalog-at="selectedCatalogAt" :stale="selectedCatalogRevision !== catalogRevision" :catalog-uncertain="!!catalogError || catalogLoading" :metrics="metrics" :metrics-at="metricsAt" :metrics-stale="!!metricsError || metricsLoading" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../api/http'
import type { McpChannelStatus, McpHealthCheckResponse, McpMetricsResponse, McpTool } from '../api/types'
import ToolIcon from '../components/agent/loop/ToolIcon.vue'
import McpToolDetailsDrawer from '../components/drawers/McpToolDetailsDrawer.vue'
import { useAuthStore } from '../stores/auth'
import { getErrorMessage } from '../utils/error'
import { formatTimestamp } from '../utils/format'
import { MCP_CHANNELS, filterMcpTools, mcpCatalogValid, mcpChannelLabel, mcpChannelState, mcpConfirmationLabel,
  mcpHealthValid, mcpMetricsValid, mcpNumber, mcpPermissionLabel, mcpRegistrationLabel, mcpRiskLabel,
  mcpToolChannel, mcpToolMetric, mcpUnixTimestamp,
  type McpChannelKey } from '../utils/mcpCenter'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('MCP 中心')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.mc-stat, .mc-section')

/** 全量目录与健康/观察分开保存，避免不同时间的数量互相覆盖。 */
interface CatalogSnapshot { items: McpTool[]; total: number }
const auth = useAuthStore()
const authorized = computed(() => auth.user?.role === 'admin' && !auth.user.disabled)
const catalog = ref<CatalogSnapshot | null>(null)
const health = ref<McpHealthCheckResponse | null>(null)
const metrics = ref<McpMetricsResponse | null>(null)
const catalogAt = ref('')
const metricsAt = ref('')
const catalogLoading = ref(false)
const checking = ref(false)
const metricsLoading = ref(false)
const catalogError = ref('')
const healthError = ref('')
const metricsError = ref('')
const keyword = ref('')
const channelFilter = ref('')
const permissionFilter = ref('')
const registrationFilter = ref('')
const toolsHeading = ref<HTMLElement | null>(null)
const detailOpen = ref(false)
const selectedTool = ref<McpTool | null>(null)
const selectedCatalogAt = ref('')
// 目录代数独立于显示时间，同一毫秒连续刷新也会标记打开时的旧契约。
const catalogRevision = ref(0)
const selectedCatalogRevision = ref(0)

// 同一读操作在按钮禁用渲染前也保持单飞；卸载/账号变更让旧请求失效。
let alive = true
let catalogRequest = 0
let healthRequest = 0
let metricsRequest = 0

/** 只按实际目录分组计数，未知项不会被塞入已有通道。 */
const channelCount = (key: McpChannelKey): number => catalog.value?.items.filter(tool => mcpToolChannel(tool) === key).length || 0
const channelOptions = computed(() => [...MCP_CHANNELS.map(channel => ({ key: channel.key, title: channel.title, count: channelCount(channel.key) })),
  ...(channelCount('unknown') ? [{ key: 'unknown' as const, title: '未识别通道', count: channelCount('unknown') }] : []),
])
const permissionOptions = computed(() => [...new Set((catalog.value?.items || []).map(tool => tool.permission || '__unknown'))])
const filteredTools = computed(() => filterMcpTools(catalog.value?.items || [], keyword.value, channelFilter.value, permissionFilter.value, registrationFilter.value))
const hasFilters = computed(() => !!(keyword.value || channelFilter.value || permissionFilter.value || registrationFilter.value))
/** 缺失时间不使用当前时间冒充服务端检查时间。 */
const healthTime = computed(() => {
  const timestamp = mcpUnixTimestamp(health.value?.timestamp)
  return timestamp ? formatTimestamp(timestamp) : '未返回有效检查时间'
})
/** 每个通道只消费自己的结构结果；未返回的结果保持未知。 */
function channelResult(key: McpChannelKey): McpChannelStatus | undefined {
  return health.value?.channels[key === 'native' ? 'native' : key === 'internal' ? 'internal_mcp' : 'external_gateway']
}
const channelState = (key: McpChannelKey) => mcpChannelState(key, channelResult(key))
const healthSummary = computed(() => {
  const states = MCP_CHANNELS.map(channel => channelState(channel.key))
  if (states.some(state => state.tone === 'error')) return '部分注册或目录检查异常'
  if (health.value?.ok !== true || states.some(state => state.tone === 'warning' || state.label === '尚无检查结果')) return '检查响应不完整或不一致，尚不能确认'
  return channelState('media').label === '未启用' ? '注册检查通过，媒体未启用' : '注册与媒体目录发现检查通过'
})
const metricFor = (tool: McpTool) => mcpToolMetric(tool, metrics.value)

/** 原生统计不在 Host 口径；无记录与未读取分别展示，不据此判定未接线。 */
function toolObservation(tool: McpTool): string {
  if (mcpToolChannel(tool) === 'native') return '不在 MCP 口径'
  if (!metrics.value) return '尚无观察快照'
  const metric = metricFor(tool)
  return metric ? `${mcpNumber(metric.total)} 次记录` : '本进程暂无记录'
}

/** 无效响应是读取失败，不能把错误结构当成正常空目录。 */
async function loadCatalog(): Promise<void> {
  if (!alive || !authorized.value || catalogLoading.value) return
  const request = ++catalogRequest
  catalogLoading.value = true
  catalogError.value = ''
  try {
    const result = await api.mcp.tools({ strict: true })
    if (!alive || request !== catalogRequest || !authorized.value) return
    if (!mcpCatalogValid(result)) throw new Error('工具目录返回格式异常，请重试或核对服务版本')
    catalog.value = result
    catalogAt.value = new Date().toISOString()
    catalogRevision.value++
  } catch (error: unknown) {
    if (alive && request === catalogRequest && authorized.value) catalogError.value = getErrorMessage(error, '加载工具目录失败')
  } finally {
    if (alive && request === catalogRequest) catalogLoading.value = false
  }
}

/** 健康检查由用户显式发起；与刷新目录/观察互不触发，不调用业务工具。 */
async function runCheck(): Promise<void> {
  if (!alive || !authorized.value || checking.value) return
  const request = ++healthRequest
  checking.value = true
  healthError.value = ''
  try {
    const result = await api.mcp.healthCheck()
    if (!alive || request !== healthRequest || !authorized.value) return
    if (!mcpHealthValid(result)) throw new Error('检查返回格式异常，尚不能确认通道状态')
    health.value = result
  } catch (error: unknown) {
    if (alive && request === healthRequest && authorized.value) healthError.value = getErrorMessage(error, '健康检查失败')
  } finally {
    if (alive && request === healthRequest) checking.value = false
  }
}

/** 调用快照独立刷新，缺数据/故障时不伪造零次或覆盖其它区域。 */
async function loadMetrics(): Promise<void> {
  if (!alive || !authorized.value || metricsLoading.value) return
  const request = ++metricsRequest
  metricsLoading.value = true
  metricsError.value = ''
  try {
    const result = await api.mcp.metrics()
    if (!alive || request !== metricsRequest || !authorized.value) return
    if (!mcpMetricsValid(result)) throw new Error('调用观察返回格式异常，请重试')
    metrics.value = result
    metricsAt.value = new Date().toISOString()
  } catch (error: unknown) {
    if (alive && request === metricsRequest && authorized.value) metricsError.value = getErrorMessage(error, '调用观察读取失败')
  } finally {
    if (alive && request === metricsRequest) metricsLoading.value = false
  }
}

/** 筛选不丢失目录或已打开详情；通道入口把键盘焦点带到工具标题。 */
async function showChannel(key: McpChannelKey): Promise<void> {
  channelFilter.value = key
  await nextTick()
  toolsHeading.value?.focus({ preventScroll: true })
  toolsHeading.value?.scrollIntoView({ block: 'start' })
}
/** 清除的只是本地条件，目录、检查和观察快照均保持不变。 */
function clearFilters(): void {
  keyword.value = ''; channelFilter.value = ''; permissionFilter.value = ''; registrationFilter.value = ''
}
/** 详情固定打开时的契约快照，刷新不会静默改写正在审阅的内容。 */
function openTool(tool: McpTool): void {
  // 工具来自 JSON 接口，深复制契约以防目录刷新或源对象修改影响正在阅读的详情。
  selectedTool.value = JSON.parse(JSON.stringify(tool)) as McpTool
  selectedCatalogAt.value = catalogAt.value
  selectedCatalogRevision.value = catalogRevision.value
  detailOpen.value = true
}

// 管理端路由守卫之外再保护组件：失去管理员身份立即清空快照并丢弃在途结果。
watch([() => auth.user?.id, () => auth.user?.role, () => auth.user?.disabled], () => {
  catalogRequest++; healthRequest++; metricsRequest++
  catalogLoading.value = false; checking.value = false; metricsLoading.value = false
  catalog.value = null; health.value = null; metrics.value = null
  catalogAt.value = ''; metricsAt.value = ''; selectedTool.value = null; selectedCatalogAt.value = ''; detailOpen.value = false
  catalogRevision.value = 0; selectedCatalogRevision.value = 0
  catalogError.value = ''; healthError.value = ''; metricsError.value = ''
  clearFilters()
  if (authorized.value) { void loadCatalog(); void loadMetrics() }
}, { immediate: true, flush: 'sync' })
onBeforeUnmount(() => { alive = false; catalogRequest++; healthRequest++; metricsRequest++ })
</script>

<style scoped src="../styles/views/mcp-center.css"></style>
