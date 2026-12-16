<template>
  <main ref="pageRef" class="model-case-compare">
    <PendingAdoptionRecovery />
    <header class="mc-heading">
      <div>
        <h1 v-if="!inAppShell">同需求 · 双模型用例对比</h1>
        <p>看业务分支、找可能的漏测、挑选互补内容。生成数量和结构分不能证明模型质量。</p>
      </div>
      <router-link class="btn btn-secondary" to="/my-models">管理我的模型</router-link>
    </header>

    <details class="mc-panel mc-conditions" :open="!result">
      <summary><span class="mc-step">1</span> 统一生成条件与需求规则</summary>
      <div class="mc-panel-body">
        <div class="mc-models">
          <label
            >模型 A<n-select
              v-model:value="modelA"
              :options="profileOptions"
              :disabled="busy || profilesLoading"
              placeholder="选择平台内置或个人模型 A"
              aria-label="模型 A"
          /></label>
          <label
            >模型 B<n-select
              v-model:value="modelB"
              :options="profileOptions"
              :disabled="busy || profilesLoading"
              placeholder="选择另一个模型 B"
              aria-label="模型 B"
          /></label>
        </div>
        <p v-if="profilesError" class="mc-error" role="alert">
          {{ profilesError }}
          <button class="mc-text-button" :disabled="profilesLoading" @click="loadProfiles">
            重新加载模型
          </button>
        </p>
        <p v-else-if="!profilesLoading && profileOptions.length < 2" class="mc-warning">
          至少需要两个当前账号可用、已启用 Agent 用途的模型。可在“我的模型”中添加 URL、Key 和 Model
          ID。
        </p>
        <p v-if="sameModelId" class="mc-warning">
          这两个配置的 Model ID 相同，可能是同一模型的两套接入配置；不能据此认为是两个不同模型。
        </p>
        <fieldset class="mc-source-mode">
          <legend>需求来源</legend>
          <label
            ><input
              v-model="sourceMode"
              type="radio"
              value="text"
              :disabled="busy"
            />粘贴需求文本</label
          ><label
            ><input
              v-model="sourceMode"
              type="radio"
              value="file"
              :disabled="busy"
            />上传需求文件</label
          >
        </fieldset>
        <label v-if="sourceMode === 'text'" class="mc-label"
          >需求正文<textarea
            v-model="sourceText"
            rows="6"
            maxlength="1000000"
            :disabled="busy"
            placeholder="粘贴真实需求、业务规则或接口规范；不会自动使用示例作为需求"
            aria-label="需求正文"
          ></textarea>
        </label>
        <div v-else class="mc-upload">
          <label class="mc-label"
            >需求文件<input
              type="file"
              accept=".txt,.md,.csv,.json,.yaml,.yml,.docx,.pdf,.xlsx"
              :disabled="busy"
              aria-label="上传需求文件"
              @change="uploadSource"
          /></label>
          <p class="mc-muted">
            {{ filename || '支持文本、DOCX、带文字层 PDF 和 XLSX；不支持扫描件 OCR。' }}
          </p>
          <p v-if="uploading" role="status">正在上传 {{ uploadPercent }}%，等待服务端保存…</p>
        </div>
        <div class="mc-parameters">
          <fieldset>
            <legend>六策略配比</legend>
            <div class="mc-weights">
              <label v-for="strategy in strategies" :key="strategy.key"
                >{{ strategy.label
                }}<span
                  ><input
                    v-model.number="weights[strategy.key]"
                    type="number"
                    min="0"
                    max="100"
                    step="1"
                    :aria-label="strategy.label + '策略百分比'"
                    :disabled="busy"
                  />%</span
                ></label
              >
            </div>
            <p :class="weightsValid ? 'mc-muted' : 'mc-error'">
              合计 {{ weightTotal }}%，须为 0–100 的整数、合计 100%。分类 HX/FHX/BJ/BL/YC
              与策略独立。
            </p>
          </fieldset>
          <label class="mc-label"
            >每个模型的条数上限<input
              v-model.number="maxCount"
              type="number"
              min="1"
              max="80"
              step="1"
              :disabled="busy"
              aria-label="每模型条数上限"
            /><span class="mc-muted">1–80 条；上限不是必须凑足的质量指标。</span></label
          >
        </div>
        <p v-if="recoveredSourcePartial" class="mc-warning" role="alert">
          历史作业只保留裁剪正文或缺少来源，当前仅供查看和采纳。重新生成前请重新粘贴完整需求或上传来源文件，不能把旧片段当成完整文档。
        </p>
        <div class="mc-actions">
          <button
            class="btn btn-secondary"
            :disabled="busy || !sourceReady || recoveredSourcePartial"
            @click="prepareSource"
          >
            {{ preparing ? '解析来源中…' : prepared ? '重新解析原文规则' : '解析原文规则' }}</button
          ><span class="mc-muted">只读解析，不调用模型。修改来源会使原确认失效。</span>
        </div>
        <section v-if="prepared" class="mc-requirements-prepare" aria-label="确认需求规则">
          <h2>确认本轮要检查的规则</h2>
          <p class="mc-muted">
            原文候选不是完整需求分析。勾选要检查的条目；没有编号的规则可从原文摘录补充。只对已确认条目统计人工判断。
          </p>
          <p v-if="prepared.source_truncated" class="mc-warning" role="alert">
            来源超过 20000 字符，本轮仅使用前 20000 字符。请拆分需求，不得认为后半段已被覆盖。
          </p>
          <p v-if="prepared.requirements_truncated" class="mc-warning">
            部分候选超出 80 条或单条过长，未列入列表；当前候选清单不是完整需求。
          </p>
          <details class="mc-original">
            <summary>查看本轮实际使用的原文（{{ [...prepared.source_text].length }} 字）</summary>
            <pre>{{ prepared.source_text }}</pre>
          </details>
          <div class="mc-rule-list">
            <article v-for="rule in rules" :key="rule.id">
              <label
                ><input
                  type="checkbox"
                  :checked="ruleIds.has(rule.id)"
                  :disabled="busy"
                  :aria-label="'确认规则 ' + rule.id"
                  @change="toggleRule(rule.id)"
                /><strong>{{ rule.id }}</strong></label
              ><input
                v-model="rule.title"
                maxlength="300"
                :disabled="busy"
                :aria-label="'规则摘要 ' + rule.id"
                @input="requirementsConfirmed = false"
              />
              <blockquote>{{ rule.evidence }}</blockquote>
            </article>
            <p v-if="!rules.length" class="mc-muted">
              未识别到明确编号、列表或约束。请从上方实际原文复制一段规则，再添加到本轮清单。
            </p>
          </div>
          <label class="mc-label"
            >补充原文片段<textarea
              v-model="manualEvidence"
              rows="2"
              :disabled="busy"
              aria-label="补充原文片段"
              placeholder="必须完整复制本轮实际原文中的片段，不接受编写的新规则"
            ></textarea></label
          ><button
            class="btn btn-secondary"
            :disabled="busy || !manualEvidence.trim() || rules.length >= 80"
            @click="addRule"
          >
            添加原文规则
          </button>
          <label class="mc-confirm"
            ><input
              v-model="requirementsConfirmed"
              type="checkbox"
              :disabled="busy || !selectedRules.length || !rulesValid"
              aria-label="已核对原文规则"
            />已核对选中的 {{ selectedRules.length }} 条规则及原文依据，作为本轮检查范围。</label
          >
        </section>
        <div class="mc-actions mc-generate">
          <button class="btn btn-primary" :disabled="!canGenerate || busy" @click="generate">
            {{ comparing ? '两个模型生成中…' : '开始双模型生成' }}
          </button>
          <p class="mc-muted">
            两侧使用同一原文、策略、条数上限及生成提示。后台按各模型已验证思考设置调用，不加载 Agent
            运行时 Skill，不额外调用裁判模型。
          </p>
        </div>
      </div>
    </details>

    <p v-if="error" class="mc-error mc-notice" role="alert">{{ error }}</p>
    <p v-if="busy" class="mc-notice" role="status">
      {{ busyMessage
      }}<template v-if="activeJobId">
        作业 {{ activeJobId }} 已入队。离开只停止页面等待，不会取消后台作业。</template
      >
    </p>
    <section v-if="result" class="mc-results">
      <header class="mc-section-head">
        <h2><span class="mc-step">2</span> 用例内容对照</h2>
        <router-link
          v-if="result.jobId"
          :to="{ path: '/model-compare', query: { job_id: result.jobId } }"
          >这轮对比的恢复链接</router-link
        >
      </header>
      <p v-if="stale" class="mc-warning mc-notice" role="alert">
        当前条件已变化或新一轮未完成，下方保留的是上一轮结果，不能按新条件采纳。<button
          class="mc-text-button"
          :disabled="busy"
          @click="restorePrevious"
        >
          恢复这轮条件和结果
        </button>
      </p>
      <p v-if="result.sourceTruncated" class="mc-warning mc-notice">
        这轮只使用裁剪后的需求，不能认为完整文档均已覆盖。
      </p>
      <div class="mc-run-grid">
        <article
          v-for="(run, sideIndex) in result.runs.slice(0, 2)"
          :key="sideIndex"
          class="mc-panel mc-run"
        >
          <header>
            <h3>模型 {{ sideIndex ? 'B' : 'A' }} · {{ run.profile_name }}</h3>
            <span class="mc-tag" :class="run.ok ? '' : 'mc-error'">{{
              run.ok ? '生成候选' : '本侧失败'
            }}</span>
          </header>
          <p>{{ run.model || '模型 ID 未记录' }}</p>
          <p v-if="run.error" class="mc-error">{{ run.error.message }}</p>
          <dl>
            <div>
              <dt>候选条数</dt>
              <dd>{{ run.items.length }}</dd>
            </div>
            <div>
              <dt>墙钟耗时</dt>
              <dd>{{ elapsed(run.elapsed_ms) }}</dd>
            </div>
            <div>
              <dt>Token 实测</dt>
              <dd>{{ comparisonTokens(run) }}</dd>
            </div>
            <div>
              <dt>结构参考</dt>
              <dd>{{ structureScore(sideIndex) }}</dd>
            </div>
          </dl>
          <p class="mc-muted">结构分检查字段、步骤格式和策略分布，不是业务正确性或模型排名。</p>
          <p
            v-for="(check, i) in run.checks.filter((check) => 'message' in check)"
            :key="i"
            class="mc-warning"
          >
            {{ 'message' in check ? check.message : '' }}
          </p>
          <details v-if="run.generation_config">
            <summary>本侧实际生成条件</summary>
            <p>提示版本：{{ run.generation_config.prompt_version }}</p>
            <p>
              温度：{{
                run.generation_config.temperature === null
                  ? '协议未发送'
                  : run.generation_config.temperature
              }}；思考模板：{{
                run.generation_config.reasoning_template_id || '未配置'
              }}；验证档位：{{
                run.generation_config.reasoning_effort || '未记录，不能推断默认行为'
              }}
            </p>
            <p class="mc-muted">同名思考档位不代表不同模型计算量相同。</p>
            <ul>
              <li v-for="(batch, index) in run.generation_config.batches" :key="index">
                {{ batch.title }}：目标 {{ batch.target }} 条，最后请求预算
                {{ batch.max_tokens }} Token，尝试 {{ batch.attempts ?? '未记录' }} 次
              </li>
            </ul>
            <p class="mc-muted">{{ run.generation_config.budget_policy }}</p>
          </details>
          <p v-else class="mc-muted">旧记录未保存完整生成参数，不补造快照。</p>
        </article>
      </div>
      <details v-if="result.snapshot" class="mc-panel mc-snapshot">
        <summary>查看本轮来源与统一条件快照</summary>
        <p>
          来源 SHA-256：<code>{{ result.snapshot.source_sha256 }}</code>
        </p>
        <p>
          每侧最多 {{ result.snapshot.max_count }} 条；确认范围
          {{ result.snapshot.confirmed_requirements.length }} 条；提示版本
          {{ result.snapshot.prompt_version }}
        </p>
        <pre>{{ result.snapshot.source_text }}</pre>
      </details>
      <div class="mc-toolbar">
        <label
          >对照筛选<select v-model="filter" aria-label="对照筛选">
            <option value="all">全部候选</option>
            <option value="exact">相同业务内容</option>
            <option value="possible">可能对应</option>
            <option value="unmatched">尚未对齐</option>
            <option value="expected">预期文字不同</option>
          </select></label
        ><label
          >查找测试点<input
            v-model="search"
            type="search"
            aria-label="查找测试点"
            placeholder="模块、测试点或正文关键词" /></label
        ><span class="mc-muted"
          >显示 {{ filteredRows.length }}/{{ rows.length }} 组；筛选不改变选择。</span
        >
      </div>
      <p class="mc-muted">
        自动对齐只给展示建议，不把相似名称当成同一分支。“未对齐”不等于另一侧漏测，“文字不同”不等于业务冲突；请对照原文判断。
      </p>
      <div class="mc-alignments" tabindex="0" aria-label="两侧完整用例对照">
        <article v-for="row in filteredRows" :key="rowKey(row)" class="mc-alignment">
          <header class="mc-alignment-head">
            <strong>{{ rowLabels[row.kind] }}</strong
            ><span v-if="row.expected_diff" class="mc-warning">预期文字不同 · 待核对原文</span>
            <p>{{ row.reason }}</p>
          </header>
          <div class="mc-pair">
            <CompareCaseCard
              v-for="side in sides"
              :key="side"
              :item="rowCase(row, side)"
              :side="side"
              :index="rowIndex(row, side)"
              :selected="selected.has(side + ':' + rowIndex(row, side))"
              :disabled="selectionDisabled"
              :different-fields="differentFields(row)"
              :findings="caseFindings(side, rowIndex(row, side))"
              @select="toggleCase(side, rowIndex(row, side))"
            />
          </div>
        </article>
        <p v-if="!filteredRows.length" class="mc-muted">
          没有匹配的对照组；可清空筛选查看全部原始候选。
        </p>
      </div>

      <section class="mc-panel mc-coverage">
        <h2>原文规则与人工覆盖判断</h2>
        <p class="mc-muted">
          编号/词面命中只是检索线索。检查规则所需的分支后再做判断，并选择具体关联用例。页面内判断刷新后不保留，不作为入库质量证据。
        </p>
        <p v-if="!resultRules.length" class="mc-warning">
          这份旧结果没有已确认规则清单，不显示自动覆盖率或“双方都漏”的结论。
        </p>
        <template v-else
          ><p class="mc-coverage-summary">
            人工已确认：A 覆盖 {{ counts.a }}/{{ counts.total }} 条，B 覆盖 {{ counts.b }}/{{
              counts.total
            }}
            条；双方均标未覆盖 {{ counts.bothUncovered }} 条；两侧完成判断
            {{ counts.fullyJudged }}/{{ counts.total }} 条。
          </p>
          <div class="mc-coverage-table">
            <article v-for="rule in resultRules" :key="rule.id">
              <div>
                <strong>{{ rule.id }} · {{ rule.title }}</strong>
                <blockquote>{{ rule.evidence }}</blockquote>
              </div>
              <div v-for="side in sides" :key="side">
                <label
                  >模型 {{ side.toUpperCase() }} 判断<select
                    :value="judgments[rule.id]?.[side] || 'unknown'"
                    :aria-label="rule.id + ' 模型 ' + side.toUpperCase() + ' 覆盖判断'"
                    :disabled="busy || stale || !sideAvailable(side)"
                    @change="setJudgment(rule.id, side, $event)"
                  >
                    <option value="unknown">待人工判断</option>
                    <option value="covered">人工确认覆盖</option>
                    <option value="uncovered">人工确认未覆盖</option>
                  </select></label
                >
                <p v-if="!sideAvailable(side)" class="mc-muted">
                  本侧未生成成功，不能用失败当作漏测结论。
                </p>
                <template v-if="judgments[rule.id]?.[side] === 'covered'"
                  ><label
                    >选择依据用例（至少一条）<n-select
                      multiple
                      :value="coverageEvidence[rule.id]?.[side] || []"
                      :options="caseOptions(side)"
                      :disabled="busy || stale"
                      :aria-label="rule.id + ' 模型 ' + side.toUpperCase() + ' 依据用例'"
                      @update:value="
                        (value: number[]) => setCoverageEvidence(rule.id, side, value)
                      "
                  /></label>
                  <p v-if="!coverageEvidence[rule.id]?.[side]?.length" class="mc-warning">
                    尚未选择依据用例，此项仍计为待判断。
                  </p></template
                >
                <p
                  v-for="candidate in requirementCandidates(rule.id, side)"
                  :key="candidate.case_index"
                  class="mc-muted"
                >
                  <button class="mc-text-button" @click="jumpTo(side, candidate.case_index)">
                    {{ side.toUpperCase() }}-{{ candidate.case_index + 1 }}
                    {{ caseName(side, candidate.case_index) }}</button
                  >：{{ candidate.reason }}
                </p>
                <p v-if="!requirementCandidates(rule.id, side).length" class="mc-muted">
                  未找到自动关联线索；请人工查看全部候选，不直接判漏测。
                </p>
              </div>
            </article>
          </div></template
        >
      </section>

      <section class="mc-panel mc-adoption">
        <h2><span class="mc-step">3</span> 逐条选择，合并为草稿</h2>
        <div class="mc-actions">
          <button class="btn btn-secondary" :disabled="selectionDisabled" @click="selectSide('a')">
            只选 A</button
          ><button class="btn btn-secondary" :disabled="selectionDisabled" @click="selectSide('b')">
            只选 B</button
          ><button class="btn btn-secondary" :disabled="selectionDisabled" @click="selectAll">
            选择两侧全部</button
          ><button
            class="btn btn-secondary"
            :disabled="selectionDisabled || !selected.size"
            @click="clearSelection"
          >
            清空选择</button
          ><strong>已选择 {{ selected.size }}/80 条</strong>
        </div>
        <p class="mc-muted">
          同名、同测试点的不同分支全部保留，不自动合并或删除。相同内容也由你决定是否重复；上方筛选不会隐藏选择计数。
        </p>
        <label class="mc-label"
          >新草稿名称<input
            v-model="draftName"
            maxlength="100"
            :disabled="busy || saveUncertain || Boolean(savedSet || savedAdoptionId)"
            aria-label="新草稿名称" /></label
        ><label class="mc-confirm"
          ><input
            v-model="reviewed"
            type="checkbox"
            :disabled="selectionDisabled"
            aria-label="已审核选中候选"
          />我已核对选中的用例内容，保存仅创建草稿，之后仍需完善、评审和人工确认入库。</label
        >
        <div class="mc-actions">
          <button class="btn btn-primary" :disabled="!canSave || busy" @click="saveDraft">
            {{ saving ? '保存草稿中…' : '保存选中用例为新草稿' }}</button
          ><button v-if="saveUncertain" class="btn btn-secondary" :disabled="busy" @click="resolveDraftSave">核对保存结果</button
          ><button v-if="savedSet || savedAdoptionId" class="btn btn-secondary" :disabled="busy" @click="saveAnotherDraft">另存新草稿</button
          ><router-link
            v-if="savedSet"
            class="btn btn-secondary"
            :to="{ path: '/cases', query: { set_id: savedSet.id } }"
            >打开已保存草稿（{{ savedSet.name }}）</router-link
          >
        </div>
        <p v-if="savedSet" class="mc-success" role="status">
          已保存 {{ savedSet.count }} 条为草稿，尚未入库。这轮已保存，选择已锁定，避免重复创建。
        </p>
        <p v-if="saveUncertain" class="mc-warning">
          保存结果暂未确认，请先核对本次保存。<router-link
            to="/cases?view=records"
            >查看生成记录</router-link
          >
        </p>
      </section>
      <p v-if="savedAdoptionId && !savedSet" class="mc-warning">
        这轮已有采纳记录，但原草稿当前无法打开（可能已删除或权限已变化）。对比内容仍可查看，不重复创建草稿。
      </p>
    </section>
    <section v-else-if="!busy" class="mc-empty">
      <h2>同一份需求，两种测试视角</h2>
      <p>
        先确认需求中的规则，再让两个模型生成。结果会保留完整八字段、结构提示和原文依据；由你选择有效用例，进入原有草稿审核流程。
      </p>
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { useDialog, useMessage } from 'naive-ui'
import { api, ApiError, CASE_AI_WAIT_MS } from '../../api/http'
import type {
  CaseAiJobDetail,
  CaseCompareAlignment,
  CaseCompareResult,
  CaseCompareSourceResult,
  CompareRequirement,
  Profile,
} from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import { createRequestId } from '../../utils/requestId'
import { forgetAdoption, rememberAdoption } from '../../utils/adoptionIntent'
import { isLoggingOut } from '../../utils/logoutState'
import {
  comparisonFields,
  comparisonRows,
  comparisonTokens,
  coverageCounts,
  originalEvidence,
  selectedDraftCases,
  validRequirement,
  type ComparisonSide,
  type CoverageDecision,
  type CoverageJudgments,
} from '../../utils/modelCaseCompare'
import CompareCaseCard from './CompareCaseCard.vue'
import { useTopbar } from '../../composables/useTopbar'
import { useScrollReveal } from '../../composables/useScrollTimeline'

