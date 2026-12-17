<template>
  <div ref="pageRef" class="aa-page">
    <header class="aa-head">
      <div><div class="aa-eyebrow">{{ ownerMode ? '团队管理' : '管理后台' }}</div><h1 v-if="!inAppShell">{{ ownerMode ? '团队审计' : '审计日志' }}</h1><p>{{ ownerMode ? '查看业务与成员治理动作；不显示 IP、平台配置、提示词与灰度记录。' : '查找操作记录，核对操作人、对象与变更明细。' }}</p></div>
      <span class="aa-readonly">只读记录</span>
    </header>

    <p v-if="!authorized" class="aa-notice" role="alert">{{ ownerMode ? '团队审计仅供团队负责人与管理员查看。' : '审计日志仅供管理员查看。' }}</p>
    <template v-else>
      <section v-if="!ownerMode" class="aa-enforcement" aria-label="角色收紧灰度状态">
        <header>
          <div>
            <strong>角色收紧模式：{{ enforcementModeLabel }}</strong>
            <p>audit 模式记录影响面；enforce 按 UTC 日与路由聚合拒绝次数，不逐条写业务审计。</p>
          </div>
          <n-button attr-type="button" :loading="enforcementLoading" @click="loadEnforcement">刷新灰度统计</n-button>
        </header>
        <p v-if="enforcementError" class="aa-form-error" role="alert">{{ enforcementError }}</p>
        <template v-else-if="enforcement">
          <div class="aa-enforcement-totals">
            <span>audit would-deny <strong>{{ enforcement.audit.total }}</strong></span>
            <span>enforce 拒绝 <strong>{{ enforcement.enforce.total }}</strong></span>
            <span v-if="enforcement.audit.truncated || enforcement.enforce.truncated">统计已截断，仅展示最近样本</span>
          </div>
          <div class="aa-enforcement-grid">
            <div>
              <h3>audit 影响面（Top 8）</h3>
              <p v-if="!enforcement.audit.by_route.length" class="aa-secondary">暂无 would-deny 记录。</p>
              <ul v-else>
                <li v-for="item in enforcement.audit.by_route.slice(0, 8)" :key="item.method + item.route_template + item.actor_role">
                  <code>{{ item.method }} {{ item.route_template }}</code>
                  <span>{{ item.actor_role }} → {{ item.required_role }} · {{ item.count }}</span>
                </li>
              </ul>
            </div>
            <div>
              <h3>enforce 拒绝聚合（最近 8 组）</h3>
              <p v-if="!enforcement.enforce.counters.length" class="aa-secondary">暂无 enforce 拒绝计数。</p>
              <ul v-else>
                <li v-for="item in enforcement.enforce.counters.slice(0, 8)" :key="item.day + item.method + item.route_template + item.actor_role">
                  <code>{{ item.method }} {{ item.route_template }}</code>
                  <span>{{ item.day }} · {{ item.actor_role }} → {{ item.required_role }} · {{ item.count }}</span>
                </li>
              </ul>
            </div>
          </div>
        </template>
      </section>
      <form class="aa-filters" aria-label="审计日志筛选" @submit.prevent="submitQuery">
        <div class="aa-section-head"><h2>筛选记录</h2><span>所有条件点击查询后生效</span></div>
        <div class="aa-filter-grid">
          <div class="aa-field" role="group" aria-labelledby="aa-date-label">
            <span id="aa-date-label" class="aa-label">发生日期</span>
            <n-date-picker v-model:value="draft.range" type="daterange" clearable
              start-placeholder="开始日期" end-placeholder="结束日期" />
          </div>
          <div class="aa-field">
            <label id="aa-action-label">操作类型</label>
            <n-select v-model:value="draft.action" :options="actionOptions" filterable tag clearable
              :input-props="{ 'aria-label': '操作类型' }" aria-labelledby="aa-action-label"
              placeholder="全部操作，可输入动作标识" />
          </div>
          <div class="aa-field">
            <label for="aa-target-id">对象 ID</label>
            <n-input v-model:value="draft.targetId" :input-props="{ id: 'aa-target-id' }" clearable
              :maxlength="64" placeholder="输入完整或部分 ID" />
          </div>
        </div>
        <div class="aa-filter-footer">
          <div class="aa-quick-dates" aria-label="日期快捷选择">
            <span>快捷日期</span>
            <n-button v-for="shortcut in shortcuts" :key="shortcut.days" quaternary
              attr-type="button" @click="draft.range = auditQuickRange(shortcut.days)">{{ shortcut.label }}</n-button>
          </div>
          <div class="aa-filter-actions">
            <n-button attr-type="button" @click="resetFilters">重置</n-button>
            <n-button class="aa-query-button" type="primary" attr-type="submit" :loading="queryInFlight" :disabled="queryInFlight">查询</n-button>
          </div>
        </div>
        <p v-if="draftChanged" class="aa-draft-note" role="status">筛选条件已修改，点击查询后生效。</p>
        <p v-if="formError" class="aa-form-error" role="alert">{{ formError }}</p>
        <div v-if="actionsError" class="aa-actions-error" role="status">
          <span>{{ actionsError }}{{ actionItems.length ? '暂用上次目录；' : '' }}也可输入动作标识精确查询。</span>
          <n-button attr-type="button" :loading="actionsLoading" :disabled="actionsLoading" @click="loadActions">重试操作目录</n-button>
        </div>
      </form>

      <section class="aa-results" aria-labelledby="aa-result-title" :aria-busy="loading">
        <header class="aa-result-head">
          <div><h2 id="aa-result-title">操作记录 <span class="aa-total">{{ snapshot ? '共 ' + snapshot.total + ' 条' : '数量待读取' }}</span></h2>
            <p class="aa-applied">当前结果：{{ snapshot ? auditFilterText(snapshot.filters) : '尚无成功查询结果' }}</p>
          </div>
          <n-button attr-type="button" :disabled="loading" @click="refreshPage">刷新当前页</n-button>
        </header>
        <div class="aa-result-meta">
          <span>最新记录在前 · 时间按 {{ timezone }} 显示</span>
          <span v-if="snapshot">读取于 {{ auditTime(snapshot.readAt).full }}</span>
        </div>
        <div v-if="loading" class="aa-notice" role="status">
          正在查询：{{ auditFilterText(submitted) }} · 第 {{ requestedPage }} 页。
          <span v-if="snapshot">下方仍为上次成功结果。</span>
        </div>
        <div v-if="error" class="aa-error" role="alert">
          <div><strong>{{ error }}</strong><p>本次查询：{{ auditFilterText(submitted) }} · 第 {{ requestedPage }} 页。</p><p v-if="snapshot">保留上次成功结果（{{ auditFilterText(snapshot.filters) }} · 第 {{ snapshot.page }} 页），未切换到本次查询。</p></div>
          <n-button attr-type="button" @click="retryQuery">重试本次查询</n-button>
        </div>

        <template v-if="snapshot?.items.length">
          <div ref="tableScroll" class="aa-table-scroll" tabindex="0" role="region" aria-label="审计日志表格，可横向滚动">
            <table class="aa-table">
              <thead><tr><th scope="col">发生时间</th><th scope="col">操作人</th><th scope="col">操作</th><th scope="col">操作对象</th><th v-if="!ownerMode" scope="col">来源 IP</th><th scope="col">明细</th></tr></thead>
              <tbody>
                <tr v-for="row in snapshot.items" :key="row.id" :data-audit-id="row.id">
                  <td class="aa-time"><span>{{ auditTime(row.at || row.ts).date }}</span><span class="aa-secondary">{{ auditTime(row.at || row.ts).time }}</span></td>
                  <td class="aa-actor"><span :title="row.actor_id || undefined">{{ auditActor(row) }}</span></td>
                  <td class="aa-action"><strong>{{ auditActionLabel(row.action) }}</strong><code v-if="auditActionLabel(row.action) !== row.action" class="aa-secondary">{{ row.action }}</code></td>
                  <td class="aa-target"><span>{{ auditTargetLabel(auditTarget(row).type) }}</span><code class="aa-secondary" :title="auditTarget(row).id || undefined">{{ auditTarget(row).id ? auditShortId(auditTarget(row).id!) : '未记录 ID' }}</code></td>
                  <td v-if="!ownerMode" class="aa-ip"><code>{{ row.ip || '未记录' }}</code></td>
                  <td><n-button text class="aa-detail-button" :aria-label="'查看日志 #' + row.id + ' 详情'" @click="openDetails(row)">查看详情</n-button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <div ref="cardScroll" class="aa-card-scroll" tabindex="0" role="region" aria-label="审计日志记录，可上下滚动">
            <ol class="aa-log-cards">
              <li v-for="row in snapshot.items" :key="row.id" :data-audit-id="row.id">
                <div class="aa-card-head"><strong>{{ auditActionLabel(row.action) }}</strong><span>#{{ row.id }}</span></div>
                <code v-if="auditActionLabel(row.action) !== row.action" class="aa-secondary aa-card-code">{{ row.action }}</code>
                <dl>
                  <div><dt>时间</dt><dd>{{ auditTime(row.at || row.ts).full }}</dd></div>
                  <div><dt>操作人</dt><dd>{{ auditActor(row) }}</dd></div>
                  <div><dt>对象</dt><dd>{{ auditTargetLabel(auditTarget(row).type) }}<code class="aa-secondary">{{ auditTarget(row).id ? auditShortId(auditTarget(row).id!) : '未记录 ID' }}</code></dd></div>
                  <div v-if="!ownerMode"><dt>来源 IP</dt><dd><code>{{ row.ip || '未记录' }}</code></dd></div>
                </dl>
                <n-button class="aa-card-details" :aria-label="'查看日志 #' + row.id + ' 详情'" @click="openDetails(row)">查看详情</n-button>
              </li>
            </ol>
          </div>
        </template>
        <div v-else-if="snapshot && !loading && !error" class="aa-empty">
          <h3>{{ snapshot.total === 0 ? '没有匹配的操作记录' : '当前页没有记录' }}</h3>
          <p>{{ snapshot.total === 0 ? '可以调整日期、操作类型或对象 ID 后重新查询。' : '结果数量可能发生变化，请返回第一页或刷新。' }}</p>
          <n-button @click="snapshot.total === 0 ? resetFilters() : loadPage(snapshot.filters, 1)">{{ snapshot.total === 0 ? '清除筛选' : '返回第一页' }}</n-button>
        </div>
        <div v-else-if="!snapshot" class="aa-empty"><p>{{ loading ? '正在读取审计日志…' : '尚未取得日志，请重试查询。' }}</p></div>

        <footer v-if="snapshot" class="aa-pagination" aria-label="审计日志分页">
          <div><span class="aa-page-range">{{ pageRange }}</span><span>每页 {{ AUDIT_PAGE_SIZE }} 条 · {{ pagePosition }}</span></div>
          <div class="aa-page-buttons"><n-button :disabled="loading || snapshot.page <= 1" @click="loadPage(snapshot.filters, snapshot.page - 1)">上一页</n-button><n-button :disabled="loading || snapshot.page >= pageCount" @click="loadPage(snapshot.filters, snapshot.page + 1)">下一页</n-button></div>
        </footer>
      </section>
      <AuditLogDetailsDrawer :show="detailShow" :entry="selection?.entry || null" :read-at="selection?.readAt || ''"
        :timezone="timezone" :stale="!!selection && selection.epoch !== snapshotEpoch"
        :uncertain="loading || !!error" @update:show="detailShow = $event" />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { adminConsole, ownerConsole, type AuditActionOption, type AuditEntry, type AuditQuery } from '../api/adminConsole'
