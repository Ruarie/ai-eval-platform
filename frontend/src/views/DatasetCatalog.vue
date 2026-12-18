<template>
  <div class="catalog-page">
    <header class="catalog-head">
      <div>
        <h1 v-if="!inAppShell">数据集目录</h1>
        <p>登记来源与固定发布版本，经不同治理成员复核后进入受控导入目录。浏览器只提交 manifest 元数据，不提交下载凭据。</p>
      </div>
      <div class="catalog-actions">
        <n-button :loading="loading" @click="load">刷新目录</n-button>
        <n-button v-if="isGovernance" @click="openImportLookup">导入作业</n-button>
        <n-button type="primary" @click="openEntryModal()">登记来源</n-button>
      </div>
    </header>

    <n-alert v-if="error" type="error" :show-icon="false">
      {{ error }}
      <n-button text type="primary" @click="load">重试</n-button>
    </n-alert>

    <section class="catalog-filters panel" aria-label="目录筛选">
      <input v-model="filters.q" class="input" placeholder="搜索来源名称…" aria-label="搜索来源名称" @keyup.enter="load" />
      <select v-model="filters.entryStatus" class="select" aria-label="来源状态筛选">
        <option value="">全部来源状态</option>
        <option value="draft">草稿</option>
        <option value="active">已启用</option>
        <option value="blocked">已封禁</option>
        <option value="deprecated">已弃用</option>
      </select>
      <select v-model="filters.releaseStatus" class="select" aria-label="发布状态筛选">
        <option value="">全部发布状态</option>
        <option value="draft">草稿</option>
        <option value="reviewing">待复核</option>
        <option value="approved">已批准</option>
        <option value="rejected">已拒绝</option>
        <option value="blocked">已封禁</option>
      </select>
      <n-button size="small" :loading="loading" @click="load">筛选</n-button>
      <span class="small tertiary">共 {{ entries.length }} 个来源</span>
    </section>

    <div v-if="loading && !entries.length" class="catalog-empty">正在读取数据集目录…</div>
    <div v-else-if="!entries.length" class="catalog-empty">
      <strong>当前没有可查看的目录来源</strong>
      <p>{{ filters.q || filters.entryStatus || filters.releaseStatus ? '调整筛选条件后重试。' : '登记来源并创建固定 release 后，审核通过的版本会出现在这里。' }}</p>
    </div>

    <article v-for="entry in entries" v-else :key="entry.id" class="catalog-entry panel">
      <header class="entry-head">
        <div class="entry-title">
          <div class="row">
            <h2>{{ entry.name }}</h2>
            <span class="status-tag" :data-status="entry.status">{{ entryStatusLabel(entry.status) }}</span>
          </div>
          <p class="small tertiary">
            上游维护方 {{ entry.upstream_owner }} · 提报人 {{ shortId(entry.submitter_id) }}
            <template v-if="entry.created_at"> · {{ formatTime(entry.created_at) }}</template>
          </p>
        </div>
        <div class="entry-links">
          <a :href="entry.official_project_url" target="_blank" rel="noopener noreferrer">官方项目地址</a>
          <n-button v-if="canManageEntry(entry) && entry.status === 'draft'" size="small" @click="openEntryModal(entry)">编辑来源</n-button>
          <n-button v-if="canManageEntry(entry) && entry.status !== 'archived'" size="small" type="primary" @click="openReleaseModal(entry)">新增发布</n-button>
        </div>
      </header>

      <div class="entry-meta">
        <span><b>允许域名</b>{{ entry.allowed_domains.join('、') || '未登记' }}</span>
        <span><b>用途</b>{{ entry.purpose || 'internal_evaluation_only' }}</span>
      </div>

      <div v-if="!entry.releases.length" class="release-empty">尚未登记固定 release。</div>
      <div v-else class="release-scroll">
        <table class="ds-table release-table">
          <thead>
            <tr>
              <th>版本</th>
              <th>任务族</th>
              <th>许可 / 支持</th>
              <th>状态</th>
              <th>提报人</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="release in entry.releases" :key="release.id">
              <td>
                <strong>{{ release.display_version }}</strong>
                <div class="small tertiary">{{ release.source_revision }} · {{ release.parser_id }}@{{ release.parser_version }}</div>
              </td>
              <td>{{ taskFamilyLabel(release.task_family) }}</td>
              <td>
                <span>{{ licenseLabel(release.license_status) }}</span>
                <div class="small tertiary">{{ supportLabel(release.support_status) }}</div>
              </td>
              <td><span class="status-tag" :data-status="release.status">{{ releaseStatusLabel(release.status) }}</span></td>
              <td class="small">{{ shortId(release.submitter_id) }}</td>
              <td>
                <div class="release-actions">
                  <n-button v-if="release.status === 'draft' && canManageRelease(release)" size="small" @click="openReleaseModal(entry, release)">编辑</n-button>
                  <n-button v-if="release.status === 'draft' && canManageRelease(release)" size="small" type="primary" @click="submitReview(release)">提交复核</n-button>
                  <n-button v-if="release.status === 'reviewing' && canApprove(release)" size="small" type="primary" @click="openAction(entry, release, 'approve')">批准</n-button>
                  <n-button v-if="(release.status === 'reviewing' || release.status === 'approved')" size="small" type="warning" @click="openAction(entry, release, 'block')">紧急封禁</n-button>
                  <n-button v-if="release.status === 'blocked' && canResolve(release)" size="small" type="primary" @click="openAction(entry, release, 'resolve')">处理封禁</n-button>
                  <n-button v-if="release.status === 'approved' && isGovernance" size="small" @click="openImportModal(entry, release)">创建导入</n-button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <n-modal :show="entryOpen" preset="card" :title="editingEntry ? '编辑目录来源' : '登记目录来源'" style="width: 560px" @update:show="entryOpen = $event">
      <div class="catalog-form">
        <label>来源名称 <span class="req">*</span></label>
        <n-input v-model:value="entryForm.name" placeholder="例如：某公开评测集" maxlength="160" />
        <label>上游维护方 <span class="req">*</span></label>
        <n-input v-model:value="entryForm.upstream_owner" placeholder="组织或项目维护方" maxlength="160" />
        <label>官方项目地址 <span class="req">*</span></label>
        <n-input v-model:value="entryForm.official_project_url" placeholder="https://…" />
        <label>允许分发域名（逗号分隔） <span class="req">*</span></label>
        <n-input v-model:value="entryForm.allowed_domains" placeholder="github.com, raw.githubusercontent.com" />
        <label>用途</label>
        <n-input v-model:value="entryForm.purpose" placeholder="internal_evaluation_only" />
        <label>证据引用（逗号分隔，可留空）</label>
        <n-input v-model:value="entryForm.evidence_refs" placeholder="评审记录、许可证链接等" />
        <p class="small tertiary">来源草稿仅自己与团队负责人/管理员可维护；不会自动进入公开导入目录。</p>
      </div>
      <template #footer>
        <div class="modal-foot">
          <n-button @click="entryOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="saveEntry">保存来源</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal :show="releaseOpen" preset="card" :title="editingRelease ? '编辑固定发布' : '新增固定发布'" style="width: 640px" @update:show="releaseOpen = $event">
      <div class="catalog-form">
        <label>展示版本 <span class="req">*</span></label>
        <n-input v-model:value="releaseForm.display_version" placeholder="例如：v1.0.0" />
        <label>不可变源修订 <span class="req">*</span></label>
        <n-input v-model:value="releaseForm.source_revision" placeholder="提交 SHA 或固定 tag，不能填写 main/master/latest" />
        <div class="form-grid">
          <div>
            <label>解析器 ID <span class="req">*</span></label>
            <n-select v-model:value="releaseForm.parser_id" :options="parserOptions" />
          </div>
          <div>
            <label>解析器版本 <span class="req">*</span></label>
            <n-input v-model:value="releaseForm.parser_version" placeholder="1" />
          </div>
        </div>
        <div class="form-grid">
          <div>
            <label>任务族</label>
            <n-select v-model:value="releaseForm.task_family" :options="taskFamilyOptions" />
          </div>
          <div>
            <label>支持状态</label>
            <n-select v-model:value="releaseForm.support_status" :options="supportOptions" />
          </div>
        </div>
        <div class="form-grid">
          <div>
            <label>许可证状态</label>
            <n-select v-model:value="releaseForm.license_status" :options="licenseOptions" />
          </div>
          <div>
            <label>允许 splits（逗号分隔）</label>
            <n-input v-model:value="releaseForm.allowed_splits" placeholder="train, validation, test" />
          </div>
        </div>
        <label>制品 HTTPS 地址 <span class="req">*</span></label>
        <n-input v-model:value="releaseForm.artifact_url" placeholder="https://raw.githubusercontent.com/…" />
        <label>制品 SHA-256 <span class="req">*</span></label>
        <n-input v-model:value="releaseForm.artifact_sha256" placeholder="64 位十六进制摘要" maxlength="64" />
        <label>风险标签（逗号分隔，可留空）</label>
        <n-input v-model:value="releaseForm.risk_labels" placeholder="license_review, benchmark_contamination" />
        <p class="small tertiary">提交复核后版本冻结；如需修改请新建 release。批准导入还要求许可为 allowed 且支持状态为 supported。</p>
      </div>
      <template #footer>
        <div class="modal-foot">
          <n-button @click="releaseOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="saveRelease">保存发布</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal :show="actionOpen" preset="card" :title="actionTitle" style="width: 500px" @update:show="actionOpen = $event">
      <div class="catalog-form">
        <p v-if="actionTarget" class="small">目标：<strong>{{ actionTarget.entry.name }} · {{ actionTarget.release.display_version }}</strong></p>
        <template v-if="actionForm.kind === 'resolve'">
          <label>复核结论</label>
          <n-select v-model:value="actionForm.decision" :options="resolveOptions" />
        </template>
        <label>复核说明（可选）</label>
        <n-input v-model:value="actionForm.note" type="textarea" :autosize="{ minRows: 3, maxRows: 6 }" maxlength="2000" placeholder="记录判断依据；不得粘贴密钥或未授权正文。" />
        <p v-if="actionForm.kind === 'resolve'" class="small tertiary">解除封禁必须由不同于提报人和封禁人的治理成员完成，否则服务端将拒绝。</p>
      </div>
      <template #footer>
        <div class="modal-foot">
          <n-button @click="actionOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitAction">确认提交</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      :show="importOpen"
      preset="card"
      :title="activeImport ? '导入作业' : importTarget ? '创建导入作业' : '查询导入作业'"
      style="width: 700px"
      @update:show="onImportShowChange"
    >
      <div class="catalog-form">
        <template v-if="!activeImport">
          <template v-if="importTarget">
            <p class="small">
              已批准发布：
              <strong>{{ importTarget.entry.name }} · {{ importTarget.release.display_version }}</strong>
            </p>
            <label>目标数据集名称 <span class="req">*</span></label>
            <n-input v-model:value="importForm.target_name" maxlength="160" placeholder="输入新数据集名称或已有同名数据集" />
            <label>导入 splits（逗号分隔） <span class="req">*</span></label>
            <n-input v-model:value="importForm.splits" placeholder="test, validation" />
            <p class="small tertiary">该发布允许的 splits：{{ importTarget.release.allowed_splits.join('、') }}。导入只读取已批准 release 的冻结制品地址。</p>
            <div class="import-start">
              <n-button type="primary" :loading="saving" @click="createImport">创建导入作业</n-button>
            </div>
          </template>
          <label>已有导入作业 ID（可留空直接创建）</label>
          <n-input v-model:value="importLookupId" placeholder="粘贴导入作业 ID 查询进度、重试或发布" />
          <div class="import-start">
            <n-button :loading="importLoading" :disabled="!importLookupId.trim()" @click="lookupImport">查询作业</n-button>
          </div>
        </template>

        <template v-else>
          <div class="import-summary">
            <div><span>作业 ID</span><code>{{ activeImport.id }}</code></div>
            <div><span>目标数据集</span><code>{{ activeImport.dataset_id }}</code></div>
            <div><span>状态</span><strong>{{ importStatusLabel(activeImport.status) }}</strong></div>
            <div><span>阶段</span><span>{{ activeImport.stage }} · 第 {{ activeImport.attempt }} / {{ activeImport.max_attempts }} 次</span></div>
            <div><span>staging revision</span><span>{{ activeImport.staging_revision ?? '尚未生成' }}</span></div>
            <div><span>来源摘要</span><span>{{ importSummaryText }}</span></div>
          </div>
          <n-alert v-if="activeImport.error" type="error" :show-icon="false">
            {{ activeImport.error.code || 'IMPORT_FAILED' }} · {{ activeImport.error.message || '导入失败' }}
            <p v-if="activeImport.status === 'failed' && ['DENIED', 'NOT_FOUND'].includes(activeImport.error.code || '')">
              原作业无法重试。请在原已批准版本选择「创建导入」，按原条件重新提交。新作业仍需另一位团队负责人或管理员复核。
            </p>
          </n-alert>

          <template v-if="activeImport.status === 'review_ready'">
            <p v-if="!canReviewImport" class="small tertiary">提报人不能审核或发布自己的导入，请由另一名团队负责人/管理员处理。</p>
            <label>审核说明（发布或拒绝时记录）</label>
            <n-input
              v-model:value="importNote"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 5 }"
              maxlength="2000"
              placeholder="记录抽样复核结论；不得粘贴密钥或未授权正文。"
            />
            <div class="release-actions">
              <n-button :loading="importLoading" @click="loadStagingRows">
                {{ stagingRowIds.length ? `重新加载 staging（${stagingRowIds.length} 行）` : '加载待发布行' }}
              </n-button>
              <n-button type="primary" :loading="saving" :disabled="!canPublishImport" @click="publishCurrentImport">
                发布 {{ stagingRowIds.length || '' }} 行
              </n-button>
              <n-button type="warning" :loading="saving" :disabled="!canReviewImport" @click="rejectCurrentImport">
                拒绝导入
              </n-button>
            </div>
          </template>

          <div class="release-actions">
            <n-button :loading="importLoading" @click="refreshImport">刷新状态</n-button>
            <n-button v-if="canRetryImport" :loading="saving" @click="retryCurrentImport">重试导入</n-button>
            <n-button @click="resetImportView">新建 / 查询其他作业</n-button>
          </div>
          <p class="small tertiary">未审核 staging 与导入详情仅团队负责人/管理员可见；Worker 每轮消费和最终写入前都会复查账号与角色。</p>
        </template>
      </div>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { api } from '../api/http'
