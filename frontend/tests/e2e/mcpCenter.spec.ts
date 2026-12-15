import { expect, test, type Page } from '@playwright/test'
import type { McpHealthCheckResponse, McpMetricsResponse, McpTool } from '../../src/api/types'

/** 使用真实壳层/组件与内存承诺，不能作为线上连接、调用或模型质量证据。 */
interface McpFixture {
  state: { autoComplete: boolean; mounted: boolean }
  calls: Array<{ kind: 'catalog' | 'health' | 'metrics'; strict?: boolean }>
  requests: Array<{ method: string; pathname: string }>
  catalog: () => { items: McpTool[]; total: number }
  health: () => McpHealthCheckResponse
  metrics: () => McpMetricsResponse
  complete: (index: number, overrides?: Record<string, unknown>) => void
  reply: (index: number, value: unknown) => void
  fail: (index: number, message?: string) => void
  setUser: (patch: Record<string, unknown>) => void
  navigate: (path: string) => Promise<unknown>
  route: () => { path: string; query: Record<string, unknown> }
  rawTools: (options?: { strict?: boolean }, status?: number, networkError?: boolean) => Promise<{ ok: boolean; status?: number; message?: string; data?: { items: McpTool[]; total: number } }>
  rawMetrics: () => Promise<McpMetricsResponse>
}

declare global { interface Window { __mcpCenterFixture: McpFixture } }

/** 拒绝真正的业务网络路径，不能误拦 Vite 的 /src/api/ 模块。 */
async function setup(page: Page, query = '', authorized = true) {
  const errors: string[] = []
  const network: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => { network.push(route.request().url()); return route.abort() })
  await page.goto(`/tests/mcp-center-fixture.html?auto=0&${query}`)
  // 夹具在 app.mount() 之后才暴露全局对象。全量回归时 Vite 要冷编译 MainLayout、
  // McpCenter、AdminProfiles 与 naive-ui 的模块图，负载下可能超过单次断言的默认
  // 5 秒；先等夹具就绪再断言页面内容，避免把模块编译耗时误判为页面缺陷。
  // 与 modelCaseCompare.spec.ts 的就绪等待保持同一做法。
  await expect.poll(() => page.evaluate(() => Boolean(window.__mcpCenterFixture)), { timeout: 15000 }).toBe(true)
  if (authorized) {
    await expect(page.getByRole('heading', { name: 'MCP 中心', exact: true })).toBeVisible()
    await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.calls.map(call => call.kind))).toEqual(['catalog', 'metrics'])
  } else {
    await expect(page.getByText('MCP 中心仅供管理员查看。', { exact: true })).toBeVisible()
    expect(await page.evaluate(() => window.__mcpCenterFixture.calls)).toEqual([])
  }
  return { errors, network }
}

/** 完成指定读操作并等 Vue 渲染，避免点击后立即断言尚未到达的承诺。 */
async function complete(page: Page, index: number, overrides: Record<string, unknown> = {}) {
  await page.evaluate(({ index, overrides }) => window.__mcpCenterFixture.complete(index, overrides), { index, overrides })
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => resolve())))
}

/** 初次目录与观察可乱序到达；检查由测试通过真实按钮明确发起。 */
async function loaded(page: Page, query = '') {
  const ctx = await setup(page, query)
  await complete(page, 1)
  await complete(page, 0)
  await expect(page.locator('.mc-tool-row')).toHaveCount(8)
  return ctx
}

/** 精确 ID 定位，避免展示名或相同后缀导致错误关联断言。 */
const row = (page: Page, id: string) => page.locator(`.mc-tool-row[data-tool="${id}"]`)

