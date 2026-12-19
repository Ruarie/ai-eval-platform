<template>
  <section class="evidence-panel" aria-labelledby="case-evidence-title">
    <div class="evidence-heading">
      <div>
        <h3 id="case-evidence-title">需求证据与分支缺口</h3>
        <p>按当前已选候选实时核对；编号和词面命中只用于定位原文，不是覆盖率或质量评分。</p>
      </div>
      <span class="evidence-badge">确定性线索</span>
    </div>

    <div class="evidence-summary" aria-label="证据核对摘要">
      <div><strong>{{ report.summary.requirementCount }}</strong><span>条需求条目</span></div>
      <div><strong>{{ report.summary.linkedSelectedCount }}/{{ report.summary.selectedCount }}</strong><span>已选候选命中来源</span></div>
      <div :class="{ warning: report.summary.branchGapCount > 0 }">
        <strong>{{ report.summary.branchGapCount }}</strong><span>个待复核分支缺口</span>
      </div>
      <div :class="{ warning: report.summary.warningSelectedCount > 0 }">
        <strong>{{ report.summary.warningSelectedCount }}</strong><span>条已选候选有提示</span>
      </div>
    </div>

    <p v-if="sourceTruncated" class="evidence-warning">
      需求超过 20,000 字符，本次只核对实际参与生成的范围，不能当作完整覆盖结论。
    </p>
    <p v-if="!hasScope" class="evidence-note">
      本轮没有需求条目快照，无法核对来源线索；仍可查看候选结构和重复提示。
    </p>
    <p v-else-if="!report.requirements.length" class="evidence-note">
      没有识别到带编号或可定位的需求条目；这不代表需求没有缺口。
    </p>

    <details v-if="report.requirements.length" class="evidence-requirements" open>
      <summary>逐条查看需求证据与缺口 <span>{{ report.requirements.length }} 条</span></summary>
      <div class="evidence-requirement-list">
        <article v-for="requirement in report.requirements" :key="requirement.requirementId">
          <div class="evidence-requirement-head">
            <span class="evidence-req-no">{{ requirement.requirementNo }}</span>
            <strong>{{ requirement.title || '未命名需求条目' }}</strong>
            <span>{{ requirement.selectedCaseIndexes.length }}/{{ requirement.linkedCaseIndexes.length }} 条关联候选已选</span>
          </div>
          <p class="evidence-text">{{ requirement.evidence || requirement.title }}</p>
          <div v-if="requirement.gaps.length" class="evidence-gap-list">
            <div v-for="gap in requirement.gaps" :key="`${requirement.requirementId}-${gap.kind}`" class="evidence-gap-row">
              <div>
                <strong>{{ gap.label }}</strong>
                <span>{{ gap.detail }}</span>
              </div>
              <button
                class="btn btn-compact btn-secondary btn-sm"
                type="button"
                :disabled="blocked || remaining <= 0"
                :aria-label="`补生成 ${requirement.requirementNo} ${gap.label}`"
                @click="supplement(requirement, gap)"
              >
                {{ busy ? '补生成中…' : '补漏' }}
              </button>
            </div>
          </div>
          <div v-else class="evidence-no-gap">
            <span>未发现三类词面分支缺口，仍需人工确认语义覆盖。</span>
            <button
              v-if="requirement.selectedCaseIndexes.length === 0"
              class="btn btn-compact btn-secondary btn-sm"
              type="button"
              :disabled="blocked || remaining <= 0"
              :aria-label="`补生成 ${requirement.requirementNo} 需求条目`"
              @click="supplement(requirement)"
            >
              {{ busy ? '补生成中…' : '补生成此条' }}
            </button>
          </div>
        </article>
      </div>
    </details>

    <details v-if="warningCases.length" class="evidence-warnings" open>
      <summary>{{ warningCases.length }} 条已选候选有结构、来源或重复提示</summary>
      <ul>
        <li v-for="item in warningCases" :key="item.index">
          <strong>候选 {{ item.index + 1 }}：</strong>{{ item.warnings.join('；') }}
        </li>
      </ul>
    </details>
    <p v-if="!remaining && report.summary.branchGapCount" class="evidence-warning">
      候选已达 80 条，请先审核保存或移除不需要的候选，再继续补生成。
    </p>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { CaseEvidenceReport, EvidenceBranchGap, RequirementEvidenceFinding } from '../../utils/caseEvidence'
import { evidenceSupplementText } from '../../utils/caseEvidence.ts'

