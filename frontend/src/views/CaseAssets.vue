<template>
  <div ref="pageRef" class="asset-page">
    <header class="page-head">
      <div>
        <h1 v-if="!inAppShell">用例资产库</h1>
        <p>查找已确认用例的资产快照，查看来源、维护标签或寻找相似候选。</p>
      </div>
      <div class="page-actions">
        <router-link class="btn btn-secondary" to="/cases">返回用例工作台</router-link>
        <button class="btn btn-secondary" :disabled="loading || statsLoading" @click="refresh">刷新</button>
      </div>
    </header>

    <aside class="scope-note">
      <span class="scope-label">资产快照</span>
      <span>用例集确认入库时生成；标签只作用于资产，查重不会自动合并或修改用例。</span>
    </aside>

    <section class="summary" aria-label="资产库概览">
      <div class="summary-card"><span>资产总数</span><strong>{{ stats?.total ?? '—' }}</strong><small>全部未撤回资产</small></div>
      <div class="summary-card"><span>来源用例集</span><strong>{{ stats?.source_sets ?? '—' }}</strong><small>有来源 ID 的集合</small></div>
      <div class="summary-card"><span>模块分布</span><strong>{{ stats ? `${stats.modules.length} 项` : '—' }}</strong><small>接口仅返回前 15 个模块</small></div>
      <div class="summary-card"><span>标签分布</span><strong>{{ stats ? `${stats.tags.length} 项` : '—' }}</strong><small>接口仅返回前 30 个标签</small></div>
    </section>
    <div v-if="statsError" class="notice" role="alert">
      <span>概览读取失败，{{ stats ? '显示上一次统计。' : '统计暂不可用。' }} {{ statsError }}</span>
      <button class="btn btn-secondary" :disabled="statsLoading" @click="refreshStats">重试概览</button>
    </div>

    <section class="panel search-panel" aria-label="检索用例资产">
      <div class="section-head">
        <div><h2>资产检索</h2><p>筛选由服务端执行；填写条件后点击查询。</p></div>
        <div class="page-actions">
          <button class="btn btn-secondary" @click="openSimilar()">文本查重</button>
          <button v-if="canWriteAssets" class="btn btn-secondary" :disabled="backfilling" @click="backfill">{{ backfilling ? '回填中…' : '回填历史用例' }}</button>
        </div>
      </div>
      <form class="filter-grid" @submit.prevent="applyFilters">
        <label class="field field-search"><span>关键词</span><input v-model="filters.q" maxlength="200" placeholder="用例描述、测试点、步骤或预期" /></label>
        <label class="field"><span>模块</span><input v-model="filters.module" list="asset-module-options" maxlength="80" placeholder="精确匹配" /></label>
        <datalist id="asset-module-options"><option v-for="item in stats?.modules || []" :key="item.module" :value="item.module" /></datalist>
        <label class="field"><span>测试策略</span><input v-model="filters.strategy" list="asset-strategies" maxlength="20" placeholder="全部策略" /></label>
        <datalist id="asset-strategies"><option v-for="strategy in strategies" :key="strategy" :value="strategy" /></datalist>
        <label class="field"><span>用例分类</span><input v-model="filters.priority" list="asset-classifications" maxlength="8" placeholder="例如 HX" /></label>
        <datalist id="asset-classifications"><option v-for="value in classifications" :key="value" :value="value" /></datalist>
        <label class="field"><span>标签</span><input v-model="filters.tag" maxlength="20" placeholder="精确匹配" /></label>
        <div class="filter-actions"><button class="btn btn-primary" type="submit">查询</button><button class="btn btn-secondary" type="button" @click="resetFilters">重置</button></div>
      </form>
      <p class="filter-hint">模块建议仅含统计返回的前 15 项；仍可输入完整模块名。历史分类可按原值输入。</p>
    </section>

    <section class="panel results-panel" aria-label="资产列表">
      <div class="section-head result-heading">
        <div><h2>资产列表</h2><p>{{ resultSummary }}</p></div>
        <span v-if="hasAppliedFilters" class="filter-badge">已应用筛选</span>
      </div>
      <div v-if="loading" class="asset-state" role="status">正在读取资产…</div>
      <div v-else-if="error" class="asset-state" role="alert"><p>{{ error }}</p><button class="btn btn-secondary" @click="load">重试</button></div>
      <div v-else-if="!assets.length" class="asset-state">
        <strong>{{ hasAppliedFilters ? '没有匹配的用例资产' : '暂无用例资产' }}</strong>
        <p>{{ hasAppliedFilters ? '可调整筛选条件后重新查询。' : '确认用例集入库后会自动生成资产，也可回填历史确认用例。' }}</p>
      </div>
      <template v-else>
        <div class="table-wrap" tabindex="0" aria-label="用例资产表格，可横向滚动">
          <table class="ds-table asset-table">
            <thead><tr><th>用例描述 / 测试点</th><th>模块 / 子模块</th><th>用例分类</th><th>测试策略</th><th>标签</th><th>来源用例集</th><th>更新时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="asset in assets" :key="asset.id">
                <td class="case-cell"><strong>{{ asset.name || '—' }}</strong><span>{{ asset.feature_point || '未填写测试点' }}</span></td>
                <td>{{ asset.module || '—' }}<span v-if="asset.submodule" class="subline">{{ asset.submodule }}</span></td>
                <td><span class="classification">{{ asset.priority || '—' }}</span></td>
                <td>{{ asset.strategy || '—' }}</td>
                <td><span v-for="tag in asset.tags" :key="tag" class="asset-tag">{{ tag }}</span><span v-if="!asset.tags.length">—</span></td>
                <td>
                  <router-link v-if="asset.source_case_set_id" :to="sourceLocation(asset.source_case_set_id)" class="link">{{ asset.source_set_name || asset.source_case_set_id }}</router-link>
                  <span v-else>来源不可用</span>
                </td>
                <td>{{ formatTime(asset.updated_at || asset.created_at) }}</td>
                <td><button class="text-button" :disabled="tagSaving" :aria-label="`查看资产详情：${asset.name}`" @click="openDetail(asset)">查看详情</button></td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div v-if="!error && !loading && total > 0" class="asset-pager">
        <span>第 {{ Math.floor(offset / limit) + 1 }} / {{ Math.max(1, Math.ceil(total / limit)) }} 页 · 共 {{ total }} 条</span>
        <div class="page-actions"><button class="btn btn-secondary" :disabled="offset === 0" @click="changePage(-1)">上一页</button><button class="btn btn-secondary" :disabled="offset + limit >= total" @click="changePage(1)">下一页</button></div>
      </div>
    </section>

    <n-drawer :show="detailOpen" width="min(760px, 96vw)" @update:show="requestDetailVisibility">
      <n-drawer-content title="用例资产详情" closable>
        <template v-if="selected">
          <div class="detail-intro"><span class="scope-label">确认时快照</span><h2>{{ selected.name || '—' }}</h2><p>来源版本 {{ selected.source_version ?? '—' }} · 更新于 {{ formatTime(selected.updated_at || selected.created_at) }}</p></div>
          <dl class="asset-kv">
            <dt>模块</dt><dd>{{ selected.module || '—' }}</dd>
            <dt>子模块</dt><dd>{{ selected.submodule || '—' }}</dd>
            <dt>测试点描述</dt><dd>{{ selected.feature_point || '—' }}</dd>
            <dt>用例描述</dt><dd>{{ selected.name || '—' }}</dd>
            <dt>用例分类</dt><dd>{{ selected.priority || '—' }}</dd>
            <dt>测试策略</dt><dd>{{ selected.strategy || '—' }}</dd>
            <dt>前提条件</dt><dd class="pre-wrap">{{ selected.precondition || '—' }}</dd>
            <dt>操作步骤</dt><dd class="pre-wrap">{{ selected.steps || '—' }}</dd>
            <dt>预期结果</dt><dd class="pre-wrap">{{ selected.expected || '—' }}</dd>
            <dt>来源用例集</dt><dd><router-link v-if="selected.source_case_set_id" :to="sourceLocation(selected.source_case_set_id)" target="_blank" rel="noopener" class="link">{{ selected.source_set_name || selected.source_case_set_id }} ↗</router-link><span v-else>来源不可用</span></dd>
          </dl>
          <div v-if="canWriteAssets" class="tag-editor">
            <div class="section-head"><div><h3>资产标签</h3><p>最多 10 个，每个最多 20 字。保存会整体替换标签，可能覆盖其他成员同时修改的内容。</p></div></div>
            <n-dynamic-tags v-model:value="tagsDraft" :max="10" :disabled="tagSaving" :input-props="{ placeholder: '输入标签（回车添加）', maxlength: 20 }">
              <template #trigger="{ activate, disabled }"><button class="btn btn-secondary" :disabled="disabled" @click="activate">添加标签</button></template>
            </n-dynamic-tags>
            <div class="detail-actions"><span v-if="tagsDirty">有未保存的标签</span><button class="btn btn-secondary" :disabled="tagSaving || !tagsDirty" @click="saveTags">{{ tagSaving ? '保存中…' : '保存标签' }}</button></div>
            <p v-if="tagError" class="inline-error" role="alert">{{ tagError }}</p>
          </div>
          <div v-else class="tag-editor">
            <div class="section-head"><div><h3>资产标签</h3><p>仅团队负责人或管理员可维护标签；当前为只读视图。</p></div></div>
            <p><span v-for="tag in selected.tags" :key="tag" class="asset-tag">{{ tag }}</span><span v-if="!selected.tags.length">暂无标签</span></p>
          </div>
          <div class="detail-actions"><button class="btn btn-secondary" @click="openSimilar(selected)">用这条查重</button><button class="btn btn-secondary" @click="copyAsset">复制用例文本</button></div>
        </template>
      </n-drawer-content>
    </n-drawer>

    <n-drawer :show="similarOpen" width="min(760px, 96vw)" @update:show="setSimilarOpen">
      <n-drawer-content title="文本查重" closable>
        <div class="scope-note">仅对最近 500 条资产做文本相似度提示，不代表业务重复，也不会自动合并。</div>
        <form class="similar-form" @submit.prevent="runSimilar">
          <label class="field"><span>用例描述（必填）</span><input v-model="similarForm.name" maxlength="300" /></label>
          <label class="field"><span>操作步骤</span><textarea v-model="similarForm.steps" rows="3" /></label>
          <label class="field"><span>预期结果</span><textarea v-model="similarForm.expected" rows="3" /></label>
          <div class="detail-actions"><button class="btn btn-primary" :disabled="similarLoading || !similarForm.name.trim()" type="submit">{{ similarLoading ? '匹配中…' : '查找相似用例' }}</button></div>
        </form>
        <div v-if="similarLoading" class="asset-state" role="status">正在计算相似度…</div>
        <div v-else-if="similarError" class="asset-state" role="alert">{{ similarError }}</div>
        <div v-else-if="similarResults.length" class="similar-results">
          <p>以下是上次提交条件的候选，请人工核对用例内容。</p>
          <div v-for="item in similarResults" :key="item.id" class="similar-item"><div><strong>{{ item.name }}</strong><span>{{ item.module || '未分模块' }} · 分类 {{ item.priority || '—' }} · {{ item.source_set_name || item.source_case_set_id || '来源不可用' }}</span></div><b>{{ Math.round(item.score * 100) }}%</b></div>
        </div>
        <div v-else class="asset-state">{{ similarSearched ? '没有找到相似候选。' : '输入用例描述后开始查找。' }}</div>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { api, ApiError } from '../api/http'