test('默认只读全量目录与观察，登记/检查/实际调用三个口径不混用', async ({ page }) => {
  const ctx = await setup(page)
  await expect(page.locator('.mc-stat strong').first()).toHaveText('—')
  await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('—')
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls[0].strict)).toBe(true)
  await complete(page, 0)
  await complete(page, 1)
  await expect(page.locator('.mc-stat strong')).toHaveText(['8', '3', '2', '2'])
  await expect(page.locator('.mc-channel-card .mc-badge')).toHaveText(['尚无检查结果', '尚无检查结果', '尚无检查结果'])
  await expect(page.locator('.mc-observation-stats strong')).toHaveText(['16', '2', '1'])
  await expect(page.locator('.mc-boundary')).toContainText('目录登记不等于当前会话授权')
  await page.locator('.mc-help summary').click()
  await expect(page.locator('.mc-help')).toContainText('不是某一会话的完整工具清单')
  await expect(page.locator('.mc-help')).toContainText('专家、主/子运行、能力开关和权限档位')
  await expect(page.getByRole('link', { name: '打开智能体查看历史轨迹' })).toHaveAttribute('target', '_blank')
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.map(call => call.kind))).toEqual(['catalog', 'metrics'])
  expect(ctx.network).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('三种读取各自单飞且独立，交错完成不会覆盖其它区域数量', async ({ page }) => {
  await loaded(page)
  for (const name of ['健康检查', '刷新目录', '刷新调用观察']) {
    await page.getByRole('button', { name, exact: true }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); button.click() })
  }
  await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.calls.map(call => call.kind))).toEqual(['catalog', 'metrics', 'health', 'catalog', 'metrics'])
  await complete(page, 4, { summary: { total_calls: 20, total_failures: 0, total_timeouts: 0, open_servers: [] } })
  await expect(page.getByRole('button', { name: /刷新目录$/ })).toBeDisabled()
  await complete(page, 2)
  await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
  await page.evaluate(() => { const f = window.__mcpCenterFixture; f.complete(3, { items: [f.catalog().items[0]], total: 1 }) })
  await expect(page.locator('.mc-stat strong')).toHaveText(['1', '1', '0', '0'])
  await expect(page.locator('[data-channel="native"] .mc-channel-numbers dd')).toHaveText(['1 个', '8 个', '1 ms'])
  await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('20')
})

test('注册检查不冒充数据库/沙箱探测，媒体 standby 中性且保留真实零发现', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await complete(page, 2)
  await expect(page.locator('.mc-channel-card .mc-badge')).toHaveText(['注册检查通过', '注册检查通过', '未启用'])
  await expect(page.locator('[data-channel="media"] .mc-badge')).toHaveClass(/tone-neutral/)
  await expect(page.locator('[data-channel="media"] .mc-channel-numbers dd')).toHaveText(['2 个', '0 个', '10 ms'])
  await expect(page.locator('[data-channel="native"] .mc-evidence')).toContainText('未探测 Runner')
  await expect(page.locator('[data-channel="internal"] .mc-evidence')).toContainText('不验证数据库连接、Worker 消费或用例质量')
  await expect(page.getByText('读写正常', { exact: true })).toHaveCount(0)
  await expect(page.getByText('PostgreSQL tasks 状态机连通正常', { exact: true })).toHaveCount(0)
  await expect(page.locator('.mc-check-summary')).toContainText('注册检查通过，媒体未启用')
})

test('媒体发现成功/失败依据状态字段，不显示上游原文或误声称生成可用', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await page.evaluate(() => { const f = window.__mcpCenterFixture; const value = f.health(); Object.assign(value.channels.external_gateway, { status: 'connected', ok: true, tools_count: 3 }); f.complete(2, value) })
  await expect(page.locator('[data-channel="media"] .mc-badge')).toHaveText('目录发现通过')
  await expect(page.locator('[data-channel="media"] .mc-evidence')).toContainText('不验证上游模型或额度')
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await page.evaluate(() => { const f = window.__mcpCenterFixture; const value = f.health(); value.ok = false; Object.assign(value.channels.external_gateway, { status: 'unavailable', ok: false, message: '上游原文不应显示：连接正常' }); f.complete(3, value) })
  await expect(page.locator('[data-channel="media"] .mc-badge')).toHaveText('目录发现失败')
  await expect(page.locator('.mc-channel-advice')).toContainText('页面无法区分连接失败与目录不完整')
  await expect(page.getByText(/上游原文不应显示/)).toHaveCount(0)
  await expect(page.locator('.mc-check-summary')).toContainText('部分注册或目录检查异常')
})

