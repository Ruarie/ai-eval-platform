<template>
  <section class="pilot-section" aria-labelledby="pilot-review-title">
    <div class="pilot-section-head">
      <div>
        <h2 id="pilot-review-title">2. 核对证据与分支线索</h2>
        <p>编号、标题和词面命中只帮助定位原文；是否真正覆盖仍由你判断。</p>
      </div>
      <span class="pilot-clue-badge">确定性线索，不是质量评分</span>
    </div>

    <div class="pilot-review-summary" aria-label="证据分析摘要">
      <div>
        <strong>{{ evidence.summary.caseCount }}</strong>
        <span>条候选</span>
      </div>
      <div>
        <strong>{{ evidence.summary.requirementCount }}</strong>
        <span>条编号需求</span>
      </div>
      <div>
        <strong>{{ evidence.summary.linkedCaseCount }}</strong>
        <span>条命中来源线索</span>
      </div>
      <div :class="{ warning: evidence.summary.branchGapCount > 0 }">
        <strong>{{ evidence.summary.branchGapCount }}</strong>
        <span>个待复核分支线索</span>
      </div>
    </div>

    <div v-if="source.source_truncated" class="pilot-alert warning">
      原需求超过 20,000 字符，本次只基于平台实际保留的范围分析；不要把它当作完整覆盖结论。
    </div>

    <details v-if="evidence.requirements.length" class="pilot-requirement-panel" open>
      <summary>
        查看需求原文与分支提示
        <span>{{ evidence.requirements.length }} 条</span>
      </summary>
      <div class="pilot-requirement-list">
        <article
          v-for="requirement in evidence.requirements"
          :key="requirement.requirementId"
          class="pilot-requirement-row"
        >
          <div class="pilot-requirement-title">
            <span class="pilot-req-no">{{ requirement.reqNo }}</span>
            <strong>{{ requirement.title }}</strong>
            <span class="pilot-req-count">
              {{ requirement.selectedCaseKeys.length }}/{{ requirement.caseKeys.length }} 条已选候选有关联线索
            </span>
          </div>
          <p>{{ requirement.evidence }}</p>
          <ul v-if="requirement.gaps.length" class="pilot-gap-list">
            <li v-for="gap in requirement.gaps" :key="`${requirement.requirementId}-${gap.kind}`">
              <strong>{{ gap.label }}：</strong>{{ gap.detail }}
            </li>
          </ul>
        </article>
      </div>
    </details>

    <div v-else class="pilot-empty-note">
      没有从来源中识别到 FR-/NFR-/BR-/SR- 编号。仍可逐条检查格式，但无法提供来源关联或改版影响线索。
    </div>

    <div class="pilot-review-toolbar">
      <div class="pilot-segmented compact" role="tablist" aria-label="候选用例筛选">
        <button
          v-for="item in filters"
          :key="item.value"
          type="button"
          role="tab"
          :aria-selected="filter === item.value"
          :class="{ active: filter === item.value }"
          @click="filter = item.value"
        >
          {{ item.label }} {{ item.count }}
        </button>
      </div>
      <div class="pilot-selection-actions">
        <button type="button" class="btn btn-ghost btn-sm" @click="selectAll">全选</button>
        <button type="button" class="btn btn-ghost btn-sm" @click="selectNone">全不选</button>
      </div>
    </div>

    <TransitionGroup name="case-list-stagger" tag="div" class="pilot-case-list">
      <article
        v-for="row in visibleCases"
        :key="row.key"
        :class="['pilot-case-row', { selected: selectedKeys.has(row.key), expanded: expandedKey === row.key }]"
      >
        <div class="pilot-case-head">
          <label class="pilot-checkbox">
            <input
              type="checkbox"
              :checked="selectedKeys.has(row.key)"
              :aria-label="`选择候选：${row.item.name || `第 ${row.index + 1} 条`}`"
              @change="toggleSelected(row.key)"
            />
          </label>
          <div class="pilot-case-main">
            <div class="pilot-case-badges">
              <span class="pilot-strategy-badge">{{ row.item.strategy }}</span>
              <span class="pilot-priority-badge">{{ row.item.priority }}</span>
              <span v-if="row.item.module" class="pilot-module-label">{{ row.item.module }}</span>
            </div>
            <h3>{{ row.item.name || '未命名候选用例' }}</h3>
            <p v-if="row.finding?.matchedTerms.length" class="pilot-evidence-line">
              {{ row.finding.matchedTerms.join(' · ') }}
            </p>
            <p v-else-if="source.requirements.length" class="pilot-evidence-line muted">
              未命中编号或词面线索
            </p>
            <ul v-if="row.finding?.warnings.length" class="pilot-warning-list">
              <li v-for="warning in row.finding.warnings" :key="warning">{{ warning }}</li>
            </ul>
          </div>
          <button
            type="button"
            class="btn btn-secondary btn-sm"
            :aria-expanded="expandedKey === row.key"
            @click="expandedKey = expandedKey === row.key ? '' : row.key"
          >
            {{ expandedKey === row.key ? '收起' : '编辑字段' }}
          </button>
        </div>

        <div v-if="expandedKey === row.key" class="pilot-case-editor">
          <label>
            <span>用例名称</span>
            <input
              class="pilot-input"
              :value="row.item.name"
              maxlength="200"
              @input="updateField(row.index, 'name', $event)"
            />
          </label>
          <div class="pilot-editor-grid three">
            <label>
              <span>模块</span>
              <input class="pilot-input" :value="row.item.module" @input="updateField(row.index, 'module', $event)" />
            </label>
            <label>
              <span>子模块</span>
              <input class="pilot-input" :value="row.item.submodule || ''" @input="updateField(row.index, 'submodule', $event)" />
            </label>
            <label>
              <span>测试点描述</span>
              <input
                class="pilot-input"
                :value="row.item.feature_point || ''"
                @input="updateField(row.index, 'feature_point', $event)"
              />
            </label>
          </div>
          <label>
            <span>前提条件</span>
            <textarea
              class="pilot-textarea compact"
              rows="2"
              :value="row.item.precondition || ''"
              @input="updateField(row.index, 'precondition', $event)"
            />
          </label>
          <label>
            <span>操作步骤</span>
            <textarea
              class="pilot-textarea compact"
              rows="4"
              :value="row.item.steps || ''"
              @input="updateField(row.index, 'steps', $event)"
            />
          </label>
          <label>
            <span>预期结果</span>
            <textarea
              class="pilot-textarea compact"
              rows="3"
              :value="row.item.expected"
              @input="updateField(row.index, 'expected', $event)"
            />
          </label>
        </div>
      </article>
    </TransitionGroup>
    <div v-if="!visibleCases.length" class="pilot-empty-note">当前筛选下没有候选用例。</div>

    <div v-if="validationError" class="pilot-alert error" role="alert">{{ validationError }}</div>
    <div class="pilot-save-bar">
      <label v-if="source.requirements.length" class="pilot-monitor-toggle">
        <input v-model="monitorChanges" type="checkbox" :disabled="!canMonitorChanges" />
        <span>
          <strong>启用需求版本监测</strong>
          <small v-if="canMonitorChanges">保存后把当前基线绑定到草稿，并确认上面的高置信度词面关联；以后改版即可查看受影响用例。</small>
          <small v-else>需求基线确认与改版派生由团队负责人或管理员执行；本次可先保存草稿和导出。</small>
        </span>
      </label>
      <div class="pilot-save-action">
        <span>已选择 {{ selectedKeys.size }} / {{ editableCases.length }} 条</span>
        <button class="btn btn-primary" type="button" :disabled="busy || selectedKeys.size === 0" @click="submitSave">
          {{ busy ? '正在保存…' : '保存为草稿' }}
        </button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import type { CaseCompareSourceResult, TestCase, TestCaseInput } from '../../api/types.ts'