import type { CaseAsset, CaseAssetSimilarItem, CaseAssetStats } from '../api/types'
import { copyText } from '../utils/clipboard'
import { getErrorMessage } from '../utils/error'
import { formatTimestamp } from '../utils/format'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'
import { useViewer } from '../composables/useViewer'

const { inAppShell } = useTopbar('用例资产库')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.summary-card, .panel')

type Filters = { q: string; module: string; strategy: string; priority: string; tag: string }
const emptyFilters = (): Filters => ({ q: '', module: '', strategy: '', priority: '', tag: '' })
const message = useMessage()
const dialog = useDialog()
const viewer = useViewer()
/** 灰度 enforce 下资产标签/回填仅 Owner/Admin 可写；检索与查重全员只读。 */
const canWriteAssets = computed(() => !viewer.enforced.value || viewer.isOwnerOrAdmin())
const filters = reactive<Filters>(emptyFilters())
const applied = ref<Filters>(emptyFilters())
const assets = ref<CaseAsset[]>([])
const total = ref(0)
const offset = ref(0)
const limit = 20
const loading = ref(false)
const error = ref('')
const stats = ref<CaseAssetStats | null>(null)
const statsLoading = ref(false)
const statsError = ref('')
const backfilling = ref(false)
const detailOpen = ref(false)
const selected = ref<CaseAsset | null>(null)
const tagsDraft = ref<string[]>([])
const tagSaving = ref(false)
const tagError = ref('')
const similarOpen = ref(false)
const similarLoading = ref(false)
const similarError = ref('')
const similarSearched = ref(false)
const similarResults = ref<CaseAssetSimilarItem[]>([])
const similarForm = reactive({ name: '', expected: '', steps: '' })
const strategies = ['正向', '反向', '边界', '等价类', '状态迁移', '场景', '等价', '状态']
const classifications = ['HX', 'FHX', 'BJ', 'BL', 'YC']
const hasAppliedFilters = computed(() => Object.values(applied.value).some(Boolean))
const tagsDirty = computed(() => JSON.stringify(tagsDraft.value) !== JSON.stringify(selected.value?.tags || []))
const resultSummary = computed(() => error.value ? '列表暂不可用' : loading.value ? '正在读取当前条件' : `共 ${total.value} 条 · 每页 ${limit} 条`)
const sourceLocation = (id: string) => ({ path: '/cases', query: { set_id: id } })
const formatTime = (value?: string | null) => formatTimestamp(value)
let alive = true
let loadEpoch = 0
let statsEpoch = 0
let similarEpoch = 0
let detailEpoch = 0

