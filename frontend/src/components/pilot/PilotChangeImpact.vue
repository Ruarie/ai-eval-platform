<template>
  <section class="pilot-section" aria-labelledby="pilot-impact-title">
    <div class="pilot-section-head">
      <div>
        <h2 id="pilot-impact-title">3. 需求改版后，找出需要重审的旧用例</h2>
        <p>只创建新基线版本并读取影响清单，不会自动修改或废弃任何已入库用例。</p>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" :disabled="loadingBaselines" @click="loadBaselines">
        {{ loadingBaselines ? '读取中…' : '刷新基线' }}
      </button>
    </div>

    <div v-if="baselineError" class="pilot-alert error" role="alert">{{ baselineError }}</div>
    <div v-if="!canManageBaseline" class="pilot-alert warning" role="status">
      需求基线确认与改版派生仅团队负责人或管理员可执行；普通成员可先保存本人草稿并导出，已有基线可在完整用例工作台只读查看。
    </div>

    <template v-if="canManageBaseline">
    <div class="pilot-impact-form">
      <label>
        <span class="pilot-field-label">旧版本需求基线</span>
        <select v-model="selectedBaseId" class="pilot-select" :disabled="!confirmedBaselines.length || loading">
          <option value="">请选择已确认基线</option>
          <option v-for="baseline in confirmedBaselines" :key="baseline.id" :value="baseline.id">
            {{ baseline.name }} · v{{ baseline.revision }} · {{ baseline.requirement_count }} 条
          </option>
        </select>
      </label>
      <label>
        <span class="pilot-field-label">新版本名称（可选）</span>
        <input
          v-model="versionName"
          class="pilot-input"
          maxlength="100"
          placeholder="默认使用：旧基线名称 · 改版"
        />
      </label>
    </div>

    <div v-if="!loadingBaselines && !confirmedBaselines.length" class="pilot-empty-note">
      还没有已确认的需求基线。首次生成时勾选“启用需求版本监测”，保存后会在这里出现。
    </div>

    <div class="pilot-change-source">
      <div class="pilot-change-tabs" role="tablist" aria-label="新版本来源">
        <button
          type="button"
          role="tab"
          :aria-selected="mode === 'text'"
          :class="{ active: mode === 'text' }"
          @click="mode = 'text'"
        >
          粘贴新版正文
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="mode === 'github'"
          :class="{ active: mode === 'github' }"
          @click="mode = 'github'"
        >
          读取公开 Issue
        </button>
      </div>
      <Transition name="tab-swap" mode="out-in">
        <textarea
          v-if="mode === 'text'"
          key="text"
          v-model="sourceText"
          class="pilot-textarea"
          rows="8"
          placeholder="粘贴改版后的完整需求。保留原编号可识别修改/删除，新编号会列为新增。"
        />
        <div v-else key="github" class="pilot-change-github">
          <input
            v-model="githubUrl"
            class="pilot-input"
            type="url"
            placeholder="https://github.com/owner/repo/issues/123"
          />
          <button class="btn btn-secondary" type="button" :disabled="!githubParsable || loading" @click="readIssue">
            读取 Issue 正文
          </button>
        </div>
      </Transition>
    </div>

    <div v-if="error" class="pilot-alert error" role="alert">{{ error }}</div>
    <div v-if="loading" class="pilot-progress-inline" role="status">
      <span class="pilot-spinner" aria-hidden="true"></span>
      正在创建新版本并核对影响范围…
    </div>

    <div class="pilot-actions">
      <button
        class="btn btn-primary"
        type="button"
        :disabled="!canCompare || loading"
        @click="runImpact"
      >
        {{ loading ? '正在分析…' : '创建改版并分析影响' }}
      </button>
      <span class="pilot-help">此操作会保存一条新需求基线版本，方便以后追溯。</span>
    </div>
    </template>

    <div v-if="diff && impact" class="pilot-impact-result">
      <div class="pilot-impact-summary">
        <div><strong>{{ diff.added_count }}</strong><span>新增需求</span></div>
        <div><strong>{{ diff.changed_count }}</strong><span>修改需求</span></div>
        <div><strong>{{ diff.removed_count }}</strong><span>删除需求</span></div>
        <div class="accent"><strong>{{ impact.affected_case_count }}</strong><span>条旧用例需重审</span></div>
      </div>
      <div v-if="impact.truncated || diff.truncated" class="pilot-alert warning">
        明细超过服务端返回上限，当前列表不完整；请结合完整需求覆盖工作台继续核对。
      </div>

      <div v-if="diff.changed.length" class="pilot-impact-block">
        <h3>修改的需求</h3>
        <article v-for="item in diff.changed.slice(0, 12)" :key="item.id" class="pilot-change-row">
          <div class="pilot-requirement-title">
            <span class="pilot-req-no">{{ item.req_no }}</span>
            <strong>{{ item.title }}</strong>
          </div>
          <dl>
            <template v-for="field in item.fields" :key="field.field">
              <dt>{{ field.label }}</dt>
              <dd><span class="before">{{ field.before || '（空）' }}</span><span aria-hidden="true">→</span><span class="after">{{ field.after || '（空）' }}</span></dd>
            </template>
          </dl>
        </article>
        <p v-if="diff.changed.length > 12" class="pilot-help">仅展示前 12 条修改，共 {{ diff.changed.length }} 条。</p>
      </div>

      <div v-if="diff.added.length || diff.removed.length" class="pilot-impact-block">
        <h3>新增与删除</h3>
        <div class="pilot-change-chip-list">
          <span v-for="item in diff.added.slice(0, 20)" :key="`add-${item.id}`" class="pilot-change-chip add">
            新增 {{ item.req_no }}
          </span>
          <span v-for="item in diff.removed.slice(0, 20)" :key="`remove-${item.id}`" class="pilot-change-chip remove">
            删除 {{ item.req_no }}
          </span>
        </div>
      </div>

      <div class="pilot-impact-block">
        <h3>受影响的已关联用例</h3>
        <div v-if="impact.cases.length" class="pilot-impact-case-list">
          <article v-for="item in impact.cases.slice(0, 50)" :key="`${item.case_set_id}-${item.case_item_id}-${item.req_no}`">
            <div>
              <strong>{{ item.case_name }}</strong>
              <span>{{ item.set_name }} · {{ item.req_no }} · {{ item.change_type === 'removed' ? '需求删除' : '需求修改' }}</span>
            </div>
            <router-link :to="{ path: '/cases', query: { set_id: item.case_set_id } }" class="btn btn-secondary btn-sm">
              打开用例集
            </router-link>
          </article>
        </div>
        <div v-else class="pilot-empty-note">
          没有找到已确认关联的受影响用例。这不等于没有风险：新增需求、未关联用例和未自动匹配的分支仍需人工核对。
        </div>
        <p v-if="impact.cases.length > 50" class="pilot-help">仅展示前 50 条，共 {{ impact.cases.length }} 条。</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { api } from '../../api/http.ts'
