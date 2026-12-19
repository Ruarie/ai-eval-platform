import test from 'node:test'
import assert from 'node:assert/strict'
import { AgentLoopWebSocket, createRequestId } from '../src/api/agentLoopWs.ts'
import { createLoopState } from '../src/agent/loop/reducer.ts'
import { createLoopStore } from '../src/agent/loop/store.ts'

globalThis.location = { protocol:'http:',host:'localhost' }
/** 可控 socket 模拟网络事件，不模拟业务副作用。 */
class Socket {
  readyState=1; sent=[]
  send(value){this.sent.push(JSON.parse(value))}
  close(){this.readyState=3}
  frame(type,data={},extra={}) { this.onmessage({data:JSON.stringify({protocol_version:2,type,data,durability:'control',correlation:{},ts:'2026-09-09T00:00:00Z',...extra})}) }
}
/** 传输与 Store 一起运行，覆盖关闭通知尚未到达而 socket 已不可写的瞬间。 */
async function connectedStore(t) {
  const socket = new Socket()
  const store = createLoopStore(() => {}, (id, options) => new AgentLoopWebSocket(id, {
    ...options, ticket: async () => 'ticket', socket: () => socket,
  }))
  t.after(() => store.close())
  const client = store.open('s')
  await Promise.resolve()
  store.sessions.s.ready = true
  const draft = store.draft('s')
  draft.content = '原稿'
  const command = client.command('turn.submit', { client_message_id: 'm', content: draft.content, attachment_refs: [] })
  return { store, draft, socket, command, client }
}

test('H06 写入前连接已关闭，允许修改后主动发送，不把未发原稿锁成待核对', async t => {
  const { store, draft, socket, command, client } = await connectedStore(t)
  draft.submitting = true
  draft.unsent = command
  socket.readyState = 2
  assert.equal(store.send('s', command), false)
  assert.equal(draft.submitting, false)
  assert.equal(draft.pending, undefined)
  assert.equal(draft.unsent?.request_id, command.request_id)
  assert.equal(draft.content, '原稿')
  assert.equal(socket.sent.length, 0)
  draft.content = '改短'
  socket.readyState = 1
  const revised = client.command('turn.submit', { client_message_id: 'm2', content: draft.content, attachment_refs: [] })
  assert.equal(store.send('s', revised), true)
  assert.deepEqual(socket.sent, [revised])
  assert.equal(draft.unsent, undefined)
})

test('H06 传输拦下超限命令时保留全文，不生成重试或未决提交', async t => {
  const { store, draft, socket, command } = await connectedStore(t)
  draft.content = command.data.content = '测'.repeat(22000)
  draft.submitting = true
  draft.unsent = command
  assert.equal(store.send('s', command), false)
  assert.equal(socket.sent.length, 0)
  assert.equal(draft.submitting, false)
  assert.equal(draft.pending, undefined)
  assert.equal(draft.unsent, undefined)
  assert.equal(draft.content, command.data.content)
  assert.match(draft.sendError, /过长/)
})

test('H06 写入时才发生异常，之后即使重试未写入，也不能把首次结果当成未发', async t => {
  const { store, draft, socket, command } = await connectedStore(t)
  socket.send = () => { throw new Error('网络关闭') }
  assert.equal(store.send('s', command), false)
  assert.equal(draft.submitting, false)
  assert.equal(draft.pending?.request_id, command.request_id)
  assert.equal(store.send('s', draft.pending), false)
  assert.equal(draft.pending?.request_id, command.request_id)
  assert.equal(draft.unsent, undefined)
  assert.equal(draft.content, '原稿')
})

test('H06 交互尚未写入时释放当前按钮，不清除其他交互', async t => {
  const { store, draft, socket, client } = await connectedStore(t)
  socket.readyState = 2
  store.sessions.s.interactions = { i: { submitting: true }, j: { submitting: true } }
  draft.pendingInteraction = 'i'
  assert.equal(store.send('s', client.command('approval.respond', { interaction_id: 'i' })), false)
  assert.equal(draft.pendingInteraction, undefined)
  assert.equal(draft.pending, undefined)
  assert.equal(store.sessions.s.interactions.i.submitting, false)
  assert.equal(store.sessions.s.interactions.j.submitting, true)
  assert.equal(socket.sent.length, 0)
})