/** 只撤销本页读取；认证失效时不能继续展示旧资产或概览。 */
function rejectAccess(err: unknown): boolean {
  if (!(err instanceof ApiError) || (err.status !== 401 && err.status !== 403)) return false
  loadEpoch++; statsEpoch++; similarEpoch++; detailEpoch++
  loading.value = false; statsLoading.value = false; similarLoading.value = false
  assets.value = []; total.value = 0; stats.value = null; selected.value = null
  detailOpen.value = false; similarOpen.value = false; similarResults.value = []
  error.value = '当前账号无权读取资产，请重新登录或检查权限。'
  statsError.value = '当前账号无权读取概览。'
  return true
}

/** 页码只使用已提交的筛选快照，避免改动输入框后翻页意外改变条件。 */
async function load(): Promise<void> {
  const epoch = ++loadEpoch
  const params = { ...applied.value, offset: offset.value, limit }
  loading.value = true; error.value = ''
  try {
    const result = await api.caseAssets.list(params)
    if (!alive || epoch !== loadEpoch) return
    if (!Array.isArray(result.items) || !Number.isInteger(result.total) || result.total < 0) throw new Error('资产列表返回格式异常')
    assets.value = result.items; total.value = result.total
  } catch (err) {
    if (!alive || epoch !== loadEpoch) return
    if (!rejectAccess(err)) { assets.value = []; total.value = 0; error.value = getErrorMessage(err, '加载用例资产失败') }
  } finally { if (alive && epoch === loadEpoch) loading.value = false }
}