import type {
  CatalogEntryCreateIn,
  CatalogReleaseCreateIn,
  CatalogImportCreateIn,
  CatalogImportDetail,
  DatasetCatalogItem,
  DatasetCatalogRelease,
} from '../api/types'
import { useAuthStore } from '../stores/auth'
import { getErrorMessage } from '../utils/error'
import { useTopbar } from '../composables/useTopbar'

const { inAppShell } = useTopbar('数据集目录')
const auth = useAuthStore()
const message = useMessage()
const dialog = useDialog()
const entries = ref<DatasetCatalogItem[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const filters = reactive({ q: '', entryStatus: '', releaseStatus: '' })
let loadSeq = 0

const isGovernance = computed(() => auth.user?.role === 'owner' || auth.user?.role === 'admin')

const entryOpen = ref(false)
const editingEntry = ref<DatasetCatalogItem | null>(null)
const entryForm = reactive({ name: '', upstream_owner: '', official_project_url: '', allowed_domains: '', purpose: 'internal_evaluation_only', evidence_refs: '' })

const releaseOpen = ref(false)
const releaseEntry = ref<DatasetCatalogItem | null>(null)
const editingRelease = ref<DatasetCatalogRelease | null>(null)
const preservedManifest = ref<Record<string, unknown>>({})
const preservedFilterSchema = ref<Record<string, unknown>>({ version: 1, fields: {} })
const releaseForm = reactive({
  display_version: '', source_revision: '', allowed_splits: 'train, validation, test',
  parser_id: 'jsonl-qa-v1', parser_version: '1', task_family: 'generation' as CatalogReleaseCreateIn['task_family'],
  support_status: 'review_required' as CatalogReleaseCreateIn['support_status'],
  license_status: 'review_required' as 'allowed' | 'review_required' | 'blocked',
  artifact_url: '', artifact_sha256: '', risk_labels: '',
})

const actionOpen = ref(false)
const actionTarget = ref<{ entry: DatasetCatalogItem; release: DatasetCatalogRelease } | null>(null)
const actionForm = reactive<{ kind: 'approve' | 'block' | 'resolve'; decision: 'approved' | 'blocked'; note: string }>({
  kind: 'approve', decision: 'approved', note: '',
})

const importOpen = ref(false)
const importLoading = ref(false)
const importTarget = ref<{ entry: DatasetCatalogItem; release: DatasetCatalogRelease } | null>(null)
const importLookupId = ref('')
const activeImport = ref<CatalogImportDetail | null>(null)
const importNote = ref('')
const stagingRowIds = ref<string[]>([])
const stagingRevision = ref<number | null>(null)
const importForm = reactive({ target_name: '', splits: '' })
let importPollTimer: number | null = null
let importSeq = 0

const supportedParserOptions = [
  { label: 'JSONL QA v1（jsonl-qa-v1）', value: 'jsonl-qa-v1' },
  { label: 'CSV QA v1（csv-qa-v1）', value: 'csv-qa-v1' },
]
const parserOptions = computed(() => {
  const current = editingRelease.value?.parser_id
  if (!current || supportedParserOptions.some(option => option.value === current)) return supportedParserOptions
  return [...supportedParserOptions, { label: `${current}（历史值，Worker 不支持）`, value: current }]
})
const taskFamilyOptions = [
  { label: '生成', value: 'generation' },
  { label: '多选', value: 'multiple_choice' },
  { label: '指令遵循', value: 'instruction_following' },
]
const supportOptions = [
  { label: '已支持', value: 'supported' },
  { label: '需人工复核', value: 'review_required' },
  { label: '计划中', value: 'planned' },
]
const licenseOptions = [
  { label: '允许使用', value: 'allowed' },
  { label: '需复核', value: 'review_required' },
  { label: '禁止导入', value: 'blocked' },
]
const resolveOptions = [
  { label: '恢复为已批准', value: 'approved' },
  { label: '维持封禁', value: 'blocked' },
]

const actionTitle = computed(() => ({ approve: '批准目录发布', block: '紧急封禁发布', resolve: '处理封禁复核' }[actionForm.kind]))

function splitList(value: string): string[] {
  return Array.from(new Set(value.split(/[,，\n]/).map(item => item.trim()).filter(Boolean)))
}

function shortId(value: string): string {
  return value ? value.slice(0, 8) : '—'
}

function formatTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function entryStatusLabel(status: string): string {
  return { draft: '草稿', active: '已启用', blocked: '已封禁', deprecated: '已弃用', archived: '已归档' }[status] || status
}

function releaseStatusLabel(status: string): string {
  return { draft: '草稿', reviewing: '待复核', approved: '已批准', rejected: '已拒绝', blocked: '已封禁' }[status] || status
}

function taskFamilyLabel(value: string): string {
  return { multiple_choice: '多选', generation: '生成', instruction_following: '指令遵循' }[value] || value
}

function licenseLabel(value?: string | null): string {
  return { allowed: '许可证允许', review_required: '许可证待复核', blocked: '许可证禁止' }[value || ''] || '未登记'
}

function supportLabel(value: string): string {
  return { supported: '解析已支持', review_required: '需人工复核', planned: '计划支持' }[value] || value
}

function canManageEntry(entry: DatasetCatalogItem): boolean {
  return isGovernance.value || entry.submitter_id === auth.user?.id
}

function canManageRelease(release: DatasetCatalogRelease): boolean {
  return isGovernance.value || release.submitter_id === auth.user?.id
}

function canApprove(release: DatasetCatalogRelease): boolean {
  return isGovernance.value && release.submitter_id !== auth.user?.id
}

function canResolve(release: DatasetCatalogRelease): boolean {
  return isGovernance.value && release.submitter_id !== auth.user?.id
}

async function load(): Promise<void> {
  const seq = ++loadSeq
  loading.value = true
  error.value = ''
  try {
    const data = await api.datasetCatalog.listManage({
      q: filters.q.trim() || undefined,
      entry_status: filters.entryStatus || undefined,
      release_status: filters.releaseStatus || undefined,
    })
    if (seq !== loadSeq) return
    entries.value = Array.isArray(data.items) ? data.items : []
  } catch (err: unknown) {
    if (seq !== loadSeq) return
    entries.value = []
    error.value = getErrorMessage(err, '加载数据集目录失败')
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function openEntryModal(entry?: DatasetCatalogItem): void {
  editingEntry.value = entry || null
  entryForm.name = entry?.name || ''
  entryForm.upstream_owner = entry?.upstream_owner || ''
  entryForm.official_project_url = entry?.official_project_url || ''
  entryForm.allowed_domains = (entry?.allowed_domains || []).join(', ')
  entryForm.purpose = entry?.purpose || 'internal_evaluation_only'
  entryForm.evidence_refs = (entry?.evidence_refs || []).join(', ')
  entryOpen.value = true
}

async function saveEntry(): Promise<void> {
  const payload: CatalogEntryCreateIn = {
    name: entryForm.name.trim(),
    upstream_owner: entryForm.upstream_owner.trim(),
    official_project_url: entryForm.official_project_url.trim(),
    allowed_domains: splitList(entryForm.allowed_domains),
    purpose: entryForm.purpose.trim() || 'internal_evaluation_only',
    evidence_refs: splitList(entryForm.evidence_refs),
  }
  if (!payload.name || !payload.upstream_owner || !payload.official_project_url || !payload.allowed_domains.length) {
    message.warning('请完整填写来源名称、上游维护方、官方地址和允许域名')
    return
  }
  saving.value = true
  try {
    if (editingEntry.value) await api.datasetCatalog.updateEntry(editingEntry.value.id, payload)
    else await api.datasetCatalog.createEntry(payload)
    message.success(editingEntry.value ? '目录来源已更新' : '目录来源已登记')
    entryOpen.value = false
    await load()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '保存目录来源失败'))
  } finally {
    saving.value = false
  }
}

function artifactRecord(manifest: Record<string, unknown>): Record<string, unknown> {
  const artifacts = Array.isArray(manifest.artifacts) ? manifest.artifacts : []
  return artifacts[0] && typeof artifacts[0] === 'object' ? { ...(artifacts[0] as Record<string, unknown>) } : {}
}

function openReleaseModal(entry: DatasetCatalogItem, release?: DatasetCatalogRelease): void {
  const manifest = release?.manifest && typeof release.manifest === 'object' ? structuredClone(release.manifest) : {}
  const artifact = artifactRecord(manifest)
  releaseEntry.value = entry
  editingRelease.value = release || null
  preservedManifest.value = manifest
  preservedFilterSchema.value = release?.filter_schema && typeof release.filter_schema === 'object'
    ? structuredClone(release.filter_schema) : { version: 1, fields: {} }
  releaseForm.display_version = release?.display_version || ''
  releaseForm.source_revision = release?.source_revision || ''
  releaseForm.allowed_splits = (release?.allowed_splits || ['train', 'validation', 'test']).join(', ')
  releaseForm.parser_id = release?.parser_id || 'jsonl-qa-v1'
  releaseForm.parser_version = release?.parser_version || '1'
  releaseForm.task_family = release?.task_family || 'generation'
  releaseForm.support_status = release?.support_status || 'review_required'
  releaseForm.license_status = release?.license_status || 'review_required'
  releaseForm.artifact_url = typeof artifact.url === 'string' ? artifact.url : ''
  releaseForm.artifact_sha256 = typeof artifact.sha256 === 'string' ? artifact.sha256 : ''
  releaseForm.risk_labels = (release?.risk_labels || []).join(', ')
  releaseOpen.value = true
}

function buildReleasePayload(): CatalogReleaseCreateIn | null {
  const artifactUrl = releaseForm.artifact_url.trim()
  const digest = releaseForm.artifact_sha256.trim().toLowerCase()
  if (!releaseForm.display_version.trim() || !releaseForm.source_revision.trim()) {
    message.warning('请填写展示版本和不可变源修订')
    return null
  }
  if (!/^https:\/\//i.test(artifactUrl)) {
    message.warning('制品地址必须是 HTTPS')
    return null
  }
  if (!/^[0-9a-f]{64}$/.test(digest)) {
    message.warning('制品 SHA-256 必须是 64 位十六进制')
    return null
  }
  const splits = splitList(releaseForm.allowed_splits)
  if (!splits.length) {
    message.warning('至少填写一个允许的 split')
    return null
  }
  const manifest = structuredClone(preservedManifest.value)
  const artifacts = Array.isArray(manifest.artifacts) ? [...(manifest.artifacts as unknown[])] : []
  const current = artifactRecord(manifest)
  current.url = artifactUrl
  current.sha256 = digest
  if (artifacts.length) artifacts[0] = current
  else artifacts.push(current)
  manifest.artifacts = artifacts
  if (!manifest.metadata || typeof manifest.metadata !== 'object') manifest.metadata = {}
  const license = { ...(editingRelease.value?.license || {}), status: releaseForm.license_status }
  return {
    display_version: releaseForm.display_version.trim(),
    source_revision: releaseForm.source_revision.trim(),
    manifest,
    license,
    allowed_splits: splits,
    filter_schema: preservedFilterSchema.value,
    parser_id: releaseForm.parser_id,
    parser_version: releaseForm.parser_version.trim() || '1',
    task_family: releaseForm.task_family,
    support_status: releaseForm.support_status,
    risk_labels: splitList(releaseForm.risk_labels),
  }
}

async function saveRelease(): Promise<void> {
  if (!releaseEntry.value) return
  const payload = buildReleasePayload()
  if (!payload) return
  saving.value = true
  try {
    if (editingRelease.value) await api.datasetCatalog.updateRelease(editingRelease.value.id, payload)
    else await api.datasetCatalog.createRelease(releaseEntry.value.id, payload)
    message.success(editingRelease.value ? '目录发布已更新' : '固定发布草稿已创建')
    releaseOpen.value = false
    await load()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '保存目录发布失败'))
  } finally {
    saving.value = false
  }
}

