import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const overview = {
  online_workers: 1, total_workers: 2, queue_depth: 99,
  avg_dispatch_cost_ms: 0, assigned_today: 0, strategy: '亲和性',
  max_running_tasks: 16, heartbeat_interval_ms: 500, paused: false,
  workloads: {
    testcase: { queued: 3, running: 2, awaiting_confirmation: 1 },
    case_ai: { queued: 7, running: 4 },
    dataset_import: { queued: 0, running: 1 },
  },
}

async function interceptDispatch(page: Page, options: { failWorkers?: boolean; rejectWrite?: boolean } = {}) {
  const writes: Array<{ path: string; body: Record<string, unknown> }> = []
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname === '/api/tasks') return route.fulfill({ json: { total: 0, items: [] } })
    if (url.pathname === '/api/dispatch/overview') return route.fulfill({ json: overview })
    if (url.pathname === '/api/dispatch/events') return route.fulfill({ json: {
      items: [{ id: 1, event: 'draining', worker_id: 'w1', ts: '2026-12-07T08:00:00Z', message: '进入排空状态' }],
      next_after_id: 1,
    } })
    if (url.pathname === '/api/dispatch/workers' && route.request().method() === 'GET') {
      if (options.failWorkers) return route.fulfill({ status: 502, json: { message: '节点服务暂不可用' } })
      return route.fulfill({ json: { items: [{
        id: 'w1', name: '用例 Worker', caps: ['testcase'], state: 'offline',
        governance_state: null, weight: 100, load_percent: 100,
        current_task: null, current_task_id: null, heartbeat_alive: false, last_heartbeat_at: null,
      }] } })
    }
    if (route.request().method() === 'PUT') {
      writes.push({ path: url.pathname, body: route.request().postDataJSON() })
      if (options.rejectWrite) return route.fulfill({ status: 400, json: { message: '配置被拒绝' } })
      if (url.pathname === '/api/dispatch/workers/w1') return route.fulfill({ json: {
        id: 'w1', name: '用例 Worker', caps: ['testcase', 'extra'], state: 'offline',
        governance_state: null, weight: 100, current_task_id: null, heartbeat_alive: false,
      } })
      return route.fulfill({ json: { ...overview, ...route.request().postDataJSON() } })
    }
    return route.fulfill({ json: {} })
  })
  await page.goto('/tests/dispatch-integration-fixture.html')
  return writes
}

test('桌面端队列和领取设置卡片等宽等高，队列更新时间贴底', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 })
  await interceptDispatch(page)
  const cards = page.locator('.dispatch-grid').first().locator(':scope > .dispatch-panel')
  const workloadCard = cards.nth(0)
  const controlsCard = cards.nth(1)
  await expect(workloadCard.getByRole('heading', { name: 'Worker 作业队列' })).toBeVisible()
  await expect(controlsCard.getByRole('heading', { name: '领取设置' })).toBeVisible()
  await expect(workloadCard.getByText(/最近更新：/)).toBeVisible()

  const workloadBox = await workloadCard.boundingBox()
  const controlsBox = await controlsCard.boundingBox()
  const updatedBox = await workloadCard.getByText(/最近更新：/).boundingBox()
  expect(workloadBox).not.toBeNull()
  expect(controlsBox).not.toBeNull()
  expect(updatedBox).not.toBeNull()
  expect(Math.abs(workloadBox!.width - controlsBox!.width)).toBeLessThanOrEqual(1)
  expect(Math.abs(workloadBox!.height - controlsBox!.height)).toBeLessThanOrEqual(1)
  const updateBottomGap = workloadBox!.y + workloadBox!.height - (updatedBox!.y + updatedBox!.height)
  expect(updateBottomGap).toBeGreaterThanOrEqual(0)
  expect(updateBottomGap).toBeLessThanOrEqual(24)
})

test('隔离的节点读取失败不会抹掉真实队列和事件，手机控件保持可用', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await interceptDispatch(page, { failWorkers: true })
  const cards = page.locator('.dispatch-grid').first().locator(':scope > .dispatch-panel')
  const workloadBox = await cards.nth(0).boundingBox()
  const controlsBox = await cards.nth(1).boundingBox()
  expect(workloadBox).not.toBeNull()
  expect(controlsBox).not.toBeNull()
  expect(workloadBox!.y + workloadBox!.height).toBeLessThanOrEqual(controlsBox!.y)
  const workload = page.getByRole('row').filter({ hasText: '页面 AI 作业' })
  await expect(workload.getByRole('cell')).toHaveText(['页面 AI 作业', '7', '4', '—'])
  await expect(page.getByRole('row').filter({ hasText: '数据集导入' }).getByRole('cell')).toHaveText(['数据集导入', '0', '1', '—'])
  await expect(page.getByText('节点服务暂不可用')).toBeVisible()
  await expect(page.getByText('进入排空状态').first()).toBeVisible()
  await expect(page.getByText('AI 调度优化建议')).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})