import { useAuthStore } from '../../stores/auth.ts'
import type {
  RequirementBaseline,
  RequirementDiff,
  RequirementImpact,
} from '../../api/types.ts'
import { getErrorMessage } from '../../utils/error.ts'
import { fetchGitHubIssue, parseGitHubIssueUrl } from '../../utils/pilot.ts'

const props = defineProps<{
  initialBaselineId?: string | null
  initialVersionName?: string
}>()

const auth = useAuthStore()
const canManageBaseline = computed(() => auth.user?.role === 'owner' || auth.user?.role === 'admin')

const emit = defineEmits<{
  impacted: [payload: {
    baselineId: string
    baselineName: string
    targetId: string
    targetName: string
    affectedCases: number
  }]
}>()

const baselines = ref<RequirementBaseline[]>([])
const selectedBaseId = ref(props.initialBaselineId || '')
const versionName = ref(props.initialVersionName || '')
const mode = ref<'text' | 'github'>('text')
const sourceText = ref('')
const githubUrl = ref('')
const loadingBaselines = ref(false)
const loading = ref(false)
const baselineError = ref('')
const error = ref('')
const diff = ref<RequirementDiff | null>(null)
const impact = ref<RequirementImpact | null>(null)

const confirmedBaselines = computed(() => baselines.value.filter((item) => item.status === 'confirmed'))
const githubParsable = computed(() => parseGitHubIssueUrl(githubUrl.value) !== null)
const canCompare = computed(() => Boolean(
  canManageBaseline.value
  && selectedBaseId.value
  && sourceText.value.trim()
  && !loading.value,
))

watch(() => props.initialBaselineId, (value) => {
  if (value) selectedBaseId.value = value
})

watch(() => props.initialVersionName, (value) => {
  if (value) versionName.value = value
})

async function loadBaselines(): Promise<void> {
  loadingBaselines.value = true
  baselineError.value = ''
  try {
    baselines.value = await api.requirements.listBaselines()
    if (props.initialBaselineId && baselines.value.some((item) => item.id === props.initialBaselineId)) {
      selectedBaseId.value = props.initialBaselineId
    } else if (!selectedBaseId.value && confirmedBaselines.value.length) {
      selectedBaseId.value = confirmedBaselines.value[0].id
    }
  } catch (cause) {
    baselineError.value = getErrorMessage(cause, '需求基线读取失败')
  } finally {
    loadingBaselines.value = false
  }
}

async function readIssue(): Promise<void> {
  error.value = ''
  try {
    const issue = await fetchGitHubIssue(githubUrl.value)
    sourceText.value = issue.sourceText
    mode.value = 'text'
    if (!versionName.value.trim()) versionName.value = `GitHub Issue #${parseGitHubIssueUrl(githubUrl.value)?.number || ''} 改版`
  } catch (cause) {
    error.value = getErrorMessage(cause, 'GitHub Issue 读取失败')
  }
}

async function runImpact(): Promise<void> {
  if (!canCompare.value || loading.value) return
  const base = baselines.value.find((item) => item.id === selectedBaseId.value)
  if (!base) {
    error.value = '请选择有效的旧版本需求基线。'
    return
  }
  loading.value = true
  error.value = ''
  diff.value = null
  impact.value = null
  try {
    const created = await api.requirements.createVersion(base.id, {
      name: versionName.value.trim() || `${base.name} · 改版`,
      source_text: sourceText.value.trim(),
      source_kind: 'text',
      source_name: mode.value === 'github' ? 'GitHub Issue' : '粘贴文本',
    })
    const confirmed = await api.requirements.confirmBaseline(created.id)
    const [nextDiff, nextImpact] = await Promise.all([
      api.requirements.diff(confirmed.id, base.id),
      api.requirements.impact(confirmed.id, base.id),
    ])
    diff.value = nextDiff
    impact.value = nextImpact
    emit('impacted', {
      baselineId: base.id,
      baselineName: base.name,
      targetId: confirmed.id,
      targetName: confirmed.name,
      affectedCases: nextImpact.affected_case_count,
    })
    await loadBaselines()
    selectedBaseId.value = confirmed.id
  } catch (cause) {
    error.value = getErrorMessage(cause, '需求改版影响分析失败')
  } finally {
    loading.value = false
  }
}

onMounted(loadBaselines)
</script>
