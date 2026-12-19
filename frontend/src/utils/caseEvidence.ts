/**
 * 候选阶段的需求证据与分支缺口提示。
 *
 * 只做确定性的编号、标题和词面核对；结果用于帮助人工定位遗漏和发起定向补生成，
 * 不代表语义覆盖、质量评分或入库门禁。
 */
import type { CaseGenerationScope } from '../api/types'
import type { AiCaseCandidate } from './caseWorkbench'

export type EvidenceRequirement = CaseGenerationScope['requirements'][number]
export type EvidenceCandidate = AiCaseCandidate
export type EvidenceGapKind = 'negative' | 'boundary' | 'state'

export interface CaseEvidenceFinding {
  caseIndex: number
  selected: boolean
  requirementIds: string[]
  matchedTerms: string[]
  warnings: string[]
}

export interface EvidenceBranchGap {
  requirementId: string
  requirementNo: string
  title: string
  kind: EvidenceGapKind
  label: string
  detail: string
}

export interface RequirementEvidenceFinding {
  requirementId: string
  requirementNo: string
  title: string
  evidence: string
  linkedCaseIndexes: number[]
  selectedCaseIndexes: number[]
  gaps: EvidenceBranchGap[]
}

export interface CaseEvidenceReport {
  requirements: RequirementEvidenceFinding[]
  gaps: EvidenceBranchGap[]
  cases: CaseEvidenceFinding[]
  summary: {
    requirementCount: number
    candidateCount: number
    selectedCount: number
    linkedSelectedCount: number
    unlinkedSelectedCount: number
    branchGapCount: number
    warningSelectedCount: number
  }
}

const STOP_TERMS = new Set([
  '系统', '可以', '应该', '需要', '进行', '如果', '以及', '或者', '并且', '不得', '不能', '支持',
  '页面', '功能', '用户', '时候', '数据', '信息', '结果', '时返', '返回', '完成', '处理',
])

const SOURCE_RESERVED_KEYS = new Set([
  'id', 'code', 'strategy', 'priority', 'module', 'submodule', 'feature_point', 'name',
  'precondition', 'steps', 'expected', 'test_type', 'selected', 'mapped', 'pending',
  'pending_complete', 'preconditions', 'stepsText', 'expected_result', 'source',
])

interface BranchRule {
  kind: EvidenceGapKind
  label: string
  cue: RegExp
  strategies: string[]
  caseCue: RegExp
  detail: string
}

const BRANCH_RULES: readonly BranchRule[] = [
  {
    kind: 'negative',
    label: '反向/异常分支',
    cue: /失败|拒绝|错误|异常|无效|不允许|不可|超时|冲突|越权|403/,
    strategies: ['反向'],
    caseCue: /失败|拒绝|错误|异常|无效|不允许|不可|超时|冲突|越权|403/,
    detail: '原文含拒绝、异常或失败条件，但当前选中的关联候选未见明确反向/异常线索。',
  },
  {
    kind: 'boundary',
    label: '边界分支',
    cue: /最大|最小|最多|最少|不超过|至少|上限|下限|范围内|以内|\d+\s*(?:天|小时|分钟|秒|次|条|个|%|元)/,
    strategies: ['边界'],
    // 不把步骤编号或 TC-001 之类的普通数字误判成边界证据，必须有边界语义词或量词线索。
    caseCue: /边界|最大|最小|最多|最少|不超过|至少|上限|下限|以内|等于|低于|高于|元|天|小时|分钟|秒|次|条|个|%/,
    detail: '原文含数值或上下限，但当前选中的关联候选未见明确边界值线索。',
  },
  {
    kind: 'state',
    label: '状态流转分支',
    cue: /状态|流转|变为|取消|撤回|过期|到期|恢复|重试|升级/,
    strategies: ['状态迁移', '状态'],
    caseCue: /状态|流转|变为|取消|撤回|过期|到期|恢复|重试|升级/,
    detail: '原文含状态变化或恢复路径，但当前选中的关联候选未见明确状态迁移线索。',
  },
]

function compact(value: unknown): string {
  return typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : ''
}