async function submitReview(release: DatasetCatalogRelease): Promise<void> {
  saving.value = true
  try {
    await api.datasetCatalog.submitReview(release.id)
    message.success('已提交复核，发布内容已冻结')
    await load()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '提交复核失败'))
  } finally {
    saving.value = false
  }
}

function openAction(entry: DatasetCatalogItem, release: DatasetCatalogRelease, kind: 'approve' | 'block' | 'resolve'): void {
  actionTarget.value = { entry, release }
  actionForm.kind = kind
  actionForm.decision = 'approved'
  actionForm.note = ''
  actionOpen.value = true
}

async function submitAction(): Promise<void> {
  if (!actionTarget.value) return
  const releaseId = actionTarget.value.release.id
  saving.value = true
  try {
    if (actionForm.kind === 'approve') await api.datasetCatalog.approve(releaseId, actionForm.note.trim())
    else if (actionForm.kind === 'block') await api.datasetCatalog.block(releaseId, actionForm.note.trim())
    else await api.datasetCatalog.resolveBlock(releaseId, actionForm.decision, actionForm.note.trim())
    message.success({ approve: '目录发布已批准', block: '目录发布已封禁', resolve: '封禁复核已提交' }[actionForm.kind])
    actionOpen.value = false
    await load()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '目录审核操作失败'))
  } finally {
    saving.value = false
  }
}

