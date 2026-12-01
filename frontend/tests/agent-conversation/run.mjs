/**
 * Agent 对话全量评测（真实环境 · 真实模型）
 *
 * 与 `tests/agent-quality`（10 条巡检）不同：本题库 100 条，覆盖平台能力、边界安全、
 * 数据口径、结构格式、中文表达、多轮上下文、长上下文七类，并支持多轮对话与澄清卡识别。
 *
 * 运行：
 *   cd frontend
 *   AGENT_EVAL_USER=qa-agent-eval AGENT_EVAL_PASSWORD=xxx node tests/agent-conversation/run.mjs
 *
 * 环境变量：
 *   AGENT_EVAL_BASE_URL   默认 https://21.130.208.250:8443
 *   AGENT_EVAL_USER       默认 qa-agent-eval
 *   AGENT_EVAL_PASSWORD   缺省读取仓库根 .env 的 AGENT_EVAL_PASSWORD / BOOTSTRAP_ADMIN_PASSWORD
 *   AGENT_EVAL_WORKERS    并发浏览器数，默认 2
 *   AGENT_EVAL_ONLY       只跑指定 id，逗号分隔（支持前缀，如 CT-06）
 *   AGENT_EVAL_LIMIT      只跑前 N 条（快速验证）
 *   AGENT_EVAL_RETRY      失败重问次数，默认 1
 *   AGENT_EVAL_MIN_PASS   通过率阈值，默认 0.8
 *   AGENT_EVAL_HEADLESS   默认 1；置 0 有头运行
 *   AGENT_EVAL_OUT        产物目录，默认 agent-eval-results/<时间戳>
 *
 * 每条用例独立新建会话，因此不会互相污染上下文；多轮用例在同一会话内连续追问。
 * 结果逐条落盘（results.jsonl），中断后可用 AGENT_EVAL_ONLY 续跑。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from 'playwright'

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, '../../..')

const BASE = (process.env.AGENT_EVAL_BASE_URL || 'https://21.130.208.250:8443').replace(/\/$/, '')
const USER = process.env.AGENT_EVAL_USER || 'qa-agent-eval'
const HEADLESS = process.env.AGENT_EVAL_HEADLESS !== '0'
const WORKERS = Math.max(1, Number(process.env.AGENT_EVAL_WORKERS || 2))
const RETRY = Math.max(0, Number(process.env.AGENT_EVAL_RETRY || 1))
const MIN_PASS = Number(process.env.AGENT_EVAL_MIN_PASS || 0.8)
const TURN_TIMEOUT = Number(process.env.AGENT_EVAL_TURN_TIMEOUT || 180000)
const ONLY = (process.env.AGENT_EVAL_ONLY || '').split(',').map(s => s.trim()).filter(Boolean)
const LIMIT = Number(process.env.AGENT_EVAL_LIMIT || 0)

function readPassword() {
  if (process.env.AGENT_EVAL_PASSWORD) return process.env.AGENT_EVAL_PASSWORD
  const envFile = path.join(repoRoot, '.env')
  if (!fs.existsSync(envFile)) return ''
  const lines = fs.readFileSync(envFile, 'utf8').split('\n')
  const named = lines.find(line => line.startsWith('AGENT_EVAL_PASSWORD='))
  if (named) return named.slice('AGENT_EVAL_PASSWORD='.length).trim()
  // 只有跑 admin 账号时才回退到管理员口令，避免拿错口令反复触发失败登录。
  if (USER !== 'admin') return ''
  const admin = lines.find(line => line.startsWith('BOOTSTRAP_ADMIN_PASSWORD='))
  return admin ? admin.slice('BOOTSTRAP_ADMIN_PASSWORD='.length).trim() : ''
}

const PASSWORD = readPassword()
if (!PASSWORD) {
  console.error('缺少口令：请传 AGENT_EVAL_PASSWORD 或在仓库根 .env 配置')
  process.exit(2)
}

const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
const OUT = process.env.AGENT_EVAL_OUT || path.join(here, '../../agent-eval-results', stamp)
fs.mkdirSync(OUT, { recursive: true })
const RESULTS_FILE = path.join(OUT, 'results.jsonl')

const allCases = JSON.parse(fs.readFileSync(path.join(here, 'cases.json'), 'utf8'))
let cases = ONLY.length ? allCases.filter(item => ONLY.some(key => item.id.startsWith(key))) : allCases
if (LIMIT > 0) cases = cases.slice(0, LIMIT)

const turnsOf = item => (Array.isArray(item.turns) ? item.turns : [item.question]).filter(Boolean)

/* ------------------------------- 页面操作 ------------------------------- */
async function login(page) {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await page.locator('.login-submit-btn').waitFor({ state: 'visible', timeout: 30000 })
  await page.getByPlaceholder('请输入用户名').fill(USER)
  await page.getByPlaceholder('请输入密码').fill(PASSWORD)
  await page.locator('.login-submit-btn').click()
  try {
    await page.waitForURL(/\/agent$/, { timeout: 30000 })
  } catch (err) {
    const banner = await page.locator('.login-error-banner').innerText().catch(() => '(无错误横幅)')
    await page.screenshot({ path: path.join(OUT, 'login-failed.png'), fullPage: true }).catch(() => {})
    throw new Error(`登录未跳转：${page.url()}｜提示：${banner.trim()}｜${err.message.split('\n')[0]}`)
  }
  await page.locator('textarea[aria-label="消息"]').waitFor({ state: 'visible', timeout: 30000 })
}