test('H06 以完整 JSON 的 UTF-8 字节数为界，超限不发、不触发重连', async () => {
  const state = createLoopState('s'), socket = new Socket()
  const client = new AgentLoopWebSocket('s', {ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect()
    state.ready = true
    for (const size of [65535, 65536, 65537]) {
      const cmd = client.command('turn.submit', {
        client_message_id: createRequestId(), agent_id: 'testcase-agent', attachment_refs: ['f'],
        content: '📝\n"\\' + '测'.repeat(19000),
      })
      cmd.data.content += 'a'.repeat(size - Buffer.byteLength(JSON.stringify(cmd)))
      assert.equal(Buffer.byteLength(JSON.stringify(cmd)), size)
      assert.equal(client.send(cmd), size <= 65536, String(size))
    }
    assert.equal(socket.sent.length, 2)
    assert.equal(state.ready, true)
    assert.equal(socket.readyState, 1)
  } finally { client.close() }
})

test('H06 普通消息按六万个码点和实际帧字节分别校验，其他命令也不写入非法大帧', async () => {
  const state = createLoopState('s'), socket = new Socket()
  const client = new AgentLoopWebSocket('s', {ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect()
    state.ready = true
    const submit = content => client.send(client.command('turn.submit', { client_message_id: 'm', content }))
    assert.equal(submit('a'.repeat(59999) + '📝'), true)
    assert.equal(submit('a'.repeat(60001)), false)
    assert.equal(submit('\n'.repeat(33000)), false)
    assert.equal(client.send(client.command('turn.submit', { content: '附件', attachment_refs: Array(33).fill('f') })), false)
    assert.equal(client.send(client.command('question.respond', { answers: [{ question_id: 'n', answer: 'a'.repeat(16001) }] })), false)
    assert.equal(client.send(client.command('question.respond', { answers: ['测'.repeat(23000)] })), false)
    assert.equal(socket.sent.length, 1)
    assert.equal(state.ready, true)
  } finally { client.close() }
})

test('socket 写入时断线保留冻结请求，不伪造发送成功', async () => {
  const state = createLoopState('s'), socket = new Socket()
  const client = new AgentLoopWebSocket('s', {ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect(); state.ready = true
    socket.send = () => { throw new Error('连接关闭') }
    const command = client.command('turn.submit', {content:'保留此消息'})
    assert.equal(client.send(command), false)
    assert.equal(state.ready, false)
    assert.equal(state.connection, 'reconnecting')
    assert.equal(command.data.content, '保留此消息')
  } finally { client.close() }
})

test('AgentLoop 使用 v2 WebSocket 路径，短票只出现在握手查询参数', async () => {
  const state = createLoopState('s'), socket = new Socket()
  let requestUrl = ''
  const client = new AgentLoopWebSocket('s', {
    ticket: async () => 'ticket', state: () => state, replace: () => {},
    socket: url => { requestUrl = url; return socket },
  })
  try {
    await client.connect()
    // 网络面板应在“WS”过滤器显示此握手；之后的 subscribe 与 turn.submit 是 Messages 帧。
    assert.equal(requestUrl, 'ws://localhost/ws/agent/v2?ticket=ticket')
  } finally { client.close() }
})

test('HTTP 环境缺少 randomUUID 时，仍可生成服务端接受的 UUID 请求标识', () => {
  const requestId = createRequestId({ getRandomValues: values => {
    values.set(Uint8Array.from({ length: 16 }, (_, index) => index)); return values
  } })
  assert.equal(requestId, '00010203-0405-4607-8809-0a0b0c0d0e0f')
  assert.match(requestId, /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/)
})
test('首次协商、缺口原连接恢复，快照在 H 后继续',async()=>{
  let state=createLoopState('s');const socket=new Socket()
  const client=new AgentLoopWebSocket('s',{ticket:async()=>'ticket',state:()=>state,replace:value=>state=value,socket:()=>socket})
  try {
    await client.connect();socket.frame('hello');socket.frame('capabilities',{stream_schema_version:'agent-loop-stream.v2.2'})
    assert.equal(socket.sent[0].data.after_cursor,0)
    const clientId = socket.sent[0].data.client_id
    assert.equal(typeof clientId,'string')
    socket.frame('replay.completed',{cursor:0},{session_id:'s'});assert.equal(state.ready,true)
    socket.frame('user.message',{content:'missed first'},{session_id:'s',durability:'persistent',cursor:2})
    assert.equal(state.cursor,0);assert.equal(socket.sent.at(-1).type,'subscribe')
    assert.ok(!socket.sent.some(c=>c.type==='unsubscribe'))
    state.controlled = true
    socket.frame('resync.required',{cursor:2,snapshot:{timeline:[],controller:{active:false,owned_by_actor:false}}}, {session_id:'s'})
    assert.equal(state.cursor,2);assert.equal(socket.sent.at(-1).data.after_cursor,2)
    assert.equal(socket.sent.at(-1).data.client_id,clientId)
    assert.equal(state.controlled,false)
  } finally { client.close() }
})
test('同一冻结命令重复发送保持 ID 和负载，错误版本关闭',async()=>{
  const state=createLoopState('s'),socket=new Socket()
  const client=new AgentLoopWebSocket('s',{ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect();state.ready=true
    const cmd=client.command('turn.submit',{content:'hi',client_message_id:'m',attachment_refs:[],reasoning_effort:'off'})
    client.send(cmd);client.send(cmd);assert.deepEqual(socket.sent[0],socket.sent[1])
    socket.frame('capabilities',{stream_schema_version:'unknown'});assert.equal(socket.readyState,3);assert.match(state.error,/协议/)
  } finally { client.close() }
})

test('旧 v2.1 服务端协商时不发送新增 client_id', async () => {
  const state=createLoopState('s'),socket=new Socket()
  const client=new AgentLoopWebSocket('s',{ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect();socket.frame('capabilities',{stream_schema_version:'agent-loop-stream.v2.1'})
    assert.deepEqual(socket.sent[0].data,{after_cursor:0})
  } finally { client.close() }
})

test('v2.3 协商保留稳定客户端身份并消费摘要计量持久帧', async () => {
  const state=createLoopState('s'),socket=new Socket()
  const client=new AgentLoopWebSocket('s',{ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket})
  try {
    await client.connect();socket.frame('capabilities',{stream_schema_version:'agent-loop-stream.v2.3'})
    assert.equal(typeof socket.sent[0].data.client_id, 'string')
    socket.frame('context.usage', { usage: { prompt_tokens: 1000, completion_tokens: 30 } }, {
      session_id: 's', durability: 'persistent', cursor: 1, correlation: { turn: 1, source_seq: 4 },
    })
    socket.frame('replay.completed', { cursor: 1 }, { session_id: 's' })
    assert.equal(state.ready, true)
    assert.equal(state.cursor, 1)
    assert.equal(Object.keys(state.summaryUsage).length, 1)
    assert.equal(Object.keys(state.attempts).length, 0)
    assert.equal(state.error, '')
  } finally { client.close() }
})

test('轨迹退订丢弃在途帧，重连按轨迹序号恢复且不自动重试拒绝的订阅', async () => {
  const state = createLoopState('s'), socket = new Socket(), frames = []
  const client = new AgentLoopWebSocket('s', {ticket:async()=>'ticket',state:()=>state,replace:()=>{},socket:()=>socket,onFrame:frame=>frames.push(frame)})
  try {
    await client.connect(); state.ready = true
    client.trace(true, -1)
    socket.frame('trace.event', {event:{seq:0}})
    client.trace(false)
    socket.frame('trace.event', {event:{seq:1}})
    socket.frame('schema.catalog', {etag:'late'})
    assert.equal(frames.length, 1)
    client.trace(true, 0)
    socket.frame('trace.event', {event:{seq:1}})
    socket.frame('replay.completed', {cursor:0})
    assert.equal(socket.sent.at(-1).data.after_seq, 1)
    const request = socket.sent.at(-1)
    socket.frame('command.rejected', {code:'UNAUTHORIZED'}, {request_id:request.request_id})
    const count = socket.sent.length
    socket.frame('replay.completed', {cursor:0})
    assert.equal(socket.sent.length, count)
  } finally { client.close() }
})