const IMPORT_STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  downloading: '下载中',
  validating: '校验中',
  parsing: '解析中',
  review_ready: '待独立复核',
  failed: '失败',
  rejected: '已拒绝',
  published: '已发布',
}

function importStatusLabel(status: string): string {
  return IMPORT_STATUS_LABELS[status] || status
}

const importSummaryText = computed(() => {
  const summary = activeImport.value?.summary || {}
  const parts: string[] = []
  const numeric = (key: string, label: string) => {
    const value = summary[key]
    if (typeof value === 'number') parts.push(`${label} ${value}`)
  }
  numeric('source_rows', '来源行')
  numeric('artifact_count', '制品')
  numeric('warning_rows', '警告行')
  numeric('published_rows', '已发布行')
  return parts.join(' · ') || '暂无摘要'
})

const canReviewImport = computed(() => Boolean(
  isGovernance.value
  && activeImport.value?.creator_id
  && activeImport.value.creator_id !== auth.user?.id,
))

const canPublishImport = computed(() => Boolean(
  canReviewImport.value
  && activeImport.value?.status === 'review_ready'
  && stagingRowIds.value.length > 0
  && stagingRevision.value !== null
  && stagingRevision.value === activeImport.value.staging_revision,
))

const canRetryImport = computed(() => {
  const job = activeImport.value
  if (!isGovernance.value || !job || job.status !== 'failed') return false
  const code = job.error?.code || ''
  return ['UPSTREAM', 'TIMEOUT', 'INTERNAL'].includes(code) && job.attempt < job.max_attempts
})