const { inAppShell } = useTopbar('同需求 · 双模型用例对比')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.mc-panel')
import PendingAdoptionRecovery from '../cases/PendingAdoptionRecovery.vue'
import '../../styles/views/model-case-compare.css'

const dialog = useDialog(),
  message = useMessage(),
  route = useRoute()
const sides = ['a', 'b'] as const
const strategies = [
  { key: 'positive', label: '正向', weight: 40 },
  { key: 'negative', label: '反向', weight: 25 },
  { key: 'boundary', label: '边界', weight: 15 },
  { key: 'equivalence', label: '等价类', weight: 10 },
  { key: 'state', label: '状态迁移', weight: 5 },
  { key: 'scenario', label: '场景', weight: 5 },
]
const weights = ref<Record<string, number>>(
  Object.fromEntries(strategies.map((row) => [row.key, row.weight])),
)
const modelA = ref<string | null>(null),
  modelB = ref<string | null>(null),
  maxCount = ref(45)
const profiles = ref<Profile[]>([]),
  profilesLoading = ref(false),
  profilesError = ref('')
const sourceMode = ref<'text' | 'file'>('text'),
  sourceText = ref(''),
  sourceDocId = ref(''),
  filename = ref('')
const prepared = ref<CaseCompareSourceResult | null>(null),
  rules = ref<CompareRequirement[]>([]),
  ruleIds = ref(new Set<string>())
