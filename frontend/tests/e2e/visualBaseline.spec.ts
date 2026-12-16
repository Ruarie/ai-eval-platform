import { expect, test, type Page } from '@playwright/test'

/**
 * 视觉基线：关键页面在明/暗 × 桌面/手机四态下的渲染快照。
 *
 * 背景：本仓库此前没有任何截图断言（`toHaveScreenshot` 出现 0 次），UI 改动只能靠
 * 推理像素结果；`design-qa.md` 里「缺少可持久化的同画布比较图」的验收长期 blocked。
 * 本文件提供可重复的渲染快照，让页面改动能被看见而不是被猜测。
 *
 * 两种模式：
 * - 默认（CI 与日常）：只把截图落盘到 `test-results/visual/`，并断言页面根节点可见。
 *   Playwright 的比对基线按平台命名（win32 / linux 各自一份），本机生成的基线不能直接
 *   提交给 ubuntu CI 使用，因此默认不做像素比对，CI 不会因缺少对应平台基线而变红。
 * - `VISUAL_ASSERT=1`：额外执行 `toHaveScreenshot` 像素比对，供本地回归或已按平台
 *   生成基线的环境使用（首次运行用 `--update-snapshots` 生成基线）。
 *
 * 确定性措施：屏蔽外部字体、等待字体就绪、强制 reduced-motion、隐藏光标。
 * 所有页面都使用仓库既有的隔离夹具或内存拦截，不访问生产 API、真实模型或业务数据。
 */

const VISUAL_ASSERT = process.env.VISUAL_ASSERT === '1'
const OUT_DIR = 'test-results/visual'

type Theme = 'light' | 'dark'
type Viewport = { name: string; width: number; height: number }

const DESKTOP: Viewport = { name: 'desktop', width: 1440, height: 900 }
const MOBILE: Viewport = { name: 'mobile', width: 390, height: 844 }

/** 屏蔽外部字体并关闭动效，避免网络与动画让同一页面两次渲染不一致。 */
async function stabilize(page: Page) {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.emulateMedia({ reducedMotion: 'reduce' })
}

/** 截图前等待字体与布局稳定；不等网络空闲，夹具本身不发真实请求。 */
async function settle(page: Page) {
  await page.evaluate(() => document.fonts.ready.then(() => true))
  // 夹具挂载后仍有一次异步渲染（路由就绪 → 组件挂载），固定让出一帧再截。
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}

/** 截图：默认只落盘；比对模式下额外做像素断言。 */
async function capture(page: Page, name: string) {
  await settle(page)
  await page.screenshot({ path: `${OUT_DIR}/${name}.png`, animations: 'disabled', caret: 'hide' })
  if (VISUAL_ASSERT) {
    await expect(page).toHaveScreenshot(`${name}.png`, { animations: 'disabled', caret: 'hide' })
  }
}

/** 不支持主题参数的夹具：直接改根节点属性，深色令牌按 `[data-theme='dark']` 生效。 */
async function forceTheme(page: Page, theme: Theme) {
  await page.evaluate(mode => document.documentElement.setAttribute('data-theme', mode), theme)
}

