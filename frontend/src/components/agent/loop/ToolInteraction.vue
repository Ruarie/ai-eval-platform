<template>
  <section class="interaction" aria-live="polite">
    <p v-if="interaction.restricted">交互内容受权限限制。</p>
    <template v-else>
      <strong>{{ titles[interaction.kind] }}</strong>
      <!-- 意图说明：模型为什么需要这一步。只有参数 JSON 时用户无法判断要不要批准。 -->
      <p v-if="interaction.kind === 'approval' && intentText" class="interaction-intent">{{ intentText }}</p>
      <p v-if="interaction.kind === 'approval'" class="interaction-meta">
        <span v-if="interaction.permission_tier">权限档位：{{ tierLabels[interaction.permission_tier] || interaction.permission_tier }}</span>
        <span v-if="interaction.risk_level"> · 风险等级：{{ interaction.risk_level }}</span>
        <span v-if="interaction.risk_level === 'code'">（破坏性命令在所有档位都需批准）</span>
      </p>
      <p v-if="testcaseSpec" class="interaction-meta">
        最多生成 {{ testcaseSpec.max_count ?? 45 }} 条
        <span> · 策略配比：{{ strategySummary || '默认配比' }}</span>
      </p>
      <template v-if="confirmationSummary">
        <p v-if="confirmationSummary.model" class="interaction-meta generation-model">生成模型：{{ confirmationSummary.model }}</p>
        <p class="interaction-meta">来源：{{ confirmationSummary.source }}<span v-if="confirmationSummary.textChars">（{{ confirmationSummary.textChars }} 字符）</span> · {{ confirmationSummary.range }}</p>
        <p v-if="!interaction.resolved && confirmationSummary.willTruncate" class="interaction-intent">
          仅前 20000 字符会参与生成。若需覆盖全文，请先拆分需求。
        </p>
      </template>
      <details v-if="interaction.display"><summary>查看参数详情</summary><pre>{{ confirmationSummary?.details ?? JSON.stringify(interaction.display, null, 2) }}</pre></details>
      <form v-if="interaction.kind === 'question' && !interaction.resolved" @submit.prevent="answer">
        <fieldset v-for="q in interaction.questions || []" :key="q.id" :disabled="disabled">
          <legend>{{ q.question || q.title }}{{ q.required === false ? '（选填）' : '' }}</legend>
          <template v-if="q.type !== 'text' && q.options?.length">
            <label v-for="option in q.options" :key="option.label"><input :type="q.type === 'checkbox' ? 'checkbox' : 'radio'" :name="interaction.key + q.id" :value="option.label" @change="choose(q.id, option.label, q.type === 'checkbox', ($event.target as HTMLInputElement).checked)" />{{ option.label }}<small v-if="option.description"> · {{ option.description }}</small></label>
          </template>
          <textarea v-else v-model="values[q.id]" :aria-label="q.question || q.title" :required="q.required !== false" rows="2" />
        </fieldset>
        <button class="loop-primary" :disabled="disabled">提交回答</button>
      </form>
      <div v-else-if="!interaction.resolved" class="interaction-actions">
        <template v-if="interaction.kind === 'approval'"><button :disabled="disabled" class="loop-primary" @click="respond({decision:'allow'})">允许一次</button><button :disabled="disabled" @click="respond({decision:'deny'})">拒绝</button><button :disabled="disabled" @click="respond({decision:'always'})">本连接持续允许</button></template>
        <template v-else><button :disabled="disabled" class="loop-primary" @click="respond({decision:'confirm'})">确认执行</button><button :disabled="disabled" @click="respond({decision:'reject'})">拒绝</button></template>
      </div>
      <p v-if="interaction.resolved">{{ decisionLabel }}<span v-if="interaction.answers"> · {{ JSON.stringify(interaction.answers) }}</span></p>
      <small v-else>{{ interaction.submitting ? '已提交，等待权威结果' : expired ? '交互已到期，等待服务端结算' : !canControl ? '当前连接没有控制权' : '操作仅在本回合和有效期内生效' }}</small>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, reactive, ref, onBeforeUnmount } from 'vue'
