import { test, expect, type Page } from '@playwright/test'
import { experts, installAgentRoutes, ui } from './agentLoopFixture.ts'

/** 挂起一条页面初始化或建会请求。按真实请求到达与响应结束同步，不靠等待固定毫秒数。 */
async function pauseRequest(page: Page, path: string, method: string) {
  let resume!: () => void, notify!: () => void
  const gate = new Promise<void>(resolve => { resume = resolve })
  const started = new Promise<void>(resolve => { notify = resolve })
  await page.route(url => url.pathname === '/api/' + path, async route => {
    if (route.request().method() === method) {
      notify()
      await gate
    }
    await route.fallback()
  })
  return { started, resume }
}

async function openDraft(page: Page, query = '') {
  await page.goto('/agent' + query, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('.agent-trigger')).toBeEnabled()
  return {
    input: page.getByRole('textbox', { name: '消息', exact: true }),
    send: page.locator('button.loop-send'),
    create: page.getByRole('button', { name: /新建会话/ }),
  }
}

const draftFile = { name: 'draft.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') }

test('H01 空白和附件草稿均不能被任一快捷卡改写，原附件只在主动发送时携带', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  const cards = page.locator('.empty-prompt-card')
  await expect(cards).toHaveCount(3)
  async function checkCards(original: string) {
    await input.fill(original)
    for (const card of await cards.all()) {
      await card.click()
      expect(await input.inputValue()).toBe(original)
    }
    expect(ctx.sessionCreates).toHaveLength(0)
    expect(ctx.submits).toBe(0)
  }
  await checkCards(' \n  ')
  await page.locator('.loop-composer input[type=file]').setInputFiles(draftFile)
  await expect.poll(() => ctx.uploading).toBe(true)
  try {
    await checkCards('')
    await expect(send).toBeDisabled()
  } finally { ctx.release() }
  await expect(page.locator('.attachment-uploading')).toHaveCount(0)
  await checkCards('  手写内容\n第二行')
  await expect(page.locator('.draft-files')).toContainText('draft.txt')
  expect(ctx.requests.filter(path => path === '/api/files')).toHaveLength(1)
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data).toMatchObject({
    content: '  手写内容\n第二行', attachment_refs: ['f'],
  })
})

test('H01 上传失败保留正文与附件，主动移除并清空后快捷卡仍可用', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  await page.route('**/api/files', route => route.fulfill({ status: 413, json: { message: '上传失败' } }))
  const { input, send } = await openDraft(page)
  await input.fill('附件仍需核对')
  await page.locator('.loop-composer input[type=file]').setInputFiles(draftFile)
  await expect(page.locator('.attachment-uploading.error')).toBeVisible()
  const card = page.locator('.empty-prompt-card').first()
  await card.click()
  expect(await input.inputValue()).toBe('附件仍需核对')
  await expect(send).toBeDisabled()
  await page.getByRole('button', { name: '移除附件' }).click()
  await input.clear()
  await card.click()
  await expect(input).not.toHaveValue('')
  expect(ctx.submits).toBe(0)
})

