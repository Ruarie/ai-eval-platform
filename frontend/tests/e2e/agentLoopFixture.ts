import type { Page, Route } from '@playwright/test'

const deepseekProfile = { id:'p',name:'DeepSeek 协议档',version:'v1',model:'deepseek-chat',protocol:'openai_chat',allowed_efforts:['off','low','medium','high','max'],default_effort:'medium' }
const compatibleProfile = { id:'p2',name:'兼容协议档',version:'v2',model:'qwen-plus',protocol:'openai_chat',allowed_efforts:['off','low','high'],default_effort:'high' }
// 与服务器实际型号/协议相同的能力夹具，验证滑动值进入 WS；真实供应商另行验收。
export const serverProfiles = [
  { id:'p3',name:'MaaS DeepSeek',version:'v3',model:'deepseek-v4-flash-0731',protocol:'anthropic_messages',allowed_efforts:['off','high','max'],default_effort:'off' },
  { id:'p4',name:'MaaS Qwen',version:'v3',model:'qwen3.6-flash',protocol:'anthropic_messages',allowed_efforts:['off','low','medium','high','xhigh','max'],default_effort:'off' },
  { id:'p5',name:'NIM StepFun',version:'v3',model:'stepfun-ai/step-3.7-flash',protocol:'openai_chat',allowed_efforts:['off'],default_effort:'off' },
]
// 专家目录夹具：与后端 /agent-ui 的 agents 投影同形（只含展示字段，不含提示词与工具视野）。
export const experts = [
  { id:'general',name:'通用助手',description:'平台默认助手：对话、工作区文件、评测任务入队与查询。',badge:'通用',default:true },
  { id:'testcase-agent',name:'测试用例设计专家',description:'从需求文档生成测试用例：需求解析 → 功能点/测试点拆分 → 六类用例 → CSV 交付。',badge:'用例设计',default:false },
]
export const ui = { version:1,enabled:true,profile:deepseekProfile,profiles:[deepseekProfile,compatibleProfile,...serverProfiles],agent:'general',agents:experts,allowed_efforts:deepseekProfile.allowed_efforts,default_effort:deepseekProfile.default_effort,permissions:{write:true,trace:true,reasoning:true,interactions:true,settings:true},controller:{active:false,owned_by_actor:false},attachments:{upload_suffixes:['.txt'],inline_suffixes:['.txt'],image_suffixes:[],max_bytes:20971520,max_image_bytes:4194304,content_required:true} }

