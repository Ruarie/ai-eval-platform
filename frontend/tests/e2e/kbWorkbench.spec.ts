import { expect, test, type Page } from '@playwright/test'
import type { KbChunk, KbDoc, KbQueryResult } from '../../src/api/types'

/** 真实 App/壳层/知识库组件消费内存响应，不访问生产或真实模型。 */
interface KbFixture {
  state: { autoComplete: boolean; mounted: boolean; uploadStatus: string; uploadReason: string }
  calls: Array<{ kind: string; kbId: string; payload: Record<string, unknown> }>
  requests: Array<{ method: string; pathname: string }>
  complete: (index: number, value?: unknown) => void
  reply: (index: number, value: unknown) => void
  fail: (index: number, message?: string, status?: number) => void
  setUser: (patch: Record<string, unknown>) => void
  setTheme: (value: string) => void
  navigate: (path: string) => Promise<unknown>
  route: () => string
  documents: Record<string, KbDoc[]>
}
declare global { interface Window { __kbFixture: KbFixture; __kbXss?: boolean } }

test.use({ viewport: { width: 1440, height: 1000 }, timezoneId: 'Asia/Shanghai' })

/** 未登记的业务网络一律拒绝，模块请求不能误当 /api/ 接口拦截。 */
async function setup(page: Page, query = '', auto = false) {
  const errors: string[] = [], network: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({ contentType: 'text/css', body: '' }))
  await page.route('https://fonts.gstatic.com/**', route => route.fulfill({ body: '' }))
  await page.route(/^https?:\/\/[^/]+\/api\//, route => { network.push(route.request().url()); return route.abort() })
  await page.goto('/tests/kb-workbench-fixture.html?auto=' + (auto ? '1' : '0') + '&' + query)
  await expect(page.getByRole('heading', { name: '知识库', exact: true })).toBeVisible()
  await expect.poll(() => page.evaluate(() => window.__kbFixture.calls[0]?.kind)).toBe('catalog')
  return { errors, network }
}

/** 等真实请求入场后再完成，避免点击刚返回就读取不存在的调用记录。 */
const calls = (page: Page, kind: string) => page.evaluate(kind => window.__kbFixture.calls.filter(call => call.kind === kind), kind)
const latest = (page: Page, kind: string) => page.evaluate(kind => window.__kbFixture.calls.map((call, i) => call.kind === kind ? i : -1).filter(i => i >= 0).at(-1)!, kind)
const complete = (page: Page, index: number, value?: unknown) => page.evaluate(({ index, value }) => window.__kbFixture.complete(index, value), { index, value })

/** 初始目录、文档、正文依次完成，之后所有读取/写入保持手动控制。 */
async function loaded(page: Page, query = '') {
  const context = await setup(page, query)
  await complete(page, 0)
  await expect.poll(() => calls(page, 'docs')).toHaveLength(1)
  await complete(page, await latest(page, 'docs'))
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(1)
  await complete(page, await latest(page, 'chunks'))
  await expect(page.locator('.kb-chunk-flow .ck-text').first()).toContainText('a-doc-01')
  return context
}

/** 库选择是受控值；真正的选择通过组件菜单，不直接修改页面内部 ref。 */
async function chooseKb(page: Page, name: string) {
  await page.locator('.kb-picker .n-select').click()
  await page.locator('.n-base-select-option', { hasText: name }).click()
}

/** 两次身份变化都必须使旧写回执失效，即使最终返回原账号也不能复用旧上下文。 */
async function reloadAfterIdentityAba(page: Page) {
  const catalogs = (await calls(page, 'catalog')).length
  const docs = (await calls(page, 'docs')).length
  const chunks = (await calls(page, 'chunks')).length
  await page.evaluate(() => {
    window.__kbFixture.setUser({ id: 'temporary-other-member' })
    window.__kbFixture.setUser({ id: 'kb-fixture-member' })
  })
  await expect.poll(() => calls(page, 'catalog')).toHaveLength(catalogs + 2)
  await complete(page, await latest(page, 'catalog'))
  await expect.poll(() => calls(page, 'docs')).toHaveLength(docs + 1)
  await complete(page, await latest(page, 'docs'))
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(chunks + 1)
  await complete(page, await latest(page, 'chunks'))
  await expect(page.locator('.kb-chunk-flow .ck-text').first()).toContainText('a-doc-01')
}

/** 查询始终显式提交，返回当前在途请求供单飞/乱序/失败验证。 */
async function submitQuery(page: Page, text: string) {
  await page.getByRole('tab', { name: '检索验证' }).click()
  await page.getByRole('textbox', { name: '检索问题' }).fill(text)
  const before = (await calls(page, 'query')).length
  await page.getByRole('button', { name: /检索$/ }).click()
  await expect.poll(() => calls(page, 'query')).toHaveLength(before + 1)
  return latest(page, 'query')
}