test('H02 新建默认保留草稿，明确清空后迟到的上传不能复活', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, create } = await openDraft(page)
  await create.click()
  await expect(input).toBeFocused()
  await input.fill('有内容的本地草稿')
  await create.click()
  await expect(page.getByText('新建将清空未发送的文字和附件')).toBeVisible()
  await expect(page.getByRole('button', { name: '保留原稿' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(input).toBeFocused()
  await expect(input).toHaveValue('有内容的本地草稿')
  await input.clear()
  await page.locator('.loop-composer input[type=file]').setInputFiles([draftFile, { ...draftFile, name: 'second.txt' }])
  await expect.poll(() => ctx.uploading).toBe(true)
  const uploadDone = page.waitForResponse('**/api/files')
  try {
    await create.click()
    await page.getByRole('button', { name: '清空并新建' }).click()
    await expect(page.locator('.draft-files')).toHaveCount(0)
  } finally { ctx.release() }
  await (await uploadDone).finished()
  // 首份文件的响应已到。连同草稿放弃的后续文件不应再触发上传。
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  expect(ctx.requests.filter(path => path === '/api/files')).toHaveLength(1)
  await expect(page.locator('.draft-files')).toHaveCount(0)
  await expect(input).toHaveValue('')
  expect(ctx.sessionCreates).toHaveLength(0)
  expect(ctx.submits).toBe(0)
})

test('H02 已建会话切回本地时可保留图文原稿，两处输入互不覆盖', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, create } = await openDraft(page)
  await input.fill('本地的附件说明')
  await page.locator('.loop-composer input[type=file]').setInputFiles(draftFile)
  await expect.poll(() => ctx.uploading).toBe(true)
  ctx.release()
  await expect(page.locator('.attachment-uploading')).toHaveCount(0)
  const other = page.locator('.session-title-text').filter({ hasText: '联调会话' })
  await other.click()
  await input.fill('已有会话的草稿')
  await create.click()
  await page.getByRole('button', { name: '保留原稿' }).click()
  await expect(input).toHaveValue('本地的附件说明')
  await expect(page.locator('.draft-files')).toContainText('draft.txt')
  await create.click()
  await page.keyboard.press('Escape')
  await expect(input).toHaveValue('本地的附件说明')
  await expect(page.locator('.draft-files')).toContainText('draft.txt')
  await other.click()
  await expect(input).toHaveValue('已有会话的草稿')
  expect(ctx.submits).toBe(0)
})

for (const action of ['保留输入', '输入后清空', '未编辑'] as const) {
  test('H03 报告预填只写入未动过的原草稿 · ' + action, async ({ page }) => {
    const ctx = await installAgentRoutes(page)
    const list = await pauseRequest(page, 'sessions', 'GET')
    const { input } = await openDraft(page, '?interpret=report17')
    await list.started
    if (action !== '未编辑') await input.fill('后写的内容')
    if (action === '输入后清空') await input.clear()
    list.resume()
    await expect(page.getByText('联调会话', { exact: true })).toBeVisible()
    const expected = action === '未编辑' ? '请解读报告 #report17' : action === '输入后清空' ? '' : '后写的内容'
    await expect(input).toHaveValue(expected)
    expect(ctx.submits).toBe(0)
    expect(ctx.sessionCreates).toHaveLength(0)
  })
}

test('H03 未编辑时工作区偏好与有效深链仍然生效，报告只预填到指定会话', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  await page.addInitScript(() => localStorage.setItem('last-workspace:u', 'ws-default'))
  const { input, create } = await openDraft(page)
  await expect(page.locator('.composer-ws-btn')).toContainText('默认工作区')
  await page.goto('/agent?session_id=s2&interpret=R21')
  await expect(page.locator('.session-item.active')).toContainText('另一个会话')
  await expect(input).toHaveValue('请解读报告 #R21')
  await create.click()
  await expect(input).toHaveValue('')
  expect(ctx.submits).toBe(0)
})

test('H03 搜索定位和工作区偏好迟到时不抢走已经编辑的草稿', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  await page.addInitScript(() => localStorage.setItem('last-workspace:u', 'ws-default'))
  const list = await pauseRequest(page, 'sessions', 'GET')
  const workspaces = await pauseRequest(page, 'workspaces', 'GET')
  const { input, send } = await openDraft(page, '?session_id=s&report_id=17')
  await Promise.all([list.started, workspaces.started])
  await input.fill('自行输入')
  workspaces.resume()
  await page.locator('.composer-ws-btn').click()
  await expect(page.locator('.ws-popover-card')).toContainText('默认工作区')
  await page.locator('.composer-ws-btn').click()
  list.resume()
  await expect(page.getByText('另一个会话', { exact: true })).toBeVisible()
  await expect(input).toHaveValue('自行输入')
  await expect(page.locator('.composer-ws-btn')).toContainText('绑定工作区')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.sessionCreates).toHaveLength(1)
  expect(ctx.sessionCreates[0].workspace_id).toBeUndefined()
})

