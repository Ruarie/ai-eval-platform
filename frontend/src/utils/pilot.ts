import type {
  CaseCompareSourceResult,
  CaseAiJobDetail,
  CompareRequirement,
  TestCase,
  TestCaseInput,
} from '../api/types.ts'

export interface PilotPreparedSource {
  kind: 'sample' | 'text' | 'file' | 'github'
  name: string
  url: string | null
  result: CaseCompareSourceResult
}

export interface PilotSample {
  id: string
  name: string
  scenario: string
  source: string
}

export const PILOT_SAMPLES: readonly PilotSample[] = [
  {
    id: 'member-invite',
    name: '成员邀请与权限',
    scenario: '覆盖重复邀请、24 小时过期、状态流转与管理员权限。',
    source: `# 成员邀请需求

FR-01 管理员可以输入已注册邮箱邀请成员，邀请记录进入待确认状态。
FR-02 同一邮箱重复邀请不得创建第二条待确认记录，应返回“已邀请”错误。
FR-03 邀请 24 小时后过期；过期后状态变为 expired，再次邀请应生成新记录。
NFR-01 邀请接口仅管理员可调用，普通成员调用时应收到 403。`,
  },
  {
    id: 'coupon-redemption',
    name: '优惠券核销',
    scenario: '覆盖金额门槛、次数上限、取消恢复与超时重试。',
    source: `# 优惠券核销需求

FR-01 订单金额满 100 元可使用 20 元优惠券；不足 100 元时拒绝使用。
FR-02 每单最多使用 1 张优惠券；同一券码只能核销一次，重复核销返回冲突。
FR-03 取消订单时，已核销且未到期的券恢复为可用；超过到期时间的券不得恢复，状态保持 expired。
FR-04 网络超时后重试不能重复扣减余额或重复核销优惠券。`,
  },
  {
    id: 'approval-flow',
    name: '审批与超时升级',
    scenario: '覆盖撤回、金额边界、72 小时升级与越权访问。',
    source: `# 审批流需求

FR-01 提交人可以撤回待审批申请；申请进入审批中后不可编辑。
FR-02 金额不超过 5000 元由直属主管审批；5000 元以上需部门负责人加签。
FR-03 审批超过 72 小时未处理时，系统自动升级给上级。
FR-04 无权限用户不得查看审批详情。`,
  },
] as const