const manualEvidence = ref(''),
  requirementsConfirmed = ref(false)
const preparing = ref(false),
  uploading = ref(false),
  comparing = ref(false),
  restoring = ref(false),
  saving = ref(false),
  confirming = ref(false),
  uploadPercent = ref(0)
const error = ref(''),
  activeJobId = ref(''),
  result = ref<CaseCompareResult | null>(null),
  selected = ref(new Set<string>())
const judgments = ref<CoverageJudgments>({}),
  coverageEvidence = ref<Record<string, { a: number[]; b: number[] }>>({})
const filter = ref('all'),
  search = ref(''),
  draftName = ref('双模型对比候选'),
  reviewed = ref(false)
const savedSet = ref<{ id: string; name: string; count: number } | null>(null),
  savedAdoptionId = ref(''),
  saveUncertain = ref(false),
  forceStale = ref(false),
  resultSignature = ref(''),
  resultEpoch = ref(0),
  recoveredSourcePartial = ref(false)
let alive = true,
  sourceRequest = 0,
  resultRequest = 0,
  profileRequest = 0,
  hydrating = false
let sourceController: AbortController | null = null,
  resultController: AbortController | null = null
let navigationPending: Promise<boolean> | null = null
let previousInput: ReturnType<typeof captureInput> | null = null
let pendingSave: Parameters<typeof api.cases.createSetFromCandidates>[0] | null = null

