import type {
  CaseCoverage,
  CaseSet,
  RequirementAutoLinkResult,
  RequirementBaseline,
  RequirementBaselineDetail,
  RequirementChangeField,
  RequirementChangeItem,
  RequirementDiff,
  RequirementImpact,
  RequirementImpactCase,
  RequirementImpactSet,
  RequirementItem,
  TestCase,
} from '../types.ts'
import { ErrorCode } from '../types.ts'

interface RequirementLink {
  caseSetId: string
  baselineId: string
  caseItemId: string
  requirementId: string
}

export interface RequirementsMockStore {
  caseSets: CaseSet[]
  cases: TestCase[]
  requirementBaselines: RequirementBaselineDetail[]
  requirementLinks: RequirementLink[]
}

export interface RequirementsMockDeps {
  store: RequirementsMockStore
  ApiError: new (message: string, code?: ErrorCode, status?: number) => Error
}

function reqNoLine(line: string): { reqNo: string; title: string } | null {
  const match = line.match(/^\s*((?:FR|NFR|BR|SR)[-_]?\d+)\s*[:：-]?\s*(.+?)\s*$/i)
  if (!match) return null
  return { reqNo: match[1].toUpperCase().replace('_', '-'), title: match[2].slice(0, 300) }
}

function parseRequirements(source: string, baselineId: string): RequirementItem[] {
  const rows: RequirementItem[] = []
  const seen = new Set<string>()
  source.split(/\r?\n/).forEach((line, lineIndex) => {
    const parsed = reqNoLine(line)
    if (!parsed || seen.has(parsed.reqNo)) return
    seen.add(parsed.reqNo)
    rows.push({
      id: `${baselineId}-req-${rows.length + 1}`,
      req_no: parsed.reqNo,
      title: parsed.title,
      description: '',
      priority: parsed.reqNo.startsWith('NFR') ? 'P1' : 'P0',
      module: '',
      source_ref: `第 ${lineIndex + 1} 行`,
      sort_order: rows.length,
    })
  })
  return rows
}

function cleanText(value: unknown, max = 1000): string {
  return typeof value === 'string' ? value.trim().slice(0, max) : ''
}