async function refreshStats(): Promise<void> {
  const epoch = ++statsEpoch
  statsLoading.value = true; statsError.value = ''
  try {
    const result = await api.caseAssets.stats()
    if (!alive || epoch !== statsEpoch) return
    if (!Array.isArray(result.modules) || !Array.isArray(result.tags) || !Number.isInteger(result.total) || !Number.isInteger(result.source_sets)) throw new Error('概览返回格式异常')
    stats.value = result
  } catch (err) {
    if (!alive || epoch !== statsEpoch) return
    if (!rejectAccess(err)) statsError.value = getErrorMessage(err, '概览读取失败')
  } finally { if (alive && epoch === statsEpoch) statsLoading.value = false }
}

function refresh(): void { void load(); void refreshStats() }
function applyFilters(): void { applied.value = Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value.trim()])) as Filters; offset.value = 0; void load() }
function resetFilters(): void { Object.assign(filters, emptyFilters()); applyFilters() }
function changePage(direction: number): void { offset.value = Math.max(0, offset.value + direction * limit); void load() }
function openDetail(asset: CaseAsset): void { detailEpoch++; selected.value = { ...asset, tags: [...asset.tags] }; tagsDraft.value = [...asset.tags]; tagError.value = ''; detailOpen.value = true }

/** 保存期间不关闭；未保存草稿关闭前明确确认。 */
function requestDetailVisibility(show: boolean): void {
  if (show) { detailOpen.value = true; return }
  if (tagSaving.value) { message.warning('标签正在保存，请等待结果。'); return }
  if (!tagsDirty.value) { detailOpen.value = false; detailEpoch++; return }
  dialog.warning({ title: '放弃未保存的标签？', content: '关闭后本次标签修改不会保存。', positiveText: '放弃修改', negativeText: '继续编辑', onPositiveClick: () => { detailOpen.value = false; detailEpoch++ } })
}