const busy = computed(
  () =>
    preparing.value ||
    uploading.value ||
    comparing.value ||
    restoring.value ||
    saving.value ||
    confirming.value,
)
const busyMessage = computed(() =>
  saving.value
    ? '正在保存选中草稿…'
    : preparing.value
      ? '正在安全解析需求来源…'
      : uploading.value
        ? '正在上传来源…'
        : restoring.value
          ? '正在恢复本人对比作业，等待真实结果…'
          : comparing.value
            ? '两侧模型正在后台分批生成，尚未完成…'
            : '等待确认…',
)
const profileOptions = computed(() =>
  profiles.value.map((profile) => ({
    value: profile.id,
    label: profile.name + ' · ' + profile.model,
  })),
)
const sameModelId = computed(() => {
  const a = profiles.value.find((row) => row.id === modelA.value),
    b = profiles.value.find((row) => row.id === modelB.value)
  return Boolean(a && b && a.id !== b.id && a.model && a.model === b.model)
})
const selectedRules = computed(() => rules.value.filter((row) => ruleIds.value.has(row.id)))
const rulesValid = computed(
  () =>
    Boolean(prepared.value) &&
    selectedRules.value.every((row) => validRequirement(prepared.value!.source_text, row)) &&
    selectedRules.value.reduce((sum, row) => sum + [...row.evidence].length, 0) <= 20000,
)
const sourceReady = computed(() =>
  sourceMode.value === 'text' ? Boolean(sourceText.value.trim()) : Boolean(sourceDocId.value),
)
const weightTotal = computed(() =>
  Object.values(weights.value).reduce((sum, value) => sum + Number(value), 0),
)
const weightsValid = computed(
  () =>
    weightTotal.value === 100 &&
    strategies.every(
      (row) =>
        Number.isInteger(weights.value[row.key]) &&
        weights.value[row.key] >= 0 &&
        weights.value[row.key] <= 100,
    ),
)
const canGenerate = computed(
  () =>
    !saveUncertain.value &&
    !recoveredSourcePartial.value &&
    Boolean(modelA.value && modelB.value && modelA.value !== modelB.value) &&
    profiles.value.some((row) => row.id === modelA.value) &&
    profiles.value.some((row) => row.id === modelB.value) &&
    sourceReady.value &&
    requirementsConfirmed.value &&
    selectedRules.value.length > 0 &&
    rulesValid.value &&
    weightsValid.value &&
    Number.isInteger(maxCount.value) &&
    maxCount.value >= 1 &&
    maxCount.value <= 80,
)
const inputSignature = computed(() =>
  JSON.stringify({
    mode: sourceMode.value,
    text: sourceText.value,
    doc: sourceDocId.value,
    a: modelA.value,
    b: modelB.value,
    count: maxCount.value,
    weights: weights.value,
    rules: selectedRules.value,
    confirmed: requirementsConfirmed.value,
  }),
)
const stale = computed(
  () =>
    Boolean(result.value) && (forceStale.value || inputSignature.value !== resultSignature.value),
)
const rows = computed(() => (result.value ? comparisonRows(result.value) : []))
const filteredRows = computed(() =>
  rows.value.filter(
    (row) =>
      (filter.value === 'all' ||
        (filter.value === 'unmatched'
          ? row.kind.endsWith('unmatched')
          : filter.value === 'expected'
            ? row.expected_diff
            : row.kind === filter.value)) &&
      (!search.value.trim() ||
        JSON.stringify([rowCase(row, 'a'), rowCase(row, 'b')])
          .toLowerCase()
          .includes(search.value.trim().toLowerCase())),
  ),
)
const resultRules = computed(() => result.value?.snapshot?.confirmed_requirements || [])
const effectiveJudgments = computed(
  () =>
    Object.fromEntries(
      resultRules.value.map((row) => [
        row.id,
        Object.fromEntries(
          sides.map((side) => [
            side,
            !sideAvailable(side) ||
            (judgments.value[row.id]?.[side] === 'covered' &&
              !coverageEvidence.value[row.id]?.[side]?.length)
              ? 'unknown'
              : judgments.value[row.id]?.[side] || 'unknown',
          ]),
        ),
      ]),
    ) as CoverageJudgments,
)
const counts = computed(() => coverageCounts(resultRules.value, effectiveJudgments.value))
const selectionDisabled = computed(
  () => busy.value || saveUncertain.value || stale.value || Boolean(savedSet.value || savedAdoptionId.value),
)
const canSave = computed(
  () =>
    selected.value.size > 0 &&
    selected.value.size <= 80 &&
    Boolean(draftName.value.trim()) &&
    reviewed.value &&
    !stale.value &&
    !savedSet.value &&
    !savedAdoptionId.value &&
    !saveUncertain.value,
)
const dirty = computed(
  () =>
    (!savedSet.value && !savedAdoptionId.value && selected.value.size > 0) ||
    Object.values(judgments.value).some((row) => row.a !== 'unknown' || row.b !== 'unknown') ||
    ((!result.value || stale.value) && sourceReady.value),
)
const rowLabels = {
  exact: '相同业务内容',
  possible: '可能对应 · 待人工确认',
  a_unmatched: 'A 候选尚未对齐',
  b_unmatched: 'B 候选尚未对齐',
}