/** 仅用来生成可信结构的内存响应，不评价真实模型语义质量。 */
function result(query = '原问题', options: Partial<KbQueryResult> = {}) {
  return { query, mode: 'hybrid', engine: 'lightrag', degraded: false, answer: null,
    evaluation: { match: 'none', expected_doc_ids: [] }, metrics: { hit_rate: null, mrr: null, recall: null, contain: null },
    items: [{ chunk_id: 'engine-hash', doc_id: 'a-doc-01', doc_name: '真实来源.md', text: '原问题的完整召回正文', similarity: null, hit: false }], ...options }
}

test('首屏分区、真实状态/45 篇目录与 20 条本地分页，不自动调用检索/模型', async ({ page }) => {
  const ctx = await loaded(page)
  await expect(page.locator('.doc-item')).toHaveCount(20)
  await expect(page.locator('.kb-doc-footer')).toContainText('已读取 45 篇 · 本地筛选 45 篇')
  await expect(page.locator('[data-doc="a-doc-02"] .kb-badge')).toHaveText('索引失败')
  await expect(page.locator('[data-doc="a-doc-03"] .kb-badge')).toHaveText('paused_by_engine')
  await expect(page.getByRole('tab', { name: '文档预览' })).toHaveAttribute('aria-selected', 'true')
  for (const kind of ['query', 'generate', 'graph', 'gold', 'uploadDoc', 'uploadGold']) expect(await calls(page, kind)).toHaveLength(0)
  expect(ctx.network).toEqual([]); expect(ctx.errors).toEqual([])
})

test('文档正文完整可读，不继承旧样式的两行截断，正文和元信息均 16px', async ({ page }) => {
  await loaded(page)
  const text = page.locator('.kb-chunk-flow .ck-text').first()
  await expect(text).toHaveCSS('font-size', '16px')
  await expect(text).toHaveCSS('display', 'block')
  expect(await text.evaluate(element => element.scrollHeight <= element.clientHeight + 1)).toBe(true)
  await expect(page.locator('.kb-chunk-meta strong').first()).toHaveCSS('font-size', '16px')
})

test('文档过滤只筛当前目录，未知状态原样显示、保留原预览和真实总数', async ({ page }) => {
  await loaded(page)
  await page.getByRole('combobox', { name: '索引状态' }).selectOption('failed')
  await expect(page.locator('.doc-item')).toHaveCount(1)
  await expect(page.locator('.kb-doc-footer')).toContainText('已读取 45 篇 · 本地筛选 1 篇')
  await expect(page.getByText('当前文档不在目录筛选结果中，预览仍保持原选择。')).toBeVisible()
  await page.getByRole('combobox', { name: '索引状态' }).selectOption('paused_by_engine')
  await expect(page.locator('.doc-item')).toHaveAttribute('data-doc', 'a-doc-03')
  await page.getByRole('textbox', { name: '查找文档' }).fill('不存在')
  await expect(page.getByRole('heading', { name: '没有匹配的文档' })).toBeVisible()
  expect(await calls(page, 'docs')).toHaveLength(1)
  expect(await calls(page, 'chunks')).toHaveLength(1)
})

test('文档分页 20/20/5，内部滚动翻页复位，完整 ID 本地查找不触发写入', async ({ page }) => {
  await loaded(page)
  await page.locator('.kb-doc-list').evaluate(element => { element.scrollTop = 200 })
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.locator('.doc-item')).toHaveCount(20)
  await expect(page.locator('.doc-item').first()).toHaveAttribute('data-doc', 'a-doc-21')
  await expect.poll(() => page.locator('.kb-doc-list').evaluate(element => element.scrollTop)).toBe(0)
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.locator('.doc-item')).toHaveCount(5)
  await expect(page.getByRole('button', { name: '下一页', exact: true })).toBeDisabled()
  await page.getByRole('textbox', { name: '查找文档' }).fill('A-DOC-45')
  await expect(page.locator('.doc-item')).toHaveCount(1)
  await page.locator('.kb-doc-select').click()
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(2)
  await complete(page, await latest(page, 'chunks'))
  await expect(page.locator('.kb-chunk-flow')).toContainText('a-doc-45')
  expect(await calls(page, 'docs')).toHaveLength(1)
})

test('预览参数只读取字符滑窗，返回真实参数，不重建索引或自动查询', async ({ page }) => {
  await loaded(page)
  await page.getByRole('combobox', { name: '预览片段大小' }).selectOption('1024')
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(2)
  await page.getByRole('combobox', { name: '相邻重叠' }).selectOption('128')
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(3)
  const read = await latest(page, 'chunks')
  expect((await calls(page, 'chunks')).at(-1)?.payload).toEqual({ docId: 'a-doc-01', chunk_size: 1024, overlap: 128 })
  await complete(page, read)
  await expect(page.locator('.kb-chunk-meta').first()).toContainText('1024 字符')
  expect(await calls(page, 'uploadDoc')).toHaveLength(0)
  expect(await calls(page, 'query')).toHaveLength(0)
})