import type { Data, InteractionRecord } from '../../../api/agentLoopTypes'
import type { TaskSpec } from '../../../api/types'
import { taskConfirmationSummary } from '../../../agent/loop/taskPresentation'
const props = defineProps<{ interaction: InteractionRecord; task?: Data | null; canControl: boolean; online: boolean }>()
const emit = defineEmits<{ respond: [InteractionRecord, Data] }>()
const now = ref(Date.now()), timer = setInterval(() => { now.value = Date.now() }, 1000)
onBeforeUnmount(() => clearInterval(timer))
const values = reactive<Record<string, string>>({}), selected = reactive<Record<string, string[]>>({})
const titles: Record<string, string> = { approval: '工具权限确认', question: '补充信息', task_confirmation: '确认任务规格' }
const taskDecisions: Record<string, string> = {
  confirm: '已确认生成', reject: '已拒绝，未入队', cancelled: '已取消确认',
  expired: '确认已过期', failed: '确认未生效，请重新发起生成',
}
const decisionLabel = computed(() => {
  const value = props.interaction.decision || props.interaction.outcome
  if (props.interaction.kind !== 'task_confirmation') return value || '已回答'
  return value && Object.prototype.hasOwnProperty.call(taskDecisions, value) ? taskDecisions[value] : '本次确认已结束'
})
const tierLabels: Record<string, string> = { tier1: '档1 请求批准', tier2: '档2 帮我批准', tier3: '档3 完全访问' }

// 确认卡先回答「要做什么」：优先用模型给的工具 description，其次命令摘要，
// 都没有时退回参数名列表，避免只丢一坨 JSON 让用户自己猜。
const intentText = computed(() => {
  const display = props.interaction.display as Record<string, unknown> | null | undefined
  if (!display || typeof display !== 'object') return ''
  const tool = typeof display.tool === 'string' ? display.tool.trim() : ''
  const desc = typeof display.description === 'string' ? display.description.trim() : ''
  const prefix = tool ? `意图：${tool} · ` : '意图：'
  if (desc) return `${prefix}${desc}`
  const command = typeof display.command === 'string' ? display.command.trim() : ''
  if (command) {
    return `${prefix}${command.length > 80 ? `${command.slice(0, 79)}…` : command}`
  }
  const keys = Object.keys(display).filter(key => key !== 'tool')
  return keys.length ? `${prefix}使用参数 ${keys.join('、')}` : ''
})
const expired = computed(() => props.interaction.expires_at && props.interaction.expires_at * 1000 <= now.value)
const disabled = computed(() => !props.canControl || !props.online || expired.value || props.interaction.submitting || props.interaction.resolved || !props.interaction.nonce)
const testcaseSpec = computed<TaskSpec | null>(() => {
  if (props.interaction.kind !== 'task_confirmation') return null
  const display = props.interaction.display as { kind?: string; spec?: TaskSpec } | undefined
  return display?.kind === 'testcase' && display.spec ? display.spec : null
})
const confirmationSummary = computed(() => testcaseSpec.value && props.interaction.display
  ? taskConfirmationSummary(props.interaction.display, props.task) : null)
const strategyLabels: Record<string, string> = {
  positive: '正向', negative: '反向', boundary: '边界',
  equivalence: '等价类', state: '状态迁移', scenario: '场景',
}
const strategySummary = computed(() => Object.entries(testcaseSpec.value?.strategy_weights || {})
  .filter(([, weight]) => weight > 0)
  .map(([key, weight]) => `${strategyLabels[key] || key} ${weight}%`).join('、'))
/** 多选用标签数组往返，含逗号的标签不能拆分。 */
function choose(id: string, label: string, multiple: boolean, checked: boolean) { selected[id] = multiple ? [...(selected[id] || []).filter(v => v !== label), ...(checked ? [label] : [])] : [label] }
function answer() { respond({ answers: (props.interaction.questions || []).map((q: Data) => ({ question_id: q.id, answer: q.type === 'checkbox' ? selected[q.id] || [] : selected[q.id]?.[0] || values[q.id] || '' })) }) }
function respond(data: Data) { if (!disabled.value) emit('respond', props.interaction, data) }
</script>
<style scoped>
.generation-model { overflow-wrap: anywhere; }
.interaction{border-top:1px solid #dbe8e1;margin-top:12px;padding:14px 0 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:260px;overflow:auto}.interaction-actions{display:flex;flex-wrap:wrap;gap:8px}button{padding:7px 12px;border:1px solid #cdded5;border-radius:7px;cursor:pointer;background:transparent}button:disabled{opacity:.5;cursor:default}fieldset{border:0;padding:10px 0}label{display:block;padding:5px}textarea{width:100%;box-sizing:border-box}small{display:block;color:#64748b;margin-top:8px}
</style>