test('缺通道、综合结果不一致与越界时间不伪造通过或导致渲染异常', async ({ page }) => {
  const ctx = await loaded(page)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await complete(page, 2, { channels: {}, timestamp: Number.MAX_VALUE })
  await expect(page.locator('.mc-channel-card .mc-badge')).toHaveText(['尚无检查结果', '尚无检查结果', '尚无检查结果'])
  await expect(page.locator('.mc-check-summary')).toContainText('尚不能确认')
  await expect(page.locator('.mc-section').first()).toContainText('未返回有效检查时间')
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await complete(page, 3, { ok: false })
  await expect(page.locator('.mc-check-summary')).toContainText('不一致')
  expect(ctx.errors).toEqual([])
})

test('搜索与组合筛选保持汇总和统计，未知登记可定位，无匹配可清除', async ({ page }) => {
  await loaded(page)
  const summary = await page.locator('.mc-overview').textContent()
  await page.getByRole('searchbox', { name: '搜索工具' }).fill('  TASK.STATUS  ')
  await page.getByRole('combobox', { name: '工具通道' }).selectOption('internal')
  await page.getByRole('combobox', { name: '权限标识' }).selectOption('read')
  await expect(page.locator('.mc-tool-row')).toHaveCount(1)
  await expect(row(page, 'platform.tasks.task.status')).toBeVisible()
  await expect(page.locator('.mc-overview')).toHaveText(summary!)
  await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('16')
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await page.getByRole('combobox', { name: '登记状态' }).selectOption('unknown')
  await expect(page.locator('.mc-tool-row')).toHaveCount(1)
  await expect(row(page, 'unclassified.check')).toContainText('未识别通道')
  await page.getByRole('searchbox', { name: '搜索工具' }).fill('不匹配')
  await expect(page.getByRole('heading', { name: '没有匹配的工具' })).toBeVisible()
  await page.getByRole('button', { name: '清除筛选', exact: true }).last().click()
  await expect(page.locator('.mc-tool-row')).toHaveCount(8)
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(2)
})

test('通道入口只筛选并移交键盘焦点，不触发检查、调用或配置变更', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '只看媒体 MCP工具', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '工具通道' })).toHaveValue('media')
  await expect(page.getByRole('heading', { name: '工具清单', exact: true })).toBeFocused()
  await expect(page.locator('.mc-tool-row')).toHaveCount(2)
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(2)
})

test('契约详情保留完整参数/输出/嵌套 JSON、零与 false，不执行工具且关闭恢复焦点', async ({ page }) => {
  const ctx = await loaded(page)
  const button = row(page, 'read').getByRole('button')
  await button.click()
  const drawer = page.locator('.mc-detail-body')
  await expect(drawer).toContainText('按会话权限裁决')
  await expect(drawer).toContainText('minimum: 0；default: 0')
  await expect(drawer).toContainText('default: false')
  await drawer.locator('summary', { hasText: '完整输入 Schema' }).click()
  const schema = await drawer.locator('.mc-detail-json pre').first().textContent()
  expect(JSON.parse(schema!).properties.rules.items.anyOf[1].$ref).toBe('#/$defs/rule')
  expect(JSON.parse(schema!).properties.include.default).toBe(false)
  await drawer.locator('summary', { hasText: '完整输出 Schema' }).click()
  await drawer.locator('summary', { hasText: '完整权限声明' }).click()
  await expect(drawer).toContainText('current-workspace')
  await expect(drawer).toContainText('不在 MCP Host 统计口径内')
  await expect(drawer.getByRole('button', { name: /执行|调用|生成/ })).toHaveCount(0)
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(2)
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await expect(button).toBeFocused()
  expect(ctx.network).toEqual([])
  expect(ctx.errors).toEqual([])
})

