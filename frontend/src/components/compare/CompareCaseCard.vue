<template>
  <article
    :id="item ? `compare-${side}-${index}` : undefined"
    class="mc-case"
    :class="{ 'mc-case-selected': selected, 'mc-case-empty': !item }"
  >
    <template v-if="item">
      <header class="mc-case-head">
        <label
          ><input
            type="checkbox"
            :checked="selected"
            :disabled="disabled"
            :aria-label="`选择 ${side.toUpperCase()}-${index + 1}`"
            @change="requestSelect"
          />
          {{ side.toUpperCase() }}-{{ index + 1 }} · {{ selected ? '已选择' : '选择候选' }}</label
        >
        <span class="mc-tag">{{ item.strategy || '策略未填写' }}</span>
      </header>
      <dl class="mc-fields">
        <div
          v-for="[key, label] in comparisonFields"
          :key="key"
          :class="{ 'mc-field-diff': differentFields.includes(key) }"
        >
          <dt>{{ label }}<span v-if="differentFields.includes(key)"> · 文字不同</span></dt>
          <dd
            :class="{
              'mc-clamped': !expanded.has(key),
              'mc-missing': item[key] === '' || item[key] == null,
            }"
          >
            {{ comparisonValue(item[key]) }}
          </dd>
          <button
            v-if="
              comparisonValue(item[key]).length > 100 ||
              comparisonValue(item[key]).split('\n').length > 4
            "
            class="mc-text-button"
            type="button"
            :aria-expanded="expanded.has(key)"
            @click="toggle(key)"
          >
            {{ expanded.has(key) ? '收起' : '展开' }}{{ label }}全文
          </button>
        </div>
      </dl>
      <details v-if="extras.length" class="mc-extra">
        <summary>扩展业务字段（{{ extras.length }}）</summary>
        <dl>
          <div v-for="[key, value] in extras" :key="key">
            <dt>{{ key }}</dt>
            <dd>{{ comparisonValue(value) }}</dd>
          </div>
        </dl>
      </details>
      <details v-if="findings.length" class="mc-findings">
        <summary>结构提示 {{ findings.length }} 项 · 非业务评审</summary>
        <ul>
          <li v-for="finding in findings" :key="finding.code + finding.field">
            <p>{{ finding.message }}</p>
            <blockquote v-if="finding.evidence">{{ finding.evidence }}</blockquote>
          </li>
        </ul>
      </details>
    </template>
    <p v-else class="mc-muted">
      本行没有找到可保守对齐的 {{ side.toUpperCase() }} 候选；不等于该模型未覆盖此需求。
    </p>
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { CaseCompareFinding, TestCaseInput } from '../../api/types'
import {
  comparisonFields,
  comparisonValue,
  type ComparisonSide,
} from '../../utils/modelCaseCompare'

/** 单条原始候选的展示属性；选择、差异与结构提示分别是独立事实。 */
const props = defineProps<{
  item: TestCaseInput | null
  side: ComparisonSide
  index: number
  selected: boolean
  disabled: boolean
  differentFields: string[]
  findings: CaseCompareFinding[]
}>()
const emit = defineEmits<{ select: [] }>()
const expanded = ref(new Set<string>())
const known = new Set<string>([
  ...comparisonFields.map(([key]) => key),
  'strategy',
  'id',
  'case_set_id',
  'mapped',
  'pending',
  'pending_complete',
  'sort_order',
  'selected',
  'created_at',
  'updated_at',
])
// 原始业务扩展完整展示，包括 false/0，不把选择状态或服务端身份展示成业务字段。
const extras = computed(() => Object.entries(props.item || {}).filter(([key]) => !known.has(key)))

/** 原生勾选先还原受控值，父级拒绝超限选择时也不能留下虚假的勾选状态。 */
function requestSelect(event: Event) {
  (event.target as HTMLInputElement).checked = props.selected
  emit('select')
}

/** 全文展开只改变本卡片展示，不裁剪或改写候选正文。 */
function toggle(key: string) {
  const next = new Set(expanded.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  expanded.value = next
}
</script>