const props = defineProps<{
  report: CaseEvidenceReport
  hasScope: boolean
  sourceTruncated: boolean
  disabled: boolean
  busy: boolean
  remaining: number
}>()
const emit = defineEmits<{ supplement: [text: string] }>()
const blocked = computed(() => props.disabled || props.busy)

const warningCases = computed(() => props.report.cases
  .filter(item => item.selected && item.warnings.length > 0)
  .map(item => ({ index: item.caseIndex, warnings: item.warnings })))

/** 明确点击后只把该需求证据与缺口关注点交给既有补生成队列。 */
function supplement(requirement: RequirementEvidenceFinding, gap?: EvidenceBranchGap): void {
  if (blocked.value || props.remaining <= 0) return
  const text = evidenceSupplementText({
    id: requirement.requirementId,
    title: requirement.title,
    evidence: requirement.evidence,
  }, gap)
  if (text.length > 20_000) return
  emit('supplement', text)
}
</script>

<style scoped>
.evidence-panel {
  display: grid;
  gap: 12px;
  margin-bottom: 14px;
  padding: 14px;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  background: var(--bg-elevated);
  color: var(--text-primary);
}
.evidence-heading, .evidence-requirement-head, .evidence-gap-row, .evidence-no-gap {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.evidence-heading h3, .evidence-heading p, .evidence-panel p, .evidence-requirements summary,
.evidence-warnings summary { margin: 0; }
.evidence-heading h3 { font-size: var(--font-size-base); }
.evidence-heading p, .evidence-note, .evidence-text, .evidence-gap-row span {
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.evidence-badge {
  flex: 0 0 auto;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--primary-weak);
  color: var(--accent-ai);
  font-size: var(--font-size-xs);
}
.evidence-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  background: var(--bg-main);
}
.evidence-summary > div {
  display: grid;
  gap: 2px;
  padding: 9px 10px;
  border-right: 1px solid var(--border-subtle);
}
.evidence-summary > div:last-child { border-right: 0; }
.evidence-summary strong { font-family: var(--font-mono); font-size: var(--font-size-lg); }
.evidence-summary span { color: var(--text-tertiary); font-size: var(--font-size-xs); }
.evidence-summary .warning strong { color: var(--accent-warning); }
.evidence-warning { color: var(--accent-warning); font-size: var(--font-size-sm); font-weight: 600; }
.evidence-requirements, .evidence-warnings {
  border-top: 1px solid var(--border-subtle);
  padding-top: 10px;
}
.evidence-requirements summary, .evidence-warnings summary {
  display: flex;
  justify-content: space-between;
  cursor: pointer;
  font-weight: 600;
  font-size: var(--font-size-sm);
}
.evidence-requirements summary span { color: var(--text-tertiary); font-weight: 400; }
.evidence-requirement-list { display: grid; gap: 0; max-height: 310px; overflow: auto; margin-top: 8px; }
.evidence-requirement-list article { padding: 10px 0; border-top: 1px solid var(--border-subtle); }
.evidence-requirement-head { justify-content: flex-start; align-items: center; flex-wrap: wrap; }
.evidence-requirement-head > span:last-child { margin-left: auto; color: var(--text-tertiary); font-size: var(--font-size-xs); }
.evidence-req-no {
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--primary-weak);
  color: var(--accent-ai);
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
}
.evidence-text { margin-top: 5px !important; white-space: pre-wrap; }
.evidence-gap-list { display: grid; gap: 6px; margin-top: 8px; }
.evidence-gap-row, .evidence-no-gap {
  align-items: center;
  padding: 8px 9px;
  border-radius: 6px;
  background: var(--t-warning);
}
.evidence-gap-row > div { display: grid; gap: 2px; min-width: 0; }
.evidence-gap-row strong { color: var(--accent-warning); font-size: var(--font-size-sm); }
.evidence-no-gap { background: var(--bg-main); color: var(--text-tertiary); font-size: var(--font-size-xs); }
.evidence-warnings ul { margin: 8px 0 0; padding-left: 18px; display: grid; gap: 5px; }
.evidence-warnings li { color: var(--text-secondary); font-size: var(--font-size-sm); line-height: 1.5; }
@media (max-width: 540px) {
  .evidence-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .evidence-summary > div:nth-child(2) { border-right: 0; }
  .evidence-summary > div:nth-child(-n + 2) { border-bottom: 1px solid var(--border-subtle); }
  .evidence-heading { flex-direction: column; }
  .evidence-gap-row, .evidence-no-gap { align-items: stretch; flex-direction: column; }
}
</style>