import type { RoleEnforcementReport } from '../api/types'
import { ApiError } from '../api/http'
import AuditLogDetailsDrawer from '../components/drawers/AuditLogDetailsDrawer.vue'
import { useAuthStore } from '../stores/auth'
import { auditActionLabel } from '../utils/auditActions'
import { AUDIT_PAGE_SIZE, auditActionsValid, auditActor, auditEntrySnapshot, auditFilterText,
  auditPageValid, auditQuery, auditQuickRange, auditShortId, auditTarget, auditTargetLabel,
  auditTime, emptyAuditFilters, normalizeAuditFilters, type AuditFilters } from '../utils/adminAudit'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const props = withDefaults(defineProps<{ mode?: 'admin' | 'owner' }>(), { mode: 'admin' })
const ownerMode = computed(() => props.mode === 'owner')
const { inAppShell } = useTopbar(() => (ownerMode.value ? '团队审计' : '审计日志'))
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.aa-filters, .aa-results')

/** 成功快照与表单草稿分离，分页/刷新不读取尚未提交的筛选值。 */
interface AuditSnapshot { items: AuditEntry[]; total: number; filters: AuditFilters; page: number; readAt: string }
/** 详情采用独立打开快照与代数，同一毫秒刷新也不会混成当前列表。 */
interface AuditSelection { entry: AuditEntry; readAt: string; epoch: number }