function clearImportPoll(): void {
  if (importPollTimer !== null) {
    window.clearTimeout(importPollTimer)
    importPollTimer = null
  }
}

function scheduleImportPoll(): void {
  clearImportPoll()
  const status = activeImport.value?.status
  if (!importOpen.value || !status || !['queued', 'downloading', 'validating', 'parsing'].includes(status)) return
  importPollTimer = window.setTimeout(() => {
    importPollTimer = null
    void refreshImport(true)
  }, 2500)
}

function openImportModal(entry: DatasetCatalogItem, release: DatasetCatalogRelease): void {
  clearImportPoll()
  importSeq += 1
  importTarget.value = { entry, release }
  activeImport.value = null
  importLookupId.value = ''
  importNote.value = ''
  stagingRowIds.value = []
  stagingRevision.value = null
  importForm.target_name = `${entry.name} ${release.display_version}`.slice(0, 160)
  importForm.splits = (release.allowed_splits || []).join(', ')
  importOpen.value = true
}

/** 管理端可按已知导入 ID 恢复进度；不新增后端列表接口，也不在浏览器推断权限。 */
function openImportLookup(): void {
  clearImportPoll()
  importSeq += 1
  importTarget.value = null
  activeImport.value = null
  importLookupId.value = ''
  importNote.value = ''
  stagingRowIds.value = []
  stagingRevision.value = null
  importOpen.value = true
}