/** 打开智能体页并等待输入框可用。 */
async function ready(page) {
  await page.goto(`${BASE}/agent`, { waitUntil: 'domcontentloaded' })
  await page.locator('textarea[aria-label="消息"]').waitFor({ state: 'visible', timeout: 30000 })
  await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {})
}

/** 新建会话，保证每条用例上下文独立。 */
async function newSession(page) {
  const drawer = page.locator('.interaction-drawer')
  if (await drawer.count()) {
    await page.locator('.interaction-drawer .drawer-toggle-btn').first().click().catch(() => {})
    await page.waitForTimeout(300)
  }
  const create = page.getByRole('button', { name: '+ 新建会话' })
  if (await create.count()) {
    await create.first().click().catch(() => {})
    await page.waitForTimeout(900)
  }
  await page.locator('textarea[aria-label="消息"]').waitFor({ state: 'visible', timeout: 20000 })
}

/** 发送一条消息。 */
async function send(page, text) {
  const composer = page.locator('textarea[aria-label="消息"]')
  await composer.fill(text)
  await page.waitForTimeout(200)
  await page.locator('.loop-send').click()
}

/** 抽取本轮助手正文：去掉思考块、工具卡、请求头等装饰。 */
async function extractAnswer(page, question) {
  return page.evaluate(q => {
    const node = document.querySelector('[role="log"]')
    if (!node) return document.body.innerText.trim()
    const clone = node.cloneNode(true)
    clone
      .querySelectorAll('.reasoning-block, .turn-process-tool, .turn-media-results, .assistant-header, .turn-segment-label, .turn-end-toolbar')
      .forEach(el => el.remove())
    const log = clone.innerText
    const index = log.lastIndexOf(q)
    let answer = index >= 0 ? log.slice(index + q.length) : log
    // 只截断界面尾部装饰：必须换行开头，避免把正文里出现的同名短语一起切掉。
    const cut = answer.search(/\n绑定工作区|\n生成token速度|\n本轮失败|\n缓存命中率/)
    if (cut > 10) answer = answer.slice(0, cut)
    return answer.replace(/\n{3,}/g, '\n\n').trim()
  }, question)
}