const auth = useAuthStore()
const identity = computed(() => auth.user ? [auth.user.id, auth.user.role, auth.user.disabled].join('|') : '')
const authorized = computed(() => Boolean(
  auth.user && auth.user.disabled === false
  && (ownerMode.value
    ? auth.user.role === 'owner' || auth.user.role === 'admin'
    : auth.user.role === 'admin'),
))
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || '浏览器本地时区'
const draft = reactive<AuditFilters>(emptyAuditFilters())
const submitted = ref<AuditFilters>(emptyAuditFilters())
const requestedPage = ref(1)
const snapshot = shallowRef<AuditSnapshot | null>(null)
const snapshotEpoch = ref(0)
const loading = ref(false)
const error = ref('')
const formError = ref('')
const actionItems = ref<AuditActionOption[]>([])
const actionsLoading = ref(false)
const actionsError = ref('')
const enforcement = ref<RoleEnforcementReport | null>(null)
const enforcementLoading = ref(false)
const enforcementError = ref('')
const detailShow = ref(false)
const selection = shallowRef<AuditSelection | null>(null)
const tableScroll = ref<HTMLElement | null>(null)
const cardScroll = ref<HTMLElement | null>(null)
const shortcuts = [{ days: 1, label: '今天' }, { days: 7, label: '近 7 天' }, { days: 30, label: '近 30 天' }]
const actionOptions = computed(() => actionItems.value.map(item => ({
  label: auditActionLabel(item.action) === item.action ? item.action : auditActionLabel(item.action) + ' · ' + item.action,
  value: item.action,
})))
const pageCount = computed(() => Math.max(1, Math.ceil((snapshot.value?.total || 0) / AUDIT_PAGE_SIZE)))
const pagePosition = computed(() => snapshot.value && snapshot.value.page > pageCount.value
  ? '第 ' + snapshot.value.page + ' 页已超出当前结果（共 ' + pageCount.value + ' 页）'
  : '第 ' + (snapshot.value?.page || 1) + ' / ' + pageCount.value + ' 页')