/** 为粘贴正文推导可辨认的需求名；用户显式填写时仍以输入为准。 */
export function inferPilotSourceName(value: string, fallback = '粘贴的需求正文'): string {
  const heading = value.match(/^\s*#\s+(.+?)\s*#*\s*$/m)?.[1] || ''
  const cleaned = heading
    .replace(/[`*_~]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  return (cleaned || fallback).slice(0, 80)
}

export interface GitHubIssueTarget {
  owner: string
  repo: string
  number: number
  htmlUrl: string
  apiUrl: string
}

export interface GitHubIssueContent {
  title: string
  body: string
  sourceText: string
  htmlUrl: string
  author: string | null
  labels: string[]
}

const GITHUB_NAME = /^[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,99})$/

/** 只接受公开 GitHub Issue URL，固定请求 api.github.com，避免把连接器变成任意网址代理。 */
export function parseGitHubIssueUrl(value: string): GitHubIssueTarget | null {
  const trimmed = value.trim()
  if (!trimmed || trimmed.length > 500) return null
  let parsed: URL
  try {
    parsed = new URL(trimmed)
  } catch {
    return null
  }
  if (parsed.protocol !== 'https:' || !['github.com', 'www.github.com'].includes(parsed.hostname.toLowerCase())) {
    return null
  }
  const parts = parsed.pathname.split('/').filter(Boolean)
  if (parts.length !== 4 || parts[2] !== 'issues') return null
  const [owner, repo, , rawNumber] = parts
  if (!GITHUB_NAME.test(owner) || !GITHUB_NAME.test(repo) || !/^[1-9]\d{0,9}$/.test(rawNumber)) return null
  const number = Number(rawNumber)
  if (!Number.isSafeInteger(number)) return null
  return {
    owner,
    repo,
    number,
    htmlUrl: `https://github.com/${owner}/${repo}/issues/${number}`,
    apiUrl: `https://api.github.com/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/issues/${number}`,
  }
}

type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>

/** 只读公开 Issue；不读取浏览器令牌，不宣称支持私有仓库。 */
export async function fetchGitHubIssue(
  value: string,
  options: { signal?: AbortSignal; fetchImpl?: FetchLike } = {},
): Promise<GitHubIssueContent> {
  const target = parseGitHubIssueUrl(value)
  if (!target) throw new Error('请输入公开 GitHub Issue 地址，例如 https://github.com/owner/repo/issues/123')
  const fetchImpl = options.fetchImpl || fetch
  const response = await fetchImpl(target.apiUrl, {
    method: 'GET',
    headers: { Accept: 'application/vnd.github+json' },
    signal: options.signal,
  })
  if (!response.ok) {
    if (response.status === 404) throw new Error('未找到该公开 Issue，或仓库/Issue 需要登录权限')
    if (response.status === 403 || response.status === 429) throw new Error('GitHub 公开接口访问受限，请稍后重试或直接粘贴 Issue 正文')
    throw new Error(`GitHub Issue 读取失败（${response.status}）`)
  }
  const payload = await response.json() as {
    title?: unknown
    body?: unknown
    html_url?: unknown
    user?: { login?: unknown } | null
    labels?: Array<{ name?: unknown } | string>
  }
  const title = typeof payload.title === 'string' ? payload.title.trim() : ''
  const body = typeof payload.body === 'string' ? payload.body.trim() : ''
  if (!title && !body) throw new Error('GitHub Issue 没有可用标题或正文')
  const owner = payload.user && typeof payload.user.login === 'string' ? payload.user.login : null
  const labels = Array.isArray(payload.labels)
    ? payload.labels
      .map((item) => typeof item === 'string' ? item : item && typeof item.name === 'string' ? item.name : '')
      .filter(Boolean)
    : []
  const sourceText = `# ${title || `Issue #${target.number}`}\n\n来源：${target.htmlUrl}\n\n${body}`.trim()
  if (sourceText.length > 1_000_000) throw new Error('Issue 正文超过 1,000,000 字符，请拆分后粘贴所需范围')
  return {
    title: title || `Issue #${target.number}`,
    body,
    sourceText,
    htmlUrl: target.htmlUrl,
    author: owner,
    labels,
  }
}

export interface PilotCaseFinding {
  caseKey: string
  index: number
  requirementIds: string[]
  matchedTerms: string[]
  warnings: string[]
}

export interface PilotBranchGap {
  requirementId: string
  reqNo: string
  title: string
  kind: 'negative' | 'boundary' | 'state'
  label: string
  detail: string
}

export interface PilotRequirementFinding {
  requirementId: string
  reqNo: string
  title: string
  evidence: string
  caseKeys: string[]
  selectedCaseKeys: string[]
  gaps: PilotBranchGap[]
}

export interface PilotEvidenceReport {
  cases: PilotCaseFinding[]
  requirements: PilotRequirementFinding[]
  gaps: PilotBranchGap[]
  duplicateNames: Array<{ name: string; caseKeys: string[] }>
  summary: {
    requirementCount: number
    caseCount: number
    selectedCount: number
    linkedCaseCount: number
    unlinkedCaseCount: number
    branchGapCount: number
  }
}

const STOP_TERMS = new Set([
  '系统', '可以', '应该', '需要', '进行', '如果', '以及', '或者', '并且', '不得', '不能', '支持',
  '页面', '功能', '用户', '时候', '数据', '信息', '结果', '时返', '返回', '完成', '处理',
])

function compact(value: unknown): string {
  return typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : ''
}

function normalized(value: string): string {
  return value.toLowerCase().replace(/[\s\-_:：，。；;、,.!?！？"'“”‘’()（）[\]【】]+/g, '')
}

function uniqueStrings(values: string[]): string[] {
  return [...new Set(values.map((item) => item.trim()).filter(Boolean))]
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

function requirementMentioned(reqNo: string, haystack: string): boolean {
  const needle = reqNo.trim().toLowerCase()
  if (!needle) return false
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`(^|[^a-z0-9])${escaped}(?=$|[^a-z0-9])`, 'i').test(haystack)
}

function caseText(item: TestCase): string {
  const fixed = [
    item.module,
    item.submodule,
    item.feature_point,
    item.name,
    item.precondition,
    item.steps,
    item.expected,
    item.test_type,
  ]
  const ignored = new Set([
    'id', 'code', 'strategy', 'priority', 'module', 'submodule', 'feature_point', 'name',
    'precondition', 'steps', 'expected', 'test_type', 'selected', 'mapped', 'pending',
    'pending_complete',
  ])
  const businessExtras = Object.entries(item)
    .filter(([key, value]) => !ignored.has(key) && typeof value === 'string')
    .map(([, value]) => value as string)
  return [...fixed, ...businessExtras].join(' ')
}

/** 固定候选身份：优先真实 ID，仅在浏览器本地分析时补稳定键，不写回服务端。 */
export function pilotCaseKey(item: TestCase, index: number): string {
  return typeof item.id === 'string' && item.id.trim() ? item.id : `candidate-${index}`
}

function genericExpected(value: string): boolean {
  const normalizedValue = value.replace(/[\s。.!！,，;；]/g, '')
  return normalizedValue.length < 8 || /^(系统)?(正常|正确|成功|符合预期|返回正确结果|功能正常)$/.test(normalizedValue)
}

function warningList(item: TestCase, hasRequirements: boolean, finding?: Pick<PilotCaseFinding, 'requirementIds'>): string[] {
  const warnings: string[] = []
  if (!compact(item.name)) warnings.push('缺少用例名称')
  if (!compact(item.precondition)) warnings.push('缺少前提条件，可能影响复现')
  if (!compact(item.steps)) warnings.push('缺少操作步骤')
  if (!compact(item.expected)) warnings.push('缺少预期结果')
  else if (genericExpected(compact(item.expected))) warnings.push('预期结果较笼统，缺少可判定信号')
  if (hasRequirements && (!finding || finding.requirementIds.length === 0)) {
    warnings.push('未命中需求编号或词面线索，需人工确认来源')
  }
  return warnings
}

interface BranchRule {
  kind: PilotBranchGap['kind']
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
    detail: '原文含拒绝、异常或失败条件，但关联候选中未见明确反向/异常线索。',
  },
  {
    kind: 'boundary',
    label: '边界分支',
    cue: /最大|最小|最多|最少|不超过|至少|上限|下限|范围内|以内|\d+\s*(?:天|小时|分钟|秒|次|条|个|%|元)/,
    strategies: ['边界'],
    caseCue: /边界|最大|最小|最多|最少|不超过|至少|上限|下限|\d+/,
    detail: '原文含数值或上下限，但关联候选中未见明确边界值线索。',
  },
  {
    kind: 'state',
    label: '状态流转分支',
    cue: /状态|流转|变为|取消|撤回|过期|到期|恢复|重试|升级/,
    strategies: ['状态迁移', '状态'],
    caseCue: /状态|流转|变为|取消|撤回|过期|到期|恢复|重试|升级/,
    detail: '原文含状态变化或恢复路径，但关联候选中未见明确状态迁移线索。',
  },
] as const

/** 只做确定性词面提示；结论必须由用户核对，不能当作语义覆盖或入库门禁。 */
export function analyzePilotEvidence(
  requirements: CompareRequirement[],
  cases: TestCase[],
  selectedKeys: ReadonlySet<string> = new Set(cases.map(pilotCaseKey)),
): PilotEvidenceReport {
  const requirementTexts = requirements.map((requirement) => {
    const raw = `${requirement.title} ${requirement.evidence}`.trim()
    return { requirement, tokens: tokenize(raw), normalizedTitle: normalized(requirement.title) }
  })
  const caseFindings: PilotCaseFinding[] = []
  const casesByRequirement = new Map<string, number[]>()

  cases.forEach((item, index) => {
    const key = pilotCaseKey(item, index)
    const haystack = caseText(item)
    const normalizedHaystack = normalized(haystack)
    const tokens = new Set(tokenize(haystack))
    const scored: Array<{ id: string; score: number; reasons: string[] }> = []
    for (const entry of requirementTexts) {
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
        const overlap = reqTokens.filter((token) => tokens.has(token))
        if (overlap.length) {
          score = Math.min(0.85, 0.2 + overlap.length * 0.15)
          reasons.push(`词面命中：${overlap.slice(0, 4).join('、')}`)
        }
      }
      if (score >= 0.32) scored.push({ id: requirement.id, score, reasons })
    }
    const top = scored.sort((left, right) => right.score - left.score || left.id.localeCompare(right.id)).slice(0, 3)
    const finding: PilotCaseFinding = {
      caseKey: key,
      index,
      requirementIds: top.map((item) => item.id),
      matchedTerms: uniqueStrings(top[0]?.reasons || []),
      warnings: [],
    }
    caseFindings.push(finding)
    for (const relation of top) {
      const indexes = casesByRequirement.get(relation.id) || []
      indexes.push(index)
      casesByRequirement.set(relation.id, indexes)
    }
  })

  const hasRequirements = requirements.length > 0
  for (const finding of caseFindings) {
    finding.warnings = warningList(cases[finding.index], hasRequirements, finding)
  }

  const nameGroups = new Map<string, string[]>()
  cases.forEach((item, index) => {
    const name = normalized(compact(item.name))
    if (!name) return
    const keys = nameGroups.get(name) || []
    keys.push(pilotCaseKey(item, index))
    nameGroups.set(name, keys)
  })
  const duplicateNames = [...nameGroups.entries()]
    .filter(([, keys]) => keys.length > 1)
    .map(([name, caseKeys]) => ({ name, caseKeys }))
  const duplicateKeySet = new Set(duplicateNames.flatMap((item) => item.caseKeys))
  for (const finding of caseFindings) {
    if (duplicateKeySet.has(finding.caseKey)) finding.warnings.push('与其他候选名称相同，需确认是否为重复分支')
  }

  const allGaps: PilotBranchGap[] = []
  const requirementFindings: PilotRequirementFinding[] = requirements.map((requirement) => {
    const text = compact(`${requirement.title} ${requirement.evidence}`)
    const relatedIndexes = casesByRequirement.get(requirement.id) || []
    const relatedTexts = relatedIndexes.map((index) => cases[index])
    const gaps = BRANCH_RULES
      .filter((rule) => rule.cue.test(text))
      .filter((rule) => !relatedTexts.some((item) => (
        rule.strategies.includes(item.strategy) || rule.caseCue.test(caseText(item))
      )))
      .map<PilotBranchGap>((rule) => ({
        requirementId: requirement.id,
        reqNo: requirement.id,
        title: requirement.title,
        kind: rule.kind,
        label: rule.label,
        detail: rule.detail,
      }))
    allGaps.push(...gaps)
    const caseKeys = relatedIndexes.map((index) => pilotCaseKey(cases[index], index))
    return {
      requirementId: requirement.id,
      reqNo: requirement.id,
      title: requirement.title,
      evidence: requirement.evidence,
      caseKeys,
      selectedCaseKeys: caseKeys.filter((key) => selectedKeys.has(key)),
      gaps,
    }
  })

  const linkedCaseCount = caseFindings.filter((finding) => finding.requirementIds.length > 0).length
  return {
    cases: caseFindings,
    requirements: requirementFindings,
    gaps: allGaps,
    duplicateNames,
    summary: {
      requirementCount: requirements.length,
      caseCount: cases.length,
      selectedCount: cases.filter((item, index) => selectedKeys.has(pilotCaseKey(item, index))).length,
      linkedCaseCount,
      unlinkedCaseCount: cases.length - linkedCaseCount,
      branchGapCount: allGaps.length,
    },
  }
}

/** 去掉仅用于前端交互的标记，保留已知业务字段与扩展列。 */
export function toPilotCaseInput(item: TestCase): TestCaseInput {
  const {
    id: _id,
    code: _code,
    selected: _selected,
    mapped: _mapped,
    pending: _pending,
    pending_complete: _pendingComplete,
    ...business
  } = item
  return business as TestCaseInput
}

export interface PilotFailureDiagnosis {
  stage: 'queued' | 'running' | 'failed' | 'timeout' | 'cancelled'
  title: string
  cause: string
  nextStep: string
  canRetry: boolean
}

/** 将已归一错误码翻译成行动建议；不根据未知错误编造根因。 */
export function diagnosePilotFailure(input: {
  status?: CaseAiJobDetail['status'] | 'timeout' | 'cancelled'
  code?: string
  message?: string
}): PilotFailureDiagnosis {
  if (input.status === 'queued') {
    return {
      stage: 'queued',
      title: '作业已入队，等待 Worker 领取',
      cause: '后台尚未开始执行；页面退出或刷新不会取消它。',
      nextStep: '先等待状态更新，不要立即重复提交。',
      canRetry: false,
    }
  }
  if (input.status === 'running') {
    return {
      stage: 'running',
      title: 'Worker 正在生成候选用例',
      cause: '模型调用和结果整理仍在后台执行。',
      nextStep: '保持页面打开；若停止等待，可稍后从完整生成记录恢复。',
      canRetry: false,
    }
  }
  if (input.status === 'timeout') {
    return {
      stage: 'timeout',
      title: '客户端已停止等待，但后台作业不一定会自动取消',
      cause: '等待期间没有收到终态，结果仍可能稍后写入。',
      nextStep: '先从完整生成记录核对作业状态，再明确选择重试或重新发起。',
      canRetry: true,
    }
  }
  const code = (input.code || '').toUpperCase()
  if (code === 'UPSTREAM') {
    return {
      stage: 'failed',
      title: '模型服务调用失败',
      cause: input.message || '上游模型网关未返回可用结果。',
      nextStep: '核对平台/个人模型状态后重试；重试会创建新作业并重新校验当前权限。',
      canRetry: true,
    }
  }
  if (code === 'TIMEOUT') {
    return {
      stage: 'failed',
      title: '后台作业执行超时',
      cause: input.message || '模型或 Worker 超过当前作业时限。',
      nextStep: '可重试一次；若再次超时，减少目标条数或拆分需求后再生成。',
      canRetry: true,
    }
  }
  if (code === 'BUDGET_EXCEEDED') {
    return {
      stage: 'failed',
      title: '作业触达预算上限',
      cause: input.message || '本次调用预计消耗超过当前预算。',
      nextStep: '降低条数、调整策略或预算后重新发起；直接重试相同参数可能再次被拒绝。',
      canRetry: false,
    }
  }
  if (code === 'VALIDATION') {
    return {
      stage: 'failed',
      title: '来源或生成参数未通过校验',
      cause: input.message || '需求内容、文件或策略参数不符合当前约束。',
      nextStep: '根据提示修正来源或参数后重新发起，不建议原样重试。',
      canRetry: false,
    }
  }
  if (code === 'CONCURRENCY') {
    return {
      stage: 'failed',
      title: '已有冲突操作或未完成作业',
      cause: input.message || '并发状态已经变化。',
      nextStep: '先刷新生成记录核对结果，避免重复创建。',
      canRetry: false,
    }
  }
  return {
    stage: 'failed',
    title: '生成作业未完成',
    cause: input.message || '后台返回失败但没有可安全推断的具体原因。',
    nextStep: '可查看错误信息并明确重试；重试保留原作业，不覆盖历史记录。',
    canRetry: true,
  }
}

export type PilotFeedbackOutcome = 'yes' | 'maybe' | 'no'

export interface PilotFeedback {
  /** 服务端试点反馈字段；旧本地记录可缺少这些可选字段。 */
  overallRating?: number | null
  completedWithoutHelp?: boolean | null
  minutesSpent?: number | null
  mostValuable?: string
  wouldRecommend?: boolean | null
  painPoint?: string
  allowFollowUp?: boolean | null
  /** 兼容旧版本地报告字段。 */
  outcome: PilotFeedbackOutcome | ''
  wouldUseAgain: boolean | null
  minutesSaved: number | null
  biggestFriction: string
  note: string
}

export interface PilotRunRecord {
  id: string
  createdAt: string
  sourceKind: string
  sourceName: string
  sourceChars: number
  sourceTruncated: boolean
  requirementCount: number
  candidateCount: number
  selectedCount: number
  warningCount: number
  branchGapCount: number
  generationElapsedMs: number | null
  retryCount: number
  jobId: string | null
  savedSetId: string | null
  savedSetName: string | null
  baselineId: string | null
  baselineName: string | null
  impactAffectedCases: number | null
  feedback: PilotFeedback
}

export const PILOT_RUNS_KEY = 'ai-eval:pilot-runs-v1'
const MAX_PILOT_RUNS = 20
export const PILOT_VALUE_LABELS: Record<string, string> = {
  generation: '生成候选',
  review: '人工审核',
  traceability: '需求追溯',
  export: '导出交付',
  setup: '首次配置',
  other: '其他',
}
const PILOT_VALUES = new Set(Object.keys(PILOT_VALUE_LABELS))

type StorageLike = Pick<Storage, 'getItem' | 'setItem'>

function browserStorage(): StorageLike | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage
  } catch {
    return null
  }
}