/** 真实页面与 WebSocket transport 使用协议夹具；不把夹具当供应商/沙箱闭环。 */
export async function installAgentRoutes(page: Page, holdNewReplay = false, attachmentFixture = false) {
  // 契约回归使用系统字体，避免第三方字体 CDN 可达性影响页面就绪判定。
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({contentType:'text/css',body:''}))
  page.on('pageerror', error => console.log('页面异常：', error.message))
  page.on('console', message => { if (message.type() === 'error') console.log('浏览器错误：', message.text()) })
  const commands: any[] = [], sessionCreates: Record<string, unknown>[] = [], sockets = new Map<string, any>(), closed: string[] = []
  const requests: string[] = []
  const tierPayloads: { sessionId: string; permission_tier: unknown }[] = []
  // 附件夹具默认关闭：仅 frontend-8 回归启用时统计 /api/files/:id 元数据读取次数。
  const fileRequests: Record<string, number> = {}
  let broadcastPersistent: ((type: string, data: Record<string, unknown>, correlation: Record<string, unknown>) => void) | undefined
  let cursor=0, submit=0
  let releaseUpload: (()=>void) | undefined
  let releaseReplay: (()=>void) | undefined
  let holdReplay = false
  let holdReceipt = false
  let holdTier = false
  let heldTier: { route: Route; sessionId: string; permissionTier: unknown } | null = null
  await page.route('**/api/**', async route => {
    const path=new URL(route.request().url()).pathname
    if (!path.startsWith('/api/')) { await route.continue(); return }
    requests.push(path)
    let body: any={}
    if(path==='/api/auth/me') body={id:'u',username:'tester',role:'admin',must_change_password:false}
    else if(path==='/api/auth/ws-ticket') body={ticket:'ticket',expires_in:300}
    else if(path==='/api/sessions' && route.request().method()==='GET') body=[{id:'s',title:'联调会话',owner_id:'u',visibility:'private',can_manage:true,can_delete:true,engine_version:'agent_loop_v2',workspace_id:'ws-default',workspace_name:'默认工作区',created_at:'2026-09-09T00:00:00Z'},{id:'s2',title:'另一个会话',owner_id:'u',visibility:'private',can_manage:true,can_delete:true,engine_version:'agent_loop_v2',workspace_id:'ws-default',workspace_name:'默认工作区',created_at:'2026-09-09T00:00:00Z'},{id:'legacy',title:'历史旧会话',owner_id:'u',visibility:'private',can_manage:true,can_delete:true,engine_version:'legacy',created_at:'2026-09-09T00:00:00Z'}]
    else if(path==='/api/sessions' && route.request().method()==='POST') { const payload=route.request().postDataJSON() as Record<string, unknown>;sessionCreates.push(payload);body={id:'s3',title:payload.title || '新会话',owner_id:'u',visibility:'private',can_manage:true,can_delete:true,engine_version:'agent_loop_v2',workspace_id:payload.workspace_id,created_at:'2026-09-09T00:00:00Z'} }
    else if(path.endsWith('/agent-ui')) body=ui
    else if(path==='/api/profiles') body=[{id:'p',name:'测试模型',model:'deepseek-chat',usages:['agent'],protocol:'openai_chat'}]
    else if(path==='/api/admin/settings') body={agent_profile_id:'p'}
    else if(['/api/datasets','/api/kb','/api/tasks'].includes(path)) body=[]
    else if(path==='/api/workspaces' && route.request().method()==='GET') body={items:[{id:'ws-default',name:'默认工作区',deleted:false}],total:1}
    else if(path==='/api/workspaces' && route.request().method()==='POST') body={id:'ws-new',name:'新建工作区',deleted:false}
    else if(path==='/api/files' && route.request().method()==='POST') { await new Promise<void>(resolve=>{releaseUpload=resolve});body={id:'f',filename:'draft.txt',size:5,content_type:'text/plain'} }
    else if(attachmentFixture && /^\/api\/files\/[^/]+$/.test(path) && route.request().method()==='GET') {
      const fileId=decodeURIComponent(path.slice('/api/files/'.length))
      fileRequests[fileId]=(fileRequests[fileId] || 0)+1
      if(fileId==='missing-file') { await route.fulfill({status:404,json:{code:'NOT_FOUND',message:'文件不存在'}}); return }
      body={id:fileId,filename:`${fileId}.txt`,size:5,content_type:'text/plain'}
    }
    else if(/^\/api\/sessions\/[^/]+\/permission-tier$/.test(path) && route.request().method()==='PUT') {
      const sessionId=path.split('/')[3]
      const permissionTier=route.request().postDataJSON().permission_tier
      tierPayloads.push({sessionId,permission_tier:permissionTier})
      if(holdTier) { holdTier=false; heldTier={route,sessionId,permissionTier}; return }
      body={id:sessionId,permission_tier:permissionTier}
    }
    await route.fulfill({json:body})
  })
  await page.routeWebSocket('**/ws/agent/v2?*', socket => {
    let socketSession = ''
    socket.onClose(() => { closed.push(socketSession) })
    const send=(type:string,data:any={},correlation:any={},persistent=false,sid='s')=>socket.send(JSON.stringify({protocol_version:2,type,durability:persistent?'persistent':'control',...(persistent?{cursor:++cursor}:{}),session_id:sid,ts:'2026-09-09T00:00:00Z',correlation,data}))
    socket.send(JSON.stringify({protocol_version:2,type:'hello',durability:'control',data:{protocol_version:2},correlation:{}}))
    socket.send(JSON.stringify({protocol_version:2,type:'capabilities',durability:'control',data:{stream_schema_version:'agent-loop-stream.v2.2'},correlation:{}}))
    socket.onMessage(raw=>{
      const cmd=JSON.parse(String(raw));commands.push(cmd);sockets.set(cmd.session_id,socket)
      socketSession = cmd.session_id
      const sid=cmd.session_id, c={turn:1,turn_id:`${sid}:1`,step:1,attempt_id:'a',call_id:'c'}
      if(cmd.type==='ping') send('pong',cmd.data,{},false,sid)
      if(cmd.type==='subscribe') {
        // 附件夹具复用内部游标推进器注入持久帧，避免手工游标与后续发送冲突。
        if(attachmentFixture && cmd.session_id==='s') broadcastPersistent=(type,data,correlation)=>send(type,data,correlation,true,'s')
        send('subscribed',{cursor:cmd.session_id==='s'?cursor:0},{},false,cmd.session_id)
        const replay=()=>send('replay.completed',{cursor:cmd.session_id==='s'?cursor:0},{},false,cmd.session_id)
        if(holdReplay || holdNewReplay && cmd.session_id==='s3') releaseReplay=replay
        else replay()
      }
      if(cmd.type==='turn.submit') {
        submit++
        if (holdReceipt) return
        send('user.message',{content:cmd.data.content,client_message_id:cmd.data.client_message_id},{turn:1,turn_id:`${sid}:1`},true,sid)
        send('turn.start',{},c,true,sid)
        socket.send(JSON.stringify({protocol_version:2,type:'command.accepted',durability:'control',session_id:sid,request_id:cmd.request_id,data:{accepted:true},correlation:c}))
        send('assistant.start',{request_summary:{model:'deepseek-chat',reasoning_effort:cmd.data.reasoning_effort,profile_version:'v1'}},c,true,sid)
        // 第一步明确携带工具调用身份，是 ReAct 执行过程而不是可操作的本轮总结。
        const isTaskFixture = ['创建评测任务', '创建用例任务', '确认后的用例任务', '带范围的用例任务', '待确认的超长用例任务'].includes(cmd.data.content)
        const processTool = isTaskFixture ? 'platform.tasks.task.create' : 'read'
        const processCallId = isTaskFixture ? 'task-create' : 'c'
        send('assistant.message',{content:'准备读取文件',reasoning_preview:'检查工作区',tool_calls:[{id:processCallId,name:processTool}],usage:{prompt_tokens:1500,completion_tokens:320,total_tokens:1820,cache_read_input_tokens:600},latency_ms:800},c,true,sid)
        send('assistant.end',{outcome:'committed'},c,true,sid)
        if (isTaskFixture) {
          // 夹具直接采用后端允许的 MCP 全名，验证前端不依赖某一种模型 wire 名。
          const taskCorrelation = {turn:1,turn_id:`${sid}:1`,step:1,attempt_id:'a',call_id:'task-create'}
          send('tool.call',{name:'platform.tasks.task.create',display:{version:1,registry_name:'task.create',wire_name:'platform.tasks.task.create',arguments_preview:'{"kind":"benchmark"}'}},taskCorrelation,true,sid)
          send('tool.dispatch',{name:'platform.tasks.task.create',registry_name:'task.create',wire_name:'platform.tasks.task.create'},taskCorrelation,true,sid)
          const taskKind = cmd.data.content === '创建评测任务' ? 'benchmark' : 'testcase'
          if (taskKind === 'testcase') {
            send('task_confirmation.requested',{
              interaction_id:'confirm-1',nonce:'confirm-once',spec_hash:'frozen-spec',expires_at:Date.now()/1000+300,
              display:{kind:'testcase',generation_model:'hy4',spec:{max_count:80,case_source:{text_chars:21800}}},
            },taskCorrelation,true,sid)
            if (cmd.data.content === '待确认的超长用例任务') return
            send('task_confirmation.resolved',{interaction_id:'confirm-1',decision:'confirm'},taskCorrelation,true,sid)
          }
          send('tool.result',{name:'platform.tasks.task.create',status:'succeeded',display:{version:1,registry_name:'task.create',wire_name:'platform.tasks.task.create',format:'json',result_preview:JSON.stringify({task_id:'task-1',kind:taskKind,status:'queued'})}},taskCorrelation,true,sid)
          send('task.queued',{status:'queued'}, {task_id:'task-1'},true,sid)
          send('task.progress',{status:'running',progress:{percent:42,message:'正在执行第 42 项'}}, {task_id:'task-1'},true,sid)
          if (taskKind === 'testcase') {
            const progressData: Record<string, unknown> = {status:'awaiting_case_confirm',progress:{percent:100,message:'用例已生成，等待确认入库'}}
            if (cmd.data.content === '带范围的用例任务') progressData.display = {generation_scope:{
              source_truncated:true,
              batches:[
                {status:'completed', candidate_count:40, title:'敏感段落'},
                {status:'failed', candidate_count:0, source_text:'未处理的秘密段落'},
              ],
            }}
            send('task.progress', progressData, {task_id:'task-1'},true,sid)
          }
          if (cmd.data.content === '确认后的用例任务') send('task.end',{status:'succeeded'}, {task_id:'task-1'},true,sid)
          send('turn.end',{reason:'completed'},c,true,sid)
        } else {
          send('tool.call',{name:'read',display:{version:1,target:'test.txt',arguments_preview:'{"path":"test.txt"}'}},c,true,sid)
          if (cmd.data.content === '补充执行信息') {
            send('question.requested',{interaction_id:'question-i',nonce:'question-nonce-memory-only',expires_at:Date.now()/1000+300,questions:[
              {id:'mode',question:'选择评测方式',type:'radio',required:true,options:[{label:'标准评测',description:'使用默认基准配置'},{label:'快速验证',description:'使用最小样本验证'}]},
              {id:'sources',question:'选择资料来源',type:'checkbox',required:true,options:[{label:'本地检索'},{label:'联网检索'}]},
              {id:'note',question:'补充执行说明',type:'text',required:true},
            ]},c,true,sid)
          } else send('approval.requested',{interaction_id:'i',nonce:'nonce-memory-only',expires_at:Date.now()/1000+300,name:'read'},c,true,sid)
        }
      }
      if(cmd.type==='approval.respond') {
        send('approval.resolved',{interaction_id:'i',decision:cmd.data.decision},c,true,sid)
        send('tool.result',{name:'read',status:cmd.data.decision==='deny'?'denied':'succeeded',display:{version:1,result_preview:'实际输出夹具'}},c,true,sid)
        // 工具结算后第二次模型输出才是总结；未返回 usage 时聚合指标保持第一步的真实字段。
        const summaryCorrelation = {...c,step:2,attempt_id:'a2'}
        send('assistant.start',{request_summary:{model:'deepseek-chat',reasoning_effort:'high',profile_version:'v1'}},summaryCorrelation,true,sid)
        send('assistant.message',{content:'文件已读取完成。',reasoning_preview:'根据工具结果总结。'},summaryCorrelation,true,sid)
        send('assistant.end',{outcome:'committed'},summaryCorrelation,true,sid)
        send('turn.end',{reason:'completed'},summaryCorrelation,true,sid)
      }
      if(cmd.type==='question.respond') {
        send('question.resolved',{interaction_id:'question-i',outcome:'answered',answers:cmd.data.answers},c,true,sid)
        send('tool.result',{name:'read',status:'succeeded',display:{version:1,result_preview:'已采用补充信息'}},c,true,sid)
        send('turn.end',{reason:'completed'},c,true,sid)
      }
      if(cmd.type==='trace.subscribe') { send('schema.catalog',{stream:{types:{'tool.call':{fields:['name','display']}}},facts:{events:{}}});send('trace.event',{event:{seq:0,type:'tool/call',data:{name:'read'},correlation:c}}) }
    })
  })
  return {
    commands, sessionCreates, sockets, closed, requests, fileRequests, tierPayloads,
    get submits() { return submit },
    get uploading() { return !!releaseUpload },
    release: () => releaseUpload?.(),
    replay: () => releaseReplay?.(),
    holdReplay: () => { holdReplay = true },
    holdReceipt: () => { holdReceipt = true },
    holdNextTier: () => { holdTier = true },
    isTierHeld: () => heldTier !== null,
    releaseTier: async () => {
      const pending = heldTier
      if (!pending) throw new Error('档位请求未挂起')
      heldTier = null
      await pending.route.fulfill({ json: { id: pending.sessionId, permission_tier: pending.permissionTier } })
    },
    pushPersistent: (type: string, data: Record<string, unknown> = {}, correlation: Record<string, unknown> = {}) => {
      if (!broadcastPersistent) throw new Error('持久帧通道尚未订阅')
      broadcastPersistent(type, data, correlation)
    },
  }
}
