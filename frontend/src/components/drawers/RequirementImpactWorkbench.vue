<template>
  <div class="req-change-impact impact-review" data-testid="requirement-impact-workbench">
    <div class="impact-head">
      <div>
        <strong>受影响用例集 {{ impact.affected_set_count }} 个 · 用例 {{ impact.affected_case_count }} 条</strong>
        <span v-if="impact.truncated" class="impact-warning">（仅返回部分影响明细，需继续核对）</span>
      </div>
      <p class="impact-boundary">
        清单只定位仍对应当前已保存正文的已核对关联；未关联、新增或导入后未经核对的用例仍需人工检查。
        分析不会自动修改用例。
      </p>
    </div>

    <div class="impact-toolbar">
      <label v-if="selectableIds.length" class="impact-select-all">
        <input
          type="checkbox"
          :checked="allSelectableChecked"
          :indeterminate="someSelectableChecked && !allSelectableChecked"
          @change="toggleAllSelectable"
        />
        <span>选择可复核草稿</span>
      </label>
      <span v-else class="impact-muted">当前影响范围内没有可直接发起复核的草稿。</span>
      <span class="impact-toolbar-spacer" />
      <button type="button" class="btn btn-secondary btn-sm" :disabled="!groups.length" @click="downloadChecklist">
        导出复核清单
      </button>
      <button
        type="button"
        class="btn btn-primary btn-sm"
        :disabled="submitting || !selectedSelectableIds.length"
        @click="confirmSelectedReviews"
      >
        {{ submitting ? '正在发起…' : `为所选 ${selectedSelectableIds.length} 个草稿发起复核` }}
      </button>
    </div>

    <p v-if="batchMessage" class="impact-batch-result" role="status">{{ batchMessage }}</p>

    <article
      v-for="group in groups"
      :key="group.id"
      class="impact-set"
      :data-set-id="group.id"
    >
      <header class="impact-set-head">
        <label v-if="group.canRequestReview && group.revision !== null" class="impact-set-check">
          <input v-model="selectedIds" type="checkbox" :value="group.id" :disabled="submitting || outcomeOf(group.id)?.kind === 'success'" />
          <span class="sr-only">选择复核 {{ group.name }}</span>
        </label>
        <div class="impact-set-title">
          <strong>{{ group.name }}</strong>
          <span class="impact-chip">{{ impactStatusLabel(group.status) }}</span>
          <span v-if="group.revision !== null" class="impact-muted mono">r{{ group.revision }}</span>
          <span class="impact-muted">{{ group.affectedCases }} 条受影响</span>
        </div>
        <a
          class="impact-open-link"
          :href="`/cases?set_id=${encodeURIComponent(group.id)}`"
          target="_blank"
          rel="noopener noreferrer"
        >
          打开用例集
        </a>
      </header>

      <p v-if="reviewBlockReason(group)" class="impact-block-reason">{{ reviewBlockReason(group) }}</p>
      <p
        v-if="outcomeOf(group.id)"
        class="impact-outcome"
        :class="`is-${outcomeOf(group.id)?.kind}`"
        role="status"
      >
        {{ outcomeOf(group.id)?.text }}
      </p>

      <div v-if="group.rows.length" class="impact-rows">
        <div
          v-for="row in visibleRows(group)"
          :key="`${row.case_item_id}-${row.req_no}`"
          class="impact-row"
        >
          <div class="impact-row-main">
            <span class="impact-req mono">{{ row.req_no }}</span>
            <span class="impact-change-type" :class="{ 'is-removed': row.change_type === 'removed' }">{{ row.changeLabel }}</span>
            <span class="impact-req-title">{{ row.req_title || '未填写需求标题' }}</span>
          </div>
          <div class="impact-case-line">
            <span>{{ row.case_name || '未命名用例' }}</span>
            <span v-if="locationText(row)" class="impact-muted">{{ locationText(row) }}</span>
            <span v-if="row.priority" class="impact-chip">{{ row.priority }}</span>
          </div>
          <div class="impact-diff-line">
            <template v-if="row.change_type === 'removed'">该需求已从新版本删除；请确认用例是否保留或改绑。</template>
            <template v-else-if="row.changeFields.length">
              <span v-for="(field, index) in row.changeFields" :key="field.field">
                {{ index ? '；' : '' }}{{ field.label }}：{{ field.before || '空' }} → {{ field.after || '空' }}
              </span>
            </template>
            <template v-else>当前差异摘要未包含字段明细，请打开新版需求原文核对。</template>
          </div>
        </div>
      </div>
      <p v-else class="impact-empty">影响总数来自服务端，但本页没有取得该集合的逐条原因；请打开用例集人工核对。</p>

      <button
        v-if="group.rows.length > IMPACT_GROUP_PREVIEW_LIMIT"
        type="button"
        class="link-btn impact-expand"
        @click="toggleExpanded(group.id)"
      >
        {{ expandedIds.includes(group.id) ? '收起明细' : `展开全部 ${group.rows.length} 条原因` }}
      </button>
      <p
        v-if="group.revision !== null && group.rows.length < group.affectedCases"
        class="impact-incomplete"
      >
        明细只返回 {{ group.rows.length }} 条原因，少于集合受影响 {{ group.affectedCases }} 条；可能受详情上限影响。
      </p>
    </article>

    <p v-if="!groups.length" class="impact-empty">
      未找到与修改或删除需求关联的用例。未关联的需求仍需人工核对；新增需求需补充用例。
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useDialog, useMessage } from 'naive-ui'