/** 保存上一轮完整输入副本；恢复不重新读取可变来源，也不调用模型。 */
function captureInput() {
  return JSON.parse(
    JSON.stringify({
      mode: sourceMode.value,
      text: sourceText.value,
      doc: sourceDocId.value,
      filename: filename.value,
      a: modelA.value,
      b: modelB.value,
      count: maxCount.value,
      weights: weights.value,
      prepared: prepared.value,
      rules: rules.value,
      ids: [...ruleIds.value],
      confirmed: requirementsConfirmed.value,
      partial: recoveredSourcePartial.value,
    }),
  ) as {
    mode: 'text' | 'file'
    text: string
    doc: string
    filename: string
    a: string | null
    b: string | null
    count: number
    weights: Record<string, number>
    prepared: CaseCompareSourceResult | null
    rules: CompareRequirement[]
    ids: string[]
    confirmed: boolean
    partial: boolean
  }
}

/** 取消只针对页面等待；上传响应迟到亦失效，不伪称撤销已上传的文件。 */
function invalidateSource() {
  sourceRequest++
  sourceController?.abort()
  preparing.value = false
  uploading.value = false
}

/** 切换恢复目标时释放旧等待状态，并使全部迟到结果失效。 */
function invalidateResult() {
  resultRequest++
  resultController?.abort()
  comparing.value = false
  restoring.value = false
}

/** 修改来源立即废弃准备结果，迟到的解析/上传不得回写新来源。 */
watch(
  [sourceMode, sourceText],
  ([_mode, text], [_previousMode, previousText]) => {
    if (hydrating) return
    invalidateSource()
    prepared.value = null
    rules.value = []
    ruleIds.value = new Set()
    requirementsConfirmed.value = false
    if (text !== previousText) recoveredSourcePartial.value = false
  },
  { flush: 'sync' },
)

/** 模型目录只接受当前账号的可用配置，连点和卸载后响应均不能改写。 */
async function loadProfiles() {
  if (profilesLoading.value) return
  const request = ++profileRequest
  profilesLoading.value = true
  profilesError.value = ''
  try {
    const list = await api.profiles.list()
    if (alive && request === profileRequest)
      profiles.value = list.filter((row) => row.usages?.includes('agent'))
  } catch (err) {
    if (alive && request === profileRequest) {
      profiles.value = []
      profilesError.value = getErrorMessage(err, '加载可用模型失败')
    }
  } finally {
    if (alive && request === profileRequest) profilesLoading.value = false
  }
}

/** 上传本人原件后才启用解析；迟到响应不能覆盖用户已切换的来源。 */
async function uploadSource(event: Event) {
  if (busy.value) return
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  input.value = '' // 上传失败后允许重新选择同一文件，不能依赖换文件触发 change。
  const request = ++sourceRequest
  sourceDocId.value = ''
  prepared.value = null
  rules.value = []
  ruleIds.value = new Set()
  requirementsConfirmed.value = false
  filename.value = file.name
  error.value = ''
  if (file.size > 20 * 1024 * 1024) {
    error.value = '单文件最多 20 MiB，请拆分需求'
    return
  }
  uploading.value = true
  uploadPercent.value = 0
  try {
    const uploaded = await api.files.upload(
      file,
      (percent) => {
        if (alive && request === sourceRequest) uploadPercent.value = percent
      },
      300000,
    )
    if (alive && request === sourceRequest) {
      sourceDocId.value = uploaded.id
      recoveredSourcePartial.value = false
    }
  } catch (err) {
    if (alive && request === sourceRequest) error.value = getErrorMessage(err, '来源上传失败')
  } finally {
    if (alive && request === sourceRequest) uploading.value = false
  }
}

/** 来源准备是只读解析，规则仍须用户重新确认，不隐式生成或沿用旧确认。 */
async function prepareSource() {
  if (busy.value || !sourceReady.value || recoveredSourcePartial.value) return
  const request = ++sourceRequest
  preparing.value = true
  error.value = ''
  sourceController = new AbortController()
  try {
    const data = await api.cases.prepareCompareSource(
      sourceMode.value === 'file'
        ? { source_doc_id: sourceDocId.value }
        : { source_text: sourceText.value },
      sourceController.signal,
    )
    if (!alive || request !== sourceRequest) return
    prepared.value = data
    rules.value = data.requirements.filter((row) => validRequirement(data.source_text, row))
    ruleIds.value = new Set(rules.value.map((row) => row.id))
    requirementsConfirmed.value = false
  } catch (err) {
    if (alive && request === sourceRequest) error.value = getErrorMessage(err, '需求解析失败')
  } finally {
    if (alive && request === sourceRequest) preparing.value = false
  }
}

