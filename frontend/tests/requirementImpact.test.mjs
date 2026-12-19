import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildImpactReviewNote,
  buildRequirementImpactGroups,
  buildRequirementImpactMarkdown,
  requestableImpactSetIds,
} from '../src/utils/requirementImpact.ts'

function makeImpact() {
  return {
    base_id: 'base-1',
    target_id: 'target-2',
    diff: {
      base_id: 'base-1',
      target_id: 'target-2',
      base_name: '退款需求 V1',
      target_name: '退款需求 V2',
      added_count: 1,
      removed_count: 1,
      changed_count: 1,
      added: [],
      removed: [{ id: 'r2', req_no: 'FR-2', title: '关闭退款', priority: 'P1', module: '退款', fields: [] }],
      changed: [{ id: 'r1', req_no: 'FR-1', title: '退款限额', priority: 'P0', module: '退款',
        fields: [{ field: 'title', label: '标题', before: '退款 100 元', after: '退款 200 元' }] }],
      truncated: false,
    },
    affected_set_count: 3,
    affected_case_count: 3,
    sets: [
      { case_set_id: 'set-a', name: '退款草稿', status: 'generated', affected_cases: 2,
        revision: 3, review_state: 'draft', expires_at: null, active_review_request_id: null, can_request_review: true },
      { case_set_id: 'set-b', name: '退款正式集', status: 'confirmed', affected_cases: 1,
        revision: 7, review_state: 'approved', expires_at: null, active_review_request_id: null, can_request_review: false },
    ],
    cases: [
      { case_set_id: 'set-a', set_name: '退款草稿', set_status: 'generated', case_item_id: 'case-1',
        case_name: '退款 100 元直接退', module: '退款', submodule: '限额', feature_point: 'FR-1 边界', priority: 'HX',
        req_no: 'FR-1', req_title: '退款限额', change_type: 'changed' },
      { case_set_id: 'set-a', set_name: '退款草稿', set_status: 'generated', case_item_id: 'case-1',
        case_name: '退款 100 元直接退', module: '退款', submodule: '限额', feature_point: 'FR-1 边界', priority: 'HX',
        req_no: 'FR-2', req_title: '关闭退款', change_type: 'removed' },
      { case_set_id: 'set-a', set_name: '退款草稿', set_status: 'generated', case_item_id: 'case-2',
        case_name: '退款后关闭原单', module: '退款', submodule: '关闭', feature_point: 'FR-2', priority: 'YC',
        req_no: 'FR-2', req_title: '关闭退款', change_type: 'removed' },
      { case_set_id: 'set-b', set_name: '退款正式集', set_status: 'confirmed', case_item_id: 'case-3',
        case_name: '历史退款用例', module: '退款', submodule: '', feature_point: 'FR-1', priority: 'FHX',
        req_no: 'FR-1', req_title: '退款限额', change_type: 'changed' },
      { case_set_id: 'set-old', set_name: '更旧集合', set_status: 'generated', case_item_id: 'case-4',
        case_name: '旧用例', module: '退款', submodule: '', feature_point: '', priority: '',
        req_no: 'FR-1', req_title: '退款限额', change_type: 'changed' },
    ],
    truncated: false,
  }
}

test('需求影响：按集合聚合并保留同一用例的多条变更原因', () => {
  const impact = makeImpact()
  const groups = buildRequirementImpactGroups(impact)
  assert.deepEqual(groups.map(group => group.id), ['set-a', 'set-b', 'set-old'])
  assert.equal(groups[0].rows.length, 3)
  assert.equal(groups[0].rows[0].changeLabel, '需求已修改')
  assert.equal(groups[0].rows[0].changeFields[0].after, '退款 200 元')
  assert.equal(groups[0].rows[1].changeLabel, '需求已删除')
  assert.equal(groups[2].isKnownSet, false)
  assert.equal(groups[2].affectedCases, 1)
  assert.equal(groups[2].canRequestReview, false)
  assert.deepEqual(requestableImpactSetIds(groups), ['set-a'])
})

test('复核说明：只汇总真实影响数量，不把新增需求写成已有关联', () => {
  const impact = makeImpact()
  const group = buildRequirementImpactGroups(impact)[0]
  const note = buildImpactReviewNote(group, impact)
  assert.match(note, /退款需求 V1 → 退款需求 V2/)
  assert.match(note, /2 条受影响用例/)
  assert.match(note, /修改需求 1 条、删除需求 1 条/)
  assert.match(note, /FR-1（1 条）、FR-2（2 条）/)
  assert.doesNotMatch(note, /新增需求 1 条已关联/)
  assert.ok(note.length <= 2000)
})

test('复核说明：全局截断或集合明细少于影响总数时明确限定统计口径', () => {
  const truncated = makeImpact()
  truncated.truncated = true
  const truncatedNote = buildImpactReviewNote(buildRequirementImpactGroups(truncated)[0], truncated)
  assert.match(truncatedNote, /影响明细存在截断或未完整返回/)
  assert.match(truncatedNote, /仅按已返回原因统计/)

  const partial = makeImpact()
  partial.sets[0].affected_cases = 5
  const partialNote = buildImpactReviewNote(buildRequirementImpactGroups(partial)[0], partial)
  assert.match(partialNote, /影响明细存在截断或未完整返回/)
  assert.match(partialNote, /5 条受影响用例/)
})

test('导出清单：保留截断、不完整原因和未勾选核对项', () => {
  const impact = makeImpact()
  impact.truncated = true
  const original = structuredClone(impact)
  const markdown = buildRequirementImpactMarkdown(impact)
  assert.match(markdown, /^# 需求变更复核清单/m)
  assert.match(markdown, /新增 1，修改 1，删除 1/)
  assert.match(markdown, /服务端影响明细已截断/)
  assert.match(markdown, /- \[ \] FR-1 退款限额 → 退款 100 元直接退/)
  assert.match(markdown, /标题：退款 100 元 → 退款 200 元/)
  assert.match(markdown, /更旧集合/)
  assert.deepEqual(impact, original)
})