test('H03 等待新工作区时已换成另一份本地草稿，旧操作不能代为绑定', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const pending = await pauseRequest(page, 'workspaces', 'POST')
  const { input, create, send } = await openDraft(page)
  await page.locator('.composer-ws-btn').click()
  await page.locator('.ws-popover-input').fill('新建工作区')
  await page.locator('.ws-popover-create-btn').click()
  await pending.started
  await page.locator('.composer-ws-btn').click()
  await create.click()
  await input.fill('下一份草稿')
  const done = page.waitForResponse(r => r.url().endsWith('/api/workspaces') && r.request().method() === 'POST')
  pending.resume()
  await (await done).finished()
  await expect(page.locator('.composer-ws-btn')).toContainText('绑定工作区')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.sessionCreates[0].workspace_id).toBeUndefined()
})

test('H04 建会等待期间已发现专家下架，新会话能力迟到也不能再发失效选择', async ({ page }) => {
  await page.clock.install()
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  const create = await pauseRequest(page, 'sessions', 'POST')
  const nextUi = await pauseRequest(page, 'sessions/s3/agent-ui', 'GET')
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
  await input.fill('下架时保留原稿')
  await send.click()
  await create.started
  await page.route('**/api/sessions/agent-ui', route => route.fulfill({ json: { ...ui, agents: [experts[0]] } }))
  await page.clock.fastForward(1500)
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(page.getByRole('alert')).toContainText('重新选择')
  create.resume()
  await nextUi.started
  await expect.poll(() => ctx.sockets.has('s3')).toBe(true)
  await expect(page.locator('button.loop-send')).not.toHaveAttribute('aria-label', '正在提交')
  nextUi.resume()
  await expect(page.locator('.agent-trigger')).toBeEnabled()
  expect(ctx.submits).toBe(0)
  await expect(input).toHaveValue('下架时保留原稿')
  await expect(page.getByRole('alert')).toContainText('重新选择')
  await expect(send).toBeDisabled()
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '通用助手' }).click()
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.agent_id).toBe('general')
  expect(ctx.sessionCreates).toHaveLength(1)
})

test('H04、H05 切到专家目录不同的 B 后，仍只按 A 已冻结的有效专家发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  await page.route('**/api/sessions/s2/agent-ui', route => route.fulfill({ json: { ...ui, agents: [experts[0]] } }))
  const { input, send } = await openDraft(page)
  const create = await pauseRequest(page, 'sessions', 'POST')
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
  await input.fill('A 的专家选择')
  await send.click()
  await create.started
  await page.getByText('另一个会话', { exact: true }).click()
  await expect(page.locator('.agent-trigger')).toContainText('通用助手')
  await expect(page.locator('.agent-trigger')).toBeEnabled()
  await input.fill('B 的原稿')
  create.resume()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit')).toMatchObject({
    session_id: 's3', data: { content: 'A 的专家选择', agent_id: 'testcase-agent' },
  })
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(input).toHaveValue('B 的原稿')
  await expect(input).toBeFocused()
})

test('H04 新会话订阅等待时已确认专家失效，恢复后不能按失效专家发出', async ({ page }) => {
  const ctx = await installAgentRoutes(page, true)
  await page.route('**/api/sessions/s3/agent-ui', route => route.fulfill({ json: { ...ui, agents: [experts[0]] } }))
  const { input, send } = await openDraft(page)
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
  await input.fill('保留这条消息')
  await send.click()
  await expect.poll(() => ctx.sockets.has('s3')).toBe(true)
  await expect(page.locator('.agent-trigger')).toBeEnabled()
  ctx.replay()
  await expect(page.getByRole('alert')).toContainText('重新选择')
  await expect(input).toHaveValue('保留这条消息')
  await expect(send).toBeDisabled()
  expect(ctx.submits).toBe(0)
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '通用助手' }).click()
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.agent_id).toBe('general')
  expect(ctx.sessionCreates).toHaveLength(1)
})