test('未返回 Schema 的详情保持未知，不补造无参、源码或执行流程', async ({ page }) => {
  await loaded(page)
  await row(page, 'unclassified.check').getByRole('button').click()
  const drawer = page.locator('.mc-detail-body')
  await expect(drawer.getByText('接口未返回此 Schema，不能据此推断参数或返回值。', { exact: true })).toHaveCount(2)
  await drawer.locator('summary', { hasText: '完整输入 Schema' }).click()
  await expect(drawer.locator('pre').first()).toHaveText('未返回')
  await expect(drawer.getByText(/无参数|源码|执行流程/)).toHaveCount(0)
  await expect(drawer).toContainText('未标注确认策略')
})

test('同一毫秒刷新也标旧详情，保留打开时内容，重新打开才核对新契约', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-04T08:00:00Z'))
  await loaded(page)
  await page.getByRole('button', { name: '刷新目录', exact: true }).click()
  await row(page, 'read').getByRole('button').click()
  await expect(page.locator('.mc-detail-body')).toContainText('目录刷新未完成或读取失败')
  await page.evaluate(() => { const f = window.__mcpCenterFixture; const data = f.catalog(); data.items[0].display_name = '新版文档读取'; data.items[0].desc = '新版契约内容'; f.complete(2, data) })
  await expect(page.locator('.mc-detail-body')).toContainText('打开时的旧目录快照')
  await expect(page.locator('.mc-detail-head')).toContainText('读取需求文档')
  await expect(page.locator('.mc-detail-head')).not.toContainText('新版契约内容')
  await page.keyboard.press('Escape')
  await row(page, 'read').getByRole('button').click()
  await expect(page.locator('.mc-detail-head')).toContainText('新版契约内容')
  await expect(page.locator('.mc-detail-body')).not.toContainText('打开时的旧目录快照')
})

test('Host 观察精确关联、保留真实零/旧 ID/熔断快照，不自动推断恢复', async ({ page }) => {
  await loaded(page)
  await expect(row(page, 'read').locator('.mc-tool-observation')).toContainText('不在 MCP 口径')
  await expect(row(page, 'platform.tasks.task.status').locator('.mc-tool-observation')).toContainText('3 次记录')
  await expect(row(page, 'platform.tasks.task.create').locator('.mc-tool-observation')).toContainText('0 次记录')
  await expect(row(page, 'media.generation.video.status').locator('.mc-tool-observation')).toContainText('本进程暂无记录')
  await expect(page.locator('.mc-metrics-table')).toContainText('old.server.task.status')
  await expect(page.locator('.mc-metrics-table tbody tr').nth(1).locator('td').nth(4)).toHaveText('—')
  await expect(page.locator('.mc-observation-scope')).toContainText('重启清空，多副本不合并')
  await expect(page.locator('.mc-circuit').last()).toContainText('快照中已熔断')
  const snapshot = await page.locator('.mc-circuits').textContent()
  await page.clock.install()
  await page.clock.fastForward(31000)
  await expect(page.locator('.mc-circuits')).toHaveText(snapshot!)
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(2)
  await row(page, 'platform.tasks.task.status').getByRole('button').click()
  await expect(page.locator('.mc-detail-body')).toContainText('不是全平台历史')
  await expect(page.locator('.mc-detail-body .mc-detail-specs').last().locator('dd').first()).toHaveText('3')
})

test('首次调用观察失败保持未知，重试真实空快照才展示零次', async ({ page }) => {
  await setup(page)
  await complete(page, 0)
  await page.evaluate(() => window.__mcpCenterFixture.fail(1, '当前观察服务不可用'))
  await expect(page.locator('.mc-observation-stats strong')).toHaveText(['—', '—', '—'])
  await expect(row(page, 'platform.tasks.task.status').locator('.mc-tool-observation')).toContainText('尚无观察快照')
  await page.getByRole('button', { name: '重试调用观察', exact: true }).click()
  await complete(page, 2, { tools: [], circuits: [], summary: { total_calls: 0, total_failures: 0, total_timeouts: 0, open_servers: [] } })
  await expect(page.locator('.mc-observation-stats strong')).toHaveText(['0', '0', '0'])
  await expect(page.locator('.mc-section').last()).toContainText('本进程暂无 MCP 调用记录')
})