function onImportShowChange(show: boolean): void {
  importOpen.value = show
  if (!show) {
    clearImportPoll()
    importSeq += 1
    importLoading.value = false
  } else {
    scheduleImportPoll()
  }
}

function resetImportView(): void {
  clearImportPoll()
  importSeq += 1
  activeImport.value = null
  importTarget.value = null
  importLookupId.value = ''
  importNote.value = ''
  stagingRowIds.value = []
  stagingRevision.value = null
}

async function refreshImport(silent = false): Promise<void> {
  const id = activeImport.value?.id || importLookupId.value.trim()
  if (!id) {
    if (!silent) message.warning('请输入导入作业 ID')
    return
  }
  clearImportPoll()
  const seq = ++importSeq
  importLoading.value = true
  try {
    const detail = await api.datasetCatalog.getImport(id)
    if (seq !== importSeq || !importOpen.value) return
    const previous = activeImport.value
    activeImport.value = detail
    importLookupId.value = detail.id
    if (
      !previous
      || previous.id !== detail.id
      || previous.staging_revision !== detail.staging_revision
      || detail.status !== 'review_ready'
    ) {
      stagingRowIds.value = []
      stagingRevision.value = null
    }
    scheduleImportPoll()
  } catch (err: unknown) {
    if (seq !== importSeq) return
    clearImportPoll()
    if (!silent) message.error(getErrorMessage(err, '读取导入作业失败'))
  } finally {
    if (seq === importSeq) importLoading.value = false
  }
}

