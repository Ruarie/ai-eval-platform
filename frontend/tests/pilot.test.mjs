import assert from 'node:assert/strict'
import test from 'node:test'

import {
  analyzePilotEvidence,
  buildPilotMarkdownReport,
  diagnosePilotFailure,
  fetchGitHubIssue,
  inferPilotSourceName,
  parseGitHubIssueUrl,
  readPilotRuns,
  savePilotRun,
  PILOT_RUNS_KEY,
} from '../src/utils/pilot.ts'

function storage() {
  const rows = new Map()
  return {
    getItem: key => rows.get(key) ?? null,
    setItem: (key, value) => rows.set(key, value),
    rows,
  }
}

test('粘贴正文名称优先取显式标题，缺失时使用文件名或安全兜底', () => {
  assert.equal(inferPilotSourceName('# 手机号登录需求\n\nFR-01 ...'), '手机号登录需求')
  assert.equal(inferPilotSourceName('FR-01 没有标题'), '粘贴的需求正文')
  assert.equal(inferPilotSourceName('FR-01 没有标题', '文件上传'), '文件上传')
  assert.equal(inferPilotSourceName('# `**采购审批**`  \nFR-01 ...'), '采购审批')
  assert.equal(inferPilotSourceName(`# ${'长'.repeat(100)}\nFR-01 ...`).length, 80)
})

test('GitHub 连接器只接受公开 Issue 地址并使用固定 API 主机', async () => {
  assert.deepEqual(parseGitHubIssueUrl('https://github.com/acme/demo/issues/42'), {
    owner: 'acme',
    repo: 'demo',
    number: 42,
    htmlUrl: 'https://github.com/acme/demo/issues/42',
    apiUrl: 'https://api.github.com/repos/acme/demo/issues/42',
  })
  for (const value of [
    'http://github.com/acme/demo/issues/42',
    'https://github.com/acme/demo/pull/42',
    'https://github.com.evil.test/acme/demo/issues/42',
    'https://example.com/acme/demo/issues/42',
    'https://github.com/acme/demo/issues/0',
  ]) assert.equal(parseGitHubIssueUrl(value), null)

  let seen = ''
  const issue = await fetchGitHubIssue('https://github.com/acme/demo/issues/42', {
    fetchImpl: async (url) => {
      seen = String(url)
      return new Response(JSON.stringify({
        title: '邀请成员',
        body: 'FR-01 管理员可邀请成员。',
        html_url: 'https://github.com/acme/demo/issues/42',
        user: { login: 'alice' },
        labels: [{ name: 'requirement' }],
      }), { status: 200, headers: { 'content-type': 'application/json' } })
    },
  })
  assert.equal(seen, 'https://api.github.com/repos/acme/demo/issues/42')
  assert.equal(issue.author, 'alice')
  assert.deepEqual(issue.labels, ['requirement'])
  assert.match(issue.sourceText, /来源：https:\/\/github.com\/acme\/demo\/issues\/42/)
})

test('证据分析只给词面线索，并明确提示缺失反向与边界分支', () => {
  const requirements = [
    {
      id: 'FR-01',
      title: '重复邀请返回错误',
      evidence: '同一邮箱重复邀请不得创建第二条记录，应返回错误；最多允许 1 条待确认记录。',
      start: 0,
      end: 10,
    },
  ]
  const cases = [
    {
      id: 'c-1',
      strategy: '正向',
      priority: 'HX',
      module: '邀请',
      name: '管理员邀请新成员成功',
      precondition: '管理员已登录',
      steps: '输入邮箱并提交',
      expected: '返回成功',
    },
    {
      id: 'c-2',
      strategy: '场景',
      priority: 'HX',
      module: '邀请',
      name: '邀请流程组合场景',
      precondition: '',
      steps: '',
      expected: '正常',
    },
  ]
  const report = analyzePilotEvidence(requirements, cases, new Set(['c-1']))
  assert.equal(report.summary.linkedCaseCount, 2)
  assert.deepEqual(report.gaps.map(item => item.kind).sort(), ['boundary', 'negative'])
  assert.ok(report.cases[0].warnings.some(item => item.includes('笼统')))
  assert.ok(report.cases[1].warnings.some(item => item.includes('前提条件')))
  assert.equal(report.requirements[0].selectedCaseKeys.length, 1)
})