test('并发阈值支持超过 8，失败保留已生效的值并允许修正草稿', async ({ page }) => {
  const writes = await interceptDispatch(page, { rejectWrite: true })
  await expect(page.getByText('当前生效：16')).toBeVisible()
  await expect(page.getByText(/设置在 Worker 下一次检查时生效/)).toBeVisible()
  await expect(page.getByText(/多个 Worker 共享该上限，不会越过阈值/)).toBeVisible()
  const input = page.getByRole('spinbutton', { name: '用例并发阈值' })
  await expect(input).toHaveValue('16')
  await input.fill('32')
  await expect(writes).toHaveLength(0)
  await page.getByRole('button', { name: '保存阈值' }).click()
  await expect(page.getByText('配置被拒绝').first()).toBeVisible()
  await expect(page.getByText('当前生效：16')).toBeVisible()
  await expect(input).toHaveValue('32')
  expect(writes).toEqual([{ path: '/api/dispatch/config', body: { max_running_tasks: 32 } }])
})

test('星图、事件和时间线分别标明自己的读取时间', async ({ page }) => {
  await interceptDispatch(page)
  await expect(page.locator('.immersive-monitor-panel')).toContainText('任务最近更新：')
  await expect(page.locator('.dispatch-audit')).toContainText('最近更新：')
  await expect(page.locator('.dispatch-timeline')).toContainText('最近更新：')
})

test('节点失联时修改备注字段不误写维护状态', async ({ page }) => {
  const writes = await interceptDispatch(page)
  await page.getByRole('button', { name: /用例 Worker/ }).click()
  await expect(page.getByText(/最近读取：.*尚无心跳/)).toBeVisible()
  await expect(page.getByRole('button', { name: '重启节点' })).toBeDisabled()
  await page.getByRole('textbox', { name: '能力标签' }).fill('testcase,extra')
  await page.getByRole('button', { name: '保存节点配置' }).click()
  await expect.poll(() => writes).toEqual([{
    path: '/api/dispatch/workers/w1', body: { caps: ['testcase', 'extra'] },
  }])
})

test('星图不猜测未知执行节点，锁定卡随任务状态刷新', async ({ page }) => {
  await interceptDispatch(page)
  let status = 'running'
  await page.route('**/api/tasks?**', route => {
    const requested = new URL(route.request().url()).searchParams.get('status')
    const task = { id: 'live-task-1', kind: 'testcase', status, config: { kind: 'testcase' }, created_at: '2026-12-07T08:00:00Z' }
    const items = !requested || requested === status ? [task] : []
    return route.fulfill({ json: { items, total: items.length } })
  })
  await expect(page.getByRole('button', { name: '刷新数据' })).toBeEnabled()
  await page.getByRole('button', { name: '刷新数据' }).click()
  const running = page.locator('.task-chip.running')
  await expect(running).toBeVisible()
  await running.hover()
  await expect(page.locator('.topo-tip')).toContainText('执行节点未知')
  await running.click()
  await expect(page.locator('.pin-card')).toContainText('执行节点未知')

  status = 'awaiting_case_confirm'
  await expect(page.getByRole('button', { name: '刷新数据' })).toBeEnabled()
  await page.getByRole('button', { name: '刷新数据' }).click()
  await expect(page.locator('.task-chip.awaiting_case_confirm')).toBeVisible()
  await expect(page.locator('.pin-card')).toContainText('待确认')
  await expect(page.locator('.pin-card')).toContainText('执行节点—')
})

test('暂停须确认，迟到的总览不能覆盖已保存的领取状态', async ({ page }) => {
  await interceptDispatch(page)
  let markReadStarted!: () => void
  let releaseRead!: () => void
  const readStarted = new Promise<void>(resolve => { markReadStarted = resolve })
  const readGate = new Promise<void>(resolve => { releaseRead = resolve })
  await expect(page.getByRole('button', { name: '刷新数据' })).toBeEnabled()
  await expect(page.getByRole('button', { name: '暂停领取' })).toBeEnabled()
  await page.route('**/api/dispatch/overview', async route => {
    markReadStarted()
    await readGate
    await route.fulfill({ json: overview }).catch(() => {})
  }, { times: 1 })
  await page.getByRole('button', { name: '刷新数据' }).click()
  await readStarted
  await page.getByRole('button', { name: '暂停领取' }).click()
  await expect(page.getByRole('button', { name: '暂停领取' })).toBeVisible()
  const saved = page.waitForRequest(req => req.method() === 'PUT' && req.url().endsWith('/api/dispatch/config'))
  await page.getByRole('button', { name: '确认', exact: true }).click()
  expect((await saved).postDataJSON()).toEqual({ paused: true })
  await expect(page.getByRole('button', { name: '恢复领取' })).toBeVisible()
  releaseRead()
  await expect(page.getByRole('button', { name: '刷新数据' })).toBeEnabled()
  await expect(page.getByRole('button', { name: '恢复领取' })).toBeVisible()
})

