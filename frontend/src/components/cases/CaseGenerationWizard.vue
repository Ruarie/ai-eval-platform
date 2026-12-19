<template>
  <n-drawer v-model:show="state.show" :width="drawerWidth" placement="right" :mask-closable="!state.applying && !state.supplementing" :close-on-esc="!state.supplementing">
    <n-drawer-content title="PRD 用例智能推导向导" :closable="!state.applying && !state.supplementing">
      <div class="drawer-step-bar">
        <div class="step-badge" :aria-current="state.step === 1 ? 'step' : undefined" :class="{ active: state.step === 1, done: state.step === 2 }">
          <span class="step-idx">1</span>
          <span>需求与策略</span>
        </div>
        <span class="step-divider-line"></span>
        <div class="step-badge" :aria-current="state.step === 2 ? 'step' : undefined" :class="{ active: state.step === 2 }">
          <span class="step-idx">2</span>
          <span>审核与采纳</span>
        </div>
      </div>

      <div v-show="state.step === 1" class="drawer-body">
        <div class="field">
          <label class="field-label">需求来源</label>
          <div class="candidate-targets">
            <label class="candidate-target"><input v-model="state.sourceMode" type="radio" value="text" :disabled="busy" />粘贴需求文本</label>
            <label class="candidate-target"><input v-model="state.sourceMode" type="radio" value="file" :disabled="busy" />上传需求文件</label>
          </div>
        </div>
        <template v-if="state.sourceMode === 'text'">
        <div class="field">
          <label class="field-label">PRD 需求预设模板</label>
          <n-select v-model:value="state.preset" :options="presetOptions" :disabled="busy" placeholder="可选示例，非真实需求来源" @update:value="emit('preset-change', $event)" />
        </div>

        <div class="field">
          <label class="field-label">PRD 需求描述 / 业务规则 / 接口规范 <span class="req">*</span></label>
          <n-input v-model:value="state.prdText" class="mono" type="textarea" :disabled="busy" :autosize="{ minRows: 4, maxRows: 8 }" placeholder="粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范..." />
        </div>
        </template>
        <div v-else class="field">
          <label class="field-label">需求文件（文本、Word、PDF 或 Excel）</label>
          <input ref="sourceFileInput" type="file" accept=".txt,.md,.csv,.json,.yaml,.yml,.xlsx,.docx,.pdf" class="source-file-input" aria-label="选择需求文件" :disabled="state.sourceUploading || busy" @change="emit('upload-source-file', $event)" />
          <button class="btn btn-compact btn-secondary btn-md" :disabled="state.sourceUploading || busy" @click="sourceFileInput?.click()">{{ state.sourceUploading ? `上传中 ${state.sourceUploadPercent}%…` : '选择需求文件' }}</button>
          <p v-if="state.sourceUploading" class="field-hint" role="status">已上传 {{ state.sourceUploadPercent }}%，等待服务端保存…</p>
          <p class="field-hint">{{ state.sourceFileName || '尚未选择文件；支持文本、Markdown、CSV、DOCX、带文字层 PDF 和 XLSX，不支持扫描件 OCR。' }}</p>
        </div>

        <div class="divider-title">六策略生成配比</div>
        <div class="strategy-weight-grid">
          <label v-for="strategy in strategyOptions" :key="strategy.key" class="strategy-weight-field">
            <span>{{ strategy.label }}</span>
            <input v-model.number="state.strategyWeights[strategy.key]" type="number" min="0" max="100" step="1" :disabled="busy" :aria-label="`${strategy.label}策略百分比`" />
            <span>%</span>
          </label>
        </div>
        <p class="field-hint" :class="{ 'strategy-weight-error': !strategyWeightsValid }" aria-live="polite">合计 {{ strategyWeightTotal }}%，须为 100%；填 0 可关闭策略。</p>

        <div class="divider-title">生成参数</div>
        <div class="form-row-3">
          <div class="field">
            <label class="field-label">用例规模 (<b class="mono">{{ state.count }}</b> 条)</label>
            <n-slider v-model:value="state.count" :min="1" :max="80" :step="1" :disabled="busy" />
          </div>
          <p class="field-hint">生成结果仅为候选；审核并保存草稿后才能确认入库。</p>
        </div>
        <div class="auto-supplement-option">
          <label class="candidate-target">
            <input v-model="state.autoSupplement" type="checkbox" :disabled="busy" />
            <span>首轮后自动补一轮明显缺口</span>
          </label>
          <p class="field-hint">
            默认关闭。仅依据反向/边界/状态确定性词面线索，最多追加 12 条候选；只补一轮，不覆盖现有候选，不自动保存或入库。
          </p>
        </div>

        <div class="divider-title">对比两个模型</div>
        <p class="field-hint"><router-link to="/model-compare" target="_blank" rel="noopener">在新页打开完整用例对比工作台</router-link>，保留当前草稿和候选，查看八字段左右对照、原文规则及逐条合并。下面保留原有整组候选采纳入口。</p>
        <div class="form-row">
          <div class="field">
            <label class="field-label">模型 A</label>
            <n-select v-model:value="state.compareLeft" :options="compareProfileOptions" :disabled="busy || state.sourceUploading" placeholder="选择协议档" />
          </div>
          <div class="field">
            <label class="field-label">模型 B</label>
            <n-select v-model:value="state.compareRight" :options="compareProfileOptions" :disabled="busy || state.sourceUploading" placeholder="选择另一个协议档" />
          </div>
        </div>
        <p class="field-hint">同一需求、同一策略配比并行生成。分数只说明这一轮候选的完整度和可执行性，不是长期排名。</p>
        <p v-if="compareProfileOptions.length < 2" class="field-hint">至少需要两个已启用 agent 用途的协议档。</p>
        <div v-if="state.comparison" class="candidate-notices" role="status" aria-live="polite">
          <p v-if="state.comparison.sourceTruncated" class="candidate-notice check-warning">来源已裁剪到前 20000 字符，不能据此认为需求被完整覆盖。</p>
          <p class="candidate-notice">{{ state.comparison.comparison.summary }}</p>
          <article v-for="(run, index) in state.comparison.runs" :key="run.profile_id || index" class="candidate-card">
            <div class="candidate-card-head">
              <span class="bold">{{ run.profile_name || '未命名协议档' }}</span>
              <span class="mono">{{ compareScoreText(index) }}</span>
            </div>
            <p v-if="run.error" class="candidate-notice check-error">{{ run.error.message }}</p>
            <p v-else class="field-hint">{{ compareIssueText(index) }} · {{ run.elapsed_ms }} ms · {{ run.items.length }} 条</p>
            <button v-if="run.ok" class="btn btn-compact btn-secondary btn-md" type="button" :disabled="busy" @click="emit('adopt-compare-run', index)">采用这组候选</button>
          </article>
          <p v-if="state.comparison.comparison.shared_points.length" class="field-hint">共有功能点：{{ state.comparison.comparison.shared_points.join('、') }}</p>
          <p v-if="state.comparison.comparison.only_a.length" class="field-hint">仅模型 A：{{ state.comparison.comparison.only_a.join('、') }}</p>
          <p v-if="state.comparison.comparison.only_b.length" class="field-hint">仅模型 B：{{ state.comparison.comparison.only_b.join('、') }}</p>
        </div>
      </div>

      <div v-show="state.step === 2" class="drawer-body">
        <p v-if="uncertainAdoption" class="candidate-notice check-warning" role="status">保存结果暂未确认。请先核对本次保存；核对前保留原候选和保存意图。</p>
        <!-- 候选阶段即展示自检与裁剪提示：不必保存入库后才发现缺项 -->
        <div v-if="state.checks.length || state.sourceTruncated || droppedTotal" class="candidate-notices" role="status" aria-live="polite">
          <p v-if="state.sourceTruncated" class="candidate-notice check-warning">
            需求超过 20000 字符，仅前 20000 字符参与生成；未读取部分可在下方补选原文。
          </p>
          <p v-if="droppedTotal" class="candidate-notice check-warning">
            按所选策略整理：<template v-if="state.droppedDuplicate">完全相同用例去重 {{ state.droppedDuplicate }} 条，</template><template v-if="state.droppedWording">仅措辞不同的近似重复整理 {{ state.droppedWording }} 条，</template>策略不匹配丢弃 {{ state.droppedUnknown }} 条，超出配额丢弃 {{ state.droppedOverQuota }} 条。
          </p>
          <p v-for="check in state.checks" :key="check.code" class="candidate-notice" :class="`check-${check.level}`">{{ check.message }}</p>
        </div>
        <CaseEvidenceReview
          v-if="state.step === 2 && state.candidates.length"
          :report="caseEvidence"
          :has-scope="Boolean(state.generationScope)"
          :source-truncated="state.sourceTruncated"
          :disabled="uncertainAdoption || state.applying || state.generating || state.comparing || state.coverageLoading || !!state.appliedToSetId"
          :busy="state.supplementing || busy"
          :remaining="Math.max(0, 80 - state.candidates.length)"
          @supplement="text => emit('run-supplement', text)"
        />
        <CaseGenerationGaps
          v-if="state.step === 2 && state.candidates.length"
          :scope="state.generationScope" :source-truncated="state.sourceTruncated" :unread-text="unreadText"
          :disabled="uncertainAdoption || state.applying || state.generating || state.comparing || state.coverageLoading || !!state.appliedToSetId"
          :busy="state.supplementing" :remaining="Math.max(0, 80 - state.candidates.length)" :reset-key="state.supplementReset"
          @supplement="text => emit('run-supplement', text)"
        />
        <div v-if="state.lastSupplement" class="candidate-notices" role="status" aria-live="polite">
          <p class="candidate-notice">本次补生成返回 {{ state.lastSupplement.count }} 条候选，尚未入库。</p>
          <p v-for="(check, index) in state.lastSupplement.checks" :key="index" class="candidate-notice" :class="`check-${check.level}`">{{ check.message }}</p>
        </div>
        <div class="field">
          <div class="row-between">
            <label class="field-label">需求覆盖检查</label>
            <button
              class="btn btn-compact btn-secondary btn-sm"
              type="button"
              :disabled="uncertainAdoption || state.coverageLoading || busy"
              @click="emit('run-coverage-check')"
            >
              {{ state.coverageLoading ? '检查中…' : '检查需求覆盖' }}
            </button>
          </div>
          <p class="field-hint">额外调用一次模型，找出需求中未被候选覆盖的功能点；不修改候选内容。</p>
          <div v-if="state.coverage" class="coverage-result" role="status" aria-live="polite">
            <p v-if="!state.coverage.uncovered.length" class="coverage-ok">
              未发现明显未覆盖的功能点（已检查 {{ state.coverage.caseCount }} 条候选）。
            </p>
            <template v-else>
              <p class="coverage-title">可能未覆盖 {{ state.coverage.uncovered.length }} 处：</p>
              <ul class="coverage-list">
                <li v-for="(item, index) in state.coverage.uncovered" :key="index">
                  <strong>{{ item.requirement }}</strong>
                  <span v-if="item.reason" class="coverage-reason">{{ item.reason }}</span>
                </li>
              </ul>
            </template>
            <p v-if="state.coverage.notes" class="coverage-notes">{{ state.coverage.notes }}</p>
          </div>
        </div>
        <div class="field">
          <label class="field-label">采纳目标</label>
          <div class="candidate-targets">
            <label v-if="canEditCases && (!state.supplementSetId || state.supplementSetId === currentSet?.id)" class="candidate-target"><input v-model="state.target" type="radio" value="current" :disabled="uncertainAdoption || busy || !!state.appliedToSetId" />追加到当前草稿「{{ currentSet?.name }}」</label>
            <label class="candidate-target"><input v-model="state.target" type="radio" value="new" :disabled="uncertainAdoption || busy || !!state.appliedToSetId" />新建草稿并保存候选</label>
          </div>
          <n-input v-if="state.target === 'new'" v-model:value="state.newSetName" :disabled="uncertainAdoption || state.applying" :input-props="{ 'aria-label': '新草稿名称' }" placeholder="输入新草稿名称" />
        </div>
        <div class="row-between mb8">
          <span class="bold" style="font-size: var(--font-size-md)">候选用例列表 (共 {{ state.candidates.length }} 条)</span>
          <button class="link-btn" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId" @click="emit('toggle-all-candidates')">全选 / 全不选</button>
        </div>
        <div class="candidate-list custom-scroll">
          <article v-for="(cand, ci) in state.candidates" :key="ci" class="candidate-card">
            <div class="candidate-card-head">
              <label><input v-model="cand.selected" type="checkbox" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId" :aria-label="`采纳候选 ${ci + 1}`" />候选 {{ ci + 1 }}</label>
              <span v-if="candidateNeedsClarification(cand)" class="status-badge-amber">待澄清</span>
              <button class="link-btn danger" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId" @click="state.candidates.splice(ci, 1)">移除</button>
            </div>
            <p v-if="candidateEvidence(ci)?.matchedTerms.length" class="candidate-evidence-line">
              来源线索：{{ candidateEvidence(ci)?.matchedTerms.join(' · ') }}
            </p>
            <p v-else-if="state.generationScope?.requirements?.length" class="candidate-evidence-line muted">
              未命中需求编号或词面线索，仍需人工确认来源。
            </p>
            <ul v-if="candidateEvidence(ci)?.warnings.length" class="candidate-evidence-warnings">
              <li v-for="warning in candidateEvidence(ci)?.warnings || []" :key="warning">{{ warning }}</li>
            </ul>
            <fieldset class="candidate-fields" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId">
              <div class="field"><label class="field-label">模块</label><n-input v-model:value="cand.module" :maxlength="100" :input-props="{ 'aria-label': `候选 ${ci + 1} 模块` }" /></div>
              <div class="field"><label class="field-label">子模块</label><n-input v-model:value="cand.submodule" :maxlength="100" :input-props="{ 'aria-label': `候选 ${ci + 1} 子模块` }" /></div>
              <div class="field candidate-wide"><label class="field-label">测试点描述</label><n-input v-model:value="cand.feature_point" type="textarea" :maxlength="100" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 测试点描述` }" /></div>
              <div class="field candidate-wide"><label class="field-label">用例描述</label><n-input v-model:value="cand.name" type="textarea" :maxlength="200" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 用例描述` }" /></div>
              <div class="field candidate-wide"><label class="field-label">前提条件</label><n-input v-model:value="cand.preconditions" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 前提条件` }" /></div>
              <div class="field candidate-wide"><label class="field-label">操作步骤（每行一步）</label><n-input v-model:value="cand.stepsText" type="textarea" :autosize="{ minRows: 3, maxRows: 8 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 操作步骤` }" /></div>
              <div class="field candidate-wide"><label class="field-label">预期结果</label><n-input v-model:value="cand.expected_result" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 预期结果` }" /></div>
              <div class="field candidate-wide"><label class="field-label">用例分类</label><n-select v-model:value="cand.priority" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId" :options="caseClassificationOptions(cand.priority)" :aria-label="`候选 ${ci + 1} 用例分类`" /></div>
              <details class="case-advanced candidate-wide">
                <summary>高级信息：测试策略</summary>
                <div class="field"><label class="field-label">测试策略（用于生成配比与质量检查）</label><n-select v-model:value="cand.strategy" :disabled="uncertainAdoption || state.applying || !!state.appliedToSetId" :options="strategies.map(s => ({ label: s, value: s }))" :aria-label="`候选 ${ci + 1} 策略`" /></div>
              </details>
            </fieldset>
          </article>
        </div>
      </div>

      <template #footer>
        <div class="drawer-footer-row">
          <n-button v-if="state.step === 2" :disabled="uncertainAdoption || busy || !!state.appliedToSetId" @click="state.step = 1">← 返回调整 PRD</n-button>
          <span v-else></span>
          <div class="row" style="gap: 8px">
            <n-button v-if="state.appliedToSetId && !state.applying" :disabled="savingCases || uncertainAdoption" @click="emit('move-candidates-to-new-draft')">{{ state.rehomePending ? '返回当前草稿' : '改存新草稿' }}</n-button>
            <n-button :disabled="state.applying || state.supplementing" @click="state.show = false">取消</n-button>
            <n-button v-if="state.step === 1" :loading="state.comparing" :disabled="state.sourceUploading || busy || !strategyWeightsValid || !canCompareModels" @click="emit('run-compare')">对比两个模型</n-button>
            <n-button v-if="state.step === 1" type="primary" :loading="state.generating" :disabled="state.sourceUploading || busy || !strategyWeightsValid" @click="emit('run-generate')">
              {{ state.generating ? '正在推导用例中…' : '推导候选用例 →' }}
            </n-button>
            <n-button v-else-if="uncertainAdoption" type="primary" :loading="state.applying" @click="emit('resolve-adoption')">核对保存结果</n-button>
            <n-button v-else type="primary" :loading="state.applying" :disabled="selectedCount === 0 || busy || (!!state.appliedToSetId && !state.rehomePending && saveConflict)" @click="emit('commit-candidates')">
              {{ state.rehomePending ? `采纳并保存候选 (${selectedCount} 条)` : state.appliedToSetId ? (saveConflict ? '版本冲突，请先核对' : '重试保存候选') : `采纳并保存候选 (${selectedCount} 条)` }}
            </n-button>
          </div>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { CaseCoverageResult, CaseCompareResult, CaseGenerationScope, CaseSet, TestCaseCheck } from '../../api/types'
import { caseClassificationOptions } from '../../utils/caseClassification'
import { analyzeCaseEvidence } from '../../utils/caseEvidence.ts'
import type { CaseStrategy } from '../../utils/caseModel'
import type { AiCaseCandidate, GenerationInputSnapshot } from '../../utils/caseWorkbench'
import CaseEvidenceReview from './CaseEvidenceReview.vue'
import CaseGenerationGaps from './CaseGenerationGaps.vue'

/** 向导状态对象：由 Cases.vue 持有并继续驱动；本组件通过 v-model:state 双向绑定，
 *  表单控件直接改写同一对象，父组件的生成/采纳/补生成逻辑读取的始终是同一份状态。 */
export interface AiGenState {
  show: boolean
  step: 1 | 2
  preset: string | null
  prdText: string
  sourceMode: 'text' | 'file'
  sourceDocId: string
  sourceFileName: string
  sourceUploading: boolean
  sourceUploadPercent: number
  strategyWeights: Record<string, number>
  count: number
  autoSupplement: boolean
  generating: boolean
  applying: boolean
  target: 'current' | 'new'
  newSetName: string
  appliedToSetId: string
  rehomePending: boolean
  appliedCaseIds: string[]
  appliedBaseSnapshot: string
  appliedBaseUnsaved: boolean
  sourceJobId: string
  candidates: AiCaseCandidate[]
  candidateInput: GenerationInputSnapshot | null
  comparisonInput: GenerationInputSnapshot | null
  generationScope: CaseGenerationScope | null
  supplementing: boolean
  supplementReset: number
  supplementSetId: string
  lastSupplement: { count: number; checks: TestCaseCheck[] } | null
  checks: TestCaseCheck[]
  sourceTruncated: boolean
  droppedUnknown: number
  droppedOverQuota: number
  droppedDuplicate: number
  droppedWording: number
  coverage: CaseCoverageResult | null
  coverageLoading: boolean
  comparing: boolean
  compareLeft: string | null
  compareRight: string | null
  comparison: CaseCompareResult | null
}

const state = defineModel<AiGenState>('state', { required: true })

const props = defineProps<{
  drawerWidth: string | number
  strategies: CaseStrategy[]
  strategyOptions: readonly { label: string; key: string; weight: number }[]
  presetOptions: { label: string; value: string }[]
  compareProfileOptions: { label: string; value: string }[]
  busy: boolean
  selectedCount: number
  droppedTotal: number
  strategyWeightTotal: number
  strategyWeightsValid: boolean
  canCompareModels: boolean
  canEditCases: boolean
  currentSet?: CaseSet
  savingCases: boolean
  saveConflict: boolean
  uncertainAdoption: boolean
  unreadText: string
  dimensionLabels: Record<string, string>
  hasClarificationMarker: (value: string) => boolean
}>()

const emit = defineEmits<{
  (e: 'preset-change', value: string): void
  (e: 'upload-source-file', event: Event): void
  (e: 'adopt-compare-run', index: number): void
  (e: 'run-supplement', text: string): void
  (e: 'run-coverage-check'): void
  (e: 'toggle-all-candidates'): void
  (e: 'move-candidates-to-new-draft'): void
  (e: 'run-compare'): void
  (e: 'run-generate'): void
  (e: 'commit-candidates'): void
  (e: 'resolve-adoption'): void
}>()

const sourceFileInput = ref<HTMLInputElement | null>(null)
const caseEvidence = computed(() => analyzeCaseEvidence(
  state.value.generationScope?.requirements || [],
  state.value.candidates,
))

/** 按候选下标返回实时证据分析结果；候选编辑或勾选变化后由 computed 重新计算。 */
function candidateEvidence(index: number) {
  return caseEvidence.value.cases[index]
}

function candidateNeedsClarification(c: AiCaseCandidate): boolean {
  return !c.name.trim() || !c.expected_result.trim() || !c.stepsText.trim()
    || [c.name, c.expected_result, c.stepsText, c.source?.test_type || ''].some(props.hasClarificationMarker)
}

function compareScoreText(index: number): string {
  const score = state.value.comparison?.comparison.scores[index]
  if (!score || score.score === null) return '未生成'
  const parts = Object.entries(score.dimensions).map(([key, value]) => `${props.dimensionLabels[key] || key} ${Math.round(value * 100)}%`)
  return `${score.score} 分 ${score.grade || ''} · ${parts.join(' / ')}`
}

function compareIssueText(index: number): string {
  const issues = state.value.comparison?.comparison.scores[index]?.issues || []
  return issues.length ? issues.join('；') : '本轮结构检查没有明显缺项'
}

defineExpose({ sourceFileInput })
</script>

<style scoped src="../../styles/components/generation-drawer.css"></style>
<style scoped src="../../styles/views/case-generation-wizard.css"></style>