test('目录/指标/健康畸形子项均失败，不把错误结构当成正常空或通过', async ({ page }) => {
  const ctx = await setup(page)
  await page.evaluate(() => { const f = window.__mcpCenterFixture; f.reply(0, { items: [null], total: 1 }); f.reply(1, { tools: [null], circuits: [], summary: {} }) })
  await expect(page.getByText('本次目录读取失败', { exact: true })).toBeVisible()
  await expect(page.getByText('本次调用观察读取失败', { exact: true })).toBeVisible()
  await expect(page.locator('.mc-stat strong').first()).toHaveText('—')
  await expect(page.getByRole('heading', { name: '本次目录没有登记工具' })).toHaveCount(0)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await complete(page, 2, { channels: { native: [] } })
  await expect(page.getByText('本次健康检查未完成', { exact: true })).toBeVisible()
  await expect(page.locator('.mc-check-summary')).toHaveCount(0)
  expect(ctx.errors).toEqual([])
})

test('目录刷新失败保留标记的旧快照和筛选，重试空目录不伪造健康结论', async ({ page }) => {
  await loaded(page)
  await page.getByRole('combobox', { name: '工具通道' }).selectOption('internal')
  await page.getByRole('button', { name: '刷新目录', exact: true }).click()
  await expect(page.locator('.mc-section').nth(1)).toContainText('保留上次目录快照和筛选条件')
  await page.evaluate(() => window.__mcpCenterFixture.fail(2, '全量目录暂不可用'))
  await expect(page.locator('.mc-tool-row')).toHaveCount(2)
  await expect(page.locator('.mc-section').nth(1)).toContainText('下方为上次目录快照，不是本次结果')
  await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
  await page.getByRole('button', { name: '重试目录', exact: true }).click()
  await complete(page, 3, { items: [], total: 0 })
  await expect(page.getByRole('heading', { name: '本次目录没有登记工具' })).toBeVisible()
  await expect(page.locator('.mc-stat strong')).toHaveText(['0', '0', '0', '0'])
  await expect(page.locator('.mc-check-summary')).toHaveCount(0)
  await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('16')
})

test('健康/观察刷新失败各保留旧快照，不覆盖当前目录或相互清除错误', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await complete(page, 2)
  await page.getByRole('button', { name: '健康检查', exact: true }).click()
  await page.getByRole('button', { name: '刷新调用观察', exact: true }).click()
  await page.evaluate(() => { const f = window.__mcpCenterFixture; f.fail(3, '当前检查失败'); f.fail(4, '当前观察失败') })
  await expect(page.locator('.mc-section').first()).toContainText('下方是上次检查快照，不代表本次通过')
  await expect(page.locator('.mc-channel-card .mc-badge')).toHaveText(['注册检查通过', '注册检查通过', '未启用'])
  await expect(page.locator('.mc-section').last()).toContainText('下方为上次调用快照')
  await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('16')
  await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
  await page.getByRole('button', { name: '重试健康检查', exact: true }).click()
  await complete(page, 5)
  await expect(page.getByText('本次健康检查未完成', { exact: true })).toHaveCount(0)
  await expect(page.getByText('本次调用观察读取失败', { exact: true })).toBeVisible()
})

for (const outcome of ['success', 'failure']) {
  test(`账号变化隔离旧${outcome}及收尾，新请求完成前不清除加载态`, async ({ page }) => {
    const ctx = await setup(page)
    await page.getByRole('button', { name: '健康检查', exact: true }).click()
    await page.evaluate(() => window.__mcpCenterFixture.setUser({ id: 'new-admin' }))
    await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.calls.map(call => call.kind))).toEqual(['catalog', 'metrics', 'health', 'catalog', 'metrics'])
    await page.evaluate(outcome => {
      const f = window.__mcpCenterFixture
      for (const index of [0, 1, 2]) {
        if (outcome === 'failure') f.fail(index, '旧账号错误不应出现')
        else f.complete(index, index === 0 ? { total: 999 } : index === 1 ? { summary: { total_calls: 999 } } : {})
      }
    }, outcome)
    await expect(page.getByRole('button', { name: /刷新目录$/ })).toBeDisabled()
    await expect(page.getByRole('button', { name: /刷新调用观察$/ })).toBeDisabled()
    await expect(page.locator('.mc-stat strong').first()).toHaveText('—')
    await complete(page, 3)
    await complete(page, 4)
    await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
    await expect(page.locator('.mc-observation-stats strong').first()).toHaveText('16')
    await expect(page.locator('.mc-channel-card .mc-badge')).toHaveText(['尚无检查结果', '尚无检查结果', '尚无检查结果'])
    await expect(page.getByText('旧账号错误不应出现', { exact: true })).toHaveCount(0)
    expect(ctx.errors).toEqual([])
  })
}

