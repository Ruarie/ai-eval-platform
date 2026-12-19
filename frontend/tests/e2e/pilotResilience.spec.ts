import { expect, test, type Page } from '@playwright/test'

const ADMIN = {
  id: 'u-admin', username: 'pilot-admin', display_name: '试点管理员', email: null,
  role: 'admin', role_enforcement_mode: 'enforce', disabled: false,
  must_change_password: false, last_login_at: null, last_login_ip: null,
  created_at: '2026-12-18T00:00:00Z',
}

const CANDIDATE = {
  id: 'c-1', strategy: '正向', priority: 'HX', module: 'FR-01',
  name: 'FR-01 执行成功', precondition: '数据已准备', steps: '执行操作',
  expected: '页面显示明确结果',
}

function source(text: string) {
  const requirement = 'FR-01 执行操作后显示明确结果。'
  return {
    source_text: `${requirement}\n${text}`,
    source_sha256: '0'.repeat(64),
    source_truncated: false,
    requirements: [{ id: 'FR-01', title: '执行操作', evidence: requirement, start: 0, end: requirement.length }],
    requirements_truncated: false,
  }
}

async function mockPilotCommon(page: Page) {
  await page.route('**/api/auth/me', route => route.fulfill({ json: ADMIN }))
  await mockPilotFeedback(page)
  await page.route('**/api/case-sets/compare-source', async (route) => {
    const body = route.request().postDataJSON() as { source_text?: string }
    await route.fulfill({ json: source(body.source_text || '') })
  })
  await page.route('**/api/case-sets/ai-generate', route => route.fulfill({
    status: 202, json: { job_id: 'job-1', status: 'queued' },
  }))
  await page.route('**/api/case-sets/ai-jobs/job-1', route => route.fulfill({
    json: {
      job_id: 'job-1', kind: 'generate', status: 'succeeded', request: {},
      result: {
        items: [CANDIDATE], checks: [], source_truncated: false,
        dropped: { dropped_unknown_strategy: 0, dropped_over_quota: 0 },
      },
    },
  }))
}

async function mockPilotFeedback(page: Page) {
  await page.route('**/api/pilot/feedback/mine', route => route.fulfill({ json: null }))
  await page.route('**/api/pilot/feedback/summary', route => route.fulfill({
    json: {
      total: 0, average_rating: null, independent_completion_rate: null,
      recommend_rate: null, average_minutes: null,
      by_valuable: ['generation', 'review', 'traceability', 'export', 'setup', 'other'].map(value => ({ value, count: 0 })),
      recent: [],
    },
  }))
}

test('快速切换来源时旧解析请求不能污染新请求的 loading 与错误态', async ({ page }) => {
  await page.route('**/api/auth/me', route => route.fulfill({ json: ADMIN }))
  let calls = 0
  await page.route('**/api/case-sets/compare-source', async (route) => {
    calls += 1
    const body = route.request().postDataJSON() as { source_text?: string }
    if (calls === 1) {
      await new Promise(resolve => setTimeout(resolve, 250))
      await route.fulfill({
        status: 500,
        json: { code: 'INTERNAL', message: '旧请求失败' },
      }).catch(() => {})
      return
    }
    await new Promise(resolve => setTimeout(resolve, 500))
    await route.fulfill({ json: source(body.source_text || '') })
  })
  await page.goto('/pilot')
  await page.getByRole('tab', { name: '粘贴或文件' }).click()
  await page.getByLabel('粘贴需求正文').fill('慢请求 FR-01 执行操作')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('tab', { name: '示例需求' }).click()
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.waitForTimeout(350)
  await expect(page.getByRole('button', { name: '正在解析来源…' })).toBeVisible()
  await expect(page.locator('.pilot-alert.error')).toHaveCount(0)
  await expect(page.locator('.pilot-ready-strip')).toContainText('成员邀请与权限')
})

test('保存等待期间切换来源，旧草稿响应不得回写到新来源', async ({ page }) => {
  await mockPilotCommon(page)
  await page.route('**/api/case-sets/from-candidates', async (route) => {
    await new Promise(resolve => setTimeout(resolve, 550))
    const payload = route.request().postDataJSON() as { name: string; cases: unknown[] }
    await route.fulfill({
      status: 201,
      json: {
        id: 'set-old', name: payload.name, status: 'generated', revision: 1,
        generated_count: payload.cases.length, confirmed_count: 0, checks: [],
        cases: [CANDIDATE], created_at: '2026-12-18T00:00:00Z',
      },
    })
  })
  await page.goto('/pilot')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await page.getByRole('heading', { name: '2. 核对证据与分支线索' }).waitFor()
  await page.getByRole('button', { name: '保存为草稿' }).click()
  await page.getByRole('radio', { name: /优惠券核销/ }).click()
  await page.getByRole('button', { name: '解析并继续' }).click()
  await expect(page.locator('.pilot-ready-strip')).toContainText('优惠券核销')
  await page.waitForTimeout(700)
  await expect(page.locator('.pilot-saved')).toHaveCount(0)
  await expect(page.getByText('草稿已保存')).toHaveCount(0)
})