async function saveTags(): Promise<void> {
  if (!selected.value || tagSaving.value || !tagsDirty.value) return
  if (!canWriteAssets.value) { message.warning('仅团队负责人或管理员可修改资产标签'); return }
  if (tagsDraft.value.length > 10) { tagError.value = '最多保存 10 个标签。'; return }
  if (tagsDraft.value.some(tag => tag.trim().length > 20)) { tagError.value = '每个标签最多 20 字，请修改后保存。'; return }
  const id = selected.value.id; const epoch = detailEpoch; const tags = [...tagsDraft.value]
  tagSaving.value = true; tagError.value = ''
  try {
    const updated = await api.caseAssets.updateTags(id, tags)
    if (!alive || epoch !== detailEpoch || selected.value?.id !== id) return
    selected.value = { ...updated, tags: [...updated.tags] }; tagsDraft.value = [...updated.tags]
    message.success('标签已保存'); void load(); void refreshStats()
  } catch (err) {
    if (!alive || epoch !== detailEpoch) return
    if (!rejectAccess(err)) tagError.value = `${getErrorMessage(err, '保存失败')}；请先刷新核实结果，再决定是否重试。`
  } finally { if (alive) tagSaving.value = false }
}

function setSimilarOpen(show: boolean): void { similarOpen.value = show; if (!show) { similarEpoch++; similarLoading.value = false } }
function openSimilar(asset?: CaseAsset): void {
  similarEpoch++; similarLoading.value = false; similarError.value = ''; similarSearched.value = false; similarResults.value = []
  Object.assign(similarForm, { name: asset?.name || '', expected: asset?.expected || '', steps: asset?.steps || '' })
  similarOpen.value = true
}
async function runSimilar(): Promise<void> {
  if (!similarForm.name.trim() || similarLoading.value) return
  const epoch = ++similarEpoch
  const payload = { name: similarForm.name.trim(), expected: similarForm.expected, steps: similarForm.steps, limit: 8 }
  similarLoading.value = true; similarError.value = ''; similarResults.value = []; similarSearched.value = false
  try {
    const results = await api.caseAssets.similar(payload)
    if (!alive || epoch !== similarEpoch || !similarOpen.value) return
    if (!Array.isArray(results)) throw new Error('查重结果格式异常')
    similarResults.value = results; similarSearched.value = true
  } catch (err) {
    if (!alive || epoch !== similarEpoch || !similarOpen.value) return
    if (!rejectAccess(err)) similarError.value = getErrorMessage(err, '查重失败')
  } finally { if (alive && epoch === similarEpoch) similarLoading.value = false }
}