async function lookupImport(): Promise<void> {
  const id = importLookupId.value.trim()
  if (!id) return
  activeImport.value = null
  stagingRowIds.value = []
  stagingRevision.value = null
  await refreshImport()
}

async function createImport(): Promise<void> {
  const target = importTarget.value
  if (!target) return
  const targetName = importForm.target_name.trim()
  const splits = splitList(importForm.splits)
  if (!targetName) {
    message.warning('请填写目标数据集名称')
    return
  }
  if (!splits.length) {
    message.warning('至少选择一个导入 split')
    return
  }
  const allowedSplits = new Set(target.release.allowed_splits || [])
  if (splits.some(split => !allowedSplits.has(split))) {
    message.warning('所选 split 不在该发布允许范围内')
    return
  }
  const rawVersion = target.release.filter_schema?.version
  const schemaVersion = typeof rawVersion === 'number' && Number.isInteger(rawVersion) && rawVersion >= 1
    ? rawVersion
    : 1
  const payload: CatalogImportCreateIn = {
    catalog_entry_id: target.entry.id,
    release_id: target.release.id,
    splits,
    filter_schema_version: schemaVersion,
    filters: {},
    target_name: targetName,
  }
  saving.value = true
  try {
    const created = await api.datasetCatalog.createImport(payload)
    importLookupId.value = created.id
    activeImport.value = null
    stagingRowIds.value = []
    stagingRevision.value = null
    message.success(created.reused ? '已复用相同条件的导入作业' : '导入作业已创建，正在等待 Worker 处理')
    await refreshImport(true)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '创建导入作业失败'))
  } finally {
    saving.value = false
  }
}

async function loadStagingRows(): Promise<void> {
  const job = activeImport.value
  if (!job || job.status !== 'review_ready') return
  importLoading.value = true
  try {
    const ids: string[] = []
    let total = 0
    let revision = job.staging_revision ?? 0
    for (let page = 1; page <= 40; page += 1) {
      const res = await api.datasetCatalog.stagingRows(job.dataset_id, job.id, page, 500)
      total = res.total
      revision = res.staging_revision
      ids.push(...res.items.map(item => item.id).filter(Boolean))
      if (!res.items.length || ids.length >= total) break
    }
    if (total > 0 && ids.length < total) {
      throw new Error('staging 行数超过可分页读取上限，请刷新后重试')
    }
    if (!total) {
      message.warning('当前导入没有可发布的 staging 行')
      return
    }
    if (activeImport.value?.id !== job.id || revision !== activeImport.value.staging_revision) {
      message.warning('staging 已发生变化，请刷新后重试')
      await refreshImport(true)
      return
    }
    stagingRowIds.value = Array.from(new Set(ids))
    stagingRevision.value = revision
    message.success(`已读取 ${stagingRowIds.value.length} 行待发布样本`)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '加载 staging 行失败'))
  } finally {
    importLoading.value = false
  }
}