import { api } from '../../api/http'
import type { RequirementImpact } from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import {
  buildImpactReviewNote,
  buildRequirementImpactGroups,
  buildRequirementImpactMarkdown,
  IMPACT_GROUP_PREVIEW_LIMIT,
  requestableImpactSetIds,
  type RequirementImpactGroup,
  type RequirementImpactRow,
} from '../../utils/requirementImpact'

const props = defineProps<{
  impact: RequirementImpact
}>()
const emit = defineEmits<{
  (event: 'busy', value: boolean): void
}>()

const dialog = useDialog()
const message = useMessage()
const selectedIds = ref<string[]>([])
const expandedIds = ref<string[]>([])
const submitting = ref(false)
const batchMessage = ref('')
const outcomes = reactive<Record<string, { kind: 'working' | 'success' | 'error'; text: string }>>({})
let reviewGeneration = 0

const groups = computed(() => buildRequirementImpactGroups(props.impact))
const selectableIds = computed(() =>
  requestableImpactSetIds(groups.value).filter(id => outcomes[id]?.kind !== 'success'))
const selectedSelectableIds = computed(() => selectedIds.value.filter(id => selectableIds.value.includes(id)))
const allSelectableChecked = computed(() =>
  selectableIds.value.length > 0 && selectableIds.value.every(id => selectedIds.value.includes(id)))
const someSelectableChecked = computed(() => selectedSelectableIds.value.length > 0)

function resetState(): void {
  reviewGeneration += 1
  selectedIds.value = []
  expandedIds.value = []
  setSubmitting(false)
  batchMessage.value = ''
  for (const key of Object.keys(outcomes)) delete outcomes[key]
}

watch(
  () => [props.impact.base_id, props.impact.target_id],
  resetState,
)
onBeforeUnmount(() => {
  reviewGeneration += 1
  if (submitting.value) {
    submitting.value = false
    emit('busy', false)
  }
})

function setSubmitting(value: boolean): void {
  if (submitting.value === value) return
  submitting.value = value
  emit('busy', value)
}

function outcomeOf(setId: string): { kind: 'working' | 'success' | 'error'; text: string } | undefined {
  return outcomes[setId]
}

function visibleRows(group: RequirementImpactGroup): RequirementImpactRow[] {
  return expandedIds.value.includes(group.id)
    ? group.rows
    : group.rows.slice(0, IMPACT_GROUP_PREVIEW_LIMIT)
}