function backfill(): void {
  if (!canWriteAssets.value) { message.warning('仅团队负责人或管理员可回填历史用例'); return }
  if (backfilling.value) return
  dialog.warning({ title: '回填历史确认用例', content: '扫描最近 100 个已确认用例集并补齐资产；重复回填不会覆盖已有标签。', positiveText: '开始回填', negativeText: '取消', onPositiveClick: async () => {
    if (backfilling.value) return
    backfilling.value = true
    try { const result = await api.caseAssets.backfill(); if (alive) { message.success(`扫描 ${result.scanned_sets} 个用例集，新增 ${result.created_assets} 条资产`); refresh() } }
    catch (err) { if (alive && !rejectAccess(err)) message.error(`${getErrorMessage(err, '回填失败')}；请先刷新核实结果。`) }
    finally { if (alive) backfilling.value = false }
  } })
}

function copyAsset(): void {
  const item = selected.value
  if (!item) return
  const text = [`模块：${item.module || '—'}`, `子模块：${item.submodule || '—'}`, `测试点描述：${item.feature_point || '—'}`, `用例描述：${item.name || '—'}`, `前提条件：${item.precondition || '—'}`, `操作步骤：\n${item.steps || '—'}`, `预期结果：${item.expected || '—'}`, `用例分类：${item.priority || '—'}`, `测试策略：${item.strategy || '—'}`].join('\n')
  void copyText(text).then(ok => {
    if (!alive) return
    if (ok) message.success('已复制用例文本')
    else message.error('复制失败，请手动选择文本')
  })
}
onMounted(refresh)
onBeforeUnmount(() => { alive = false; loadEpoch++; statsEpoch++; similarEpoch++; detailEpoch++ })
</script>