test('H05 服务端返回了错误归属的会话，不能将正文提交到该会话', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  await page.route('**/api/sessions', route => route.fulfill({ json: {
    id: 'foreign', owner_id: 'other', title: '错误归属', engine_version: 'agent_loop_v2',
  } }))
  await input.fill('保留原稿')
  await send.click()
  await expect(page.getByRole('alert')).toContainText('草稿已保留')
  await expect(input).toHaveValue('保留原稿')
  await expect(send).toBeEnabled()
  expect(ctx.commands.filter(c => c.session_id === 'foreign')).toEqual([])
  expect(ctx.submits).toBe(0)
})

test('H05 等待首次订阅期间会话被撤权，回到原本的会话且不会补发', async ({ page }) => {
  const ctx = await installAgentRoutes(page, true)
  const { input, send } = await openDraft(page)
  await input.fill('撤权后不发送')
  await send.click()
  await expect.poll(() => ctx.sockets.has('s3')).toBe(true)
  await page.locator('.session-title-text').filter({ hasText: '另一个会话' }).click()
  await input.fill('B 的原稿')
  ctx.sockets.get('s3').close({ code: 4404 })
  await expect(page.locator('.session-title-text').filter({ hasText: '撤权后不发送' })).toHaveCount(0)
  await expect(input).toHaveValue('B 的原稿')
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(ctx.submits).toBe(0)
})

for (const fromSession of [false, true]) {
  test('H04 首条消息冻结已选专家 · ' + (fromSession ? '已有会话点新建' : '直接进入'), async ({ page }) => {
    const ctx = await installAgentRoutes(page)
    const { input, send, create } = await openDraft(page)
    if (fromSession) {
      await page.locator('.session-title-text').filter({ hasText: '另一个会话' }).click()
      await expect.poll(() => ctx.commands.some(c => c.type === 'subscribe')).toBe(true)
      await create.click()
    }
    await page.locator('.agent-trigger').click()
    await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
    await expect(page.locator('.agent-trigger')).toContainText('测试用例设计专家')
    const session = await pauseRequest(page, 'sessions', 'POST')
    await input.fill('按所选专家发送')
    await send.click()
    await session.started
    // 即使建会期间切换到别的专家，本次已提交的快照也不能漂移。
    if (!fromSession) {
      await page.locator('.agent-trigger').click()
      await page.locator('.model-option').filter({ hasText: '通用助手' }).click()
    }
    session.resume()
    await expect.poll(() => ctx.submits).toBe(1)
    expect(ctx.commands.find(c => c.type === 'turn.submit')).toMatchObject({
      session_id: 's3', data: { agent_id: 'testcase-agent', profile_id: 'p', reasoning_effort: 'medium' },
    })
  })
}

test('H04 刷新发现所选专家不可用时保留原稿，重新选择后才按新专家发送', async ({ page }) => {
  await page.clock.install()
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
  await input.fill('不能自动换成通用助手')
  await page.route('**/api/sessions/agent-ui', route => route.fulfill({ json: { ...ui, agents: [experts[0]] } }))
  await page.clock.fastForward(31000)
  await expect(page.getByRole('alert')).toContainText('重新选择')
  await input.press('Enter')
  await expect(send).toBeDisabled()
  await expect(input).toHaveValue('不能自动换成通用助手')
  expect(ctx.sessionCreates).toHaveLength(0)
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '通用助手' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.agent_id).toBe('general')
})

test('H04 新对话未换专家也要传通用助手，迟到的能力刷新不改变已发命令', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const delayed = await pauseRequest(page, 'sessions/s3/agent-ui', 'GET')
  const { input, send } = await openDraft(page)
  await input.fill('默认专家')
  await send.click()
  await delayed.started
  await expect.poll(() => ctx.submits).toBe(1)
  delayed.resume()
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.agent_id).toBe('general')
})