function publishCurrentImport(): void {
  const job = activeImport.value
  if (!job || !canPublishImport.value || stagingRevision.value === null) return
  dialog.warning({
    title: '发布该导入批次？',
    content: `将把 ${stagingRowIds.value.length} 行发布为数据集的新不可变版本；发布后本次 staging 不可再次修改。`,
    positiveText: '确认发布',
    negativeText: '取消',
    onPositiveClick: async () => {
      if (saving.value) return
      saving.value = true
      try {
        await api.datasetCatalog.publishImport(job.dataset_id, {
          import_id: job.id,
          expected_staging_revision: stagingRevision.value ?? 0,
          accepted_row_ids: [...stagingRowIds.value],
          note: importNote.value.trim(),
        })
        message.success('数据集新版本已发布')
        stagingRowIds.value = []
        stagingRevision.value = null
        await refreshImport(true)
      } catch (err: unknown) {
        message.error(getErrorMessage(err, '发布导入失败'))
      } finally {
        saving.value = false
      }
    },
  })
}

function rejectCurrentImport(): void {
  const job = activeImport.value
  if (!job || !canReviewImport.value || job.status !== 'review_ready') return
  dialog.warning({
    title: '拒绝该导入批次？',
    content: '拒绝只结束本次 staging，不会修改任何已发布的数据集版本；原因会写入安全截断的审核摘要。',
    positiveText: '确认拒绝',
    negativeText: '取消',
    onPositiveClick: async () => {
      if (saving.value) return
      saving.value = true
      try {
        await api.datasetCatalog.rejectImport(job.id, importNote.value.trim())
        message.success('导入作业已拒绝')
        stagingRowIds.value = []
        stagingRevision.value = null
        await refreshImport(true)
      } catch (err: unknown) {
        message.error(getErrorMessage(err, '拒绝导入失败'))
      } finally {
        saving.value = false
      }
    },
  })
}

async function retryCurrentImport(): Promise<void> {
  const job = activeImport.value
  if (!job || !canRetryImport.value) return
  saving.value = true
  try {
    await api.datasetCatalog.retryImport(job.id)
    message.success('导入作业已重新排队')
    await refreshImport(true)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '重试导入失败'))
  } finally {
    saving.value = false
  }
}

onBeforeUnmount(() => {
  clearImportPoll()
  importSeq += 1
})

onMounted(load)
</script>

<style scoped>
.catalog-page { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.catalog-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.catalog-head h1 { margin: 0; font-size: 22px; }
.catalog-head p { margin: 6px 0 0; max-width: 760px; color: var(--text-secondary); line-height: 1.6; }
.catalog-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.catalog-filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 14px; }
.catalog-filters .input { width: 230px; }
.catalog-filters .select { width: 150px; }
.catalog-empty { padding: 40px 16px; text-align: center; border: 1px solid var(--border-subtle); border-radius: 12px; color: var(--text-tertiary); }
.catalog-empty strong { display: block; color: var(--text-primary); margin-bottom: 6px; }
.catalog-entry { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.entry-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.entry-title { min-width: 0; }
.entry-title h2 { margin: 0; font-size: 18px; }
.entry-title p { margin: 4px 0 0; }
.entry-links { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.entry-links a { color: var(--accent-primary); font-size: 14px; }
.entry-meta { display: flex; gap: 20px; flex-wrap: wrap; color: var(--text-secondary); font-size: 14px; }
.entry-meta b { margin-right: 6px; color: var(--text-tertiary); font-weight: 500; }
.status-tag { display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px; font-size: 13px; background: var(--bg-elevated); color: var(--text-secondary); white-space: nowrap; }
.status-tag[data-status='approved'], .status-tag[data-status='active'] { color: var(--c-success); background: var(--t-success); }
.status-tag[data-status='reviewing'], .status-tag[data-status='draft'] { color: var(--c-warning); background: var(--t-warning); }
.status-tag[data-status='blocked'], .status-tag[data-status='rejected'] { color: var(--c-danger); background: var(--t-danger); }
.release-empty { padding: 12px; border: 1px dashed var(--border-subtle); border-radius: 8px; color: var(--text-tertiary); font-size: 14px; }
.release-scroll { overflow-x: auto; }
.release-table { width: 100%; min-width: 880px; }
.release-actions { display: flex; gap: 6px; flex-wrap: wrap; }
.catalog-form { display: flex; flex-direction: column; gap: 9px; }
.catalog-form label { font-size: 14px; font-weight: 500; color: var(--text-secondary); }
.catalog-form .req { color: var(--accent-error); }
.catalog-form p { margin: 0; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.form-grid > div { display: flex; flex-direction: column; gap: 6px; }
.modal-foot { display: flex; justify-content: flex-end; gap: 8px; }
.import-start { display: flex; justify-content: flex-start; gap: 8px; }
.import-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 18px; padding: 12px 14px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-canvas); }
.import-summary > div { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.import-summary > div > span:first-child { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.import-summary code { overflow-wrap: anywhere; }
.row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
@media (max-width: 640px) {
  .catalog-filters .input, .catalog-filters .select { width: 100%; }
  .form-grid { grid-template-columns: 1fr; }
  .import-summary { grid-template-columns: 1fr; }
}
</style>
