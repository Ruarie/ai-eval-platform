import { expect, test } from '@playwright/test'

const tasks = Array.from({ length: 60 }, (_, index) => ({
  id: `task-${String(index + 1).padStart(3, '0')}`,
  kind: 'testcase',
  status: 'succeeded',
  creator: 'tester',
  created_by: 'u',
  created_at: '2026-09-28T00:00:00Z',
  config: { kind: 'testcase' },
  events: [],
  progress: index === 59 ? { done: 1, total: 4, message: '生成中' } : null,
}))
const records = tasks.map(task => ({
  ...task, source: 'task', kind: 'generate', creator_id: 'u', creator_name: 'tester',
  started_at: null, finished_at: null, case_set_id: null, case_set_name: null,
  case_set_status: null, progress: null, error: null, can_cancel: false, can_retry: true, has_result: false,
}))

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => console.log('页面异常：', error.message))
  page.on('console', entry => { if (entry.type() === 'error') console.log('浏览器错误：', entry.text()) })
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) { await route.continue(); return }
    if (url.pathname === '/api/auth/me') {
      await route.fulfill({ json: { id: 'u', username: 'tester', role: 'admin' } })
    } else if (url.pathname === '/api/case-sets/generation-records') {
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 50)
      await route.fulfill({ json: { items: records.slice(offset, offset + limit), total: records.length } })
    } else if (url.pathname === '/api/case-sets') {
      await route.fulfill({ json: { items: [] } })
    } else if (url.pathname.startsWith('/api/tasks/')) {
      const id = url.pathname.split('/')[3]
      const task = tasks.find(item => item.id === id)
      await route.fulfill({ status: task ? 200 : 404, json: task || { code: 'NOT_FOUND', message: '任务不存在' } })
    } else {
      await route.fulfill({ json: {} })
    }
  })
})

test('旧任务页跳转用例生成记录，按服务端分页且不展示虚构巡检数据', async ({ page }) => {
  await page.goto('/tasks')
  await expect(page).toHaveURL(/\/cases\?view=records/)
  await expect(page.locator('.sidebar').getByText('任务中心', { exact: true })).toHaveCount(0)
  await expect(page.getByText('第 1 页 · 共 60 项')).toBeVisible()
  await expect(page.getByText('task-060', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.getByText('第 2 页 · 共 60 项')).toBeVisible()
  await expect(page.getByText('task-060', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('Worker 节点在线 8/10')).toHaveCount(0)
  await expect(page.getByText('AI 巡检诊断')).toHaveCount(0)
})

test('不在当前分页的任务深链仍可直读详情', async ({ page }) => {
  await page.goto('/tasks?id=task-060')
  await expect(page.getByText('第 1 页 · 共 60 项')).toBeVisible()
  await expect(page.getByText('ID: task-060', { exact: false })).toBeVisible()
  // 任务详情进度条样式必须存在（base.css 重构曾误删 .progress-bar 规则）。
  const progressBar = page.locator('.task-detail .progress-bar')
  await expect(progressBar).toBeVisible()
  await expect(progressBar).toHaveCSS('height', '5px')
  await expect(progressBar.locator('i')).toHaveCSS('display', 'block')
  await expect.poll(async () => Math.round((await progressBar.locator('i').boundingBox())?.width ?? 0)).toBeGreaterThan(0)
  await expect(page).toHaveURL(/record_task_id=task-060/)
})

test('旧 task_id 参数不会误触发集合定位或清空已有工作台', async ({ page }) => {
  await page.goto('/tasks?task_id=task-060')
  await expect(page).toHaveURL(/record_task_id=task-060/)
  const url = new URL(page.url())
  expect(url.searchParams.has('task_id')).toBe(false)
  await expect(page.getByText('ID: task-060', { exact: false })).toBeVisible()
})