/** 检查范围变动立即使原确认失效；不擅自把未勾选条目计入分母。 */
function toggleRule(id: string) {
  const next = new Set(ruleIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  ruleIds.value = next
  requirementsConfirmed.value = false
}
/** 人工补充必须引用本轮实际原文，不接受新编规则或超长摘录。 */
function addRule() {
  if (!prepared.value || busy.value || rules.value.length >= 80) return
  let suffix = rules.value.length + 1
  while (rules.value.some((row) => row.id === 'MANUAL-' + suffix)) suffix++
  const id = 'MANUAL-' + suffix
  const row = originalEvidence(prepared.value.source_text, manualEvidence.value, id)
  if (!row) {
    message.warning('请完整复制实际原文片段，最多 2000 字')
    return
  }
  rules.value.push(row)
  ruleIds.value = new Set([...ruleIds.value, row.id])
  manualEvidence.value = ''
  requirementsConfirmed.value = false
}

/** 二次确认在本页单飞，拒绝保留旧选择；不在弹窗未回答时调用模型。 */
function ask(messageText: string): Promise<boolean> {
  return new Promise((resolve) => {
    dialog.warning({
      title: '确认继续？',
      content: messageText,
      positiveText: '继续',
      negativeText: '保留当前内容',
      onPositiveClick: () => resolve(true),
      onNegativeClick: () => resolve(false),
      onClose: () => resolve(false),
      onMaskClick: () => resolve(false),
      onEsc: () => resolve(false),
    })
  })
}

/** 只有完整接受新结果时清空页面选择/判断，结果代数同时重置卡片展开状态。 */
function applyResult(data: CaseCompareResult) {
  result.value = data
  resultEpoch.value++
  selected.value = new Set()
  judgments.value = {}
  coverageEvidence.value = {}
  reviewed.value = false
  savedSet.value = null
  savedAdoptionId.value = ''
  saveUncertain.value = false
  forceStale.value = false
  resultRules.value.forEach((row) => {
    judgments.value[row.id] = { a: 'unknown', b: 'unknown' }
    coverageEvidence.value[row.id] = { a: [], b: [] }
  })
  resultSignature.value = inputSignature.value
  previousInput = captureInput()
  filter.value = 'all'
  search.value = ''
}

/** 用户确认后单次入队，等待真实结果；新轮失败保留旧候选并标记旧条件。 */
async function generate() {
  if (busy.value || !canGenerate.value) return
  confirming.value = true
  const proceed =
    !dirty.value ||
    !result.value ||
    (await ask('重新生成会替换当前对比结果、逐条选择和页面内覆盖判断；已保存的草稿不受影响。'))
  confirming.value = false
  if (!proceed || !alive || !canGenerate.value) return
  const request = ++resultRequest
  comparing.value = true
  error.value = ''
  activeJobId.value = ''
  resultController = new AbortController()
  const signature = inputSignature.value
  try {
    const data = await api.cases.compareCases(
      {
        source_text: sourceMode.value === 'text' ? sourceText.value : '',
        ...(sourceMode.value === 'file' ? { source_doc_id: sourceDocId.value } : {}),
        profile_ids: [modelA.value!, modelB.value!],
        max_count: maxCount.value,
        strategy_weights: { ...weights.value },
        source_sha256: prepared.value!.source_sha256,
        confirmed_requirements: selectedRules.value.map((row) => ({ ...row })),
      },
      {
        signal: resultController.signal,
        onQueued: (id) => {
          if (alive && request === resultRequest) activeJobId.value = id
        },
      },
    )
    if (!alive || request !== resultRequest || signature !== inputSignature.value) return
    if (result.value && !data.runs.some((run) => run.ok)) {
      forceStale.value = true
      error.value =
        '这一轮两侧都未生成成功，保留上一轮结果。' +
        data.runs
          .map((run, i) => `${i ? 'B' : 'A'}：${run.error?.message || '无有效用例'}`)
          .join('；')
      return
    }
    applyResult(data)
  } catch (err) {
    if (alive && request === resultRequest) {
      forceStale.value = Boolean(result.value)
      error.value = getErrorMessage(err, '双模型生成失败，原结果及选择保持不变')
    }
  } finally {
    if (alive && request === resultRequest) comparing.value = false
  }
}

/** 显式恢复原轮条件和已有选择；裁剪来源仍不能据此解除重新生成限制。 */
async function restorePrevious() {
  if (busy.value || !previousInput) return
  const input = previousInput
  hydrating = true
  sourceMode.value = input.mode
  sourceText.value = input.text
  sourceDocId.value = input.doc
  filename.value = input.filename
  modelA.value = input.a
  modelB.value = input.b
  maxCount.value = input.count
  weights.value = { ...input.weights }
  prepared.value = input.prepared ? JSON.parse(JSON.stringify(input.prepared)) : null
  rules.value = input.rules.map((row) => ({ ...row }))
  ruleIds.value = new Set(input.ids)
  requirementsConfirmed.value = input.confirmed
  recoveredSourcePartial.value = input.partial
  hydrating = false
  forceStale.value = false
  resultSignature.value = inputSignature.value
  error.value = ''
}

/** 恢复本人作业只读轮询，绝不把恢复链接当作重新生成授权。 */
async function recoverJob(id: string) {
  invalidateSource()
  invalidateResult()
  const request = resultRequest
  restoring.value = true
  error.value = ''
  activeJobId.value = id
  resultController = new AbortController()
  const signal = resultController.signal,
    deadline = Date.now() + CASE_AI_WAIT_MS
  try {
    let job: CaseAiJobDetail
    do {
      job = await api.cases.getAiJob(id, signal)
      if (!alive || request !== resultRequest) return
      if (job.kind !== 'compare') throw new Error('该记录不是模型用例对比，请在生成记录中查看')
      if (job.status === 'failed') throw new Error(job.error?.message || '对比作业失败')
      if (job.status === 'succeeded') break
      await pause(signal)
    } while (Date.now() < deadline)
    if (job!.status !== 'succeeded' || !job!.result?.runs || !job!.result.comparison)
      throw new Error('作业仍在处理或没有完整结果，请稍后通过此链接查看；没有重新调用模型')
    const raw = job!.result,
      snapshot = raw.snapshot,
      requirements = snapshot?.confirmed_requirements || job!.request.confirmed_requirements || []
    hydrating = true
    sourceMode.value = 'text'
    sourceText.value = snapshot?.source_text || job!.request.source_text || ''
    sourceDocId.value = ''
    filename.value = ''
    modelA.value = job!.request.profile_ids?.[0] || raw.runs![0]?.profile_id || null
    modelB.value = job!.request.profile_ids?.[1] || raw.runs![1]?.profile_id || null
    maxCount.value = snapshot?.max_count || job!.request.max_count || 45
    weights.value = snapshot?.strategy_weights ||
      job!.request.strategy_weights || { ...weights.value }
    prepared.value = {
      source_text: sourceText.value,
      source_sha256: snapshot?.source_sha256 || job!.request.source_sha256 || '',
      source_truncated: Boolean(raw.source_truncated || snapshot?.source_truncated || job!.request.source_truncated),
      requirements,
      requirements_truncated: false,
    }
    rules.value = requirements.map((row) => ({ ...row }))
    ruleIds.value = new Set(requirements.map((row) => row.id))
    requirementsConfirmed.value = Boolean(prepared.value.source_sha256 && requirements.length)
    hydrating = false
    recoveredSourcePartial.value = Boolean(
      prepared.value.source_truncated || !sourceText.value.trim(),
    )
    applyResult({
      jobId: id,
      runs: raw.runs!,
      comparison: raw.comparison!,
      sourceTruncated: Boolean(
        raw.source_truncated || snapshot?.source_truncated || job!.request.source_truncated,
      ),
      snapshot,
    })
    if (raw.saved_case_set_id) {
      savedAdoptionId.value = raw.saved_case_set_id
      try {
        const set = await api.cases.getSet(raw.saved_case_set_id)
        if (alive && request === resultRequest)
          savedSet.value = { id: set.id, name: set.name, count: set.generated_count }
      } catch {
        /* 草稿已删除/不可读时仍保留真实对比内容和采纳锁，不把它误当恢复失败。 */
      }
    }
  } catch (err) {
    hydrating = false
    if (alive && request === resultRequest) {
      forceStale.value = Boolean(result.value)
      error.value = getErrorMessage(err, '恢复对比记录失败')
    }
  } finally {
    if (alive && request === resultRequest) restoring.value = false
  }
}
/** 可中断的短轮询间隔，停止页面等待不代表取消已入队的后台作业。 */
function pause(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const done = () => {
      clearTimeout(timer)
      signal.removeEventListener('abort', done)
      resolve()
    }
    const timer = setTimeout(done, 1000)
    signal.addEventListener('abort', done, { once: true })
    if (signal.aborted) done()
  })
}