test('预览 A→B→A 乱序与迟到失败不覆盖当前文档', async ({ page }) => {
  await loaded(page)
  await page.locator('[data-doc="a-doc-02"] .kb-doc-select').click()
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(2)
  const old = await latest(page, 'chunks')
  await page.locator('[data-doc="a-doc-01"] .kb-doc-select').click()
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(3)
  await complete(page, await latest(page, 'chunks'))
  await page.evaluate(index => window.__kbFixture.fail(index, '上一个文档的旧错误'), old)
  await expect(page.locator('.kb-chunk-flow')).toContainText('a-doc-01')
  await expect(page.getByText('上一个文档的旧错误')).toHaveCount(0)
})

test('正文按原文转义，脚本/HTML 不能变成页面节点', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '刷新预览', exact: true }).click()
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(2)
  const text = '<img src=x onerror="window.__kbXss=true"><script>window.__kbXss=true</script>原文'
  const chunk: KbChunk = { chunk_id: 'a-doc-01#c01', doc_id: 'a-doc-01', text, tokens: text.length }
  await complete(page, await latest(page, 'chunks'), { items: [chunk] })
  await expect(page.locator('.ck-text')).toHaveText(text)
  await expect(page.locator('.ck-text img, .ck-text script')).toHaveCount(0)
  expect(await page.evaluate(() => window.__kbXss)).toBeUndefined()
})

test('空问题不检索，模式与条数编辑不自动调用，显式提交真实 Top-K', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '检索验证' }).click()
  await expect(page.getByRole('textbox', { name: '检索问题' })).toHaveValue('')
  await page.getByRole('button', { name: '检索', exact: true }).click()
  expect(await calls(page, 'query')).toHaveLength(0)
  await page.getByRole('combobox', { name: '检索模式' }).selectOption('global')
  await page.getByRole('textbox', { name: 'Top-K', exact: true }).fill('20')
  await page.getByRole('textbox', { name: '检索问题' }).fill('  业务查询  ')
  expect(await calls(page, 'query')).toHaveLength(0)
  await page.getByRole('button', { name: '检索', exact: true }).click()
  await expect.poll(() => calls(page, 'query')).toHaveLength(1)
  expect((await calls(page, 'query'))[0].payload).toEqual({ query: '业务查询', mode: 'global', k: 20 })
  await complete(page, await latest(page, 'query'))
  await expect(page.locator('.kb-query-snapshot')).toContainText('global · Top-20')
})

test('无参考问答时不评分，真实零相似度不消失、来源不按 hash 伪造', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '普通问题'))
  await expect(page.locator('.kb-query-snapshot')).toContainText('LightRAG 引擎')
  await expect(page.locator('.kb-metrics strong')).toHaveText(['—', '—', '—', '—'])
  await expect(page.locator('.kb-score strong')).toHaveText('0.00')
  await expect(page.getByText('未匹配参考问答，本次不评分；不代表知识库质量为零。')).toBeVisible()
  await expect(page.getByText('命中期望文档', { exact: true })).toHaveCount(0)
  await page.locator('.kb-source-details summary').click()
  await expect(page.locator('.kb-source-details')).toContainText('real-engine-hash')
  await expect(page.locator('.kb-source-details')).toContainText('a-doc-01')
})

test('有金标的 1 分和真实 0 分分别保留，参考集版本与原问题完整显示', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '参考命中问题'))
  await expect(page.locator('.kb-metrics strong')).toHaveText(['1.00', '1.00', '1.00', '1.00'])
  await expect(page.locator('.kb-evaluation')).toContainText('已审核退款问答 · v3')
  await complete(page, await submitQuery(page, '真实零问题'))
  await expect(page.locator('.kb-metrics strong')).toHaveText(['0.00', '0.00', '0.00', '0.00'])
  await expect(page.locator('.kb-evaluation')).toContainText('missing-doc')
})

test('有歧义的参考不任意选取，没有召回明确真实空态不显示示例', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '歧义问题'))
  await expect(page.locator('.kb-evaluation')).toContainText('依据有歧义，本次不评分')
  await expect(page.locator('.kb-metrics strong')).toHaveText(['—', '—', '—', '—'])
  await complete(page, await submitQuery(page, '无召回问题'))
  await expect(page.getByRole('heading', { name: '本次没有召回片段' })).toBeVisible()
  await expect(page.locator('.recall-card')).toHaveCount(0)
  await expect(page.locator('.kb-query-snapshot')).toContainText('LightRAG 引擎')
})

test('本地兜底来源与词元分数明确标注，不冒充向量相似度', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '兜底问题'))
  await expect(page.locator('.kb-query-snapshot')).toContainText('本地关键词兜底')
  await expect(page.getByText('分数为词元命中比例，不是向量相似度。', { exact: false })).toBeVisible()
  await expect(page.locator('.kb-score')).toContainText('词元命中比例')
})