function toggleExpanded(setId: string): void {
  expandedIds.value = expandedIds.value.includes(setId)
    ? expandedIds.value.filter(id => id !== setId)
    : [...expandedIds.value, setId]
}

function toggleAllSelectable(): void {
  if (allSelectableChecked.value) {
    selectedIds.value = selectedIds.value.filter(id => !selectableIds.value.includes(id))
  } else {
    selectedIds.value = [...new Set([...selectedIds.value, ...selectableIds.value])]
  }
}

/** 服务端返回的集合状态决定可执行动作；未知摘要保持只读，不在前端补造资格。 */
function reviewBlockReason(group: RequirementImpactGroup): string {
  if (group.canRequestReview) return ''
  if (!group.isKnownSet || group.revision === null) return '集合摘要已被截断，当前不能一键发起复核，请打开用例集核对。'
  if (group.activeReviewRequestId) return `已有进行中的评审（${group.activeReviewRequestId}）；请先完成或关闭后再发起。`
  if (group.status === 'generated' && group.expiresAt) {
    const deadline = new Date(group.expiresAt).getTime()
    if (Number.isFinite(deadline) && deadline <= Date.now()) {
      return '该用例集确认期限已过，不能再发起评审，请重新生成。'
    }
  }
  if (group.status === 'confirmed') return '该用例集已入库且只读；如需处理改版，请从版本历史新建改版草稿后再评审。'
  if (group.status === 'cancelled') return '该用例集已废弃，不再发起新的评审。'
  return '当前状态不满足发起人工评审的条件。'
}

function impactStatusLabel(status: string): string {
  if (status === 'generated') return '草稿'
  if (status === 'confirmed') return '已入库'
  if (status === 'cancelled') return '已废弃'
  return status || '状态未知'
}

function locationText(row: RequirementImpactRow): string {
  return [row.module, row.submodule, row.feature_point].filter(Boolean).join(' / ')
}

function confirmSelectedReviews(): void {
  const ids = selectedSelectableIds.value
  if (!ids.length || submitting.value) return
  const targets = groups.value.filter(group => ids.includes(group.id) && group.revision !== null)
  dialog.warning({
    title: '发起需求变更复核',
    content: `将为所选 ${targets.length} 个草稿用例集各创建一份人工评审请求，默认由你本人负责；当前批量操作不会通知其他成员。已入库集合不会改变。`,
    positiveText: '发起复核',
    negativeText: '取消',
    onPositiveClick: async () => {
      await submitReviews(targets)
    },
  })
}

/** 每个集合独立调用既有评审接口；部分失败只保留失败项供人工重试，不自动重复提交成功项。 */
async function submitReviews(targets: RequirementImpactGroup[]): Promise<void> {
  if (submitting.value) return
  const generation = reviewGeneration
  const impactKey = `${props.impact.base_id}:${props.impact.target_id}`
  const stillCurrent = () => generation === reviewGeneration
    && impactKey === `${props.impact.base_id}:${props.impact.target_id}`
  setSubmitting(true)
  batchMessage.value = ''
  let succeeded = 0
  let failed = 0
  for (const group of targets) {
    if (!stillCurrent()) return
    if (group.revision === null) continue
    outcomes[group.id] = { kind: 'working', text: '正在发起人工评审…' }
    try {
      await api.caseReviews.createRequest(group.id, {
        expected_revision: group.revision,
        note: buildImpactReviewNote(group, props.impact),
      })
      if (!stillCurrent()) return
      succeeded += 1
      outcomes[group.id] = { kind: 'success', text: '已发起人工评审，默认由你本人负责。' }
      selectedIds.value = selectedIds.value.filter(id => id !== group.id)
    } catch (err: unknown) {
      if (!stillCurrent()) return
      failed += 1
      outcomes[group.id] = { kind: 'error', text: getErrorMessage(err, '发起复核失败，请核对最新修订后重试') }
    }
  }
  if (stillCurrent()) {
    selectedIds.value = selectedIds.value.filter(id => outcomes[id]?.kind === 'error')
    batchMessage.value = failed
      ? `已发起 ${succeeded} 个，失败 ${failed} 个。失败项保留勾选，请核对原因后手动重试。`
      : `已发起 ${succeeded} 个人工评审请求。`
    setSubmitting(false)
  }
  if (succeeded) message.success(`已发起 ${succeeded} 个需求变更复核`)
  if (failed) message.warning(`${failed} 个用例集未发起，请查看卡片内原因`)
}