test('节点接口返回 403 时清理已有快照，并禁用写入按钮', async ({ page }) => {
  await interceptDispatch(page)
  await expect(page.getByRole('button', { name: /用例 Worker/ })).toBeVisible()
  await expect(page.getByText('进入排空状态').first()).toBeVisible()
  await page.route('**/api/dispatch/workers', route => route.fulfill({ status: 403, json: { message: '没有访问权限' } }))
  await page.getByRole('button', { name: '刷新数据' }).click()
  await expect(page.getByRole('alert')).toContainText('无权读取调度数据')
  await expect(page.getByRole('button', { name: /用例 Worker/ })).toHaveCount(0)
  await expect(page.getByText('进入排空状态')).toHaveCount(0)
  await expect(page.getByRole('row').filter({ hasText: '页面 AI 作业' }).getByRole('cell')).toHaveText(['页面 AI 作业', '—', '—', '—'])
  await expect(page.getByRole('button', { name: '登记节点' })).toBeDisabled()
})

/** 大队列只取有限星图样本，旧运行任务按状态独立查询，未展示数量使用服务端总量。 */
test('调度大盘在两万条队列下保持有界请求和真实状态计数', async ({ page }) => {
  const task = (id: string, status: string, index: number) => ({
    id, kind: 'testcase', status, config: { kind: 'testcase' },
    created_at: new Date(Date.UTC(2026, 8, 28) - index * 1000).toISOString(),
  })
  const recent = Array.from({ length: 50 }, (_, i) => task(`done-${i}`, 'succeeded', i))
  const queued = Array.from({ length: 20_000 }, (_, i) => task(`queued-${i}`, 'queued', i + 50))
  const awaiting = Array.from({ length: 400 }, (_, i) => task(`awaiting-${i}`, 'awaiting_case_confirm', i + 20_050))
  const running = task('old-running', 'running', 20_450)
  const taskQueries: Array<{ status: string | null; offset: number; limit: number }> = []

  await page.route('**/api/**', route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname === '/api/tasks') {
      const status = url.searchParams.get('status')
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 50)
      taskQueries.push({ status, offset, limit })
      const rows = status === 'queued' ? queued : status === 'running' ? [running]
        : status === 'awaiting_case_confirm' ? awaiting : recent
      return route.fulfill({ json: { items: rows.slice(offset, offset + Math.min(limit, 200)), total: rows.length } })
    }
    if (url.pathname === '/api/dispatch/overview') {
      return route.fulfill({ json: { online_workers: 0, total_workers: 0, queue_depth: 20_000,
        avg_dispatch_cost_ms: 0, assigned_today: 0, strategy: '负载均衡', max_running_tasks: 3, heartbeat_interval_ms: 500, paused: false,
        workloads: { ...overview.workloads, testcase: { queued: 20_000, running: 1, awaiting_confirmation: 400 } } } })
    }
    if (url.pathname === '/api/dispatch/workers') return route.fulfill({ json: [] })
    if (url.pathname === '/api/dispatch/events') return route.fulfill({ json: { items: [], next_after_id: 0 } })
    return route.fulfill({ json: {} })
  })

  await page.goto('/tests/dispatch-integration-fixture.html')
  await expect(page.locator('.skill-node')).toHaveCount(1)
  await expect(page.locator('.skill-node')).toContainText('Testcase')
  await expect(page.locator('.task-chip.running')).toContainText('old-runn')
  await expect(page.locator('.task-chip.awaiting_case_confirm')).toHaveCount(2)
  await expect(page.getByRole('row').filter({ hasText: 'Agent 用例任务' }).getByRole('cell')).toHaveText(['Agent 用例任务', '20000', '1', '400'])
  await expect(page.getByText('星图仅展示代表任务')).toContainText('排队 19994、运行中 0、待确认 398')
  await expect.poll(() => taskQueries.length, { timeout: 10_000 }).toBeGreaterThanOrEqual(8)
  expect(taskQueries).toHaveLength(8)
  expect(taskQueries.every(query => query.offset === 0)).toBe(true)
  expect(taskQueries.filter(query => query.status === 'queued').map(query => query.limit)).toEqual([8, 8])
  expect(taskQueries.filter(query => query.status === 'running').map(query => query.limit)).toEqual([64, 64])
  expect(taskQueries.filter(query => query.status === 'awaiting_case_confirm').map(query => query.limit)).toEqual([8, 8])
})