test('查询参数草稿不改写成功快照，失败保留旧结果，重试发送失败请求而非新草稿', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '原问题'))
  const failed = await submitQuery(page, '第二个问题')
  await page.evaluate(index => window.__kbFixture.fail(index, '本次引擎失败'), failed)
  await expect(page.locator('.kb-query-snapshot')).toContainText('原问题')
  await expect(page.getByText('本次引擎失败', { exact: false })).toBeVisible()
  await page.getByRole('textbox', { name: '检索问题' }).fill('尚未提交的新草稿')
  await expect(page.getByText('问题或参数已修改，结果仍是上次成功查询', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: '重试本次查询' }).click()
  await expect.poll(() => calls(page, 'query')).toHaveLength(3)
  expect((await calls(page, 'query')).at(-1)?.payload.query).toBe('第二个问题')
  await complete(page, await latest(page, 'query'))
  await expect(page.locator('.kb-query-snapshot')).toContainText('第二个问题')
  await expect(page.getByRole('textbox', { name: '检索问题' })).toHaveValue('尚未提交的新草稿')
})

test('键盘和按钮共用同步单飞，在途强行连点不新增模型请求', async ({ page }) => {
  await loaded(page)
  const pending = await submitQuery(page, '单飞问题')
  await page.getByRole('textbox', { name: '检索问题' }).press('Control+Enter')
  await page.getByRole('button', { name: /检索中/ }).evaluate(button => { button.dispatchEvent(new MouseEvent('click', { bubbles: true })) })
  expect(await calls(page, 'query')).toHaveLength(1)
  await complete(page, pending)
  await expect(page.locator('.kb-query-snapshot')).toContainText('单飞问题')
})

test('查询返回的问题或模式不一致时拒绝本次结果，不静默拼接旧数据', async ({ page }) => {
  await loaded(page)
  const request = await submitQuery(page, '正确问题')
  await complete(page, request, result('另一个问题'))
  await expect(page.getByText('检索返回的问题或模式与请求不一致，请重试')).toBeVisible()
  await expect(page.locator('.kb-query-snapshot')).toHaveCount(0)
})

test('召回片段只定位真实来源文档，不把引擎 hash 当作预览片段', async ({ page }) => {
  await loaded(page)
  await complete(page, await submitQuery(page, '来源问题'))
  await page.getByRole('button', { name: '查看来源文档' }).click()
  await expect(page.getByRole('tab', { name: '文档预览' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('.kb-doc-details')).toContainText('a-doc-01')
  await expect(page.locator('.kb-chunk-flow code').first()).toHaveText('a-doc-01#c01')
  await expect(page.locator('.kb-chunk-flow')).not.toContainText('real-engine-hash')
})

test('知识库 A→B→A 旧查询及旧文档不能回写，重新打开 A 仍为新上下文', async ({ page }) => {
  await loaded(page)
  const oldQuery = await submitQuery(page, '旧 A 问题')
  await chooseKb(page, '订单业务知识库')
  await expect.poll(() => calls(page, 'docs')).toHaveLength(2)
  const oldDocs = await latest(page, 'docs')
  await chooseKb(page, '账户与退款知识库')
  await expect.poll(() => calls(page, 'docs')).toHaveLength(3)
  await complete(page, await latest(page, 'docs'))
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(2)
  await complete(page, await latest(page, 'chunks'))
  await complete(page, oldQuery)
  await complete(page, oldDocs)
  await page.getByRole('tab', { name: '检索验证' }).click()
  await expect(page.getByRole('textbox', { name: '检索问题' })).toHaveValue('')
  await expect(page.locator('.kb-query-snapshot')).toHaveCount(0)
  await expect(page.locator('.doc-item').first()).toHaveAttribute('data-doc', 'a-doc-01')
})

test('任何读取 401/403 都清空旧资产并撤销其它读请求，迟到结果不恢复数据', async ({ page }) => {
  await loaded(page)
  const query = await submitQuery(page, '在途旧问题')
  await page.getByRole('tab', { name: '参考问答' }).click()
  await expect.poll(() => calls(page, 'gold')).toHaveLength(1)
  await page.evaluate(index => window.__kbFixture.fail(index, '访问已失效', 403), await latest(page, 'gold'))
  await complete(page, query)
  await expect(page.getByText('访问已失效', { exact: true })).toBeVisible()
  await expect(page.locator('.doc-item, .kb-query-snapshot, .kb-gold-card')).toHaveCount(0)
})

test('身份变化及卸载使在途响应失效，不给新账号显示旧候选/检索', async ({ page }) => {
  await loaded(page)
  const request = await submitQuery(page, '旧账号问题')
  await page.evaluate(() => window.__kbFixture.setUser({ id: 'new-fixture-user' }))
  await expect.poll(() => calls(page, 'catalog')).toHaveLength(2)
  await complete(page, request)
  await expect(page.locator('.kb-query-snapshot, .doc-item')).toHaveCount(0)
  await page.evaluate(() => { window.__kbFixture.state.mounted = false })
  await complete(page, await latest(page, 'catalog'))
  await expect(page.getByText('知识库组件已卸载')).toBeVisible()
  await expect(page.locator('.kb-workbench')).toHaveCount(0)
})

test('身份 A→B→A 后旧创建回执不关闭新表单、不解除新创建的在途保护', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '+ 新建知识库', exact: true }).click()
  await page.getByRole('textbox', { name: '知识库名称' }).fill('旧上下文知识库')
  await page.getByRole('button', { name: '创建知识库', exact: true }).click()
  await expect.poll(() => calls(page, 'create')).toHaveLength(1)
  const old = await latest(page, 'create')
  await reloadAfterIdentityAba(page)
  await page.getByRole('button', { name: '+ 新建知识库', exact: true }).click()
  await page.getByRole('textbox', { name: '知识库名称' }).fill('新上下文知识库')
  await page.getByRole('button', { name: '创建知识库', exact: true }).click()
  await expect.poll(() => calls(page, 'create')).toHaveLength(2)
  const current = await latest(page, 'create')
  await complete(page, old, { id: 'kb-obsolete', name: '旧上下文知识库', kind: 'lightrag', is_core: false, doc_count: 0 })
  await expect(page.getByRole('textbox', { name: '知识库名称' })).toHaveValue('新上下文知识库')
  await expect(page.getByRole('button', { name: /创建知识库$/ })).toBeDisabled()
  await expect(page.locator('.kb-picker')).toContainText('账户与退款知识库')
  await complete(page, current)
  await expect(page.locator('.kb-picker')).toContainText('新上下文知识库')
  await expect(page.getByRole('textbox', { name: '知识库名称' })).toHaveCount(0)
  expect(await calls(page, 'create')).toHaveLength(2)
})