/** 对照缺席侧使用 -1，不能误取另一侧的首条候选。 */
function rowIndex(row: CaseCompareAlignment, side: ComparisonSide) {
  return (side === 'a' ? row.a_index : row.b_index) ?? -1
}
/** 原始侧别/索引指向完整候选，不按名称查找或合并分支。 */
function rowCase(row: CaseCompareAlignment, side: ComparisonSide) {
  const index = rowIndex(row, side)
  return result.value?.runs[side === 'a' ? 0 : 1]?.items[index] || null
}
/** 新结果即使索引相同，也不能继承上一轮卡片的本地状态。 */
function rowKey(row: CaseCompareAlignment) {
  return `${resultEpoch.value}:${row.a_index}:${row.b_index}`
}
/** 八字段文字差异仅作高亮，不能升级为业务冲突判定。 */
function differentFields(row: CaseCompareAlignment) {
  const a = rowCase(row, 'a'),
    b = rowCase(row, 'b')
  return a && b
    ? comparisonFields
        .filter(([key]) => JSON.stringify(a[key]) !== JSON.stringify(b[key]))
        .map(([key]) => key)
    : []
}
/** 结构提示严格属于某侧某条用例，原值证据与正文一起展示。 */
function caseFindings(side: ComparisonSide, index: number) {
  return (
    result.value?.comparison.quality_findings?.filter(
      (row) => row.side === side && row.case_index === index,
    ) || []
  )
}
/** 缺失或非法耗时显示未知，不能用零估算真实等待。 */
function elapsed(value: number) {
  return Number.isFinite(value) && value >= 0 ? (value / 1000).toFixed(1) + ' 秒' : '未记录'
}
/** 旧结构分只作为辅助信息，缺评分不补零，也不输出自动胜者。 */
function structureScore(index: number) {
  const value = result.value?.comparison.scores[index]?.score
  return typeof value === 'number' && Number.isFinite(value) ? value + ' 分（辅助）' : '未评分'
}
/** 失败或无有效候选的侧别保持未知，不能据此判为未覆盖。 */
function sideAvailable(side: ComparisonSide) {
  const run = result.value?.runs[side === 'a' ? 0 : 1]
  return Boolean(run?.ok && run.items.length)
}
/** 名称只是显示标签，不作为分支身份或去重键。 */
function caseName(side: ComparisonSide, index: number) {
  return result.value?.runs[side === 'a' ? 0 : 1]?.items[index]?.name || '未命名候选'
}
/** 人工覆盖依据可以选择本侧全部用例，不被自动检索线索限制。 */
function caseOptions(side: ComparisonSide) {
  return (
    result.value?.runs[side === 'a' ? 0 : 1]?.items.map((item, index) => ({
      value: index,
      label: `${side.toUpperCase()}-${index + 1} ${item.name}`,
    })) || []
  )
}
/** 关联建议必须引用当前有效索引，坏历史建议不能链接不存在的候选。 */
function requirementCandidates(id: string, side: ComparisonSide) {
  const link = result.value?.comparison.requirement_links?.find((row) => row.requirement_id === id)
  return (
    (side === 'a' ? link?.a_candidates : link?.b_candidates)?.filter(
      (row) =>
        Number.isInteger(row.case_index) &&
        row.case_index >= 0 &&
        row.case_index < (result.value?.runs[side === 'a' ? 0 : 1]?.items.length || 0),
    ) || []
  )
}
/** 覆盖仅接受用户显式判断，失败侧/旧条件/在途操作不得产生新判断。 */
function setJudgment(id: string, side: ComparisonSide, event: Event) {
  const value = (event.target as HTMLSelectElement).value as CoverageDecision
  if (
    busy.value ||
    stale.value ||
    !sideAvailable(side) ||
    !['covered', 'uncovered', 'unknown'].includes(value) ||
    !judgments.value[id]
  )
    return
  judgments.value[id][side] = value
}
/** 具体依据只接受本侧有效用例索引，空依据仍按待判断统计。 */
function setCoverageEvidence(id: string, side: ComparisonSide, values: number[]) {
  if (!busy.value && !stale.value && coverageEvidence.value[id])
    coverageEvidence.value[id][side] = values.filter(
      (index) =>
        Number.isInteger(index) &&
        index >= 0 &&
        index < (result.value?.runs[side === 'a' ? 0 : 1]?.items.length || 0),
    )
}
/** 先清展示筛选再定位原始候选，避免跳转到被过滤的空位置。 */
async function jumpTo(side: ComparisonSide, index: number) {
  filter.value = 'all'
  search.value = ''
  await nextTick()
  document.getElementById(`compare-${side}-${index}`)?.scrollIntoView({ block: 'nearest' })
}
/** 逐条采纳不删除相似分支；选择变动使人工核对确认失效。 */
function toggleCase(side: ComparisonSide, index: number) {
  if (selectionDisabled.value || index < 0) return
  const key = side + ':' + index,
    next = new Set(selected.value)
  if (next.has(key)) next.delete(key)
  else if (next.size < 80) next.add(key)
  else {
    message.warning('最多选择 80 条，以便既有 AI 评审能检查全部用例')
    return
  }
  selected.value = next
  reviewed.value = false
}
/** 单侧全选替换选择；超限不静默截断、不改变用户已选内容。 */
function selectSide(side: ComparisonSide) {
  if (selectionDisabled.value) return
  const options = result.value?.runs[side === 'a' ? 0 : 1]?.ok ? caseOptions(side) : []
  if (options.length > 80) {
    message.warning('本侧超过 80 条，请逐条选择')
    return
  }
  selected.value = new Set(options.map((row) => side + ':' + row.value))
  reviewed.value = false
}
/** 两侧全选只对成功候选生效，超过完整评审上限须逐条筛选。 */
function selectAll() {
  if (selectionDisabled.value || !result.value) return
  const all = new Set(
    result.value.runs
      .slice(0, 2)
      .flatMap((run, side) =>
        run.ok ? run.items.map((_item, index) => `${side ? 'b' : 'a'}:${index}`) : [],
      ),
  )
  if (all.size > 80) {
    message.warning('两侧合计超过 80 条，请逐条选择需要的分支')
    return
  }
  selected.value = all
  reviewed.value = false
}
/** 显式清空选择，同时撤销对已选内容的审核确认。 */
function clearSelection() {
  selected.value = new Set()
  reviewed.value = false
}