function normalized(value: string): string {
  return value.toLowerCase().replace(/[\s\-_:：，。；;、,.!?！？"'“”‘’()（）[\]【】]+/g, '')
}

function uniqueStrings(values: string[]): string[] {
  return [...new Set(values.map(item => item.trim()).filter(Boolean))]
}

function tokenize(value: string): string[] {
  const lower = value.toLowerCase()
  const tokens: string[] = []
  for (const match of lower.matchAll(/[a-z][a-z0-9_]{2,}/g)) {
    if (!['nfr', 'http', 'https'].includes(match[0])) tokens.push(match[0])
  }
  for (const match of value.matchAll(/[\u4e00-\u9fff]{2,}/g)) {
    const segment = match[0]
    if (segment.length <= 4) {
      if (!STOP_TERMS.has(segment)) tokens.push(segment)
      continue
    }
    for (let index = 0; index < segment.length - 1; index += 1) {
      const token = segment.slice(index, index + 2)
      if (!STOP_TERMS.has(token)) tokens.push(token)
    }
  }
  return uniqueStrings(tokens)
}

function requirementMentioned(requirementNo: string, haystack: string): boolean {
  const needle = requirementNo.trim().toLowerCase()
  if (!needle) return false
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`(^|[^a-z0-9])${escaped}(?=$|[^a-z0-9])`, 'i').test(haystack)
}

function candidateText(candidate: EvidenceCandidate): string {
  const fixed = [
    candidate.module,
    candidate.submodule,
    candidate.feature_point,
    candidate.name,
    candidate.preconditions,
    candidate.stepsText,
    candidate.expected_result,
    candidate.strategy,
    candidate.priority,
  ]
  const extras = candidate.source
    ? Object.entries(candidate.source as unknown as Record<string, unknown>)
      .filter(([key, value]) => !SOURCE_RESERVED_KEYS.has(key) && typeof value === 'string')
      .map(([, value]) => value as string)
    : []
  return [...fixed, ...extras].join(' ')
}

function genericExpected(value: string): boolean {
  const normalizedValue = value.replace(/[\s。.!！,，;；]/g, '')
  return normalizedValue.length < 8
    || /^(系统)?(正常|正确|成功|符合预期|返回正确结果|功能正常)$/.test(normalizedValue)
}

function structuralWarnings(candidate: EvidenceCandidate): string[] {
  const warnings: string[] = []
  if (!compact(candidate.name)) warnings.push('缺少用例名称')
  if (!compact(candidate.preconditions)) warnings.push('缺少前提条件，可能影响复现')
  if (!compact(candidate.stepsText)) warnings.push('缺少操作步骤')
  if (!compact(candidate.expected_result)) warnings.push('缺少预期结果')
  else if (genericExpected(compact(candidate.expected_result))) warnings.push('预期结果较笼统，缺少可判定信号')
  return warnings
}

/** 按当前候选内容实时分析；只把当前选中的关联候选视为待保存覆盖。 */
export function analyzeCaseEvidence(
  requirements: readonly EvidenceRequirement[],
  candidates: readonly EvidenceCandidate[],
): CaseEvidenceReport {
  const requirementTerms = requirements.map(requirement => {
    const raw = `${requirement.id} ${requirement.title} ${requirement.evidence}`.trim()
    return {
      requirement,
      tokens: tokenize(raw),
      normalizedTitle: normalized(requirement.title),
    }
  })
  const findings: CaseEvidenceFinding[] = []
  const candidatesByRequirement = new Map<string, number[]>()

  candidates.forEach((candidate, caseIndex) => {
    const haystack = candidateText(candidate)
    const normalizedHaystack = normalized(haystack)
    const tokens = new Set(tokenize(haystack))
    const scored: Array<{ id: string; score: number; reasons: string[] }> = []
    for (const entry of requirementTerms) {
      const { requirement, tokens: reqTokens, normalizedTitle } = entry
      const reasons: string[] = []
      let score = 0
      if (requirementMentioned(requirement.id, haystack)) {
        score = 1
        reasons.push(`命中编号 ${requirement.id}`)
      } else if (normalizedTitle.length >= 4 && normalizedHaystack.includes(normalizedTitle)) {
        score = 0.9
        reasons.push('命中完整标题')
      } else {
        const overlap = reqTokens.filter(token => tokens.has(token))
        if (overlap.length) {
          score = Math.min(0.85, 0.2 + overlap.length * 0.15)
          reasons.push(`词面命中：${overlap.slice(0, 4).join('、')}`)
        }
      }
      if (score >= 0.32) scored.push({ id: requirement.id, score, reasons })
    }
    const top = scored
      .sort((left, right) => right.score - left.score || left.id.localeCompare(right.id))
      .slice(0, 3)
    const finding: CaseEvidenceFinding = {
      caseIndex,
      selected: candidate.selected,
      requirementIds: top.map(item => item.id),
      matchedTerms: uniqueStrings(top[0]?.reasons || []),
      warnings: structuralWarnings(candidate),
    }
    findings.push(finding)
    for (const relation of top) {
      const indexes = candidatesByRequirement.get(relation.id) || []
      indexes.push(caseIndex)
      candidatesByRequirement.set(relation.id, indexes)
    }
  })

  const selectedNameGroups = new Map<string, number[]>()
  candidates.forEach((candidate, index) => {
    if (!candidate.selected) return
    const name = normalized(compact(candidate.name))
    if (!name) return
    const indexes = selectedNameGroups.get(name) || []
    indexes.push(index)
    selectedNameGroups.set(name, indexes)
  })
  const duplicateSelected = new Set(
    [...selectedNameGroups.values()].filter(indexes => indexes.length > 1).flat(),
  )
  for (const finding of findings) {
    if (finding.requirementIds.length === 0 && requirements.length > 0) {
      finding.warnings.push('未命中需求编号或词面线索，需人工确认来源')
    }
    if (duplicateSelected.has(finding.caseIndex)) {
      finding.warnings.push('与其他已选候选名称相同，需确认是否为重复分支')
    }
  }

  const allGaps: EvidenceBranchGap[] = []
  const requirementFindings = requirements.map<RequirementEvidenceFinding>(requirement => {
    const linkedCaseIndexes = candidatesByRequirement.get(requirement.id) || []
    const selectedCaseIndexes = linkedCaseIndexes.filter(index => candidates[index]?.selected)
    const selectedTexts = selectedCaseIndexes.map(index => candidates[index])
    const requirementText = compact(`${requirement.id} ${requirement.title} ${requirement.evidence}`)
    const gaps = BRANCH_RULES
      .filter(rule => rule.cue.test(requirementText))
      .filter(rule => !selectedTexts.some(candidate => (
        rule.strategies.includes(candidate.strategy) || rule.caseCue.test(candidateText(candidate))
      )))
      .map<EvidenceBranchGap>(rule => ({
        requirementId: requirement.id,
        requirementNo: requirement.id,
        title: requirement.title,
        kind: rule.kind,
        label: rule.label,
        detail: rule.detail,
      }))
    allGaps.push(...gaps)
    return {
      requirementId: requirement.id,
      requirementNo: requirement.id,
      title: requirement.title,
      evidence: requirement.evidence,
      linkedCaseIndexes,
      selectedCaseIndexes,
      gaps,
    }
  })

  const selectedIndexes = candidates
    .map((candidate, index) => candidate.selected ? index : -1)
    .filter(index => index >= 0)
  const linkedSelectedCount = selectedIndexes.filter(index => findings[index]?.requirementIds.length).length
  const warningSelectedCount = selectedIndexes.filter(index => findings[index]?.warnings.length).length
  return {
    requirements: requirementFindings,
    gaps: allGaps,
    cases: findings,
    summary: {
      requirementCount: requirements.length,
      candidateCount: candidates.length,
      selectedCount: selectedIndexes.length,
      linkedSelectedCount,
      unlinkedSelectedCount: selectedIndexes.length - linkedSelectedCount,
      branchGapCount: allGaps.length,
      warningSelectedCount,
    },
  }
}

/** 生成定向补生成文本：保留原需求证据，并明确本次要补的分支。 */
export function evidenceSupplementText(
  requirement: Pick<EvidenceRequirement, 'id' | 'title' | 'evidence'>,
  gap?: Pick<EvidenceBranchGap, 'label' | 'detail'> | null,
): string {
  const head = compact(`${requirement.id} ${requirement.title}`)
  const evidence = compact(requirement.evidence)
  const base = evidence || head
  if (!gap) return base
  return `${base}\n补充关注：${gap.label}。${gap.detail}`.trim()
}