test('H05 创建失败只能提示在发起草稿，切回时还可以编辑重发', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send, create } = await openDraft(page)
  await page.route('**/api/sessions', route => route.fulfill({ status: 503, json: { message: '建会服务暂不可用' } }), { times: 1 })
  const session = await pauseRequest(page, 'sessions', 'POST')
  await input.fill('保留在本地的 A')
  await send.click()
  await session.started
  await page.getByText('另一个会话', { exact: true }).click()
  await input.fill('留在会话 B')
  const failed = page.waitForResponse(r => r.url().endsWith('/api/sessions') && r.status() === 503)
  session.resume()
  await (await failed).finished()
  await expect(input).toHaveValue('留在会话 B')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await create.click()
  await page.getByRole('button', { name: '保留原稿' }).click()
  await expect(input).toHaveValue('保留在本地的 A')
  await expect(page.getByRole('alert')).toContainText('草稿已保留')
  await input.fill('再次主动发送 A')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.content).toBe('再次主动发送 A')
})

test('H05 慢建会不抢回已选会话，A 只发一次，B 的原稿和焦点不变', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const session = await pauseRequest(page, 'sessions', 'POST')
  const { input, send } = await openDraft(page)
  await input.fill('消息 A')
  await send.click()
  await session.started
  await page.locator('.session-title-text').filter({ hasText: '另一个会话' }).click()
  await input.fill('B 的未发原稿')
  session.resume()
  await expect.poll(() => ctx.submits).toBe(1)
  await expect(page.locator('.session-item.active')).toContainText('另一个会话')
  await expect(input).toHaveValue('B 的未发原稿')
  await expect(input).toBeFocused()
  expect(ctx.commands.find(c => c.type === 'turn.submit')).toMatchObject({ session_id: 's3', data: { content: '消息 A' } })
  await page.locator('.session-title-text').filter({ hasText: '消息 A' }).click()
  await expect(input).toHaveValue('')
  await page.locator('.session-title-text').filter({ hasText: '另一个会话' }).click()
  await expect(input).toHaveValue('B 的未发原稿')
  expect(ctx.submits).toBe(1)
})

test('H05 创建中再次新建不能清掉或替换待提交的原稿', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const session = await pauseRequest(page, 'sessions', 'POST')
  const { input, send, create } = await openDraft(page)
  await input.fill('保留这份稿')
  await send.click()
  await session.started
  await create.click()
  const before = await input.inputValue()
  session.resume()
  expect(before).toBe('保留这份稿')
  await expect.poll(() => ctx.submits).toBe(1)
  await expect(input).toHaveValue('')
  expect(ctx.sessionCreates).toHaveLength(1)
})

test('H05 建会响应晚于退出时，不重新订阅旧会话或代用户发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const session = await pauseRequest(page, 'sessions', 'POST')
  const { input, send } = await openDraft(page)
  await input.fill('只属于原登录身份')
  await send.click()
  await session.started
  await page.locator('.logout-btn').click()
  await page.getByRole('button', { name: '确认退出' }).click()
  await expect(page.locator('.login-submit-btn')).toBeVisible()
  const created = page.waitForResponse(r => r.url().endsWith('/api/sessions') && r.request().method() === 'POST')
  session.resume()
  await (await created).finished()
  // 给浏览器处理已结束请求的回调，再核对页面没有重新打开连接。
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  expect(ctx.commands.filter(c => c.session_id === 's3')).toEqual([])
})