test('基线绑定半成功后重试复用已确认基线，不重复创建', async ({ page }) => {
  await mockPilotCommon(page)
  let createCount = 0
  let confirmCount = 0
  let bindCount = 0
  const baseline = {
    id: 'base-1', parent_id: null, name: '成员邀请与权限 · 基线',
    source_kind: 'text', source_name: '成员邀请与权限', status: 'draft',
    revision: 1, requirement_count: 1, created_by: 'u-admin',
    created_at: '2026-12-18T00:00:00Z', updated_at: '2026-12-18T00:00:00Z',
    requirements: [{
      id: 'req-1', req_no: 'FR-01', title: '执行操作', description: '',
      priority: 'P0', module: '', source_ref: '第 1 行', sort_order: 0,
    }],
  }
  await page.route('**/api/case-sets/from-candidates', route => route.fulfill({
    status: 201,
    json: {
      id: 'set-1', name: '成员邀请与权限 · 试点草稿', status: 'generated',
      revision: 1, generated_count: 1, confirmed_count: 0, checks: [],
      cases: [CANDIDATE], created_at: '2026-12-18T00:00:00Z',
    },
  }))
  await page.route('**/api/requirement-baselines', (route) => {
    createCount += 1
    return route.fulfill({ status: 201, json: baseline })
  })
  await page.route('**/api/requirement-baselines/base-1/confirm', (route) => {
    confirmCount += 1
    return route.fulfill({ json: { ...baseline, status: 'confirmed', revision: 2 } })
  })
  await page.route('**/api/case-sets/set-1/requirement-baseline', (route) => {
    bindCount += 1
    if (bindCount === 1) {
      return route.fulfill({ status: 500, json: { code: 'INTERNAL', message: '临时绑定失败' } })
    }
    return route.fulfill({
      json: {
        baseline_id: 'base-1', baseline_name: baseline.name, baseline_version: 2,
        total: 1, covered: 0, coverage_percent: 0, p0_total: 1, p0_covered: 0,
        p0_percent: 0, requirements: [], uncovered: [], modules: [],
        linked_case_count: 0, unlinked_case_count: 1,
      },
    })
  })
  await page.route('**/api/case-sets/set-1/requirements/auto-link', route => route.fulfill({
    json: { links: [], matched_case_count: 0 },
  }))
  await page.route('**/api/case-sets/set-1/coverage', route => route.fulfill({
    json: {
      baseline_id: 'base-1', baseline_name: baseline.name, baseline_version: 2,
      total: 1, covered: 0, coverage_percent: 0, p0_total: 1, p0_covered: 0,
      p0_percent: 0, requirements: [], uncovered: [], modules: [],
      linked_case_count: 0, unlinked_case_count: 1,
    },
  }))
  await page.goto('/pilot')
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await page.getByRole('button', { name: '保存为草稿' }).click()
  await expect(page.getByText('临时绑定失败')).toBeVisible()
  await page.getByRole('button', { name: '重试启用监测' }).click()
  await expect(page.getByText(/版本监测已启用/)).toBeVisible()
  expect(createCount).toBe(1)
  expect(confirmCount).toBe(1)
  expect(bindCount).toBe(2)
})

test('等待超时后查询到原作业仍在运行，会重新轮询并恢复结果', async ({ page }) => {
  await page.route('**/api/auth/me', route => route.fulfill({ json: ADMIN }))
  await mockPilotFeedback(page)
  await page.route('**/api/case-sets/compare-source', (route) => {
    const body = route.request().postDataJSON() as { source_text?: string }
    return route.fulfill({ json: source(body.source_text || '') })
  })
  await page.route('**/api/case-sets/ai-generate', route => route.fulfill({
    status: 202, json: { job_id: 'resume-job', status: 'queued' },
  }))
  let queryMode = false
  let postQueryCalls = 0
  const running = {
    job_id: 'resume-job', kind: 'generate', status: 'running', request: {},
  }
  const succeeded = {
    job_id: 'resume-job', kind: 'generate', status: 'succeeded', request: {},
    result: {
      items: [CANDIDATE], checks: [], source_truncated: false,
      dropped: { dropped_unknown_strategy: 0, dropped_over_quota: 0 },
    },
  }
  await page.route('**/api/case-sets/ai-jobs/resume-job', (route) => {
    if (!queryMode) return route.fulfill({ json: running })
    postQueryCalls += 1
    return route.fulfill({ json: postQueryCalls === 1 ? running : succeeded })
  })
  await page.goto('/pilot')
  await page.clock.install()
  await page.getByRole('button', { name: '解析并继续' }).click()
  await page.getByRole('button', { name: '开始生成' }).click()
  await expect(page.getByText('Worker 正在生成候选用例')).toBeVisible()
  await page.clock.fastForward(291_000)
  await expect(page.getByText('客户端已停止等待', { exact: true })).toBeVisible()
  queryMode = true
  await page.getByRole('button', { name: '查询原作业状态' }).click()
  await expect(page.getByRole('heading', { name: '2. 核对证据与分支线索' })).toBeVisible()
  expect(postQueryCalls).toBeGreaterThanOrEqual(2)
})