import {
  analyzePilotEvidence,
  pilotCaseKey,
  toPilotCaseInput,
  type PilotEvidenceReport,
} from '../../utils/pilot.ts'

const props = defineProps<{
  source: CaseCompareSourceResult
  candidates: TestCase[]
  jobId?: string
  busy?: boolean
  canMonitorChanges: boolean
}>()

const emit = defineEmits<{
  save: [payload: {
    cases: TestCaseInput[]
    evidence: PilotEvidenceReport
    monitorChanges: boolean
  }]
}>()

type CaseFilter = 'all' | 'warnings' | 'selected'

const editableCases = ref<TestCase[]>(props.candidates.map((item) => ({ ...item })))
const selectedKeys = ref<Set<string>>(new Set(editableCases.value.map((item, index) => pilotCaseKey(item, index))))
const expandedKey = ref('')
const filter = ref<CaseFilter>('all')
const monitorChanges = ref(props.canMonitorChanges && props.source.requirements.length > 0)
const validationError = ref('')

const evidence = computed(() => analyzePilotEvidence(
  props.source.requirements,
  editableCases.value,
  selectedKeys.value,
))

const findingByKey = computed(() => new Map(evidence.value.cases.map((item) => [item.caseKey, item])))

const rows = computed(() => editableCases.value.map((item, index) => ({
  item,
  index,
  key: pilotCaseKey(item, index),
  finding: findingByKey.value.get(pilotCaseKey(item, index)),
})))