/** 浏览器端生成 Markdown，不上传原文或用例正文；清单保留截断和不完整提示。 */
function downloadChecklist(): void {
  const markdown = buildRequirementImpactMarkdown(props.impact)
  const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  const safeName = (props.impact.diff.target_name || props.impact.target_id)
    .replace(/[\\/:*?"<>|]/g, '_')
    .slice(0, 80)
  anchor.href = url
  anchor.download = `需求变更复核清单-${safeName || '当前版本'}.md`
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
</script>

<style scoped>
.impact-review {
  display: grid;
  gap: 12px;
  font-size: 16px;
}

.impact-head,
.impact-set {
  border: 1px solid var(--border, #dfe3e8);
  border-radius: 8px;
  padding: 12px;
  background: var(--bg-card, transparent);
}

.impact-head strong,
.impact-set-title strong {
  font-size: 16px;
}

.impact-boundary,
.impact-muted,
.impact-block-reason,
.impact-empty,
.impact-incomplete {
  color: var(--text-secondary);
  line-height: 1.6;
}

.impact-boundary {
  margin: 6px 0 0;
}

.impact-warning,
.impact-incomplete {
  color: var(--accent-warning, #9a6a18);
}

.impact-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.impact-toolbar-spacer {
  flex: 1;
}

.impact-select-all,
.impact-set-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
}

.impact-select-all input,
.impact-set-check input {
  width: 18px;
  height: 18px;
}

.impact-batch-result {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--bg-elevated, rgba(15, 23, 42, 0.04));
  line-height: 1.5;
}

.impact-set-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.impact-set-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 220px;
  flex-wrap: wrap;
}

.impact-open-link {
  color: var(--accent-primary, #245b8f);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.impact-chip {
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  padding: 1px 7px;
  border: 1px solid var(--border, #dfe3e8);
  border-radius: 999px;
  font-size: 14px;
  color: var(--text-secondary);
}

.impact-block-reason {
  margin: 8px 0 0;
  padding: 7px 9px;
  border-left: 3px solid var(--border-strong, #aeb7c2);
  background: var(--bg-elevated, rgba(15, 23, 42, 0.03));
}

.impact-outcome {
  margin: 8px 0 0;
  padding: 7px 9px;
  border-radius: 6px;
  line-height: 1.5;
}

.impact-outcome.is-success {
  color: var(--accent-success, #2f6b52);
  background: rgba(47, 107, 82, 0.1);
}

.impact-outcome.is-error {
  color: var(--accent-danger, #a33f3a);
  background: rgba(163, 63, 58, 0.1);
}

.impact-rows {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}

.impact-row {
  border-top: 1px solid var(--border-subtle, #edf0f3);
  padding-top: 8px;
}

.impact-row-main,
.impact-case-line {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  line-height: 1.55;
}

.impact-req {
  font-weight: 700;
}

.impact-change-type {
  color: var(--accent-warning, #8b5e16);
  font-weight: 600;
}

.impact-change-type.is-removed {
  color: var(--accent-danger, #a33f3a);
}

.impact-case-line {
  margin-top: 3px;
}

.impact-diff-line {
  margin-top: 3px;
  color: var(--text-secondary);
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.impact-expand {
  margin-top: 8px;
}

.impact-empty,
.impact-incomplete {
  margin: 8px 0 0;
}

@media (max-width: 640px) {
  .impact-toolbar-spacer {
    display: none;
  }

  .impact-toolbar .btn {
    width: 100%;
  }

  .impact-open-link {
    width: 100%;
  }
}
</style>