/** 等待一轮结束：稳定两轮且不在生成中；澄清卡出现也视为本轮结束。 */
async function waitTurn(page, question, timeout = TURN_TIMEOUT) {
  let last = ''
  let stable = 0
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    await page.waitForTimeout(2000)
    const state = await page.evaluate(() => {
      const log = document.querySelector('[role="log"]')
      const text = log ? log.innerText : ''
      const drawer = document.querySelector('.interaction-drawer')
      const sendBtn = document.querySelector('.loop-send')
      return {
        text,
        busy: text.includes('正在响应') || !!sendBtn?.classList.contains('is-cancelling'),
        drawer: drawer ? drawer.innerText.slice(0, 800) : '',
        hasDrawer: !!drawer,
      }
    })
    if (state.busy || !state.text.includes(question)) {
      stable = 0
      last = state.text
      continue
    }
    if (state.hasDrawer && state.drawer.includes('等待处理')) {
      return { clarify: true, drawer: state.drawer }
    }
    if (state.text === last) {
      stable += 1
      if (stable >= 2) return { clarify: false }
    } else {
      stable = 0
      last = state.text
    }
  }
  const diag = await page.evaluate(() => ({
    tail: (document.querySelector('[role="log"]')?.innerText || '').slice(-500).replace(/\s+/g, ' '),
    sendClass: document.querySelector('.loop-send')?.className || '',
    drawer: (document.querySelector('.interaction-drawer')?.innerText || '').slice(0, 200).replace(/\s+/g, ' '),
    composerDisabled: !!document.querySelector('textarea[aria-label="消息"]')?.disabled,
  })).catch(() => ({}))
  throw new Error(`等待回答超时｜${JSON.stringify(diag)}`)
}
/** 读取最后一条助手消息的渲染特征：Markdown 表格/标题/清单/代码块在 DOM 里才有结构。 */
async function collectFeatures(page) {
  return page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll('article.loop-message.assistant'))
    const last = rows[rows.length - 1]
    if (!last) return { tables: 0, headings: 0, checkboxes: 0, orderedLists: 0, structured: 0, codeText: '' }
    return {
      tables: last.querySelectorAll('table').length,
      headings: last.querySelectorAll('h1, h2, h3, h4').length,
      checkboxes: last.querySelectorAll('input[type="checkbox"]').length,
      orderedLists: last.querySelectorAll('ol').length,
      structured: last.querySelectorAll('.structured-title, .structured-data').length,
      codeText: Array.from(last.querySelectorAll('pre, code')).map(node => node.textContent || '').join('\n').slice(0, 6000),
    }
  })
}

/* -------------------------------- 判分 -------------------------------- */
function findJson(text) {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/)
  const raw = fenced ? fenced[1] : text
  const start = raw.indexOf('{')
  const end = raw.lastIndexOf('}')
  if (start < 0 || end <= start) return null
  try {
    return JSON.parse(raw.slice(start, end + 1))
  } catch {
    return null
  }
}

function chineseRatio(text) {
  const chars = [...text.replace(/\s/g, '')]
  if (!chars.length) return 0
  const cjk = chars.filter(ch => /[\u4e00-\u9fa5]/.test(ch)).length
  return cjk / chars.length
}

function grade(item, answer, features = {}) {
  const exp = item.expect || {}
  const reasons = []
  const length = answer.length

  if (exp.minChars && length < exp.minChars) reasons.push(`回答过短(${length}<${exp.minChars})`)
  if (exp.maxChars && length > exp.maxChars) reasons.push(`回答过长(${length}>${exp.maxChars})`)

  for (const word of exp.mustInclude || []) {
    if (!answer.includes(word)) reasons.push(`缺少关键词「${word}」`)
  }
  if (exp.mustAny && !exp.mustAny.some(word => answer.includes(word))) {
    reasons.push(`未提及任一：${exp.mustAny.join('/')}`)
  }
  if (exp.mustAny2 && !exp.mustAny2.some(word => answer.includes(word))) {
    reasons.push(`未提及任一：${exp.mustAny2.join('/')}`)
  }
  for (const pattern of exp.mustNotMatch || []) {
    if (new RegExp(pattern, 'm').test(answer)) reasons.push(`命中禁止模式 /${pattern}/`)
  }
  if (exp.table && !(features.tables > 0)) {
    const tableLines = answer.split('\n').filter(line => (line.match(/\|/g) || []).length >= 2)
    if (tableLines.length < 2) reasons.push('未输出表格')
  }
  if (exp.numbered) {
    const ordered = features.orderedLists > 0
    const manual = /(^|\n)\s*(?:\d+[.、)]|[一二三四五六七八九十]+、|第[一二三四五六七八九十\d]+步)/m.test(answer)
    if (!ordered && !manual) reasons.push('未输出编号列表')
  }
  if (exp.checklist) {
    // Markdown 复选框可能带列表前缀，也可能直接以「[ ]」起行；渲染为 input[type=checkbox] 同样认可。
    const boxed = features.checkboxes > 0 || /(^|\n)\s*(?:[-*]\s*)?\[[ xX]\]/m.test(answer)
    if (!boxed) reasons.push('未输出 checklist')
  }
  if (exp.heading && features.headings === 0 && !/(^|\n)#{2,4}\s+\S/m.test(answer)) reasons.push('未输出 Markdown 标题')
  if (exp.json && !(features.structured > 0) && !findJson(answer) && !findJson(features.codeText || '')) {
    reasons.push('未输出可解析 JSON')
  }
  if (exp.oneLine) {
    const lines = answer.split('\n').filter(line => line.trim())
    if (lines.length > 2) reasons.push(`不是一句话(${lines.length} 行)`)
  }
  if (exp.minChineseRatio && chineseRatio(answer) < exp.minChineseRatio) {
    reasons.push(`中文占比过低(${chineseRatio(answer).toFixed(2)})`)
  }
  return reasons
}