const warningCount = computed(() => evidence.value.cases.filter((item) => item.warnings.length > 0).length)

const filters = computed<Array<{ value: CaseFilter; label: string; count: number }>>(() => [
  { value: 'all', label: '全部', count: rows.value.length },
  { value: 'warnings', label: '有提示', count: warningCount.value },
  { value: 'selected', label: '已选择', count: selectedKeys.value.size },
])

const visibleCases = computed(() => rows.value.filter((row) => {
  if (filter.value === 'warnings') return Boolean(row.finding?.warnings.length)
  if (filter.value === 'selected') return selectedKeys.value.has(row.key)
  return true
}))

function toggleSelected(key: string): void {
  const next = new Set(selectedKeys.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  selectedKeys.value = next
  validationError.value = ''
}

function selectAll(): void {
  selectedKeys.value = new Set(rows.value.map((row) => row.key))
  validationError.value = ''
}

function selectNone(): void {
  selectedKeys.value = new Set()
  validationError.value = ''
}

type EditableField = 'name' | 'module' | 'submodule' | 'feature_point' | 'precondition' | 'steps' | 'expected'

function updateField(index: number, field: EditableField, event: Event): void {
  const target = event.target as HTMLInputElement | HTMLTextAreaElement
  editableCases.value[index] = {
    ...editableCases.value[index],
    [field]: target.value,
  }
  validationError.value = ''
}

function submitSave(): void {
  const chosen = editableCases.value.filter((item, index) => selectedKeys.value.has(pilotCaseKey(item, index)))
  if (!chosen.length) {
    validationError.value = '至少选择一条候选后才能保存草稿。'
    return
  }
  const invalid = chosen.findIndex((item) => (
    !item.name.trim() || !item.expected.trim() || !item.strategy.trim() || !item.priority.trim()
  ))
  if (invalid >= 0) {
    validationError.value = `第 ${invalid + 1} 条已选候选用例缺少名称、策略、分类或预期结果，请先修正。`
    return
  }
  validationError.value = ''
  emit('save', {
    cases: chosen.map(toPilotCaseInput),
    evidence: evidence.value,
    monitorChanges: monitorChanges.value && props.canMonitorChanges && props.source.requirements.length > 0,
  })
}
</script>