test('身份 A→B→A 后旧核心库回执不清除新操作的单飞保护', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '★ 标为核心库', exact: true }).click()
  await expect.poll(() => calls(page, 'core')).toHaveLength(1)
  const old = await latest(page, 'core')
  await reloadAfterIdentityAba(page)
  await chooseKb(page, '订单业务知识库')
  await expect.poll(() => calls(page, 'docs')).toHaveLength(3)
  await complete(page, await latest(page, 'docs'))
  await page.getByRole('button', { name: '★ 标为核心库', exact: true }).click()
  await expect.poll(() => calls(page, 'core')).toHaveLength(2)
  const current = await latest(page, 'core')
  await complete(page, old, { id: 'kb-a', name: '账户与退款知识库', kind: 'lightrag', is_core: true, doc_count: 45 })
  await expect(page.getByRole('button', { name: /★ 标为核心库$/ })).toBeDisabled()
  await expect(page.locator('.kb-picker')).toContainText('订单业务知识库')
  await complete(page, current)
  await expect(page.locator('.kb-current-meta')).toContainText('★ 核心知识库')
  expect(await calls(page, 'core')).toHaveLength(2)
})

test('参考问答目录按需读取，明确元信息/版本，不伪造全文', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '参考问答' }).click()
  await expect.poll(() => calls(page, 'gold')).toHaveLength(1)
  await complete(page, await latest(page, 'gold'))
  await expect(page.locator('.kb-gold-card')).toContainText('已审核退款问答')
  await expect(page.locator('.kb-gold-card')).toContainText('v3')
  await expect(page.getByText('当前接口只提供集合元信息，不伪造问答正文。', { exact: false })).toBeVisible()
  expect(await calls(page, 'generate')).toHaveLength(0)
  await page.getByRole('button', { name: 'AI 生成候选' }).click()
  expect(await calls(page, 'generate')).toHaveLength(0)
})

test('候选生成须显式点击，来源/截断可见，取消放弃保留候选且不会保存', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '参考问答' }).click()
  await page.getByRole('button', { name: 'AI 生成候选' }).click()
  await page.locator('.kb-modal').getByRole('button', { name: '生成候选', exact: true }).click()
  await expect.poll(() => calls(page, 'generate')).toHaveLength(1)
  await complete(page, await latest(page, 'generate'))
  await expect(page.locator('.kb-candidate-list')).toContainText('退款如何核实？')
  await expect(page.locator('.kb-modal')).toContainText('文档摘录已截断')
  await page.locator('.kb-modal').getByRole('button', { name: '关闭', exact: true }).click()
  await expect(page.getByText('候选尚未保存', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '保留候选' }).click()
  await expect(page.locator('.kb-candidate-list')).toContainText('退款如何核实？')
  expect(await calls(page, 'uploadGold')).toHaveLength(0)
})

test('候选重新生成失败不丢失原批次，确认前不能偷偷覆盖已有候选', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '参考问答' }).click()
  await page.getByRole('button', { name: 'AI 生成候选' }).click()
  await page.locator('.kb-modal').getByRole('button', { name: '生成候选', exact: true }).click()
  await expect.poll(() => calls(page, 'generate')).toHaveLength(1)
  await complete(page, await latest(page, 'generate'))
  await page.locator('.kb-modal').getByRole('button', { name: /生成候选$/ }).click()
  await expect(page.getByText('候选尚未保存', { exact: true })).toBeVisible()
  expect(await calls(page, 'generate')).toHaveLength(1)
  await page.getByRole('button', { name: '放弃候选' }).click()
  await expect.poll(() => calls(page, 'generate')).toHaveLength(2)
  await page.evaluate(index => window.__kbFixture.fail(index, '本次生成失败'), await latest(page, 'generate'))
  await expect(page.locator('.kb-candidate-list')).toContainText('退款如何核实？')
  await expect(page.locator('.kb-modal')).toContainText('本次生成失败')
})

