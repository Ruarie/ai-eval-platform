import type {
  RequirementChangeField,
  RequirementChangeItem,
  RequirementDiff,
  RequirementImpact,
  RequirementImpactCase,
} from '../api/types'

/** 单个需求集默认直接展示的核对项；更多内容由用户主动展开，避免 1000 条明细一次占满抽屉。 */
export const IMPACT_GROUP_PREVIEW_LIMIT = 10

export interface RequirementImpactRow extends RequirementImpactCase {
  changeLabel: string
  changeFields: RequirementChangeField[]
}

export interface RequirementImpactGroup {
  id: string
  name: string
  status: string
  affectedCases: number
  revision: number | null
  reviewState: string
  expiresAt: string | null
  activeReviewRequestId: string | null
  canRequestReview: boolean
  isKnownSet: boolean
  rows: RequirementImpactRow[]
}

function requirementKey(value: string): string {
  return value.trim().toUpperCase()
}

function diffItemMap(diff: RequirementDiff): Map<string, RequirementChangeItem> {
  const result = new Map<string, RequirementChangeItem>()
  for (const item of [...diff.changed, ...diff.removed]) {
    result.set(requirementKey(item.req_no), item)
  }
  return result
}

/** 影响接口按关联保留多种原因；展示时以集合聚合，但不合并或删除同一用例的多条原因。 */
export function buildRequirementImpactGroups(impact: RequirementImpact): RequirementImpactGroup[] {
  const byReqNo = diffItemMap(impact.diff)
  const groups = new Map<string, RequirementImpactGroup>()
  for (const item of impact.sets) {
    groups.set(item.case_set_id, {
      id: item.case_set_id,
      name: item.name || '未命名用例集',
      status: item.status,
      affectedCases: item.affected_cases,
      revision: item.revision,
      reviewState: item.review_state,
      expiresAt: item.expires_at,
      activeReviewRequestId: item.active_review_request_id,
      canRequestReview: item.can_request_review,
      isKnownSet: true,
      rows: [],
    })
  }
  for (const row of impact.cases) {
    let group = groups.get(row.case_set_id)
    if (!group) {
      // 集合摘要超过 100 条时，明细仍可能包含更旧集合。保留其只读事实，
      // 但因为缺少当前修订与状态，不提供一键发起评审。
      group = {
        id: row.case_set_id,
        name: row.set_name || '未命名用例集',
        status: row.set_status,
        affectedCases: 0,
        revision: null,
        reviewState: '',
        expiresAt: null,
        activeReviewRequestId: null,
        canRequestReview: false,
        isKnownSet: false,
        rows: [],
      }
      groups.set(row.case_set_id, group)
    }
    const changed = byReqNo.get(requirementKey(row.req_no))
    group.rows.push({
      ...row,
      changeLabel: row.change_type === 'removed' ? '需求已删除' : '需求已修改',
      changeFields: changed?.fields || [],
    })
  }
  for (const group of groups.values()) {
    if (!group.isKnownSet) {
      group.affectedCases = new Set(group.rows.map(row => row.case_item_id)).size
    }
  }
  return [...groups.values()]
}

/** 提供可复核草稿的稳定 ID，不把确认态、已取消或缺元数据的集合混入批量操作。 */
export function requestableImpactSetIds(groups: RequirementImpactGroup[]): string[] {
  return groups
    .filter(group => group.canRequestReview && group.revision !== null)
    .map(group => group.id)
}

/** 生成一段有界的评审说明，只引用集合影响事实，不把候选或 AI 分数写成质量结论。 */
export function buildImpactReviewNote(group: RequirementImpactGroup, impact: RequirementImpact): string {
  const diff = impact.diff
  const counts = new Map<string, number>()
  for (const row of group.rows) {
    const key = requirementKey(row.req_no)
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  const reasons = [...counts.entries()]
    .slice(0, 12)
    .map(([reqNo, count]) => `${reqNo}（${count} 条）`)
    .join('、')
  const rest = Math.max(0, counts.size - 12)
  const changed = new Set(group.rows.filter(row => row.change_type === 'changed').map(row => requirementKey(row.req_no))).size
  const removed = new Set(group.rows.filter(row => row.change_type === 'removed').map(row => requirementKey(row.req_no))).size
  const reasonText = `${reasons}${rest ? `等另 ${rest} 条需求` : ''}`
  const incomplete = impact.truncated || group.rows.length < group.affectedCases
  const incompleteText = incomplete
    ? '注意：影响明细存在截断或未完整返回，以下需求数量仅按已返回原因统计。'
    : ''
  const note = `需求变更复核：${diff.base_name || diff.base_id} → ${diff.target_name || diff.target_id}。`
    + incompleteText
    + `本用例集有 ${group.affectedCases} 条受影响用例，涉及修改需求 ${changed} 条、删除需求 ${removed} 条。`
    + `请重点核对：${reasonText || '无已关联原因'}。核对后请在本草稿提交结论或关闭请求。`
  return note.slice(0, 2000)
}

/** 导出完整清单，确认态集合也可离线交接待办；不触发任何服务端写入。 */
export function buildRequirementImpactMarkdown(impact: RequirementImpact): string {
  const groups = buildRequirementImpactGroups(impact)
  const diff = impact.diff
  const lines = [
    '# 需求变更复核清单',
    '',
    `- 基准版本：${diff.base_name || diff.base_id}`,
    `- 目标版本：${diff.target_name || diff.target_id}`,
    `- 差异：新增 ${diff.added_count}，修改 ${diff.changed_count}，删除 ${diff.removed_count}`,
    `- 影响范围：用例集 ${impact.affected_set_count} 个，用例 ${impact.affected_case_count} 条`,
    '- 口径：只列仍对应当前已保存正文的已核对关联；导入、手工新增或未关联用例仍需人工核对。',
  ]
  if (impact.truncated) {
    lines.push('- 注意：服务端影响明细已截断，本清单不完整，必须继续核对原版本与用例集。')
  }
  for (const group of groups) {
    lines.push(
      '',
      `## ${group.name}`,
      '',
      `- 状态：${group.status}${group.revision === null ? '' : ` · 修订 r${group.revision}`} · 受影响 ${group.affectedCases} 条`,
    )
    if (group.rows.length < group.affectedCases) {
      lines.push(`- 明细只返回 ${group.rows.length} 条原因，少于集合影响总数，不能据本清单判断全部已覆盖。`)
    }
    for (const row of group.rows) {
      const location = [row.module, row.submodule, row.feature_point].filter(Boolean).join(' / ')
      const detail = row.changeLabel === '需求已删除'
        ? '需求已删除'
        : row.changeFields.length
          ? row.changeFields.map(field => `${field.label}：${field.before || '空'} → ${field.after || '空'}`).join('；')
          : '需求内容已修改，请核对目标版本原文'
      lines.push(`- [ ] ${row.req_no} ${row.req_title} → ${row.case_name}${location ? `（${location}）` : ''}：${detail}`)
    }
  }
  return `${lines.join('\n')}\n`
}