function cleanText(value: unknown, max = 500): string {
  return typeof value === 'string' ? value.trim().slice(0, max) : ''
}

function cleanNumber(value: unknown, max = 1_000_000_000): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= max ? Math.round(value) : null
}

function sanitizeRun(value: unknown): PilotRunRecord | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Partial<PilotRunRecord>
  const id = cleanText(raw.id, 80)
  const createdAt = cleanText(raw.createdAt, 40)
  if (!id || !createdAt) return null
  const feedback = (raw.feedback && typeof raw.feedback === 'object' ? raw.feedback : {}) as Partial<PilotFeedback>
  return {
    id,
    createdAt,
    sourceKind: cleanText(raw.sourceKind, 40) || 'unknown',
    sourceName: cleanText(raw.sourceName, 160),
    sourceChars: cleanNumber(raw.sourceChars) || 0,
    sourceTruncated: raw.sourceTruncated === true,
    requirementCount: cleanNumber(raw.requirementCount) || 0,
    candidateCount: cleanNumber(raw.candidateCount) || 0,
    selectedCount: cleanNumber(raw.selectedCount) || 0,
    warningCount: cleanNumber(raw.warningCount) || 0,
    branchGapCount: cleanNumber(raw.branchGapCount) || 0,
    generationElapsedMs: cleanNumber(raw.generationElapsedMs),
    retryCount: cleanNumber(raw.retryCount) || 0,
    jobId: cleanText(raw.jobId, 80) || null,
    savedSetId: cleanText(raw.savedSetId, 80) || null,
    savedSetName: cleanText(raw.savedSetName, 160) || null,
    baselineId: cleanText(raw.baselineId, 80) || null,
    baselineName: cleanText(raw.baselineName, 160) || null,
    impactAffectedCases: cleanNumber(raw.impactAffectedCases),
    feedback: {
      overallRating: (() => {
        const value = cleanNumber(feedback.overallRating, 5)
        return value !== null && value >= 1 ? value : null
      })(),
      completedWithoutHelp: typeof feedback.completedWithoutHelp === 'boolean' ? feedback.completedWithoutHelp : null,
      minutesSpent: (() => {
        const value = cleanNumber(feedback.minutesSpent, 480)
        return value !== null && value >= 1 ? value : null
      })(),
      mostValuable: PILOT_VALUES.has(feedback.mostValuable || '') ? String(feedback.mostValuable) : '',
      wouldRecommend: typeof feedback.wouldRecommend === 'boolean' ? feedback.wouldRecommend : null,
      painPoint: cleanText(feedback.painPoint, 2000),
      allowFollowUp: typeof feedback.allowFollowUp === 'boolean' ? feedback.allowFollowUp : null,
      outcome: ['yes', 'maybe', 'no'].includes(raw.feedback?.outcome || '') ? raw.feedback!.outcome as PilotFeedbackOutcome : '',
      wouldUseAgain: typeof feedback.wouldUseAgain === 'boolean' ? feedback.wouldUseAgain : null,
      minutesSaved: cleanNumber(feedback.minutesSaved, 10_000),
      biggestFriction: cleanText(feedback.biggestFriction, 300),
      note: cleanText(feedback.note, 1000),
    },
  }
}

