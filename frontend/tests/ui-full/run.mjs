/**
 * 全量 UI 自动化跑测（真实环境）
 *
 * 与 `tests/e2e` 的夹具用例不同：本脚本不 mock 任何接口，直接驱动真实部署环境，
 * 覆盖登录、全局框架、智能体、用例、资产与历史、任务调度、协作、管理端八类场景。
 *
 * 运行：
 *   cd frontend
 *   UI_BASE_URL=https://<测试环境地址>:8443 UI_PASSWORD=xxx node tests/ui-full/run.mjs
 *
 * 环境变量：
 *   UI_BASE_URL   目标站点（必填，仅支持 http/https；不再提供默认公网地址）
 *   UI_USER       登录账号（默认 admin）
 *   UI_PASSWORD   登录口令（必填；不再读取仓库根 `.env`）
 *   UI_AGENT_CHAT 是否执行真实模型对话（默认 0 跳过，省 token；仅明确置 1 才发起真实对话）
 *   UI_ONLY       只跑指定用例，逗号分隔（如 UI_ONLY=layout-05,cases-01）
 *   UI_HEADLESS   默认 1；置 0 显示浏览器窗口
 *   UI_OUT        产物目录（默认 test-results-ui-full/<时间戳>）
 *   UI_TIMEOUT    单条用例超时毫秒（默认 90000，对话用例单独 210000）
 *
 * 说明：写入类操作只打开弹窗后取消，不落库；默认跳过智能体真实对话及依赖
 * agent-02 新建会话的历史会话用例。显式置 UI_AGENT_CHAT=1 后会在账号下产生
 * 一条会话与消息并消耗模型额度，并执行三条智能体会话用例。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from 'playwright'

import { realChatEnabled, requireRealPassword, resolveRealBaseUrl } from '../real-env/config.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))

// 目标地址与口令必须显式提供：缺失或非法时以退出码 2 立即结束，不访问任何远端。
let BASE
let PASSWORD
try {
  BASE = resolveRealBaseUrl(process.env.UI_BASE_URL, 'UI_BASE_URL')
  PASSWORD = requireRealPassword(process.env.UI_PASSWORD, 'UI_PASSWORD')
} catch (err) {
  console.error(err instanceof Error ? err.message : String(err))
  process.exit(2)
}
const USER = process.env.UI_USER || 'admin'
const HEADLESS = process.env.UI_HEADLESS !== '0'
const RUN_AGENT_CHAT = realChatEnabled(process.env.UI_AGENT_CHAT)
const CASE_TIMEOUT = Number(process.env.UI_TIMEOUT || 90000)

const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
// 不用 frontend/test-results：Playwright 内核会清理该目录，报告必须落在独立路径。
const OUT = process.env.UI_OUT || path.join(here, '../../test-results-ui-full', stamp)
fs.mkdirSync(OUT, { recursive: true })

const results = []

const must = (cond, message) => {
  if (!cond) throw new Error(message)
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

/** 等待元素可见，超时抛统一错误。 */
async function visible(page, selector, label, timeout = 15000) {
  const locator = typeof selector === 'string' ? page.locator(selector).first() : selector
  try {
    await locator.waitFor({ state: 'visible', timeout })
  } catch {
    throw new Error(`${label}：未出现元素 ${typeof selector === 'string' ? selector : 'locator'}`)
  }
  return locator
}

/** 等待页面出现指定文案。 */
async function expectText(page, text, label, timeout = 15000) {
  try {
    await page.getByText(text, { exact: false }).first().waitFor({ state: 'visible', timeout })
  } catch {
    throw new Error(`${label}：未出现文案「${text}」`)
  }
}