test.describe('视觉基线', () => {
  for (const theme of ['light', 'dark'] as const) {
    for (const viewport of [DESKTOP, MOBILE]) {
      test(`智能体工作台 ${theme} ${viewport.name}`, async ({ page }) => {
        await stabilize(page)
        await page.setViewportSize({ width: viewport.width, height: viewport.height })
        await page.goto(`/tests/typography-fixture.html?view=agent&theme=${theme}`)
        await expect(page.locator('.loop-workspace')).toBeVisible()
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
        await capture(page, `agent-${theme}-${viewport.name}`)
      })

      test(`用例工作台 ${theme} ${viewport.name}`, async ({ page }) => {
        await stabilize(page)
        await page.setViewportSize({ width: viewport.width, height: viewport.height })
        await page.goto(`/tests/typography-fixture.html?view=cases&theme=${theme}&case_layout=1`)
        await expect(page.locator('.cases-workbench')).toBeVisible()
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
        await capture(page, `cases-${theme}-${viewport.name}`)
      })

      test(`登录页 ${theme} ${viewport.name}`, async ({ page }) => {
        await stabilize(page)
        await page.setViewportSize({ width: viewport.width, height: viewport.height })
        await page.route('**/api/**', route => {
          const path = new URL(route.request().url()).pathname
          // 只接管后端接口：模块请求必须放行，否则页面白屏。
          if (!path.startsWith('/api/')) return route.continue()
          if (path === '/api/auth/me') {
            return route.fulfill({ status: 401, json: { code: 'UNAUTHORIZED', message: '未登录' } })
          }
          return route.fulfill({ json: {} })
        })
        await page.addInitScript(mode => {
          try { localStorage.setItem('data-theme', mode) } catch { /* 存储不可用时按默认主题 */ }
        }, theme)
        await page.goto('/login')
        await expect(page.locator('.login-wrapper')).toBeVisible()
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
        // 登录页有随指针移动的视差层，截图前把指针移到固定位置保证可重复。
        await page.mouse.move(0, 0)
        await capture(page, `login-${theme}-${viewport.name}`)
      })
    }

    test(`调度中心 ${theme} desktop`, async ({ page }) => {
      await stabilize(page)
      await page.setViewportSize({ width: DESKTOP.width, height: DESKTOP.height })
      await page.route('**/api/**', route => {
        const path = new URL(route.request().url()).pathname
        if (!path.startsWith('/api/')) return route.continue()
        if (path === '/api/tasks') return route.fulfill({ json: { total: 0, items: [] } })
        if (path === '/api/dispatch/overview') {
          return route.fulfill({ json: {
            online_workers: 1, total_workers: 2, queue_depth: 99,
            avg_dispatch_cost_ms: 0, assigned_today: 0, strategy: '亲和性',
            max_running_tasks: 16, heartbeat_interval_ms: 500, paused: false,
            workloads: {
              testcase: { queued: 3, running: 2, awaiting_confirmation: 1 },
              case_ai: { queued: 7, running: 4 },
              dataset_import: { queued: 0, running: 1 },
            },
          } })
        }
        if (path === '/api/dispatch/events') {
          return route.fulfill({ json: {
            items: [{ id: 1, event: 'draining', worker_id: 'w1', ts: '2026-12-07T08:00:00Z', message: '进入排空状态' }],
            next_after_id: 1,
          } })
        }
        if (path === '/api/dispatch/workers') {
          return route.fulfill({ json: { items: [{
            id: 'w1', name: '用例 Worker', caps: ['testcase'], state: 'offline',
            governance_state: null, weight: 100, load_percent: 100,
            current_task: null, current_task_id: null, heartbeat_alive: false, last_heartbeat_at: null,
          }] } })
        }
        return route.fulfill({ json: {} })
      })
      await page.goto('/tests/dispatch-integration-fixture.html')
      await expect(page.locator('.dispatch-page')).toBeVisible()
      await forceTheme(page, theme)
      await capture(page, `dispatch-${theme}-desktop`)
    })

    test(`报告中心 ${theme} desktop`, async ({ page }) => {
      await stabilize(page)
      await page.setViewportSize({ width: DESKTOP.width, height: DESKTOP.height })
      const reports = Array.from({ length: 21 }, (_, index) => ({
        id: `report-${index + 1}`, title: `报告 ${index + 1}`, task_id: `task-${index + 1}`,
        kind: 'benchmark', created_at: new Date(Date.UTC(2026, 8, 28, 0, 0, 21 - index)).toISOString(),
      }))
      await page.route('**/api/**', route => {
        const url = new URL(route.request().url())
        if (!url.pathname.startsWith('/api/')) return route.continue()
        if (url.pathname === '/api/reports') {
          const offset = Number(url.searchParams.get('offset') || 0)
          const limit = Number(url.searchParams.get('limit') || 20)
          return route.fulfill({ json: { items: reports.slice(offset, offset + limit), total: reports.length } })
        }
        return route.fulfill({ json: {} })
      })
      await page.goto('/tests/report-integration-fixture.html')
      await expect(page.locator('.report-page')).toBeVisible()
      await forceTheme(page, theme)
      await capture(page, `report-${theme}-desktop`)
    })
  }
})