test('候选保存先确认集合与同名覆盖风险，失败文件/候选保留不自动重试', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '参考问答' }).click()
  await page.getByRole('button', { name: 'AI 生成候选' }).click()
  await page.locator('.kb-modal').getByRole('button', { name: '生成候选', exact: true }).click()
  await expect.poll(() => calls(page, 'generate')).toHaveLength(1)
  await complete(page, await latest(page, 'generate'))
  await page.locator('.kb-modal').getByRole('button', { name: '确认保存', exact: true }).click()
  await expect(page.getByText('确认保存参考问答', { exact: true })).toBeVisible()
  expect(await calls(page, 'uploadGold')).toHaveLength(0)
  await page.locator('.n-dialog').getByRole('button', { name: '确认保存', exact: true }).click()
  await expect.poll(() => calls(page, 'uploadGold')).toHaveLength(1)
  const upload = (await calls(page, 'uploadGold'))[0]
  expect(upload.kbId).toBe('kb-a')
  expect(JSON.parse(upload.payload.text as string)).toHaveLength(1)
  await page.evaluate(index => window.__kbFixture.fail(index, '保存响应未确认'), await latest(page, 'uploadGold'))
  await expect(page.locator('.kb-modal')).toContainText('候选保留，请先刷新问答目录')
  await expect(page.locator('.kb-candidate-list')).toBeVisible()
  expect(await calls(page, 'uploadGold')).toHaveLength(1)
})

test('上传失败不是成功提示，保留文件/失败 ID 并刷新真实 failed 文档', async ({ page }) => {
  await loaded(page)
  await page.evaluate(() => { window.__kbFixture.state.uploadStatus = 'failed' })
  await page.getByRole('button', { name: '↑ 上传文档', exact: true }).click()
  await page.locator('.kb-upload-modal input[type="file"]').setInputFiles({ name: '扫描.pdf', mimeType: 'application/pdf', buffer: Buffer.from('fixture-only') })
  await page.locator('.kb-upload-modal').getByRole('button', { name: '上传并申请索引' }).click()
  await expect.poll(() => calls(page, 'uploadDoc')).toHaveLength(1)
  await complete(page, await latest(page, 'uploadDoc'))
  await expect(page.locator('.kb-upload-modal')).toContainText('文档已保存，但索引失败')
  await expect(page.locator('.kb-upload-modal')).toContainText('扫描.pdf')
  await expect(page.locator('.kb-upload-modal')).toContainText('本次已保存文档 ID')
  await expect.poll(() => calls(page, 'docs')).toHaveLength(2)
  await complete(page, await latest(page, 'docs'))
  await page.locator('.kb-upload-modal').getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('textbox', { name: '查找文档' }).fill('扫描.pdf')
  await expect(page.locator('.doc-item .kb-badge')).toHaveText('索引失败')
})

test('上传在途不能切库或导航，关闭后文件列表重置，旧身份成功不能回写', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '↑ 上传文档', exact: true }).click()
  await page.locator('.kb-upload-modal input[type="file"]').setInputFiles({ name: '业务.md', mimeType: 'text/plain', buffer: Buffer.from('fixture-only') })
  await page.locator('.kb-upload-modal').getByRole('button', { name: '上传并申请索引' }).click()
  await expect.poll(() => calls(page, 'uploadDoc')).toHaveLength(1)
  await expect(page.locator('.kb-picker .n-base-selection')).toHaveClass(/n-base-selection--disabled/)
  await page.evaluate(() => { void window.__kbFixture.navigate('/agent') })
  expect(await page.evaluate(() => window.__kbFixture.route())).toBe('/kb')
  await page.evaluate(() => window.__kbFixture.setUser({ id: 'replacement-user' }))
  await complete(page, await latest(page, 'uploadDoc'))
  await expect(page.locator('.kb-upload-modal')).toHaveCount(0)
  await expect(page.locator('.doc-item')).toHaveCount(0)
})