test('H05 建会超时后保留内容并可重新发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  await page.route('**/api/sessions', route => route.abort('timedout'), { times: 1 })
  await input.fill('建会超时保留原稿')
  await send.click()
  await expect(page.getByRole('alert')).toContainText('草稿已保留')
  await expect(input).toHaveValue('建会超时保留原稿')
  await expect(send).toBeEnabled()
  expect(ctx.submits).toBe(0)
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('H05、H06 会话往返后重写相同文字和同 ID 附件，旧回执不能清除后来编辑的稿件', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  ctx.holdReceipt()
  // 模拟服务端对相同内容返回同一个文件 ID，客户端的本次选择仍需独立保留。
  await page.route('**/api/files', route => route.fulfill({ json: { id: 'f', filename: 'draft.txt' } }))
  const list = await pauseRequest(page, 'sessions', 'GET')
  const { input, send } = await openDraft(page)
  await list.started
  const addFile = async () => {
    await page.locator('.loop-composer input[type=file]').setInputFiles(draftFile)
    await expect(page.locator('.draft-files')).toContainText('draft.txt')
    await expect(page.locator('.attachment-uploading')).toHaveCount(0)
  }
  await input.fill('同样的消息')
  await addFile()
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  list.resume()
  const other = page.getByText('另一个会话', { exact: true })
  await other.click()
  await input.fill('会话 B 保留')
  await page.locator('.session-title-text').filter({ hasText: '同样的消息' }).click()
  await expect(input).toHaveValue('同样的消息')
  await input.clear()
  await input.fill('同样的消息')
  await page.getByRole('button', { name: '移除附件' }).click()
  await addFile()
  const sent = ctx.commands.find(command => command.type === 'turn.submit')
  ctx.sockets.get('s3').send(JSON.stringify({ protocol_version: 2, type: 'command.accepted',
    session_id: 's3', durability: 'control', request_id: sent.request_id, data: { accepted: true }, correlation: {} }))
  await expect(page.locator('.draft-note')).toHaveCount(0)
  expect(await input.inputValue()).toBe('同样的消息')
  await expect(page.locator('.draft-files')).toContainText('draft.txt')
  await other.click()
  await expect(input).toHaveValue('会话 B 保留')
  expect(ctx.submits).toBe(1)
})

test('H06 超长消息本地保留且不取票、不建会，改短后可发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  for (const text of ['📝'.repeat(20000), 'a'.repeat(60001)]) {
    await input.fill(text)
    await send.click()
    await expect(page.getByRole('alert')).toContainText(/过长|超出/, { timeout: 3000 })
    expect(await input.inputValue()).toBe(text)
    await expect(send).toBeEnabled()
    expect(ctx.sessionCreates).toHaveLength(0)
    expect(ctx.requests).not.toContain('/api/auth/ws-ticket')
    expect(ctx.submits).toBe(0)
  }
  await input.fill('改短后主动发送')
  await input.press('Enter')
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.sessionCreates).toHaveLength(1)
})

test('H06 真实会话标识与附件把完整命令推到字节边界，精确拦截后仍能原会话发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  ctx.holdReceipt()
  const { input, send } = await openDraft(page)
  await page.locator('.loop-composer input[type=file]').setInputFiles(draftFile)
  await expect.poll(() => ctx.uploading).toBe(true)
  ctx.release()
  await expect(page.locator('.attachment-uploading')).toHaveCount(0)
  // 建会后 s3 比空标识多 2 字节。使用与浏览器相同长度的 UUID，另以实际发出的命令复核。
  const id = '00000000-0000-4000-8000-000000000000'
  const stub = { protocol_version: 2, type: 'turn.submit', session_id: 's3', request_id: id, data: {
    client_message_id: id, content: '📝\n"\\' + '测'.repeat(21000), attachment_refs: ['f'],
    profile_id: 'p', reasoning_effort: 'medium', agent_id: 'general',
  } }
  const base = Buffer.byteLength(JSON.stringify(stub))
  const text = (bytes: number) => stub.data.content + 'a'.repeat(bytes - base)
  await input.fill(text(65537))
  await send.click()
  await expect(page.getByRole('alert')).toContainText('拆分')
  await expect(page.getByRole('button', { name: '使用原请求 ID 重发' })).toHaveCount(0)
  expect(await input.inputValue()).toBe(text(65537))
  expect(ctx.submits).toBe(0)
  for (const bytes of [65535, 65536]) {
    await input.fill(text(bytes))
    await send.click()
    await expect.poll(() => ctx.submits).toBe(bytes - 65534)
    const cmd = ctx.commands.filter(item => item.type === 'turn.submit').at(-1)
    expect(Buffer.byteLength(JSON.stringify(cmd))).toBe(bytes)
    expect(cmd.data.attachment_refs).toEqual(['f'])
    const reject = (request_id: string) => ctx.sockets.get('s3').send(JSON.stringify({
      protocol_version: 2, type: 'command.rejected', durability: 'control', session_id: 's3',
      request_id, correlation: {}, data: { message: '本轮被拒绝' },
    }))
    reject('other-command')
    await expect(send).toBeDisabled()
    reject(cmd.request_id)
    await expect(page.getByRole('alert')).toContainText('本轮被拒绝')
    await expect(send).toBeEnabled()
    expect(await input.inputValue()).toBe(text(bytes))
    await expect(page.locator('.draft-files')).toContainText('draft.txt')
  }
  expect(ctx.sessionCreates).toHaveLength(1)
  const submits = ctx.commands.filter(item => item.type === 'turn.submit')
  expect(submits[1].request_id).not.toBe(submits[0].request_id)
})