test('同身份对象刷新不丢失筛选或已打开详情，不重复读取目录', async ({ page }) => {
  await loaded(page)
  await page.getByRole('combobox', { name: '工具通道' }).selectOption('native')
  await row(page, 'read').getByRole('button').click()
  await page.evaluate(() => window.__mcpCenterFixture.setUser({ display_name: '同一账号新昵称' }))
  await expect(page.locator('.mc-detail-head')).toContainText('读取需求文档')
  expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(2)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('combobox', { name: '工具通道' })).toHaveValue('native')
})

for (const patch of [{ role: 'member' }, { disabled: true }]) {
  test(`撤销${patch.role ? '管理员角色' : '账号资格'}立即清空快照与详情，旧响应不泄露`, async ({ page }) => {
    const ctx = await loaded(page)
    await page.getByRole('button', { name: '刷新目录', exact: true }).click()
    await row(page, 'read').getByRole('button').click()
    await page.evaluate(patch => window.__mcpCenterFixture.setUser(patch), patch)
    await expect(page.getByText('MCP 中心仅供管理员查看。', { exact: true })).toBeVisible()
    await expect(page.locator('.mc-detail-body')).toHaveCount(0)
    await complete(page, 2, { total: 999 })
    await expect(page.locator('.mc-stat')).toHaveCount(0)
    expect(await page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(3)
    await page.evaluate(() => window.__mcpCenterFixture.setUser({ role: 'admin', disabled: false }))
    await complete(page, 3)
    await complete(page, 4)
    await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
    expect(ctx.errors).toEqual([])
  })
}

for (const query of ['role=member', 'disabled=1']) {
  test(`组件直链防御 ${query} 不发 MCP 读取且无管理内容`, async ({ page }) => {
    const ctx = await setup(page, query, false)
    await expect(page.locator('.mc-page')).toHaveCount(0)
    expect(await page.evaluate(() => window.__mcpCenterFixture.requests.some(request => request.pathname.startsWith('/api/mcp/')))).toBe(false)
    expect(ctx.network).toEqual([])
    expect(ctx.errors).toEqual([])
  })
}

for (const outcome of ['success', 'failure']) {
  test(`卸载后旧${outcome}不影响新实例，目录和统计不残留`, async ({ page }) => {
    const ctx = await setup(page)
    await page.evaluate(() => { window.__mcpCenterFixture.state.mounted = false })
    await expect(page.getByText('MCP 组件已卸载', { exact: true })).toBeVisible()
    await page.evaluate(outcome => {
      const f = window.__mcpCenterFixture
      if (outcome === 'success') { f.complete(0, { total: 999 }); f.complete(1) }
      else { f.fail(0, '卸载旧错误'); f.fail(1, '卸载旧错误') }
      f.state.mounted = true
    }, outcome)
    await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.calls.length)).toBe(4)
    await complete(page, 2)
    await complete(page, 3)
    await expect(page.locator('.mc-stat strong').first()).toHaveText('8')
    await expect(page.getByText('卸载旧错误', { exact: true })).toHaveCount(0)
    expect(ctx.errors).toEqual([])
  })
}