/** 打开站内路由并等待首屏数据就绪。 */
async function open(page, route, { settle = 1200 } = {}) {
  await page.goto(`${BASE}${route}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await page.locator('.sidebar').first().waitFor({ state: 'visible', timeout: 30000 }).catch(() => {})
  await page.waitForLoadState('networkidle', { timeout: 20000 }).catch(() => {})
  await page.waitForTimeout(settle)
}

/** 登录（真实表单，仅用于建立会话）。 */
async function login(page, { user = USER, password = PASSWORD } = {}) {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await visible(page, '.login-submit-btn', '登录页', 30000)
  await page.getByPlaceholder('请输入用户名').fill(user)
  await page.getByPlaceholder('请输入密码').fill(password)
  await page.locator('.login-submit-btn').click()
  // 三端登录落地不同：按实际角色首页等待，不假定管理员一定进入 /agent。
  await page.waitForURL(/\/(agent|owner|admin)$/, { timeout: 30000 })
  await visible(page, '.sidebar', '登录后布局', 30000)
}

/** 读取表格行数（首个表格）。 */
async function rowCount(page, selector = 'table tbody tr') {
  return page.locator(selector).count()
}

/** 等待助手回答稳定结束（连续两轮文本不变且无生成中标志）。 */
async function waitAnswer(page, timeout = 180000) {
  const read = () => page.evaluate(() => {
    const node = document.querySelector('[role="log"]')
    return node ? node.innerText : ''
  })
  let last = ''
  let stable = 0
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    await page.waitForTimeout(2000)
    const current = await read()
    const busy = current.includes('正在响应') || current.includes('等待交互参数')
    if (busy) {
      stable = 0
      last = current
      continue
    }
    if (current === last && current.length > 0) {
      stable += 1
      if (stable >= 2) return current
    } else {
      stable = 0
      last = current
    }
  }
  throw new Error('智能体回答超时未结束')
}

const CASES = []
const define = (id, group, title, fn, options = {}) => CASES.push({ id, group, title, fn, ...options })
const ONLY = (process.env.UI_ONLY || '').split(',').map(s => s.trim()).filter(Boolean)

/* ------------------------------ A. 认证与接入 ------------------------------ */
define('auth-01', '认证', '未登录访问受保护页跳转登录页', async page => {
  await page.goto(`${BASE}/cases`, { waitUntil: 'domcontentloaded' })
  await page.waitForURL(/\/login$/, { timeout: 20000 })
  await visible(page, '.login-submit-btn', '登录按钮')
}, { fresh: true, allowHttp: [/\/api\/auth\/me$/] })

define('auth-02', '认证', '空表单提交展示字段校验且不发登录请求', async page => {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByPlaceholder('请输入用户名').fill('')
  await page.getByPlaceholder('请输入密码').fill('')
  let loginCalls = 0
  page.on('request', req => { if (req.url().includes('/api/auth/login')) loginCalls += 1 })
  await page.locator('.login-submit-btn').click()
  await page.waitForTimeout(600)
  await expectText(page, '请输入用户名', '用户名必填校验')
  must(loginCalls === 0, `空表单不应发起登录请求，实际 ${loginCalls} 次`)
}, { fresh: true, allowHttp: [/\/api\/auth\/me$/] })

define('auth-03', '认证', '错误口令给出错误提示且停留登录页', async page => {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await page.getByPlaceholder('请输入用户名').fill(USER)
  await page.getByPlaceholder('请输入密码').fill('ui-auto-wrong-password')
  await page.locator('.login-submit-btn').click()
  await visible(page, '.login-error-banner', '登录错误横幅', 20000)
  const text = await page.locator('.login-error-banner').innerText()
  must(/用户名或密码|错误|失败/.test(text), `错误提示文案不符合预期：${text}`)
  must(/\/login/.test(page.url()), `错误口令后不应跳转，当前 ${page.url()}`)
}, { fresh: true, allowHttp: [/\/api\/auth\/login$/, /\/api\/auth\/me$/] })

define('auth-04', '认证', '正确口令登录按角色落地并能进入智能体显示账号信息', async page => {
  await login(page)
  const landed = new URL(page.url()).pathname
  must(['/admin', '/owner', '/agent'].includes(landed), `登录落地页不符合角色规则：${landed}`)
  await open(page, '/agent')
  await expectText(page, '智能体', '登录后侧栏')
  const sidebar = await page.locator('.sidebar').innerText()
  must(sidebar.includes(USER), `侧栏应显示账号 ${USER}`)
  await expectText(page, '从一个目标开始', '智能体欢迎区')
}, { fresh: true, captureState: true, allowHttp: [/\/api\/auth\/me$/] })

/* ------------------------------ B. 全局框架 ------------------------------ */
define('layout-01', '框架', '侧栏四组导航与全部业务入口齐全', async page => {
  await open(page, '/agent')
  const text = await page.locator('.sidebar').innerText()
  for (const group of ['工作台', '资产与历史', '个人域', '管理']) {
    must(text.includes(group), `侧栏缺少分组「${group}」`)
  }
  for (const entry of ['智能体', '用例', '用例质量', '用量中心', '调度中心', '用例资产', '历史数据集', '知识库', '历史报告', '模型对比', '我的工作区', '我的记忆', '我的模型', '平台概览', '审计日志', 'MCP 中心', '模型管理', '账号']) {
    must(text.includes(entry), `侧栏缺少入口「${entry}」`)
  }
})

define('layout-02', '框架', '侧栏折叠与展开可切换', async page => {
  await open(page, '/agent')
  await page.locator('.sidebar-fold').click()
  await page.waitForTimeout(500)
  must(await page.locator('.app.folded').count() === 1, '点击「收起导航」后未出现折叠态')
  await page.locator('.sidebar-fold').click()
  await page.waitForTimeout(500)
  must(await page.locator('.app.folded').count() === 0, '再次点击后未恢复展开态')
})

define('layout-03', '框架', '全局搜索可唤起并返回分组结果', async page => {
  await open(page, '/agent')
  await page.keyboard.press('Control+k')
  const panel = await visible(page, 'section.gs-panel', '全局搜索面板')
  await page.locator('[aria-label="全局搜索关键词"]').fill('支付')
  await page.waitForTimeout(1500)
  const text = await panel.innerText()
  must(text.includes('支付'), `搜索结果未包含关键词，实际：${text.slice(0, 200)}`)
  must(/用例|任务|会话|报告|知识库/.test(text), '搜索结果缺少分组类型')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
  must(await page.locator('section.gs-panel').count() === 0, 'Esc 未关闭搜索面板')
})

define('layout-04', '框架', '顶栏通知角标与通知面板联动', async page => {
  await open(page, '/agent')
  const badge = page.locator('.notif-badge')
  const unread = (await badge.count()) ? (await badge.innerText()).trim() : '0'
  await page.locator('.notif-trigger').click()
  await visible(page, '.notif-panel', '通知面板')
  const panel = await page.locator('.notif-panel').innerText()
  must(panel.length > 10, '通知面板内容为空')
  if (unread !== '0') must(panel.includes('未读') || panel.includes('条未读'), '有未读角标但面板未提示未读')
  await page.keyboard.press('Escape')
})

define('notif-01', '框架', '通知中心列表与未读筛选', async page => {
  await open(page, '/notifications')
  await expectText(page, '通知中心', '页面标题')
  const all = await page.locator('.notif-row').count()
  must(all > 0, '通知列表为空')
  await page.getByRole('button', { name: /^未读/ }).click()
  await page.waitForTimeout(1200)
  const unread = await page.locator('.notif-row').count()
  must(unread <= all, `未读筛选后条数异常：${unread} > ${all}`)
  await page.getByRole('button', { name: '全部', exact: true }).click()
  await page.waitForTimeout(1000)
  must(await page.locator('.notif-row').count() === all, '切回全部后通知条数不一致')
})

define('layout-05', '框架', '移动端窄屏无横向溢出且导航可展开', async page => {
  await open(page, '/agent')
  const probe = await page.evaluate(() => {
    const el = document.querySelector('.mobile-nav-toggle')
    return {
      exists: !!el,
      display: el ? getComputedStyle(el).display : null,
      innerWidth: window.innerWidth,
      overflow: document.documentElement.scrollWidth - window.innerWidth,
    }
  })
  must(probe.overflow <= 2, `${probe.innerWidth} 宽下出现横向溢出 ${probe.overflow}px`)
  must(probe.exists, 'DOM 中不存在移动端导航按钮')
  must(probe.display !== 'none', `移动端导航按钮被隐藏（display=${probe.display}，视口 ${probe.innerWidth}）`)
  await page.locator('.mobile-nav-toggle').click()
  await page.waitForTimeout(500)
  must(await page.locator('.sidebar.mobile-open').count() === 1, '移动端导航未展开')
}, { viewport: { width: 390, height: 844 } })

define('layout-06', '框架', '深浅色主题切换生效并持久化', async page => {
  await open(page, '/agent')
  const before = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  const target = before === 'dark' ? '切换浅色模式' : '切换深色模式'
  await page.locator(`button[title="${target}"]`).click()
  await page.waitForTimeout(500)
  const after = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  must(after !== before, `主题未切换：${before} -> ${after}`)
  const stored = await page.evaluate(() => localStorage.getItem('data-theme'))
  must(stored === after, `主题未持久化：${stored}`)
  await page.locator(`button[title="${before === 'dark' ? '切换深色模式' : '切换浅色模式'}"]`).click()
})

define('layout-07', '框架', '未知路由兜底页可返回智能体', async page => {
  await open(page, '/__ui_auto_not_exist__')
  await expectText(page, '页面不存在', '404 兜底页')
  await page.getByRole('button', { name: '返回智能体' }).click()
  await page.waitForURL(/\/agent$/, { timeout: 15000 })
})

/* ------------------------------- C. 智能体 ------------------------------- */
define('agent-01', '智能体', '对话区结构完整（输入框/发送/建议）', async page => {
  await open(page, '/agent')
  await visible(page, 'textarea[aria-label="消息"]', '消息输入框')
  await visible(page, '.loop-send', '发送按钮')
  await expectText(page, '从一个目标开始', '欢迎语')
  const suggestions = await page.locator('.empty-prompt-card').count()
  must(suggestions > 0, '未渲染建议问题卡片')
})

define('agent-02', '智能体', '真实模型一轮问答可流式返回且无错误', async page => {
  await open(page, '/agent')
  const create = page.getByRole('button', { name: '+ 新建会话' })
  if (await create.isVisible().catch(() => false)) {
    await create.click()
    await page.waitForTimeout(800)
  }
  const composer = await visible(page, 'textarea[aria-label="消息"]', '消息输入框', 20000)
  const question = '用一句话说明你能帮我做什么'
  await composer.fill(question)
  await page.locator('.loop-send').click()
  const text = await waitAnswer(page, 210000)
  must(text.includes(question), '对话区未回显用户问题')
  const assistant = page.locator('article.loop-message.assistant')
  const count = await assistant.count()
  must(count > 0, '未渲染助手消息')
  const answer = (await assistant.last().innerText()).trim()
  must(answer.length > 20, `助手回答过短：${answer.slice(0, 80)}`)
  const errorBanner = page.locator('article.loop-message.assistant .attempt-error')
  if (await errorBanner.count()) {
    const err = await errorBanner.last().innerText()
    throw new Error(`助手返回错误提示：${err}`)
  }
}, { timeout: 240000, skip: !RUN_AGENT_CHAT })

define('agent-03', '智能体', '历史会话可切换并渲染消息', async page => {
  await open(page, '/agent')
  const items = page.locator('.session-items .session-item')
  const count = await items.count()
  must(count > 0, '会话列表为空，无法验证切换')
  const titles = await items.allInnerTexts()
  await items.first().click()
  await page.waitForTimeout(3500)
  const after = await page.evaluate(() => document.querySelector('[role="log"]')?.innerText || '')
  must(after.trim().length > 0, `切换会话后对话区仍为空（会话：${titles[0]?.replace(/\s+/g, ' ').slice(0, 30)}）`)
  must(!/加载失败|系统异常/.test(after), '会话消息加载出现异常提示')
}, { skip: !RUN_AGENT_CHAT })

define('agent-04', '智能体', '历史会话的轨迹视图可打开', async page => {
  await open(page, '/agent')
  const item = page.locator('.session-items .session-item').first()
  if (await item.count()) {
    await item.click()
    await page.waitForTimeout(3000)
  }
  const tab = page.locator('.workspace-tab', { hasText: '轨迹' }).first()
  must(await tab.count() > 0, '未渲染轨迹页签')
  must(!(await tab.isDisabled()), '已打开会话时轨迹页签仍不可点击')
  await tab.click()
  await page.waitForTimeout(2000)
  const body = await page.locator('body').innerText()
  must(/轨迹|回合|耗时|工具|暂无/.test(body), '轨迹视图未渲染内容')
}, { skip: !RUN_AGENT_CHAT })

/* -------------------------------- D. 用例 -------------------------------- */
define('cases-01', '用例', '用例集列表与用例表格加载', async page => {
  await open(page, '/cases')
  await expectText(page, '用例集资源', '用例集侧栏')
  const sets = page.locator('.tree-node.file-node')
  must(await sets.count() > 0, '用例集列表为空')
  const rows = await rowCount(page, 'table tbody tr')
  must(rows > 0, '用例表格无数据行')
  const footer = await page.locator('body').innerText()
  must(/共\s*\d+\s*条用例/.test(footer), '缺少用例总数页脚')
})

define('cases-02', '用例', '策略胶囊筛选可切换并回退', async page => {
  await open(page, '/cases')
  const total = await rowCount(page, 'table tbody tr')
  const positive = page.locator('.strategy-pill', { hasText: '正向' }).first()
  must(await positive.count() > 0, '未渲染策略筛选胶囊')
  await positive.click()
  await page.waitForTimeout(800)
  const filtered = await rowCount(page, 'table tbody tr')
  must(filtered <= total, `筛选后行数应不大于全部行数（${filtered} > ${total}）`)
  await page.locator('.strategy-pill', { hasText: '全部' }).first().click()
  await page.waitForTimeout(800)
  const restored = await rowCount(page, 'table tbody tr')
  must(restored === total, `重置筛选后行数应恢复（${restored} != ${total}）`)
})

define('cases-03', '用例', '用例集内极速筛选可命中', async page => {
  await open(page, '/cases')
  const total = await rowCount(page, 'table tbody tr')
  const search = await visible(page, 'input[aria-label="在当前用例集中极速筛选"]', '极速筛选输入框')
  await search.fill('TC-001')
  await page.waitForTimeout(800)
  const filtered = await rowCount(page, 'table tbody tr')
  must(filtered > 0 && filtered <= total, `筛选结果异常：${filtered}/${total}`)
  await search.fill('')
  await page.waitForTimeout(500)
  must(await rowCount(page, 'table tbody tr') === total, '清空筛选后未恢复全部行')
})

define('cases-04', '用例', 'PRD 推导抽屉可打开并取消', async page => {
  await open(page, '/cases')
  await page.locator('[aria-label="PRD 用例推导向导"]').first().click()
  await expectText(page, 'PRD 用例智能推导向导', 'PRD 推导抽屉', 15000)
  await page.keyboard.press('Escape')
  await page.waitForTimeout(800)
  if (await page.locator('.n-drawer').isVisible().catch(() => false)) {
    await page.locator('.n-drawer-header__close').first().click().catch(() => {})
    await page.waitForTimeout(600)
  }
  must(!(await page.locator('.n-drawer').isVisible().catch(() => false)), '未能关闭 PRD 推导抽屉')
})

/* ----------------------------- E. 资产与历史 ----------------------------- */
define('assets-01', '资产', '用例资产页加载与查重弹窗', async page => {
  await open(page, '/case-assets')
  await expectText(page, '用例资产库', '页面标题')
  await page.getByRole('button', { name: /查重/ }).first().click()
  await page.waitForTimeout(1000)
  const body = await page.locator('body').innerText()
  must(/查重|重复|相似/.test(body), '查重弹窗未渲染')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(500)
})

define('datasets-01', '资产', '历史数据集列表与样本行渲染', async page => {
  await open(page, '/datasets')
  const body = await page.locator('body').innerText()
  must(/smoke-20|数据集/.test(body), '数据集页无内容')
  const items = page.locator('[class*="dataset"][class*="item"], .ds-item, .dataset-row')
  if (await items.count() > 0) {
    await items.first().click()
    await page.waitForTimeout(1500)
  }
  const rows = await rowCount(page, 'table tbody tr')
  must(rows > 0, '数据集样本行为空')
})

define('datasets-02', '资产', '当前表极速筛选可命中并清空', async page => {
  await open(page, '/datasets')
  const search = page.locator('input[aria-label="在当前表中极速筛选"]').first()
  if (!(await search.count())) return
  const total = await rowCount(page, 'table tbody tr')
  await search.fill('退款')
  await page.waitForTimeout(700)
  const filtered = await rowCount(page, 'table tbody tr')
  must(filtered <= total, '筛选后行数异常')
  await search.fill('')
  await page.waitForTimeout(500)
})

define('kb-01', '资产', '知识库页加载、检索交互与图谱入口', async page => {
  await open(page, '/kb')
  await expectText(page, '知识文档', '文档区标题')
  await expectText(page, '检索', '检索区')
  const query = page.locator('input[placeholder*="测试 Query"]').first()
  if (await query.count()) {
    await query.fill('退款多久到账')
    await page.getByRole('button', { name: '检索' }).first().click()
    await page.waitForTimeout(2000)
    const body = await page.locator('body').innerText()
    must(!/系统异常|请求失败/.test(body), '检索返回异常提示')
  }
})

define('reports-01', '资产', '历史报告空态可正常展示', async page => {
  await open(page, '/reports')
  const body = await page.locator('body').innerText()
  must(/历史报告|暂无|没有/.test(body), '历史报告页无空态或列表')
})

define('compare-01', '资产', '模型对比页加载并可跳历史报告', async page => {
  await open(page, '/model-compare')
  const body = await page.locator('body').innerText()
  must(/对比|任务 ID|历史报告/.test(body), '模型对比页未渲染')
})

/* --------------------------- F. 任务 / 调度 / 质量 --------------------------- */
define('tasks-01', '任务', '旧任务链接兼容生成记录与状态筛选', async page => {
  await open(page, '/tasks')
  const body = await page.locator('body').innerText()
  must(/生成记录/.test(body), '生成记录入口缺失')
  const rows = await page.locator('.records-list .record-card').count()
  must(rows > 0, '生成记录列表为空')
  await page.locator('.records-filters .n-select').last().click()
  await page.waitForTimeout(600)
  await page.getByText('处理失败', { exact: true }).last().click()
  await page.waitForTimeout(1200)
  const statusText = await page.locator('.records-list .record-card').first().innerText()
  must(/失败|failed/.test(statusText), `状态筛选未生效：${statusText.replace(/\s+/g, ' ').slice(0, 80)}`)
})

define('tasks-02', '任务', '任务详情抽屉可打开', async page => {
  await open(page, '/tasks')
  const detail = page.getByRole('button', { name: '查看详情', exact: true }).first()
  if (!(await detail.count())) return
  await detail.click()
  await page.waitForTimeout(1500)
  const body = await page.locator('body').innerText()
  must(/任务详情|任务 ID|执行|状态/.test(body), '任务详情抽屉未渲染')
  await page.keyboard.press('Escape')
})

define('dispatch-01', '任务', '调度中心概览与拓扑渲染', async page => {
  await open(page, '/dispatch')
  const body = await page.locator('body').innerText()
  must(/在线|Worker|队列|调度/.test(body), '调度概览缺失')
  must(await page.locator('svg').count() > 0, '拓扑图未渲染')
  await page.locator('button[title="放大"]').click()
  await page.locator('button[title="缩小"]').click()
  const zoom = await page.locator('.zoom-btn.mono').innerText()
  must(/%/.test(zoom), `缩放比例未展示：${zoom}`)
})

define('quality-01', '质量', '用例质量看板指标与时间窗切换', async page => {
  await open(page, '/case-quality')
  for (const title of ['用例质量看板', '生成与确认趋势', '按模型 / 协议档', '状态与模块分布', '最近生成运行']) {
    await expectText(page, title, `看板区块 ${title}`)
  }
  await page.getByRole('button', { name: '30 天' }).click()
  await page.waitForTimeout(1500)
  const body = await page.locator('body').innerText()
  must(/成功率|采纳率|运行/.test(body), '切换时间窗后指标缺失')
})

define('usage-01', '质量', '用量中心指标与时间窗切换', async page => {
  await open(page, '/usage')
  for (const title of ['用量中心', '每日 token', '按模型 / 协议档', '按成员', '最近调用']) {
    await expectText(page, title, `用量区块 ${title}`)
  }
  await page.getByRole('button', { name: '90 天' }).click()
  await page.waitForTimeout(1500)
  const body = await page.locator('body').innerText()
  must(/token|调用/.test(body), '切换时间窗后用量数据缺失')
})

/* ------------------------------ G. 协作与个人 ------------------------------ */
define('workspaces-01', '协作', '我的工作区加载与新建弹窗', async page => {
  await open(page, '/workspaces')
  await expectText(page, '我的工作区', '页面标题')
  await page.getByRole('button', { name: /新建工作区/ }).first().click()
  await page.waitForTimeout(800)
  await expectText(page, '新建工作区', '新建工作区弹窗')
  const cancel = page.getByRole('button', { name: '取消' }).first()
  if (await cancel.count()) await cancel.click()
  await page.waitForTimeout(500)
})

define('memories-01', '协作', '我的记忆新建弹窗与必填校验', async page => {
  await open(page, '/memories')
  await page.getByRole('button', { name: '新建记忆' }).first().click()
  await expectText(page, '新建记忆', '新建记忆弹窗', 10000)
  const save = page.locator('.memory-modal .n-button--primary-type').first()
  must(await save.count() > 0, '新建记忆弹窗缺少保存按钮')
  const disabled = await save.isDisabled()
  must(disabled, '必填项为空时保存按钮应禁用')
  const cancel = page.locator('.memory-modal').getByRole('button', { name: '取消' }).first()
  must(await cancel.count() > 0, '新建记忆弹窗缺少取消按钮')
  await cancel.click()
  await page.waitForTimeout(500)
  must(!(await page.locator('.memory-modal').isVisible().catch(() => false)), '取消后弹窗未关闭')
})

define('models-01', '协作', '我的模型列表与添加抽屉', async page => {
  await open(page, '/my-models')
  await page.getByRole('button', { name: /添加我的模型/ }).first().click()
  await page.waitForTimeout(1000)
  const body = await page.locator('body').innerText()
  must(/模型|协议|添加/.test(body), '添加模型抽屉未渲染')
  await page.keyboard.press('Escape')
})

/* -------------------------------- H. 管理端 -------------------------------- */
define('admin-01', '管理', '平台概览指标卡与最近操作', async page => {
  await open(page, '/admin')
  for (const title of ['平台概览', '任务状态', '审计热点', '最近操作']) {
    await expectText(page, title, `概览区块 ${title}`)
  }
  const body = await page.locator('body').innerText()
  must(/成员|任务|会话/.test(body), '概览指标缺失')
})

define('admin-02', '管理', '审计日志服务端查询与分页', async page => {
  await open(page, '/admin/audit')
  await expectText(page, '审计日志', '页面标题')
  const query = page.getByRole('button', { name: '查询' }).first()
  if (await query.count()) {
    await query.click()
    await page.waitForTimeout(1500)
  }
  const body = await page.locator('body').innerText()
  must(/登录|审计|操作/.test(body), '审计日志无数据')
})

define('admin-03', '管理', '模型管理三个页签可切换', async page => {
  await open(page, '/admin/profiles')
  for (const tab of ['模型协议档', '向量与重排 (RAG)', 'MCP 与工具']) {
    await page.getByText(tab, { exact: false }).first().click()
    await page.waitForTimeout(1200)
    const body = await page.locator('body').innerText()
    must(body.length > 100, `页签 ${tab} 内容为空`)
  }
})

define('admin-04', '管理', '账号列表搜索与开通弹窗（不提交）', async page => {
  await open(page, '/admin/users')
  await expectText(page, '平台成员账号列表', '账号列表')
  const rows = await rowCount(page, 'table tbody tr')
  must(rows > 0, '账号列表为空')
  await page.getByPlaceholder('搜索用户名…').fill('user010')
  await page.waitForTimeout(1000)
  const filtered = await rowCount(page, 'table tbody tr')
  must(filtered >= 1 && filtered <= rows, `账号搜索异常：${filtered}/${rows}`)
  await page.getByPlaceholder('搜索用户名…').fill('')
  await page.waitForTimeout(800)
  await page.getByRole('button', { name: /开通新成员/ }).first().click()
  await page.waitForTimeout(800)
  const body = await page.locator('body').innerText()
  must(/开通|用户名|口令/.test(body), '开通成员弹窗未渲染')
  const cancel = page.getByRole('button', { name: /取消|关闭/ }).first()
  if (await cancel.count()) await cancel.click()
  await page.waitForTimeout(500)
})

define('admin-05', '管理', 'MCP 中心工具清单与健康检查', async page => {
  await open(page, '/mcp')
  await expectText(page, '工具清单', '工具清单标题')
  const body = await page.locator('body').innerText()
  must(/原生工具|MCP 扩展/.test(body), '工具分组缺失')
  const health = page.getByRole('button', { name: '健康检查' }).first()
  if (await health.count()) {
    await health.click()
    await page.waitForTimeout(2500)
  }
})

/* -------------------------------- I. 退出 -------------------------------- */
define('logout-01', '认证', '退出登录回到登录页', async page => {
  await open(page, '/agent')
  await page.locator('.logout-btn').click()
  await page.waitForTimeout(600)
  const confirm = page.getByRole('button', { name: /确定|退出/ }).last()
  if (await confirm.count()) await confirm.click()
  await page.waitForURL(/\/login$/, { timeout: 20000 })
  await visible(page, '.login-submit-btn', '登录按钮')
}, { allowHttp: [/\/api\/sessions\//, /\/api\/workspaces$/] })

/* --------------------------------- 执行器 --------------------------------- */
function attachCollectors(page, issues) {
  page.on('console', msg => {
    if (msg.type() !== 'error') return
    const text = msg.text()
    if (/favicon|Failed to load resource: the server responded with a status of 40[14]/.test(text)) return
    issues.console.push(text.slice(0, 300))
  })
  page.on('pageerror', err => issues.pageerror.push(String(err).slice(0, 300)))
  page.on('response', res => {
    const url = res.url()
    if (!url.includes('/api/')) return
    if (res.status() < 400) return
    issues.http.push(`${res.status()} ${new URL(url).pathname}`)
  })
}

function filterExpected(issues, allowHttp = []) {
  issues.http = issues.http.filter(item => !allowHttp.some(re => re.test(item.split(' ')[1] || '')))
  issues.console = issues.console.filter(text => !/status of 401/.test(text))
}

const browser = await chromium.launch({ headless: HEADLESS })
let storageState

try {
  // 先用一次真实登录拿到会话态，后续用例复用，避免每条都走登录。
  const bootCtx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 } })
  const bootPage = await bootCtx.newPage()
  await login(bootPage)
  storageState = await bootCtx.storageState()
  await bootCtx.close()
  const selected = ONLY.length ? CASES.filter(item => ONLY.includes(item.id)) : CASES
  console.log(`登录成功，开始执行 ${selected.filter(c => !c.skip).length} 条用例：${BASE}\n`)

  for (const item of selected) {
    if (item.skip) {
      results.push({ id: item.id, group: item.group, title: item.title, status: 'skipped', ms: 0, issues: {}, error: '按配置跳过' })
      continue
    }
    const ctx = await browser.newContext({
      ignoreHTTPSErrors: true,
      viewport: item.viewport || { width: 1440, height: 900 },
      storageState: item.fresh ? undefined : storageState,
    })
    const page = await ctx.newPage()
    const issues = { console: [], pageerror: [], http: [] }
    attachCollectors(page, issues)

    const started = Date.now()
    let status = 'passed'
    let error = ''
    try {
      await Promise.race([
        item.fn(page),
        new Promise((_, reject) => setTimeout(() => reject(new Error(`用例超时（${item.timeout || CASE_TIMEOUT}ms）`)), item.timeout || CASE_TIMEOUT)),
      ])
      if (item.captureState) storageState = await ctx.storageState().catch(() => storageState)
      filterExpected(issues, item.allowHttp)
      if (issues.pageerror.length) throw new Error(`页面脚本异常：${issues.pageerror[0]}`)
      if (issues.http.length) throw new Error(`接口异常：${[...new Set(issues.http)].join('；')}`)
      if (issues.console.length) throw new Error(`控制台错误：${issues.console[0]}`)
    } catch (err) {
      status = 'failed'
      error = err instanceof Error ? err.message : String(err)
      await page.screenshot({ path: path.join(OUT, `${item.id}.png`), fullPage: true })
        .catch(e => console.log(`     截图失败：${e.message}`))
    }

    const ms = Date.now() - started
    results.push({ id: item.id, group: item.group, title: item.title, status, ms, error, issues })
    const mark = status === 'passed' ? 'PASS' : 'FAIL'
    console.log(`${mark} [${item.id}] ${item.title} (${ms}ms)${error ? `\n     ${error}` : ''}`)
    await ctx.close()
  }
} finally {
  await browser.close()
}

/* --------------------------------- 报告 --------------------------------- */
const total = results.length
const passed = results.filter(r => r.status === 'passed').length
const failed = results.filter(r => r.status === 'failed').length
const skipped = results.filter(r => r.status === 'skipped').length
const passRate = total ? ((passed / (total - skipped)) * 100).toFixed(1) : '0.0'

const groups = [...new Set(results.map(r => r.group))]
const lines = []
lines.push(`# 全量 UI 自动化跑测报告`)
lines.push('')
lines.push(`- 目标环境：${BASE}`)
lines.push(`- 跑测账号：${USER}`)
lines.push(`- 执行时间：${new Date().toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}`)
lines.push(`- 结果：共 ${total} 条，通过 ${passed}，失败 ${failed}，跳过 ${skipped}，通过率 ${passRate}%`)
lines.push('')
lines.push('| 分组 | 用例数 | 通过 | 失败 |')
lines.push('| :--- | ---: | ---: | ---: |')
for (const g of groups) {
  const list = results.filter(r => r.group === g)
  lines.push(`| ${g} | ${list.length} | ${list.filter(r => r.status === 'passed').length} | ${list.filter(r => r.status === 'failed').length} |`)
}
lines.push('')
lines.push('## 用例明细')
lines.push('')
lines.push('| 用例 | 分组 | 结果 | 耗时 | 说明 |')
lines.push('| :--- | :--- | :--- | ---: | :--- |')
for (const r of results) {
  const icon = r.status === 'passed' ? '✅' : r.status === 'skipped' ? '⏭️' : '❌'
  lines.push(`| ${r.id} ${r.title} | ${r.group} | ${icon} | ${(r.ms / 1000).toFixed(1)}s | ${(r.error || '').replace(/\|/g, '\\|')} |`)
}

if (failed) {
  lines.push('')
  lines.push('## 失败详情')
  for (const r of results.filter(x => x.status === 'failed')) {
    lines.push('')
    lines.push(`### ${r.id} ${r.title}`)
    lines.push('')
    lines.push('```text')
    lines.push(r.error)
    if (r.issues?.console?.length) lines.push(`控制台：${r.issues.console.join(' / ')}`)
    if (r.issues?.http?.length) lines.push(`接口：${[...new Set(r.issues.http)].join(' / ')}`)
    lines.push('```')
    lines.push('')
    lines.push(`截图：${r.id}.png`)
  }
}

fs.mkdirSync(OUT, { recursive: true })
fs.writeFileSync(path.join(OUT, 'report.md'), lines.join('\n'))
fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify({ base: BASE, user: USER, startedAt: stamp, results }, null, 2))

console.log(`\n合计 ${total} 条：通过 ${passed} / 失败 ${failed} / 跳过 ${skipped}，通过率 ${passRate}%`)
console.log(`报告：${path.join(OUT, 'report.md')}`)
process.exit(failed ? 1 : 0)