/** 明确另存才创建新的保存意图。 */
function saveAnotherDraft() {
  if (busy.value || saveUncertain.value) return
  savedSet.value = null
  savedAdoptionId.value = ''
  reviewed.value = false
}

/** 草稿保存单飞且不继承对比评分；未知结果保留原请求。 */
async function saveDraft() {
  if (busy.value || !canSave.value || !result.value) return
  saving.value = true
  error.value = ''
  let dispatched = false
  try {
    const cases = selectedDraftCases(result.value, selected.value)
    pendingSave = {
      name: draftName.value.trim(),
      cases,
      save_intent_id: createRequestId(),
      ...(result.value.jobId ? { source_job_id: result.value.jobId } : {}),
    }
    rememberAdoption({ id: pendingSave.save_intent_id!, operation: 'create' })
    dispatched = true
    const set = await api.cases.createSetFromCandidates(pendingSave)
    if (alive) {
      try { forgetAdoption(pendingSave.save_intent_id!) } catch (err) { message.warning(getErrorMessage(err)) }
      savedSet.value = { id: set.id, name: set.name, count: set.cases.length }
      savedAdoptionId.value = set.id
      pendingSave = null
      message.success('选中用例已保存为草稿，尚未入库')
    }
  } catch (err) {
    if (alive) {
      error.value = getErrorMessage(err, '保存失败，选中的候选保持不变')
      saveUncertain.value = dispatched && (!(err instanceof ApiError) || !err.status || err.status === 408 || err.status >= 500)
      if (!saveUncertain.value) {
        if (dispatched && pendingSave?.save_intent_id) try { forgetAdoption(pendingSave.save_intent_id) } catch (forgetError) { message.warning(getErrorMessage(forgetError)) }
        pendingSave = null
      }
    }
  } finally {
    if (alive) saving.value = false
  }
}

/** 回执未出现也可能仍在提交；只重发冻结的同一意图。 */
async function resolveDraftSave() {
  if (busy.value || !saveUncertain.value || !pendingSave?.save_intent_id) return
  saving.value = true
  error.value = ''
  try {
    let receipt: Awaited<ReturnType<typeof api.cases.getAdoptionIntent>> | null = null
    try { receipt = await api.cases.getAdoptionIntent(pendingSave.save_intent_id) }
    catch (err) { if (!(err instanceof ApiError) || err.status !== 404) throw err }
    if (receipt && receipt.operation !== 'create') throw new Error('保存回执与当前操作不一致')
    const set = receipt ? await api.cases.getSet(receipt.case_set_id) : await api.cases.createSetFromCandidates(pendingSave)
    if (alive) {
      try { forgetAdoption(pendingSave.save_intent_id!) } catch (err) { message.warning(getErrorMessage(err)) }
      savedSet.value = { id: set.id, name: set.name, count: set.cases?.length ?? set.generated_count }
      savedAdoptionId.value = set.id
      pendingSave = null
      saveUncertain.value = false
      message.success('已核对本次保存，草稿尚未入库')
    }
  } catch (err) {
    if (alive) error.value = getErrorMessage(err, '暂时无法核对保存结果，请稍后重试')
  } finally {
    if (alive) saving.value = false
  }
}

/** 导航保护共用一个确认承诺，保存结果未确认时不能卸载或重复操作。 */
async function guardNavigation() {
  // 退出登录流程直接放行，避免已注销用户被未保存确认留在对比工作台。
  if (isLoggingOut()) return true
  if (navigationPending) return navigationPending
  if (saveUncertain.value) {
    message.warning('保存结果暂未确认，请先核对保存结果')
    return false
  }
  if (saving.value || confirming.value) {
    message.warning('当前操作尚未完成，请等待确认或保存结果')
    return false
  }
  if (!(dirty.value || busy.value)) return true
  confirming.value = true
  navigationPending = ask(
    '离开会丢失页面内选择和未保存的覆盖判断；已入队的作业会继续，可从生成记录恢复。',
  )
  try {
    return await navigationPending
  } finally {
    navigationPending = null
    confirming.value = false
  }
}
onBeforeRouteLeave(guardNavigation)
onBeforeRouteUpdate((to, from) =>
  to.query.view === from.query.view &&
  to.query.job_id === from.query.job_id &&
  to.query.task_id === from.query.task_id
    ? true
    : guardNavigation(),
)
/** 刷新/关页会丢失本地选择和判断，在途操作须保留浏览器原生提醒。 */
function beforeUnload(event: BeforeUnloadEvent) {
  if (isLoggingOut()) return
  if (dirty.value || busy.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}
watch(
  () => route.query.job_id,
  (value) => {
    if (typeof value === 'string' && value) void recoverJob(value)
  },
  { immediate: true },
)
onMounted(() => {
  void loadProfiles()
  window.addEventListener('beforeunload', beforeUnload)
})
onUnmounted(() => {
  alive = false
  sourceRequest++
  resultRequest++
  profileRequest++
  sourceController?.abort()
  resultController?.abort()
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>