test('H06 断线后等待回放，不自动发送，持久消息回显结算旧请求并保留下一轮输入', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  ctx.holdReceipt()
  const { input, send } = await openDraft(page)
  await input.fill('等待回执')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  const first = ctx.commands.find(item => item.type === 'turn.submit')
  await input.fill('后写的消息')
  ctx.sockets.get('s3').close({ code: 1012 })
  await expect(page.getByText(/提交结果待核对/)).toBeVisible()
  await expect.poll(() => ctx.commands.filter(item => item.type === 'subscribe').length).toBe(2)
  await expect(page.getByRole('button', { name: '使用原请求 ID 重发' })).toBeEnabled()
  await expect(send).toBeDisabled()
  ctx.sockets.get('s3').send(JSON.stringify({ protocol_version: 2, type: 'user.message', session_id: 's3',
    durability: 'persistent', cursor: 1, correlation: { turn: 1, turn_id: 's3:1' }, data: first.data }))
  await expect(page.getByRole('button', { name: '使用原请求 ID 重发' })).toHaveCount(0)
  await expect(input).toHaveValue('后写的消息')
  await expect(send).toBeEnabled()
  expect(ctx.submits).toBe(1)
})

test('H06 回执长时间无响应后可核对，重试按钮不会抢在原命令发出之前或连点重复提交', async ({ page }) => {
  await page.clock.install()
  const ctx = await installAgentRoutes(page, true)
  ctx.holdReceipt()
  const { input, send } = await openDraft(page)
  await input.fill('保留冻结请求')
  await send.click()
  await expect.poll(() => ctx.sockets.has('s3')).toBe(true)
  const retry = page.getByRole('button', { name: '使用原请求 ID 重发' })
  await expect(retry).not.toBeEnabled()
  ctx.replay()
  await expect.poll(() => ctx.submits).toBe(1)
  await expect(retry).not.toBeEnabled()
  await page.clock.fastForward(16000)
  await expect(page.getByText(/提交结果待核对/)).toBeVisible()
  await retry.click()
  await expect.poll(() => ctx.submits).toBe(2)
  await expect(retry).not.toBeEnabled()
  await input.press('Enter')
  expect(ctx.submits).toBe(2)
})

test('H06 确认卡无关联拒绝不会解锁另一个决定，明确重试后持久终态准确结算', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  await input.fill('待确认的超长用例任务')
  await send.click()
  const card = page.locator('[data-task-tool="task.create"]')
  await card.getByRole('button', { name: '拒绝' }).click()
  const responses = () => ctx.commands.filter(c => c.type === 'task_confirmation.respond')
  await expect.poll(responses).toHaveLength(1)
  const socket = ctx.sockets.get('s3')
  socket.send(JSON.stringify({ type: 'command.rejected', protocol_version: 2, durability: 'control',
    data: { message: '无关联' }, correlation: {} }))
  await expect(page.getByText(/提交结果待核对/)).toBeVisible()
  await expect(card.getByRole('button', { name: '确认执行' })).toBeDisabled()
  await input.fill('仍保留下一轮')
  await page.getByRole('button', { name: '使用原请求 ID 重发' }).click()
  await expect.poll(responses).toHaveLength(2)
  expect(responses()[1]).toEqual(responses()[0])
  // 已收到 user.message、turn.start、三条模型事实、工具调用与分发、任务确认请求。
  socket.send(JSON.stringify({ type: 'task_confirmation.resolved', protocol_version: 2, durability: 'persistent',
    session_id: 's3', cursor: 9, data: { interaction_id: 'confirm-1', decision: 'reject' },
    correlation: { turn: 1, turn_id: 's3:1', step: 1, attempt_id: 'a', call_id: 'task-create' } }))
  await expect(page.locator('.draft-note')).toHaveCount(0)
  await expect(input).toHaveValue('仍保留下一轮')
  expect(ctx.submits).toBe(1)
})