/** 试点记录只存计数、内部 ID 与反馈，不保存需求原文或用例正文。 */
export function readPilotRuns(storage: StorageLike | null = browserStorage()): PilotRunRecord[] {
  if (!storage) return []
  try {
    const parsed = JSON.parse(storage.getItem(PILOT_RUNS_KEY) || '[]') as unknown
    if (!Array.isArray(parsed)) return []
    return parsed.map(sanitizeRun).filter((item): item is PilotRunRecord => item !== null)
      .sort((left, right) => right.createdAt.localeCompare(left.createdAt))
      .slice(0, MAX_PILOT_RUNS)
  } catch {
    return []
  }
}

export function savePilotRun(record: PilotRunRecord, storage: StorageLike | null = browserStorage()): PilotRunRecord[] {
  const clean = sanitizeRun(record)
  if (!clean) throw new Error('试点记录不完整，无法保存')
  const rows = [clean, ...readPilotRuns(storage).filter((item) => item.id !== clean.id)].slice(0, MAX_PILOT_RUNS)
  if (!storage) throw new Error('浏览器存储不可用，无法保存试点记录')
  storage.setItem(PILOT_RUNS_KEY, JSON.stringify(rows))
  return rows
}

export function removePilotRun(id: string, storage: StorageLike | null = browserStorage()): PilotRunRecord[] {
  if (!storage) return []
  const rows = readPilotRuns(storage).filter((item) => item.id !== id)
  storage.setItem(PILOT_RUNS_KEY, JSON.stringify(rows))
  return rows
}