const pageRange = computed(() => {
  if (!snapshot.value?.items.length) return '此页未显示记录'
  const offset = (snapshot.value.page - 1) * AUDIT_PAGE_SIZE
  return '显示第 ' + (offset + 1) + '–' + (offset + snapshot.value.items.length) + ' 条'
})
const draftKey = computed(() => {
  try { return JSON.stringify(normalizeAuditFilters(draft)) } catch { return '__invalid' }
})
const draftChanged = computed(() => draftKey.value !== JSON.stringify(submitted.value))
const queryInFlight = computed(() => loading.value && requestedPage.value === 1 && !draftChanged.value)
const enforcementModeLabel = computed(() => {
  const labels = { off: '关闭（off）', audit: '灰度观察（audit）', enforce: '强制拦截（enforce）' }
  return enforcement.value ? labels[enforcement.value.mode] : '读取中'
})
let logEpoch = 0
let actionsEpoch = 0
let enforcementEpoch = 0
let logController: AbortController | null = null
let actionsController: AbortController | null = null
let enforcementController: AbortController | null = null
let activeQuery = ''
let mounted = false
let disposed = false

/** 页码和条件共同单飞；新条件取消旧 GET，但仍用代数和身份防迟到回写。 */
async function loadPage(filters: AuditFilters, page: number): Promise<void> {
  if (!authorized.value || disposed) return
  let normalized: AuditFilters
  let params: AuditQuery
  try { normalized = normalizeAuditFilters(filters); params = auditQuery(normalized, page) }
  catch (err) { formError.value = err instanceof Error ? err.message : '请检查筛选条件。'; return }
  const key = JSON.stringify({ filters: normalized, page })
  if (loading.value && activeQuery === key) return
  logController?.abort()
  const controller = new AbortController()
  logController = controller
  const epoch = ++logEpoch
  const owner = identity.value
  activeQuery = key
  submitted.value = normalized
  requestedPage.value = page
  loading.value = true
  error.value = ''
  formError.value = ''
  const current = () => !disposed && epoch === logEpoch && owner === identity.value && authorized.value
  try {
    const source = ownerMode.value ? ownerConsole : adminConsole
    const result = await source.audit(params, { signal: controller.signal })
    if (!current() || controller.signal.aborted) return
    if (!auditPageValid(result)) {
      error.value = '日志返回格式异常，请重试。'
      return
    }
    snapshot.value = { items: result.items.map(auditEntrySnapshot), total: result.total, filters: normalized,
      page, readAt: new Date().toISOString() }
    snapshotEpoch.value += 1
  } catch (err) {
    if (!current() || controller.signal.aborted) return
    // 权限拒绝时取消其它在途读取并清除旧数据；其它错误不泄露原文，也不补零。
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) rejectAccess()
    else error.value = '日志读取失败，请重试。'
  } finally {
    if (current()) {
      loading.value = false
      logController = null
      activeQuery = ''
    }
  }
}