function normalized(value: string): string {
  return value.toLowerCase().replace(/[\s\-_:：，。；;、,.!?！？"'“”‘’()（）[\]【】]+/g, '')
}

function tokens(value: string): string[] {
  const result = new Set<string>()
  for (const match of value.toLowerCase().matchAll(/[a-z0-9_]{2,}/g)) result.add(match[0])
  for (const match of value.matchAll(/[\u4e00-\u9fff]{2,}/g)) {
    const segment = match[0]
    if (segment.length <= 4) result.add(segment)
    else for (let index = 0; index < segment.length - 1; index += 1) result.add(segment.slice(index, index + 2))
  }
  return [...result]
}

function caseSetCases(store: RequirementsMockStore, caseSet: CaseSet): TestCase[] {
  if (Array.isArray(caseSet.cases) && caseSet.cases.length) return caseSet.cases
  return store.cases
}

export function createRequirementsMock({ store, ApiError }: RequirementsMockDeps) {
  const findBaseline = (id: string): RequirementBaselineDetail => {
    const baseline = store.requirementBaselines.find((item) => item.id === id)
    if (!baseline) throw new ApiError('需求基线不存在', ErrorCode.NOT_FOUND, 404)
    return baseline
  }
  const findSet = (id: string): CaseSet => {
    const caseSet = store.caseSets.find((item) => item.id === id)
    if (!caseSet) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
    return caseSet
  }
  const create = (
    payload: { name: string; source_text: string; source_kind?: 'text' | 'file'; source_name?: string },
    parentId: string | null = null,
    revision = 1,
  ): RequirementBaselineDetail => {
    const source = cleanText(payload.source_text, 1_000_000)
    const id = `mock-baseline-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    const requirements = parseRequirements(source, id)
    if (!requirements.length) throw new ApiError('未识别到需求编号（FR-/NFR-/BR-/SR-）', ErrorCode.VALIDATION, 400)
    const baseline: RequirementBaselineDetail = {
      id,
      parent_id: parentId,
      name: cleanText(payload.name, 100) || '未命名需求基线',
      source_kind: payload.source_kind || 'text',
      source_name: cleanText(payload.source_name, 200),
      status: 'draft',
      revision,
      requirement_count: requirements.length,
      created_by: 'u-admin',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      requirements,
    }
    store.requirementBaselines.unshift(baseline)
    return baseline
  }
  const diff = (targetId: string, baseId?: string): RequirementDiff => {
    const target = findBaseline(targetId)
    const base = findBaseline(baseId || target.parent_id || '')
    const before = new Map(base.requirements.map((item) => [item.req_no, item]))
    const after = new Map(target.requirements.map((item) => [item.req_no, item]))
    const added: RequirementChangeItem[] = []
    const removed: RequirementChangeItem[] = []
    const changed: RequirementChangeItem[] = []
    const push = (targetList: RequirementChangeItem[], item: RequirementItem, fields: RequirementChangeField[]) => {
      targetList.push({
        id: item.id,
        req_no: item.req_no,
        title: item.title,
        priority: item.priority,
        module: item.module,
        fields,
      })
    }
    for (const [reqNo, item] of after) {
      const old = before.get(reqNo)
      if (!old) {
        push(added, item, [])
        continue
      }
      const fields: RequirementChangeField[] = []
      const labels: Record<'title' | 'description' | 'priority' | 'module', string> = {
        title: '标题',
        description: '说明',
        priority: '优先级',
        module: '模块',
      }
      for (const key of ['title', 'description', 'priority', 'module'] as const) {
        if ((old[key] || '') !== (item[key] || '')) {
          fields.push({ field: key, label: labels[key], before: old[key] || '', after: item[key] || '' })
        }
      }
      if (fields.length) push(changed, item, fields)
    }
    for (const [reqNo, item] of before) if (!after.has(reqNo)) push(removed, item, [])
    return {
      base_id: base.id,
      target_id: target.id,
      base_name: base.name,
      target_name: target.name,
      added_count: added.length,
      removed_count: removed.length,
      changed_count: changed.length,
      added,
      removed,
      changed,
      truncated: false,
    }
  }
  const coverage = (caseSetId: string, baselineId: string): CaseCoverage => {
    const caseSet = findSet(caseSetId)
    const baseline = findBaseline(baselineId)
    const cases = caseSetCases(store, caseSet)
    const links = store.requirementLinks.filter((item) => (
      item.caseSetId === caseSetId && item.baselineId === baselineId
    ))
    const requirements = baseline.requirements.map((item) => {
      const linked = links.filter((link) => link.requirementId === item.id)
      const caseNames = linked.map((link) => cases.find((entry) => entry.id === link.caseItemId)?.name || '').filter(Boolean)
      return {
        id: item.id,
        req_no: item.req_no,
        title: item.title,
        priority: item.priority,
        module: item.module,
        covered: linked.length > 0,
        case_count: linked.length,
        case_ids: linked.map((link) => link.caseItemId),
        case_names: caseNames,
      }
    })
    const covered = requirements.filter((item) => item.covered).length
    const p0 = requirements.filter((item) => item.priority.toUpperCase() === 'P0')
    const p0Covered = p0.filter((item) => item.covered).length
    const linkedCaseCount = new Set(links.map((item) => item.caseItemId)).size
    const percent = (part: number, total: number) => total ? Math.round(part * 1000 / total) / 10 : 0
    return {
      baseline_id: baseline.id,
      baseline_name: baseline.name,
      baseline_version: baseline.revision,
      case_revision: caseSet.revision,
      total: requirements.length,
      covered,
      coverage_percent: percent(covered, requirements.length),
      p0_total: p0.length,
      p0_covered: p0Covered,
      p0_percent: percent(p0Covered, p0.length),
      requirements,
      uncovered: requirements.filter((item) => !item.covered),
      modules: [],
      linked_case_count: linkedCaseCount,
      unlinked_case_count: Math.max(0, cases.length - linkedCaseCount),
    }
  }
  return {
    listBaselines(): RequirementBaseline[] {
      return store.requirementBaselines.map(({ requirements: _requirements, ...baseline }) => baseline)
    },
    createBaseline(payload: { name: string; source_text: string; source_kind?: 'text' | 'file'; source_name?: string }) {
      return create(payload)
    },
    getBaseline(id: string) {
      return findBaseline(id)
    },
    confirmBaseline(id: string) {
      const baseline = findBaseline(id)
      baseline.status = 'confirmed'
      baseline.updated_at = new Date().toISOString()
      baseline.requirement_count = baseline.requirements.length
      return baseline
    },
    createVersion(baseId: string, payload: { name: string; source_text: string; source_kind?: 'text' | 'file'; source_name?: string }) {
      const base = findBaseline(baseId)
      return create(payload, base.id, base.revision + 1)
    },
    diff,
    impact(targetId: string, baseId?: string): RequirementImpact {
      const delta = diff(targetId, baseId)
      const base = findBaseline(delta.base_id)
      const baseByReqNo = new Map(base.requirements.map((item) => [item.req_no, item]))
      const changes = [...delta.changed, ...delta.removed]
      const affectedCases: RequirementImpactCase[] = []
      const affectedSets = new Map<string, RequirementImpactSet>()
      for (const change of changes) {
        const requirement = baseByReqNo.get(change.req_no)
        if (!requirement) continue
        const links = store.requirementLinks.filter((link) => (
          link.baselineId === base.id && link.requirementId === requirement.id
        ))
        for (const link of links) {
          const caseSet = store.caseSets.find((item) => item.id === link.caseSetId)
          if (!caseSet) continue
          const caseItem = caseSetCases(store, caseSet).find((item) => item.id === link.caseItemId)
          if (!caseItem) continue
          if (affectedCases.some((item) => item.case_set_id === caseSet.id && item.case_item_id === caseItem.id)) continue
          affectedCases.push({
            case_set_id: caseSet.id,
            set_name: caseSet.name,
            set_status: caseSet.status,
            case_item_id: caseItem.id,
            case_name: caseItem.name,
            module: caseItem.module,
            submodule: caseItem.submodule || '',
            feature_point: caseItem.feature_point || '',
            priority: caseItem.priority || '',
            req_no: change.req_no,
            req_title: change.title,
            change_type: delta.changed.some((item) => item.req_no === change.req_no) ? 'changed' : 'removed',
          })
          const group = affectedSets.get(caseSet.id) || {
            case_set_id: caseSet.id,
            name: caseSet.name,
            status: caseSet.status,
            affected_cases: 0,
            revision: caseSet.revision,
            review_state: caseSet.review_state || 'draft',
            expires_at: caseSet.expires_at || null,
            active_review_request_id: null,
            can_request_review: caseSet.status === 'generated'
              && caseSet.review_state !== 'reviewing'
              && (!caseSet.expires_at || new Date(caseSet.expires_at).getTime() > Date.now()),
          }
          group.affected_cases += 1
          affectedSets.set(caseSet.id, group)
        }
      }
      return {
        base_id: delta.base_id,
        target_id: delta.target_id,
        diff: delta,
        affected_set_count: affectedSets.size,
        affected_case_count: affectedCases.length,
        sets: [...affectedSets.values()],
        cases: affectedCases,
        truncated: false,
      }
    },
    bind(caseSetId: string, baselineId: string) {
      const caseSet = findSet(caseSetId)
      findBaseline(baselineId)
      caseSet.requirement_baseline_id = baselineId
      store.requirementLinks = store.requirementLinks.filter((item) => item.caseSetId !== caseSetId)
      return coverage(caseSetId, baselineId)
    },
    coverage,
    autoLink(caseSetId: string, baselineId: string): RequirementAutoLinkResult {
      const caseSet = findSet(caseSetId)
      const baseline = findBaseline(baselineId)
      const cases = caseSetCases(store, caseSet)
      const links = []
      for (const caseItem of cases) {
        const caseTokens = new Set(tokens(`${caseItem.module} ${caseItem.name} ${caseItem.expected}`))
        let best: { item: RequirementItem; score: number } | null = null
        for (const requirement of baseline.requirements) {
          const reqTokens = tokens(`${requirement.title} ${requirement.description}`)
          const overlap = reqTokens.filter((token) => caseTokens.has(token)).length
          const sameNo = normalized(`${caseItem.module} ${caseItem.name} ${caseItem.expected}`).includes(normalized(requirement.req_no))
          const score = sameNo ? 1 : Math.min(0.8, overlap * 0.2)
          if (score >= 0.34 && (!best || score > best.score)) best = { item: requirement, score }
        }
        if (best) {
          links.push({
            case_item_id: caseItem.id,
            requirement_id: best.item.id,
            confidence: best.score,
            reason: best.score === 1 ? '命中需求编号' : '词面线索',
            req_no: best.item.req_no,
            req_title: best.item.title,
            case_name: caseItem.name,
          })
        }
      }
      return { links, matched_case_count: new Set(links.map((item) => item.case_item_id)).size }
    },
    link(
      caseSetId: string,
      baselineId: string,
      links: Array<{ case_item_id: string; requirement_ids: string[] }>,
    ) {
      findSet(caseSetId)
      findBaseline(baselineId)
      const ids = new Set(links.map((item) => item.case_item_id))
      store.requirementLinks = store.requirementLinks.filter((item) => !(item.caseSetId === caseSetId && ids.has(item.caseItemId)))
      for (const link of links) {
        for (const requirementId of link.requirement_ids) {
          store.requirementLinks.push({
            caseSetId,
            baselineId,
            caseItemId: link.case_item_id,
            requirementId,
          })
        }
      }
    },
  }
}