test('媒体配置深链复用已有表单，白名单 tab 和切换保留其它查询参数', async ({ page }) => {
  const ctx = await loaded(page)
  await page.getByRole('link', { name: '媒体 MCP 配置', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.route())).toEqual({ path: '/admin/profiles', query: { tab: 'mcp' } })
  await complete(page, 2)
  await complete(page, 3)
  await expect(page.locator('.profile-tab-btn.active')).toContainText('MCP')
  await expect(page.getByRole('button', { name: '保存媒体 MCP 配置' })).toBeVisible()
  await expect(page.getByPlaceholder('留空保留已保存密钥')).toHaveValue('')
  await page.evaluate(() => window.__mcpCenterFixture.navigate('/admin/profiles?tab=unknown&keep=1'))
  await expect(page.locator('.profile-tab-btn.active')).not.toContainText('MCP')
  await page.locator('.profile-tab-btn', { hasText: 'MCP' }).click()
  await expect.poll(() => page.evaluate(() => window.__mcpCenterFixture.route().query)).toEqual({ tab: 'mcp', keep: '1' })
  await page.evaluate(() => window.__mcpCenterFixture.navigate('/admin/profiles?tab=mcp&tab=skills'))
  await expect(page.locator('.profile-tab-btn.active')).not.toContainText('MCP')
  expect(await page.evaluate(() => window.__mcpCenterFixture.requests.every(request => request.method === 'get'))).toBe(true)
  expect(ctx.network).toEqual([])
  expect(ctx.errors).toEqual([])
})

for (const status of [404, 405]) {
  test(`HTTP 客户端 ${status} 只在普通兼容模式降级，strict 全量目录不回退`, async ({ page }) => {
    await loaded(page)
    await page.evaluate(() => { window.__mcpCenterFixture.requests.length = 0 })
    const fallback = await page.evaluate(status => window.__mcpCenterFixture.rawTools(undefined, status), status)
    expect(fallback.ok).toBe(true)
    expect(fallback.data?.items).toHaveLength(4)
    expect(await page.evaluate(() => window.__mcpCenterFixture.requests.map(request => request.pathname))).toEqual(['/api/mcp/all-tools', '/api/mcp/tools'])
    await page.evaluate(() => { window.__mcpCenterFixture.requests.length = 0 })
    const strict = await page.evaluate(status => window.__mcpCenterFixture.rawTools({ strict: true }, status), status)
    expect(strict).toMatchObject({ ok: false, status })
    expect(await page.evaluate(() => window.__mcpCenterFixture.requests.map(request => request.pathname))).toEqual(['/api/mcp/all-tools'])
  })
}

test('HTTP 鉴权、服务故障和超时不降级，metrics 只 GET 既有接口', async ({ page }) => {
  await loaded(page)
  // 401 在业务页面会跳转登录；仅将夹具路径置为登录页，保留真实错误与不回退断言。
  await page.evaluate(() => history.replaceState(null, '', '/login?fixture=mcp'))
  for (const status of [401, 403, 500, 502, 504]) {
    await page.evaluate(() => { window.__mcpCenterFixture.requests.length = 0 })
    expect(await page.evaluate(status => window.__mcpCenterFixture.rawTools(undefined, status), status)).toMatchObject({ ok: false, status })
    expect(await page.evaluate(() => window.__mcpCenterFixture.requests.map(request => request.pathname))).toEqual(['/api/mcp/all-tools'])
  }
  await page.evaluate(() => { window.__mcpCenterFixture.requests.length = 0 })
  expect(await page.evaluate(() => window.__mcpCenterFixture.rawTools(undefined, 200, true))).toMatchObject({ ok: false, message: '隔离超时' })
  expect(await page.evaluate(() => window.__mcpCenterFixture.requests.map(request => request.pathname))).toEqual(['/api/mcp/all-tools'])
  await page.evaluate(() => { window.__mcpCenterFixture.requests.length = 0 })
  const metrics = await page.evaluate(() => window.__mcpCenterFixture.rawMetrics())
  expect(metrics.summary.total_calls).toBe(16)
  expect(await page.evaluate(() => window.__mcpCenterFixture.requests)).toEqual([{ method: 'get', pathname: '/api/mcp/metrics' }])
})