test('参考文件同名覆盖须确认，取消不上传，重新打开不沿用旧文件', async ({ page }) => {
  await loaded(page)
  await page.getByRole('tab', { name: '参考问答' }).click()
  await page.getByRole('button', { name: '上传参考问答' }).click()
  await page.getByRole('textbox', { name: '问答集名称' }).fill('已审核退款问答')
  await page.locator('.gold-upload-modal input[type="file"]').setInputFiles({ name: '金标.json', mimeType: 'application/json', buffer: Buffer.from('[{"question":"q"}]') })
  await page.locator('.gold-upload-modal').getByRole('button', { name: '确认上传', exact: true }).click()
  await expect(page.locator('.n-dialog')).toContainText('覆盖当前内容并升级版本')
  expect(await calls(page, 'uploadGold')).toHaveLength(0)
  await page.locator('.n-dialog').getByRole('button', { name: '取消', exact: true }).click()
  await page.locator('.gold-upload-modal').getByRole('button', { name: '取消', exact: true }).click()
  await expect(page.locator('.gold-upload-modal')).toHaveCount(0)
  await page.getByRole('button', { name: '上传参考问答' }).click()
  await expect(page.getByRole('textbox', { name: '问答集名称' })).toHaveValue('')
  await expect(page.locator('.gold-upload-modal .n-upload-file')).toHaveCount(0)
})

test('文档读取失败保留旧状态但可见，不把失败响应变成空目录', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '刷新文档', exact: true }).click()
  await expect.poll(() => calls(page, 'docs')).toHaveLength(2)
  await page.evaluate(index => window.__kbFixture.fail(index, '当前状态读取失败'), await latest(page, 'docs'))
  await expect(page.getByText('当前状态读取失败', { exact: false })).toBeVisible()
  await expect(page.locator('.doc-item')).toHaveCount(20)
  await expect(page.getByRole('heading', { name: '当前库暂无文档' })).toHaveCount(0)
})

test('畸形目录或正文响应显示错误，不用空库/空正文掩盖服务异常', async ({ page }) => {
  await setup(page)
  await complete(page, 0, { items: [null] })
  await expect(page.getByText('知识库目录响应格式异常，请重试')).toBeVisible()
  await expect(page.getByRole('heading', { name: '暂无知识库' })).toHaveCount(0)
  await page.getByRole('button', { name: '重试知识库目录' }).click()
  await expect.poll(() => calls(page, 'catalog')).toHaveLength(2)
  await complete(page, await latest(page, 'catalog'))
  await expect.poll(() => calls(page, 'docs')).toHaveLength(1)
  await complete(page, await latest(page, 'docs'))
  await expect.poll(() => calls(page, 'chunks')).toHaveLength(1)
  await complete(page, await latest(page, 'chunks'), {})
  await expect(page.getByText('正文预览响应格式异常，请重试')).toBeVisible()
})

test('图谱同目标刷新单飞，关闭重开后旧图不能覆盖新图，失败保留上次图', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '知识图谱', exact: true }).click()
  await expect.poll(() => calls(page, 'graph')).toHaveLength(1)
  const old = await latest(page, 'graph')
  await page.keyboard.press('Escape')
  await expect(page.locator('.kb-graph-drawer')).toHaveCount(0)
  await page.getByRole('button', { name: '知识图谱', exact: true }).click()
  await expect.poll(() => calls(page, 'graph')).toHaveLength(2)
  await complete(page, await latest(page, 'graph'))
  await complete(page, old, { kb_id: 'kb-a', engine: 'lightrag', truncated: false, nodes: [], edges: [] })
  await expect(page.locator('.graph-node')).toHaveCount(2)
  await page.locator('.kb-graph-drawer').getByRole('button', { name: '刷新', exact: true }).click()
  await expect.poll(() => calls(page, 'graph')).toHaveLength(3)
  await page.locator('.kb-graph-drawer').getByRole('button', { name: '刷新中…' }).evaluate(button => button.dispatchEvent(new MouseEvent('click', { bubbles: true })))
  expect(await calls(page, 'graph')).toHaveLength(3)
  await page.evaluate(index => window.__kbFixture.fail(index, '本次图谱刷新失败'), await latest(page, 'graph'))
  await expect(page.locator('.graph-error')).toContainText('保留上一次读取的图谱')
  await expect(page.locator('.graph-node')).toHaveCount(2)
})

test('图谱读取授权失效清空整个知识库，而不只关闭抽屉', async ({ page }) => {
  await loaded(page)
  await page.getByRole('button', { name: '知识图谱', exact: true }).click()
  await expect.poll(() => calls(page, 'graph')).toHaveLength(1)
  await page.evaluate(index => window.__kbFixture.fail(index, '图谱访问授权失效', 401), await latest(page, 'graph'))
  await expect(page.getByText('图谱访问授权失效', { exact: true })).toBeVisible()
  await expect(page.locator('.doc-item, .kb-graph-drawer')).toHaveCount(0)
})

test('外部库不显示本地文档/图谱/生成，询问只发绑定服务请求且来源未知保留', async ({ page }) => {
  await loaded(page)
  await chooseKb(page, '外部业务知识库')
  await expect(page.getByRole('tab', { name: '外部试问' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('.kb-documents')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '知识图谱', exact: true })).toHaveCount(0)
  await page.getByRole('textbox', { name: '检索问题' }).fill('外部问题')
  await page.getByRole('button', { name: '询问', exact: true }).click()
  await expect.poll(() => calls(page, 'query')).toHaveLength(1)
  expect((await calls(page, 'query'))[0]).toEqual({ kind: 'query', kbId: 'kb-external', payload: { query: '外部问题', k: 5 } })
  await complete(page, await latest(page, 'query'))
  await expect(page.locator('.kb-answer')).toContainText('外部服务的隔离答案')
  await expect(page.locator('.kb-query-snapshot')).toContainText('绑定的外部 Chat 服务')
  await expect(page.getByRole('button', { name: '查看来源文档' })).toHaveCount(0)
})

