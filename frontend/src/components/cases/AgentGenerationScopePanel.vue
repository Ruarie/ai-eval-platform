<template>
  <section class="agent-scope" aria-label="智能体生成范围">
    <div>
      <strong>智能体生成范围</strong>
      <template v-if="scope">
        <p>{{ completeCount }} / {{ scope.batches.length }} 批完整返回<span v-if="completeCount < scope.batches.length"> · 部分可审</span></p>
        <p v-if="completeCount < scope.batches.length">部分返回 {{ counts.partial }} 批 · 失败 {{ counts.failed }} 批 · 未执行 {{ counts.not_run }} 批</p>
        <p v-if="scope.source_truncated">来源仅前 20000 字符参与生成；未读取部分请重新提供原文。</p>
        <p>批次状态反映生成过程，不代表业务分支覆盖或测试通过。</p>
      </template>
      <p v-else>历史任务没有生成范围明细，请结合原文人工核对。</p>
    </div>
    <div v-if="canEdit" class="agent-scope-actions">
      <button class="btn btn-secondary btn-md" type="button" @click="$emit('coverage')">核对需求覆盖</button>
      <button class="btn btn-secondary btn-md" type="button" :disabled="disabled || busy" @click="showInput = !showInput">提供原文补生成</button>
    </div>
    <div v-if="showInput && canEdit" class="agent-scope-source">
      <label for="agent-supplement-source">需要补生成的需求原文</label>
      <textarea id="agent-supplement-source" v-model="source" rows="3" :disabled="disabled || busy" />
      <p>只发送此处原文，最多 20000 字符；候选仍需人工采纳。</p>
      <p v-if="selection.length > SUPPLEMENT_SOURCE_LIMIT">内容超出 20000 字符，请分次补充。</p>
      <button class="btn btn-secondary btn-md" type="button" :disabled="disabled || busy || !selection.valid" @click="$emit('supplement', selection.text)">
        {{ busy ? '正在补生成…' : '只为此原文补生成' }}
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AgentGenerationScope } from '../../api/types'
import { supplementSource, SUPPLEMENT_SOURCE_LIMIT } from '../../utils/caseSupplement'
const props = defineProps<{ scope?: AgentGenerationScope | null; canEdit: boolean; disabled: boolean; busy: boolean }>()
defineEmits<{ coverage: []; supplement: [text: string] }>()
const showInput = ref(false)
const source = ref('')
const selection = computed(() => supplementSource([source.value]))
const completeCount = computed(() => props.scope?.batches.filter(batch => batch.status === 'completed').length ?? 0)
const counts = computed(() => ({
  partial: props.scope?.batches.filter(batch => batch.status === 'partial').length ?? 0,
  failed: props.scope?.batches.filter(batch => batch.status === 'failed').length ?? 0,
  not_run: props.scope?.batches.filter(batch => batch.status === 'not_run').length ?? 0,
}))
</script>

<style scoped>
.agent-scope { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px; border-bottom: 1px solid var(--border); color: var(--text-primary); font-size: 16px; }
.agent-scope p { margin: 4px 0 0; line-height: 1.5; }
.agent-scope-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.agent-scope-source { flex: 1 0 100%; display: grid; gap: 8px; }
.agent-scope-source textarea { width: 100%; box-sizing: border-box; font: inherit; color: inherit; background: var(--bg-surface); border: 1px solid var(--border); border-radius: 6px; padding: 8px; }
.agent-scope-source button { justify-self: start; }
</style>