test('诊断按状态与错误码给出行动建议，不鼓励盲目重试', () => {
  assert.equal(diagnosePilotFailure({ status: 'queued' }).canRetry, false)
  assert.equal(diagnosePilotFailure({ status: 'failed', code: 'BUDGET_EXCEEDED' }).canRetry, false)
  assert.equal(diagnosePilotFailure({ status: 'failed', code: 'VALIDATION' }).canRetry, false)
  assert.equal(diagnosePilotFailure({ status: 'failed', code: 'UPSTREAM' }).canRetry, true)
  assert.equal(diagnosePilotFailure({ status: 'timeout' }).stage, 'timeout')
})

test('试点记录只保留计数与反馈，不保存需求原文，并能恢复和生成报告', () => {
  const store = storage()
  const rows = savePilotRun({
    id: 'run-1',
    createdAt: '2026-12-18T06:00:00.000Z',
    sourceKind: 'github_issue',
    sourceName: 'acme/demo#42',
    sourceChars: 128,
    sourceTruncated: false,
    requirementCount: 4,
    candidateCount: 12,
    selectedCount: 9,
    warningCount: 3,
    branchGapCount: 2,
    generationElapsedMs: 1600,
    retryCount: 1,
    jobId: 'job-1',
    savedSetId: 'set-1',
    savedSetName: '邀请成员',
    baselineId: 'base-1',
    baselineName: '邀请需求',
    impactAffectedCases: 2,
    feedback: {
      outcome: 'yes',
      wouldUseAgain: true,
      minutesSaved: 18,
      biggestFriction: '修改用例',
      note: '希望批量编辑',
    },
  }, store)
  assert.equal(rows.length, 1)
  const payload = store.getItem(PILOT_RUNS_KEY)
  assert.equal(payload.includes('FR-01 管理员'), false)
  assert.equal(readPilotRuns(store)[0].selectedCount, 9)
  const report = buildPilotMarkdownReport(rows[0])
  assert.match(report, /人工选择：9/)
  assert.match(report, /不包含需求原文或用例正文/)
})

test('服务端试点反馈字段进入本地运行报告，不伪造旧版节省时间口径', () => {
  const store = storage()
  const rows = savePilotRun({
    id: 'run-server-feedback',
    createdAt: '2026-12-19T06:00:00.000Z',
    sourceKind: 'sample',
    sourceName: '成员邀请与权限',
    sourceChars: 165,
    sourceTruncated: false,
    requirementCount: 4,
    candidateCount: 14,
    selectedCount: 14,
    warningCount: 0,
    branchGapCount: 0,
    generationElapsedMs: 8300,
    retryCount: 0,
    jobId: 'job-2',
    savedSetId: 'set-2',
    savedSetName: '成员邀请与权限 · 试点草稿',
    baselineId: null,
    baselineName: null,
    impactAffectedCases: null,
    feedback: {
      overallRating: 5,
      completedWithoutHelp: true,
      minutesSpent: 18,
      mostValuable: 'review',
      wouldRecommend: true,
      painPoint: '希望批量编辑预期结果',
      allowFollowUp: true,
      outcome: 'yes',
      wouldUseAgain: true,
      minutesSaved: null,
      biggestFriction: '希望批量编辑预期结果',
      note: '希望批量编辑预期结果',
    },
  }, store)
  assert.equal(readPilotRuns(store)[0].feedback.overallRating, 5)
  assert.equal(readPilotRuns(store)[0].feedback.minutesSpent, 18)
  const report = buildPilotMarkdownReport(rows[0])
  assert.match(report, /总体评分：5 \/ 5/)
  assert.match(report, /完成耗时：18 分钟/)
  assert.match(report, /最有价值环节：人工审核/)
  assert.equal(report.includes('估计节省时间'), false)
})