test('真实应用路由成员直访 MCP 回到智能体，不发 MCP 请求或展示管理导航', async ({ page }) => {
  const mcpRequests: string[] = []
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^http:\/\/127\.0\.0\.1:5273\/api\//, route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname.startsWith('/api/mcp/')) mcpRequests.push(pathname)
    if (pathname === '/api/auth/me') return route.fulfill({ json: { id: 'member', username: '隔离成员', role: 'member', disabled: false } })
    if (pathname === '/api/notifications/unread-count') return route.fulfill({ json: { unread: 0 } })
    return route.fulfill({ json: { items: [], total: 0 } })
  })
  await page.goto('/mcp')
  await expect(page).toHaveURL(/\/agent$/)
  await expect(page.locator('.nav-item', { hasText: 'MCP 中心' })).toHaveCount(0)
  expect(mcpRequests).toEqual([])
})

for (const theme of ['light', 'dark']) for (const width of [1440, 1280, 390]) {
  test(`MCP 中心 ${theme} ${width}px 正文/控件 16px、明暗对比度和内部滚动`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 })
    const ctx = await loaded(page, `theme=${theme}&long=1`)
    await page.getByRole('button', { name: '健康检查', exact: true }).click()
    await page.evaluate(() => { const f = window.__mcpCenterFixture; const value = f.health(); value.ok = false; value.channels.internal_mcp.ok = false; Object.assign(value.channels.external_gateway, { status: 'unavailable', ok: false }); f.complete(2, value) })
    await expect(page.locator('.mc-channel-advice')).toBeVisible()
    for (const selector of ['.mc-head p', '.mc-evidence', '.mc-description', '.mc-tool-id', '.mc-badge', '.mc-filters input', '.mc-filters select', '.mc-metrics-table td', '.mc-page .n-button']) {
      expect(await page.locator(selector).first().evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    }
    // 按真实祖先背景逐层合成半透明色，并将文字 alpha 叠到背景，测最终可见对比度。
    const contrast = await page.locator('.mc-evidence, .mc-badge, .mc-channel-advice, .mc-page a, .mc-secondary').evaluateAll(elements => {
      const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1
      const context = canvas.getContext('2d')!
      const color = (value: string) => { context.clearRect(0, 0, 1, 1); context.fillStyle = value; context.fillRect(0, 0, 1, 1); return [...context.getImageData(0, 0, 1, 1).data] }
      const blend = (front: number[], back: number[]) => back.map((value, index) => front[index] * front[3] / 255 + value * (1 - front[3] / 255))
      const luminance = (value: number[]) => value.slice(0, 3).map(value => { const channel = value / 255; return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4 }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0)
      return elements.map(element => {
        const layers: number[][] = []
        for (let parent: Element | null = element; parent; parent = parent.parentElement) layers.push(color(getComputedStyle(parent).backgroundColor))
        let background = [255, 255, 255]
        layers.reverse().forEach(layer => { background = blend(layer, background) })
        const front = luminance(blend(color(getComputedStyle(element).color), background)); const back = luminance(background)
        return (Math.max(front, back) + 0.05) / (Math.min(front, back) + 0.05)
      })
    })
    expect(Math.min(...contrast)).toBeGreaterThanOrEqual(4.5)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(await page.locator('.mc-page').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    if (width === 390) {
      await expect(row(page, 'read').locator('.mc-description')).toBeVisible()
      await expect(row(page, 'read').locator('.mc-tool-field').nth(2)).toContainText('10 s')
      expect(await page.locator('.mc-metrics-scroll').evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
    }
    await row(page, 'read').getByRole('button').click()
    const drawer = page.locator('.mc-detail-body')
    await expect(drawer).toBeVisible()
    await drawer.locator('summary', { hasText: '完整输出 Schema' }).click()
    const pre = drawer.locator('.mc-detail-json pre').nth(1)
    expect(await pre.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
    expect(await pre.evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
    expect(await drawer.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
    expect(await page.locator('.n-drawer').evaluate(element => element.getBoundingClientRect().width <= innerWidth + 1)).toBe(true)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(ctx.network).toEqual([])
    expect(ctx.errors).toEqual([])
  })
}