/** 操作目录与日志主体各自读取；失败保留旧目录并提供真实重试和原标识输入。 */
async function loadActions(): Promise<void> {
  if (!authorized.value || actionsLoading.value || disposed) return
  const epoch = ++actionsEpoch
  const owner = identity.value
  const controller = new AbortController()
  actionsController = controller
  actionsLoading.value = true
  actionsError.value = ''
  const current = () => !disposed && epoch === actionsEpoch && owner === identity.value && authorized.value
  try {
    const source = ownerMode.value ? ownerConsole : adminConsole
    const items = await source.auditActions({ signal: controller.signal })
    if (!current() || controller.signal.aborted) return
    if (!auditActionsValid(items)) { actionsError.value = '操作目录格式异常。'; return }
    actionItems.value = items
  } catch (err) {
    if (!current() || controller.signal.aborted) return
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) rejectAccess()
    else actionsError.value = '操作目录读取失败。'
  } finally {
    if (current()) { actionsLoading.value = false; actionsController = null }
  }
}

/** 管理端独立读取角色灰度统计；失败保留旧快照并明确提示。 */
async function loadEnforcement(): Promise<void> {
  if (ownerMode.value || !authorized.value || enforcementLoading.value || disposed) return
  const epoch = ++enforcementEpoch
  const owner = identity.value
  const controller = new AbortController()
  enforcementController?.abort()
  enforcementController = controller
  enforcementLoading.value = true
  enforcementError.value = ''
  const current = () => !disposed && epoch === enforcementEpoch && owner === identity.value && authorized.value
  try {
    const result = await adminConsole.roleEnforcement({ signal: controller.signal })
    if (!current() || controller.signal.aborted) return
    if (!result || typeof result !== 'object' || !result.audit || !result.enforce
      || !Array.isArray(result.audit.by_route) || !Array.isArray(result.enforce.counters)) {
      enforcementError.value = '角色灰度统计返回格式异常，请重试。'
      return
    }
    enforcement.value = result
  } catch (err) {
    if (!current() || controller.signal.aborted) return
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) rejectAccess()
    else enforcementError.value = '角色灰度统计读取失败，请重试。'
  } finally {
    if (current()) {
      enforcementLoading.value = false
      enforcementController = null
    }
  }
}

/** 表单错误不取消在途有效查询，未提交草稿不能标作成功条件。 */
function submitQuery(): void {
  void loadPage(draft, 1)
}

/** 重置全部日期/操作/对象，明确发起默认查询，不在当前页做本地过滤。 */
function resetFilters(): void {
  Object.assign(draft, emptyAuditFilters())
  submitQuery()
}

