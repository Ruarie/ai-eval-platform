<template>
  <section class="gap-panel" aria-label="本轮生成范围与补漏">
    <h3>本轮生成范围与补漏</h3>
    <p>范围与关联线索来自本轮生成时的快照，不代表完整分支覆盖或测试通过。</p>
    <p v-if="sourceTruncated" class="gap-warning">
      未读取来源：仅前 20000 字符参与本轮生成。用下方原文输入补选未读取的内容。
    </p>
    <p v-if="!scope">本轮没有范围明细，可粘贴认为需要补充的需求原文。</p>
    <template v-else>
      <p>{{ completedCount }} / {{ scope.batches.length }} 批完整返回 · {{ linkedCount }} / {{ scope.requirements.length }} 条有候选关联线索</p>
      <p v-if="scope.requirements_truncated" class="gap-warning">原文条目索引受限；未列出的条目没有在此核对。</p>
      <p v-else-if="!scope.requirements.length">未识别到可核对的编号、列表或约束，不代表没有缺口。</p>
      <details v-for="group in groups" :key="group.label" :open="group.items.length <= 6" class="gap-group">
        <summary>{{ group.label }}（{{ group.items.length }}）</summary>
        <div class="gap-items">
          <label v-for="item in group.items" :key="item.id" class="gap-item">
            <input v-model="selected" type="checkbox" :value="item.id" :disabled="blocked" :aria-label="`补生成 ${item.title}`" />
            <span><strong>{{ item.title }}</strong><span v-if="item.text !== item.title">{{ item.text }}</span></span>
          </label>
        </div>
      </details>
    </template>
    <details class="gap-manual" :open="sourceTruncated || undefined">
      <summary>粘贴要补的需求原文</summary>
      <button v-if="unreadText" class="btn btn-secondary btn-sm" type="button" :disabled="blocked || !!extra.trim()" @click="extra = unreadText">
        载入粘贴原文的下一段
      </button>
      <n-input v-model:value="extra" :disabled="blocked" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }"
        :input-props="{ 'aria-label': '补生成原文' }" placeholder="只粘贴需要补生成的原文，不会发送整份需求" />
    </details>
    <details v-if="source.length" class="gap-preview">
      <summary>核对将发送的片段（{{ source.length }} 字符）</summary>
      <pre>{{ source.text }}</pre>
    </details>
    <p v-if="source.length > SUPPLEMENT_SOURCE_LIMIT" class="gap-warning">超出 20000 字符，请分次选择，内容不会静默裁剪。</p>
    <p v-if="!remaining" class="gap-warning">候选已达 80 条，请先审核保存或移除不需要的候选。</p>
    <div class="gap-actions">
      <button class="btn btn-secondary btn-md" type="button" :disabled="blocked || !source.valid || !remaining" @click="start">
        {{ busy ? '正在补生成…' : '只为选中片段补生成' }}
      </button>
      <span>最多追加 {{ Math.min(remaining, SUPPLEMENT_MAX_CASES) }} 条候选，不替换原候选或自动保存。</span>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CaseGenerationScope } from '../../api/types'
import { supplementSource, SUPPLEMENT_MAX_CASES, SUPPLEMENT_SOURCE_LIMIT } from '../../utils/caseSupplement'

const props = defineProps<{
  scope?: CaseGenerationScope | null
  sourceTruncated: boolean
  unreadText?: string
  disabled: boolean
  busy: boolean
  remaining: number
  resetKey: number
}>()
const emit = defineEmits<{ supplement: [text: string] }>()
const selected = ref<string[]>([])
const extra = ref('')
const blocked = computed(() => props.disabled || props.busy)
const completedCount = computed(() => props.scope?.batches.filter(row => row.status === 'completed').length ?? 0)
const linkedCount = computed(() => props.scope?.requirements.filter(row => row.candidate_count > 0).length ?? 0)
const groups = computed(() => {
  // 分开显示实际批次状态与启发式关联提示，历史记录不受本地候选编辑影响。
  const batches = props.scope?.batches ?? []
  const entries = [
    ...(['failed', 'not_run', 'partial'] as const).map((status, index) => ({
      label: ['批次失败', '批次未执行', '批次部分返回'][index],
      items: batches.filter(row => row.status === status && row.source_text?.trim())
        .map(row => ({ id: row.id, title: row.title, text: row.source_text! })),
    })),
    { label: '未找到候选关联线索', items: (props.scope?.requirements ?? []).filter(row => !row.candidate_count)
      .map(row => ({ id: row.id, title: row.title, text: row.evidence })) },
  ]
  return entries.filter(group => group.items.length)
})
const source = computed(() => supplementSource([
  ...groups.value.flatMap(group => group.items.filter(row => selected.value.includes(row.id)).map(row => row.text)), extra.value,
]))
watch(() => [props.scope, props.resetKey], () => { selected.value = []; extra.value = '' })

/** 预览与发起使用同一份内容；单飞与候选提交由外层向导管理。 */
function start() {
  if (!blocked.value && source.value.valid && props.remaining > 0) emit('supplement', source.value.text)
}
</script>

<style scoped>
.gap-panel { display: grid; gap: 12px; padding: 14px; border: 1px solid var(--border); border-radius: 10px; margin: 0 0 16px; color: var(--text-primary); }
.gap-panel h3, .gap-panel p { margin: 0; }
.gap-panel, .gap-panel :is(p, label, summary, pre) { font-size: 16px; line-height: 1.5; overflow-wrap: anywhere; }
.gap-warning { font-weight: 600; }
.gap-group summary { font-weight: 600; }
.gap-items { display: grid; gap: 8px; max-height: 300px; overflow: auto; margin-top: 8px; }
.gap-item { display: flex; align-items: flex-start; gap: 10px; padding: 8px; border: 1px solid var(--border); border-radius: 8px; }
.gap-item input { flex: none; inline-size: 16px; block-size: 16px; margin-top: 4px; }
.gap-item span { display: block; min-width: 0; white-space: pre-wrap; }
.gap-manual > :not(summary), .gap-preview pre { margin: 8px 0 0; }
.gap-panel summary { cursor: pointer; }
.gap-preview pre { max-height: 160px; overflow: auto; white-space: pre-wrap; font-family: inherit; }
.gap-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
</style>