<style scoped>
.asset-page { display: flex; flex-direction: column; gap: 16px; min-width: 0; font-size: 16px; color: var(--text-primary); }
.page-head, .section-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.page-head h1 { font-size: 24px; margin: 0; }.page-head p, .section-head p, .detail-intro p { margin: 6px 0 0; color: var(--text-secondary); line-height: 1.5; }
.page-actions, .filter-actions, .detail-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.scope-note, .notice { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 16px; background: var(--glass-bg); -webkit-backdrop-filter: blur(16px); backdrop-filter: blur(16px); border: 1px solid var(--border-subtle); border-radius: 14px; line-height: 1.5; }
.notice { justify-content: space-between; }.scope-label, .filter-badge, .classification { display: inline-flex; padding: 2px 10px; border-radius: var(--radius-pill); background: var(--bg-elevated); border: 1px solid var(--border-subtle); font-size: 16px; }
.summary { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }.summary-card { display: flex; flex-direction: column; gap: 5px; padding: 18px; border: 1px solid var(--border-subtle); border-radius: 16px; background: var(--glass-bg); -webkit-backdrop-filter: blur(18px) saturate(150%); backdrop-filter: blur(18px) saturate(150%); box-shadow: var(--shadow-glass); }.summary-card strong { font-family: var(--font-mono); font-size: 24px; }.summary-card small { font-size: 16px; color: var(--text-secondary); }
.panel { background: var(--glass-bg); -webkit-backdrop-filter: blur(18px) saturate(150%); backdrop-filter: blur(18px) saturate(150%); border: 1px solid var(--border-subtle); border-radius: 16px; box-shadow: var(--shadow-glass); padding: 18px; min-width: 0; }.section-head h2, .section-head h3 { margin: 0; font-size: 19px; }.filter-grid { display: grid; grid-template-columns: minmax(190px, 2fr) repeat(4, minmax(120px, 1fr)); gap: 12px; margin-top: 18px; }.field { display: flex; flex-direction: column; gap: 6px; min-width: 0; }.field span { color: var(--text-secondary); }.field input, .field select, .field textarea { width: 100%; min-height: 42px; padding: 8px 12px; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-surface); color: var(--text-primary); font: inherit; }.field textarea { resize: vertical; }.field input:focus-visible, .field select:focus-visible, .field textarea:focus-visible, .text-button:focus-visible { outline: 2px solid var(--accent-ai); outline-offset: 2px; }.filter-actions { grid-column: 1 / -1; }.filter-hint { margin: 12px 0 0; color: var(--text-secondary); line-height: 1.5; }
.result-heading { margin-bottom: 14px; }.table-wrap { overflow-x: auto; max-width: 100%; }.asset-table { min-width: 1040px; width: 100%; }.asset-table th, .asset-table td { font-size: 16px; vertical-align: top; }.asset-table th { white-space: nowrap; }.case-cell { min-width: 220px; max-width: 330px; }.case-cell strong, .case-cell span, .subline { display: block; overflow-wrap: anywhere; }.case-cell span, .subline { margin-top: 5px; color: var(--text-secondary); }.asset-tag { display: inline-block; padding: 2px 9px; margin: 0 4px 4px 0; border-radius: var(--radius-pill); background: var(--bg-elevated); border: 1px solid var(--border-subtle); }.text-button { border: 0; background: none; color: var(--accent-ai); text-decoration: underline; cursor: pointer; font: inherit; white-space: nowrap; }.asset-pager { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 16px; }.asset-state { padding: 36px 12px; text-align: center; color: var(--text-secondary); line-height: 1.6; }.asset-state p { margin: 8px 0 12px; }
.detail-intro { margin-bottom: 20px; }.detail-intro h2 { margin: 10px 0 0; font-size: 21px; overflow-wrap: anywhere; }.asset-kv { display: grid; grid-template-columns: 112px minmax(0, 1fr); gap: 12px; margin: 0; line-height: 1.6; }.asset-kv dt { color: var(--text-secondary); }.asset-kv dd { margin: 0; overflow-wrap: anywhere; }.pre-wrap { white-space: pre-wrap; }.tag-editor { margin: 20px 0; padding: 16px; border: 1px solid var(--border); border-radius: 10px; }.tag-editor :deep(.n-dynamic-tags) { margin-top: 12px; }.detail-actions { justify-content: flex-end; margin-top: 12px; }.detail-actions span { margin-right: auto; color: var(--text-secondary); }.inline-error { color: var(--accent-error); }.similar-form { display: grid; gap: 12px; margin-top: 18px; }.similar-results { display: grid; gap: 8px; }.similar-results p { color: var(--text-secondary); }.similar-item { display: flex; justify-content: space-between; gap: 12px; padding: 12px; border: 1px solid var(--border); border-radius: 8px; }.similar-item div { display: grid; gap: 5px; min-width: 0; overflow-wrap: anywhere; }.similar-item span { color: var(--text-secondary); }
.tag-editor :deep(.n-tag) { font-size: 16px; }
@media (max-width: 1050px) { .summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }.filter-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }.field-search, .filter-actions { grid-column: 1 / -1; } }
@media (max-width: 600px) { .panel { padding: 14px; }.filter-grid { grid-template-columns: 1fr; }.field-search, .filter-actions { grid-column: auto; }.asset-kv { grid-template-columns: 1fr; gap: 4px; }.asset-kv dd { margin-bottom: 8px; }.summary-card { padding: 12px; }.asset-table th:last-child, .asset-table td:last-child { position: sticky; right: 0; z-index: 1; background: var(--bg-main); box-shadow: -2px 0 5px rgba(0, 0, 0, .08); } }
</style>