/** 刷新当前成功页；无成功快照时重试最近提交条件，不偷用新草稿。 */
function refreshPage(): void {
  if (loading.value) return
  void loadPage(snapshot.value?.filters || submitted.value, snapshot.value?.page || requestedPage.value)
}

/** 失败重试固定本次条件和页码，草稿另行修改仍须点击查询。 */
function retryQuery(): void {
  void loadPage(submitted.value, requestedPage.value)
}

/** 展示副本再次深复制，列表刷新、分页、目录变化不修改打开的详情。 */
function openDetails(entry: AuditEntry): void {
  if (!snapshot.value || !authorized.value) return
  selection.value = { entry: auditEntrySnapshot(entry), readAt: snapshot.value.readAt, epoch: snapshotEpoch.value }
  detailShow.value = true
}

/** 身份/角色/停用变化同步撤销请求和旧数据；同身份资料刷新不丢筛选。 */
function invalidate(): void {
  logEpoch += 1
  actionsEpoch += 1
  enforcementEpoch += 1
  logController?.abort()
  actionsController?.abort()
  enforcementController?.abort()
  logController = null
  actionsController = null
  enforcementController = null
  loading.value = false
  actionsLoading.value = false
  enforcementLoading.value = false
  activeQuery = ''
  snapshot.value = null
  actionItems.value = []
  enforcement.value = null
  selection.value = null
  detailShow.value = false
  error.value = ''
  actionsError.value = ''
  enforcementError.value = ''
  formError.value = ''
  submitted.value = emptyAuditFilters()
  Object.assign(draft, emptyAuditFilters())
  requestedPage.value = 1
  snapshotEpoch.value += 1
}

/** 即使本地身份未刷新，服务端 401/403 也不能继续展示旧日志或接受迟到结果。 */
function rejectAccess(): void {
  invalidate()
  error.value = ownerMode.value
    ? '无权读取团队审计，历史记录已隐藏。请重新登录或刷新页面。'
    : '无权读取审计日志，历史记录已隐藏。请重新登录或刷新页面。'
}

/** 换页/新筛选从首条开始阅读，同页刷新保留位置；失败不能移动旧快照。 */
watch(snapshot, (current, previous) => {
  if (!current || previous && current.page === previous.page
    && JSON.stringify(current.filters) === JSON.stringify(previous.filters)) return
  if (tableScroll.value) tableScroll.value.scrollTop = 0
  if (cardScroll.value) cardScroll.value.scrollTop = 0
}, { flush: 'post' })

watch(identity, () => {
  invalidate()
  if (mounted && authorized.value) {
    void loadActions()
    void loadPage(emptyAuditFilters(), 1)
    if (!ownerMode.value) void loadEnforcement()
  }
}, { flush: 'sync' })
onMounted(() => {
  mounted = true
  if (authorized.value) {
    void loadActions()
    void loadPage(emptyAuditFilters(), 1)
    if (!ownerMode.value) void loadEnforcement()
  }
})
onBeforeUnmount(() => { disposed = true; invalidate() })
</script>

<style scoped src="../styles/views/admin-audit.css"></style>
<style scoped>
.aa-enforcement { display: flex; flex-direction: column; gap: 12px; padding: 16px; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-card); }
.aa-enforcement header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.aa-enforcement h3 { margin: 0 0 8px; font-size: 16px; }
.aa-enforcement p { margin: 4px 0 0; color: var(--text-secondary); font-size: 14px; line-height: 1.55; }
.aa-enforcement-totals { display: flex; gap: 18px; flex-wrap: wrap; font-size: 15px; color: var(--text-secondary); }
.aa-enforcement-totals strong { color: var(--text-primary); font-family: var(--font-mono); font-size: 18px; }
.aa-enforcement-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.aa-enforcement-grid ul { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 8px; }
.aa-enforcement-grid li { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.aa-enforcement-grid code { overflow-wrap: anywhere; font-size: 13px; }
.aa-enforcement-grid span { font-size: 13px; color: var(--text-tertiary); }
@media (max-width: 760px) { .aa-enforcement-grid { grid-template-columns: 1fr; } }
</style>