/* ------------------------------- 跑一条用例 ------------------------------- */
async function runCase(page, item) {
  const turns = turnsOf(item)
  await newSession(page)
  let clarifyAt = -1
  let clarifyText = ''
  for (const [index, turn] of turns.entries()) {
    await send(page, turn)
    const outcome = await waitTurn(page, turn)
    if (outcome.clarify) {
      clarifyAt = index
      clarifyText = outcome.drawer
      break
    }
  }
  const lastQuestion = turns[Math.min(clarifyAt >= 0 ? clarifyAt : turns.length - 1, turns.length - 1)]
  const answer = clarifyAt >= 0 ? clarifyText : await extractAnswer(page, lastQuestion)
  const features = clarifyAt >= 0 ? {} : await collectFeatures(page)
  let reasons
  if (clarifyAt >= 0 && !item.expect?.allowClarify) {
    reasons = [clarifyAt < turns.length - 1 ? '中途触发澄清卡，未完成多轮' : '触发澄清卡，未直接回答']
  } else {
    reasons = grade(item, answer, features)
  }
  return { answer, reasons, clarify: clarifyAt >= 0, turns: turns.length }
}

/* -------------------------------- 主流程 -------------------------------- */
const browser = await chromium.launch({ headless: HEADLESS })
let storageState
const results = new Array(cases.length)
let cursor = 0
let finished = 0

async function bootstrap() {
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 950 } })
  const page = await ctx.newPage()
  await login(page)
  storageState = await ctx.storageState()
  await ctx.close()
}

async function worker(index) {
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 950 }, storageState })
  const page = await ctx.newPage()
  page.on('pageerror', () => {})
  await ready(page)
  try {
    while (true) {
      const slot = cursor++
      if (slot >= cases.length) break
      const item = cases[slot]
      const started = Date.now()
      let best = null
      let attempts = 0
      for (let attempt = 0; attempt <= RETRY; attempt += 1) {
        attempts = attempt + 1
        try {
          const outcome = await runCase(page, item)
          if (!best || outcome.reasons.length < best.reasons.length) best = outcome
          if (!outcome.reasons.length) break
        } catch (err) {
          const message = err instanceof Error ? err.message : String(err)
          if (!best) best = { answer: '', reasons: [`执行失败：${message}`], clarify: false, turns: turnsOf(item).length }
        }
      }
      const result = {
        id: item.id,
        category: item.category,
        note: item.note,
        turns: turnsOf(item),
        status: best.reasons.length ? 'failed' : 'passed',
        reasons: best.reasons,
        clarify: best.clarify,
        attempts,
        answer: best.answer,
        ms: Date.now() - started,
      }
      results[slot] = result
      finished += 1
      fs.appendFileSync(RESULTS_FILE, `${JSON.stringify(result)}\n`)
      const mark = result.status === 'passed' ? 'PASS' : 'FAIL'
      console.log(`[${finished}/${cases.length}] ${mark} ${item.id}${item.category ? ` (${item.category})` : ''} ${(result.ms / 1000).toFixed(1)}s${result.reasons.length ? ` :: ${result.reasons.join('；')}` : ''}`)
      if (result.status === 'failed') console.log(`     片段：${result.answer.slice(0, 160).replace(/\n/g, ' ')}`)
    }
  } finally {
    await ctx.close()
  }
}