for (const theme of ['light', 'dark']) {
  for (const width of [1440, 1280, 390]) {
    test(`布局 ${theme} ${width}px：正文/控件 16px、内部滚动、无页面横向溢出和语义色达标`, async ({ page }) => {
      await page.setViewportSize({ width, height: 1000 })
      const ctx = await setup(page, 'theme=' + theme, true)
      await expect(page.locator('.kb-chunk-flow .ck-text').first()).toBeVisible()
      await expect(page.locator('.kb-chunk-meta strong').first()).toHaveCSS('font-size', '16px')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      expect(await page.locator('.kb-doc-list').evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true)
      await page.getByRole('tab', { name: '检索验证' }).click()
      await page.getByRole('textbox', { name: '检索问题' }).fill('兜底问题')
      await page.getByRole('button', { name: '检索', exact: true }).click()
      await expect(page.locator('.kb-query-snapshot')).toBeVisible()
      const fonts = await page.locator('.kb-workbench p, .kb-tabs button, .kb-doc-select, .kb-workbench code, .kb-workbench .n-button').evaluateAll(elements =>
        elements.filter(element => element.getBoundingClientRect().width > 0).map(element => parseFloat(getComputedStyle(element).fontSize)))
      expect(Math.min(...fonts)).toBeGreaterThanOrEqual(16)
      await expect(page.locator('.kb-picker .n-base-selection-overlay__wrapper')).toHaveCSS('font-size', '16px')
      const contrasts = await page.locator('.kb-secondary, .kb-notice, .kb-badge, .kb-doc-stats span, .kb-picker .n-base-selection-overlay__wrapper').evaluateAll(elements => {
        /** 合成所有祖先透明背景后计算实际对比度，不只比较 CSS 令牌。 */
        const color = (value: string) => {
          const numbers = value.match(/[\d.]+/g)?.map(Number) || [0, 0, 0]
          // color-mix 的计算样式是 color(srgb 0–1)，不能当成 rgb 的 0–255。
          const scale = value.startsWith('color(srgb ') ? 255 : 1
          return [numbers[0] * scale, numbers[1] * scale, numbers[2] * scale, numbers[3] ?? 1]
        }
        const blend = (front: number[], back: number[]) => [0, 1, 2].map(i => front[i] * front[3] + back[i] * (1 - front[3])).concat(1)
        const luminance = (value: number[]) => value.slice(0, 3).map(v => { const c = v / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4 }).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0)
        return elements.filter(element => element.getBoundingClientRect().width > 0).map(element => {
          const chain: Element[] = []; for (let e: Element | null = element; e; e = e.parentElement) chain.unshift(e)
          const background = chain.reduce((back, e) => blend(color(getComputedStyle(e).backgroundColor), back), [255, 255, 255, 1])
          const front = luminance(blend(color(getComputedStyle(element).color), background)), back = luminance(background)
          return (Math.max(front, back) + .05) / (Math.min(front, back) + .05)
        })
      })
      expect(Math.min(...contrasts)).toBeGreaterThanOrEqual(4.5)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      expect(ctx.errors).toEqual([]); expect(ctx.network).toEqual([])
    })

    test(`图谱布局 ${theme} ${width}px：实际节点/关系标签 16px，画布与侧栏无横向溢出`, async ({ page }) => {
      await page.setViewportSize({ width, height: 1000 })
      const ctx = await setup(page, 'theme=' + theme, true)
      await page.getByRole('button', { name: '知识图谱', exact: true }).click()
      await expect(page.locator('.graph-node')).toHaveCount(2)
      await expect.poll(() => page.locator('.graph-label').first().evaluate(element => {
        const svg = element as SVGTextElement
        return parseFloat(getComputedStyle(svg).fontSize) * (svg.getScreenCTM()?.a || 0)
      })).toBeGreaterThanOrEqual(15.99)
      await page.locator('.graph-side').getByRole('button', { name: /退款申请/ }).click()
      await expect(page.locator('.graph-edge-label')).toHaveCount(1)
      expect(await page.locator('.graph-edge-label').evaluate(element => {
        const svg = element as SVGTextElement
        return parseFloat(getComputedStyle(svg).fontSize) * (svg.getScreenCTM()?.a || 0)
      })).toBeGreaterThanOrEqual(15.99)
      await expect(page.locator('.side-desc')).toHaveCSS('font-size', '16px')
      expect(await page.locator('.kb-graph-drawer').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      expect(ctx.errors).toEqual([]); expect(ctx.network).toEqual([])
    })
  }
}