test('H06 确定未写入的订阅超时，编辑后改用新消息，不补发旧消息', async ({ page }) => {
  await page.clock.install()
  const ctx = await installAgentRoutes(page, true)
  const { input, send } = await openDraft(page)
  await input.fill('首次订阅超时')
  await send.click()
  await expect.poll(() => ctx.sockets.has('s3')).toBe(true)
  await page.clock.fastForward(16000)
  await expect(page.getByRole('alert')).toContainText('草稿已保留')
  await input.fill('重新编辑')
  ctx.replay()
  await expect(send).toBeEnabled()
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.content).toBe('重新编辑')
  await expect(input).toHaveValue('')
})

test('H06 附件超过服务端上限时保留原稿，手动移除后可发送', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  const { input, send } = await openDraft(page)
  let uploads = 0
  await page.route('**/api/files', route => route.fulfill({ json: { id: 'file-' + ++uploads } }))
  await input.fill('保留全部附件')
  await page.locator('.loop-composer input[type=file]').setInputFiles(
    Array.from({ length: 33 }, (_, i) => ({ ...draftFile, name: 'upload-' + i + '.txt' })),
  )
  await expect.poll(() => uploads).toBe(33)
  await expect(send).toBeEnabled()
  await send.click()
  await expect(page.getByRole('alert')).toContainText('32')
  await expect(input).toHaveValue('保留全部附件')
  expect(ctx.sessionCreates).toHaveLength(0)
  expect(ctx.submits).toBe(0)
  await page.getByRole('button', { name: '移除附件' }).last().click()
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  expect(ctx.commands.find(c => c.type === 'turn.submit').data.attachment_refs).toHaveLength(32)
})

test('H06 无关联拒绝保留冻结请求，换专家和编辑正文后只允许显式原样重试', async ({ page }) => {
  const ctx = await installAgentRoutes(page)
  ctx.holdReceipt()
  const { input, send } = await openDraft(page)
  await input.fill('原消息')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(1)
  const first = ctx.commands.find(c => c.type === 'turn.submit')
  const socket = ctx.sockets.get(first.session_id)
  const control = (type: string, data: Record<string, unknown>, request_id?: string) =>
    socket.send(JSON.stringify({ protocol_version: 2, type, durability: 'control', session_id: first.session_id, request_id, data, correlation: {} }))
  control('command.rejected', { code: 'VALIDATION', message: '命令格式无效' })
  await expect(page.getByText(/提交结果待核对/).first()).toBeVisible({ timeout: 3000 })
  await expect(input).toHaveValue('原消息')
  await expect(page.getByRole('button', { name: '正在提交' })).toHaveCount(0)
  await page.locator('.agent-trigger').click()
  await page.locator('.model-option').filter({ hasText: '测试用例设计专家' }).click()
  await input.fill('下一份原稿')
  await input.press('Enter')
  await expect(send).toBeDisabled()
  expect(ctx.submits).toBe(1)
  await page.getByRole('button', { name: '使用原请求 ID 重发' }).click()
  await expect.poll(() => ctx.submits).toBe(2)
  expect(ctx.commands.filter(c => c.type === 'turn.submit')[1]).toEqual(first)
  control('command.accepted', { accepted: true }, first.request_id)
  await expect(send).toBeEnabled()
  await expect(input).toHaveValue('下一份原稿')
  await send.click()
  await expect.poll(() => ctx.submits).toBe(3)
  const next = ctx.commands.filter(c => c.type === 'turn.submit')[2]
  expect(next.request_id).not.toBe(first.request_id)
  expect(next.data).toMatchObject({ agent_id: 'testcase-agent', content: '下一份原稿' })
})