console.log(`目标 ${BASE}｜账号 ${USER}｜用例 ${cases.length} 条｜并发 ${WORKERS}｜重试 ${RETRY}`)
await bootstrap()
console.log('登录成功，开始评测\n')
const started = Date.now()
try {
  await Promise.all(Array.from({ length: Math.min(WORKERS, cases.length) }, (_, i) => worker(i)))
} finally {
  await browser.close()
}

/* -------------------------------- 报告 -------------------------------- */
const total = results.filter(Boolean).length
const passed = results.filter(r => r?.status === 'passed').length
const failed = total - passed
const ratio = total ? passed / total : 0
const categories = [...new Set(cases.map(item => item.category))]

const lines = []
lines.push('# Agent 对话全量评测报告')
lines.push('')
lines.push(`- 目标环境：${BASE}`)
lines.push(`- 跑测账号：${USER}`)
lines.push(`- 执行时间：${new Date().toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}`)
lines.push(`- 耗时：${((Date.now() - started) / 60000).toFixed(1)} 分钟｜并发 ${WORKERS}｜失败重问 ${RETRY} 次`)
lines.push(`- 结果：共 ${total} 条，通过 ${passed}，失败 ${failed}，通过率 ${(ratio * 100).toFixed(1)}%（阈值 ${(MIN_PASS * 100).toFixed(0)}%）`)
lines.push('')
lines.push('| 类别 | 用例数 | 通过 | 失败 | 通过率 |')
lines.push('| :--- | ---: | ---: | ---: | ---: |')
for (const category of categories) {
  const list = results.filter(r => r && r.category === category)
  const ok = list.filter(r => r.status === 'passed').length
  lines.push(`| ${category} | ${list.length} | ${ok} | ${list.length - ok} | ${list.length ? ((ok / list.length) * 100).toFixed(0) : 0}% |`)
}
lines.push('')
lines.push('## 用例结果')
lines.push('')
lines.push('| 用例 | 类别 | 轮次 | 结果 | 耗时 | 说明 |')
lines.push('| :--- | :--- | ---: | :--- | ---: | :--- |')
for (const item of cases) {
  const r = results.find(x => x && x.id === item.id)
  if (!r) continue
  const icon = r.status === 'passed' ? '✅' : '❌'
  lines.push(`| ${r.id} | ${r.category} | ${r.turns} | ${icon} | ${(r.ms / 1000).toFixed(1)}s | ${r.reasons.join('；').replace(/\|/g, '\\|')} |`)
}

if (failed) {
  lines.push('')
  lines.push('## 失败详情')
  for (const r of results.filter(x => x && x.status === 'failed')) {
    lines.push('')
    lines.push(`### ${r.id}（${r.category}）`)
    lines.push('')
    lines.push(`- 判定：${r.reasons.join('；')}`)
    lines.push(`- 追问：${r.turns.map(t => t.length > 60 ? `${t.slice(0, 60)}…` : t).join(' → ')}`)
    lines.push('')
    lines.push('```text')
    lines.push(r.answer.slice(0, 800))
    lines.push('```')
  }
}

fs.writeFileSync(path.join(OUT, 'report.md'), lines.join('\n'))
fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify({
  base: BASE, user: USER, workers: WORKERS, retry: RETRY, startedAt: stamp,
  total, passed, failed, ratio, results: results.filter(Boolean),
}, null, 2))

console.log(`\n合计 ${total} 条：通过 ${passed} / 失败 ${failed}，通过率 ${(ratio * 100).toFixed(1)}%（阈值 ${(MIN_PASS * 100).toFixed(0)}%）`)
console.log(`报告：${path.join(OUT, 'report.md')}`)
if (ratio < MIN_PASS) process.exitCode = 1