export function makePilotRunId(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  } catch {
    // 隐私模式等环境可能禁用 crypto，回退到不含正文的时间标识。
  }
  return `pilot-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export function buildPilotMarkdownReport(record: PilotRunRecord): string {
  const seconds = record.generationElapsedMs === null ? '未知' : `${(record.generationElapsedMs / 1000).toFixed(1)} 秒`
  const minutesSaved = record.feedback.minutesSaved === null ? '未填写' : `${record.feedback.minutesSaved} 分钟`
  const useAgain = record.feedback.wouldUseAgain === null ? '未填写' : record.feedback.wouldUseAgain ? '是' : '否'
  const outcomeLabels: Record<string, string> = { yes: '是', maybe: '不确定', no: '否' }
  const hasServerFeedback = typeof record.feedback.overallRating === 'number'
  const feedbackLines = hasServerFeedback
    ? [
        `- 总体评分：${record.feedback.overallRating} / 5`,
        `- 无需帮助完成：${record.feedback.completedWithoutHelp ? '是' : '否'}`,
        `- 完成耗时：${record.feedback.minutesSpent ?? '未填写'} 分钟`,
        `- 最有价值环节：${PILOT_VALUE_LABELS[record.feedback.mostValuable || ''] || '未填写'}`,
        `- 愿意推荐：${record.feedback.wouldRecommend ? '是' : '否'}`,
        `- 最大阻力或保留能力：${record.feedback.painPoint || '未填写'}`,
        `- 允许后续回访：${record.feedback.allowFollowUp ? '是' : '否'}`,
      ]
    : [
        `- 本次是否节省时间：${outcomeLabels[record.feedback.outcome] || '未填写'}`,
        `- 是否愿意再次使用：${useAgain}`,
        `- 估计节省时间：${minutesSaved}`,
        `- 最大阻力：${record.feedback.biggestFriction || '未填写'}`,
        `- 补充说明：${record.feedback.note || '未填写'}`,
      ]
  return [
    '# 受控试点记录',
    '',
    `- 记录 ID：${record.id}`,
    `- 时间：${record.createdAt}`,
    `- 来源：${record.sourceKind} / ${record.sourceName || '未命名'}（${record.sourceChars} 字符）`,
    `- 来源是否被裁剪：${record.sourceTruncated ? '是' : '否'}`,
    `- 需求条目：${record.requirementCount}`,
    `- 生成候选：${record.candidateCount}`,
    `- 人工选择：${record.selectedCount}`,
    `- 证据/结构提示：${record.warningCount}`,
    `- 分支缺口线索：${record.branchGapCount}`,
    `- 生成等待：${seconds}，重试 ${record.retryCount} 次`,
    `- 作业 ID：${record.jobId || '无'}`,
    `- 保存用例集：${record.savedSetName || '未保存'}（${record.savedSetId || '无'}）`,
    `- 需求基线：${record.baselineName || '未启用'}（${record.baselineId || '无'}）`,
    `- 改版影响用例数：${record.impactAffectedCases === null ? '未执行' : record.impactAffectedCases}`,
    '',
    '## 人工反馈',
    '',
    ...feedbackLines,
    '',
    '> 报告只包含操作计数、内部 ID 与人工反馈，不包含需求原文或用例正文。',
    '',
  ].join('\n')
}
