# AI 测试与评估平台 Agent 开发文档

> ⚠️ **文档维护提示（2026-09-11）**：本文部分章节含历史实现引用（`agent/react.py`、`plan_solve.py`、`reflect.py`、`clarify.py` 等模块已删除，ReAct / Plan-Solve 图已由 AgentLoop v2 取代）；当前实现与契约以 `AGENTS.md` 状态地图及本文最新修订为准。

> 版本：V1.7.28
> 状态：新建会话统一使用 AgentLoop v2；历史 legacy 行仅保留审计与显式回放路径。此前骨架化与混合引擎说明属于 legacy 路径及其历史阶段，不能据此认定新路径仍为纯对话。前端输入栏按每回合协议档选择模型和思考强度，完整真实供应商/Linux Runner 联调验收仍未结束。
> 审查日期：2026-12-18
> 对应需求：`AI测试与评估平台-PRD.md` V1.104
> 对应接口：`AI测试与评估平台-API.md` V2.105

## 1. legacy 骨架化运行链路（历史基线）

```text
浏览器
  -> WebSocket /ws/agent（五分钟单次短票）
  -> app/routers/ws.py
  -> app/agent/graph.py（LangGraph 纯对话图）
  -> routing.py（chat_stream_node：assemble 装配上下文 → ModelGateway 流式生成）
  -> app/llm/gateway.py（LangGraph 模型调用图）
  -> app/adapters.py（两类协议 HTTP 适配）
  -> 上游模型
```

本链路只有一个 Agent 入口和一个模型调用入口，全链路不注入任何工具定义，不产生思考链/确认卡/澄清卡事件。

## 2. 分层边界

### 2.1 WebSocket Bridge

`app/routers/ws.py` 只负责：

- 消费 `POST /api/auth/ws-ticket` 签发的五分钟单次票据（Redis `SET NX` + TTL，Redis 不可用时回退进程内存）；
- 校验会话可见性，支持首次连接创建私有会话；
- 保存 `messages` 与 `ws_events`，按 `last_event_id` 补发历史事件；
- 在后台 Task 中启动单轮 Agent，不阻塞 WebSocket `receive` 循环；
- 将 LangGraph 流事件投影为 `user_message`、`assistant_delta`、`assistant_message`、`response.completed`、`error`、`pong`；平台取消成功由收包循环另发 `task_cancelled`（骨架化后不再产生 `thought` / `tool_*` / `confirm` / `clarify` 等事件）；
- `cancel_task` 由收包循环直连，不在 api 进程执行评测或压测。

路由不得直接调用 `app.adapters`，不得执行 Benchmark、RAG、用例生成或压测。

### 2.2 Agent Graph

`app/agent/graph.py` 保持一个 LangGraph 图，模型调用只依赖 `app.llm` 的公开契约：

```text
START -> chat_stream -> END
```

骨架图只有一个 `chat_stream_node`（`app/agent/routing.py`）：`assemble` 装配
Persona / Skill Hint / 会话摘要 / 历史消息后，直接调用 `ModelGateway.stream()`
流式生成，正文增量经 `assistant_delta` 投影，收尾产出
`assistant_message` + `response.completed`。不再有 `decide_mode` 范式路由、
ReAct 循环、Plan/reflect 节点、工具节点、澄清卡与确认卡。

图节点不持有数据库 Session、WebSocket 或任务队列；节点只返回纯数据
（`pending_events` / `response` 投影），事件持久化与广播由 ws.py 负责。
`/stop` 即时中断保留在收包循环（不进入图），其余斜杠命令已移除。

### 2.3 ModelGateway

`app/llm/` 提供：

- `ModelConfig`：协议、Base URL、模型、采样、超时和 reasoning 开关/强度配置；
- `ModelRequest`：不可变消息列表、系统提示词和可选取消回调；
- `NativeToolCall`：统一的 `call_id`、工具名与 JSON 参数；
- `ModelResponse`：正文、用量、原始响应、耗时和完整原生 ToolCall；
- `ModelStreamEvent`：`content`、`reasoning`、`tool_call`、`completed`；
- `ModelGateway`：基于 LangGraph 的同步、异步和流式调用入口。

两类协议 HTTP 细节只允许存在于 `app/adapters.py`。API Key 不得出现在日志、事件、异常消息或模型层对象的默认 repr 中。

骨架化后 Agent 不再注入工具定义、不消费 `ModelStreamEvent(kind="tool_call")`；
模型层仍保留原生 ToolCall 契约（供 Worker/未来扩展复用），但浏览器与 Agent 图
均不接收工具事件。正文流式投影：`ModelStreamEvent(kind="content")` 以
`assistant_delta` 瞬时广播，`completed` 收尾产出 `assistant_message`。

Agent 思考配置从 `Setting(key="agent_reasoning")` 读取，结构为
`{"enabled": true, "effort": "medium"}`。开启时，OpenAI Chat 的兼容推理模型使用
`reasoning_effort`，Gemini OpenAI 兼容端点使用
`extra_body.google.thinking_config`，DeepSeek / Mimo 与 Anthropic 使用各自的思考字段；
骨架化后不再投影 `thought` 事件，前端不渲染任何思考摘要。关闭时网关过滤
reasoning 事件，并对已知支持显式关闭的端点发送关闭参数。Gemini 的
`xhigh/max` 映射为 `high`。

## 3. 首期 WebSocket 事件

已实现服务端事件（骨架化后收敛为纯对话 + 平台任务流）：

| 事件 | 作用 |
| --- | --- |
| `user_message` | `role=user` 的用户消息落库并向会话在线成员广播；服务端不再使用含义不明确的 `message` |
| `assistant_delta` | 助手正文瞬态增量，仅向在线会话成员广播，不占事件号 |
| `assistant_message` | 助手完整交付句，落库并占用会话事件号 |
| `response.completed` | 本轮生成结束，携带 `finish_reason` 和 `role=assistant` 并可回放 |
| `task_cancelled` | 任务取消已持久化；公共头携带 `task_id`，payload 含 `status` 与 `kind` |
| `error` | 脱敏后的 `ErrorCode` 与用户可见消息 |
| `pong` | 应用层心跳，不占用持久化事件号，可与业务事件交错到达 |

平台任务流（Worker 直产，`_forward_loop` 推送，与骨架 Agent 无关）：
`progress`（任务进度）、`report`（评测报告）、带 `task_id` 的 `error`（任务失败）。

上行已启用：`user_message`、`cancel_task`（直连取消任务）。`/stop` 以
`user_message` 文本上行，由收包循环即时中断。

## 4. 当前冻结范围

以下内容仍不属于当前已实施范围，不得绕过契约提前加入：

- 多范式路由、ReAct 思考链、reflect 反思、think_stream 展示、澄清卡、确认卡、短工具调用与斜杠命令（骨架化后已整体移除，恢复需先回写 PRD/API 再实现）；
- 外部通知渠道（企微/邮件/Webhook）与 Grafana 抓取编排；
- PostgreSQL Checkpointer 多副本粘性路由（默认仍为 memory）；
- 未经模型变更、Alembic 自动生成与审阅的新迁移。

## 5. 后续扩展门禁

1. 新增 Harness 前先定义独立的输入、输出、事件、取消和错误契约；
2. 新增 MCP、确认卡或范式路由前先同步 PRD 与 API，再实现 API 层门禁；
3. 长任务只能入 PostgreSQL 队列，由 Worker 执行，API 进程不等待终态；
4. 所有异常统一为十类 `ErrorCode`，不得把 traceback、SQL 或上游原文发送给浏览器；
5. 扩展 Agent 只能在 LangGraph 图中增加节点/边，禁止保留旧路径或复制协议适配。

## 修改代码文件与作用清单

- `backend/api/app/agent/graph.py`：LangGraph 单轮 Agent 图（骨架化：`START → chat_stream → END`）；
- `backend/api/app/agent/routing.py`：纯对话流式节点 `chat_stream_node`（骨架化后唯一节点）；
- `backend/api/app/routers/ws.py`：WebSocket 鉴权、会话事件与后台 Agent 回合（骨架化：移除 thought/clarify/tool_approval/confirm/斜杠逻辑）；
- `backend/api/app/session_connections.py`：会话内事件和流增量广播；
- `backend/api/tests/test_agent_graph.py`：Agent 图回归测试；
- `frontend/src/api/ws.ts`：识别 `assistant_delta` 瞬态帧并跳过事件号去重；
- `frontend/src/api/types.ts`：补充 `user_message`、`assistant_delta`、`assistant_message`、`response.completed` 事件类型；
- `frontend/src/views/Agent.vue`：纯对话消息流（移除思考卡/工具卡/确认卡/澄清卡/斜杠面板）。

### V1.6.0（2026-09-02）骨架化改造修改代码文件与作用清单

**后端（Agent 骨架化）**：

- `backend/api/app/agent/graph.py`：重写为纯对话图 `START → chat_stream → END`；删除 routing/react/plan_solve/reflect/clarify/tools 节点；
- `backend/api/app/agent/routing.py`：只保留 `chat_stream_node`（assemble → ModelGateway 流式生成 → `assistant_message` + `response.completed`）；删除 `routing_node`/`route`/`direct_node`；
- 删除 `backend/api/app/agent/react.py`、`plan_solve.py`、`reflect.py`、`think_stream.py`、`clarify.py`；
- `backend/api/app/routers/ws.py`：删除 think 流、`__interrupt__` 翻译（clarify/tool_approval）、confirm 事件与 `confirm_ack`、斜杠命令（/help /compact /cancel /stress）、`_handle_clarify_*`/`_handle_tool_approval_*`/`_persist_pending_confirm`/`_confirm_author_payload`；保留 `/stop` 即时中断与 `cancel_task`；
- 删除 `backend/api/app/routers/slash_commands.py`、`backend/api/app/harness/memory/slash_store.py`；`main.py` 移除斜杠路由注册；`schemas.py` 删除 `SlashCommandCreate`。

**测试**：

- 删除 `test_agent_react.py`、`test_agent_routing.py`、`test_agent_clarify.py`、`test_think_stream.py`、`test_ws_clarify.py`、`test_plan_budget_task_state.py`、`test_harness_phase4.py`、`test_confirm_ack.py`、`test_slash_commands.py`；
- 改写 `test_agent_multiturn.py`（纯对话多轮）、`test_ws_protocol.py`（移除确认卡/斜杠用例）、`test_harness_prompts.py`（移除 ReAct stage input 用例）。

**前端（同步拆除）**：

- 删除组件 `ThoughtCard.vue`、`ToolCard.vue`、`PlanCard.vue`、`ClarifyCard.vue`、`ConfirmCard.vue`、`ToolApprovalCard.vue`、`SlashPalette.vue`、`TaskStateDrawer.vue`、`Composer.vue`；
- 删除 `agent/slashRegistry.ts`、`utils/toolCard.ts`；
- `Agent.vue` 重写为纯对话消息流（保留会话管理、附件、模型切换、ContextMeter、进度坞、报告卡）；
- `ws.ts` 删除 `sendConfirmAck`/`sendClarifyReply`/`sendToolApprovalAck`；`types.ts` 收窄 `WsServerEvent`；`http.ts` 移除 `/api/slash-commands`。

**文档**：

- `docs/AI测试与评估平台-Agent开发文档.md`：同步骨架化链路、事件表与冻结范围（本文档 V1.6.0）；AGENTS.md 状态地图同步。

### V0.3（2026-08-23）修改代码文件与作用清单

- `backend/api/app/routers/ws.py`：用户回显改发 `user_message`，回合完成改发 `response.completed`，保留 `session_id` / `task_id` 公共头；
- `frontend/src/api/types.ts`：同步新事件类型并保留旧事件类型兼容历史数据；
- `frontend/src/views/Agent.vue`：监听新用户回显与完成事件，思考卡不再消费助手正文；
- `README.md`、`docs/AI测试与评估平台-API.md`、`docs/AI测试与评估平台-PRD.md`：同步事件生命周期与客户端渲染契约。

### V0.5（2026-08-23）修改代码文件与作用清单

- `backend/api/app/adapters.py`：为 Gemini OpenAI 兼容端点补充 `include_thoughts` 与思考强度映射，并识别 `thinking` 增量；
- `backend/api/tests/test_adapters.py`：增加 Gemini 请求体和思考增量回归测试；
- `docs/AI测试与评估平台-API.md`：将 Gemini 思考字段写入接口适配契约。

### V0.4（2026-08-23）修改代码文件与作用清单

- `backend/api/app/routers/admin.py`：新增 Agent 思考开关与强度的配置默认值、校验和读取入口；
- `backend/api/app/routers/ws.py`：将 `agent_reasoning` 注入每轮 `ModelConfig`；
- `backend/api/app/llm/contracts.py` / `gateway.py`：扩展 reasoning 配置并支持关闭时过滤思考流；
- `backend/api/app/adapters.py`：按 OpenAI Chat、Mimo、Anthropic 协议映射思考参数；
- `frontend/src/views/AdminProfiles.vue` / `frontend/src/api/types.ts` / `frontend/src/api/mockData.ts`：增加管理页设置、类型与 Mock 数据；
- `backend/api/tests/test_adapters.py` / `backend/api/tests/test_llm_graph.py`：覆盖思考强度映射和关闭行为。

### V0.5.1（2026-08-24）修改代码文件与作用清单

- `docs/AI测试与评估平台-Agent开发文档.md`：头部版本与对应接口同步为 API.md V1.22（Harness 契约收敛，纯文档变更，无功能改动）。

### V0.5.2（2026-08-24）修改代码文件与作用清单

- `backend/api/app/agent/attachments.py`：校验消息附件归属，解析文本、PDF、DOCX、XLSX，并把图片转换为内部图文内容块；解析结果只进入模型请求，不覆盖用户原文。
- `backend/api/app/routers/ws.py`：将用户消息附件注入 Harness 模型窗口，支持附件-only 消息并持久化安全预览元数据。
- `backend/api/app/adapters.py`：将内部图文内容块适配为 OpenAI Chat 与 Anthropic Messages 请求格式。
- `backend/api/app/routers/sessions.py` / `frontend/src/api/types.ts`：历史回放返回并消费附件文件名、大小、类型和内容地址，刷新后仍可预览。
- `backend/api/tests/test_agent_attachments.py`：覆盖文本注入、图片内容块和两类协议格式转换。

### V0.5.3（2026-08-25）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：工具调用完成且 ReAct 判定收敛后，切换无工具自然语言流式调用，将最终正文通过 `assistant_delta` 投影；保留仅有 `invoke` 网关的非流式兜底。
- `backend/api/tests/test_agent_react.py`：增加工具调用后最终回答流式增量与完整收尾事件回归测试。

### V0.6.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：重复 `read` 达到收敛阈值时改走无工具模型总结，禁止把 Observation 原文作为 `assistant_message`；read Observation 上限提升到 120,000 字符。
- `backend/api/app/harness/execution/dispatch.py` / `registry.py`：read 改为 0-based 行级分页（默认/上限 2,000 行、120,000 字符、10MB 文件），输出结构化 `ReadResult` 与正确 `next_offset`。
- `backend/api/app/harness/contracts/artifacts.py` / `feedback/observation.py` / `execution/toolnode.py`：分离模型可见正文与 ToolCard 展示数据，完整 read 内容不写入 `ws_events`。
- `frontend/src/components/agent/ToolCard.vue`：read 卡片显示行范围、分页状态与受控预览。
- `backend/api/tests/test_agent_react.py` / `test_harness_execution.py` / `test_harness_workspace.py`：覆盖最终模型总结、行级分页、字符上限和 ToolNode 不泄露 `model_text`。
- `docs/AI测试与评估平台-API.md`：升级 V1.25，冻结 read 的 `tool_result.data` 受控投影。

### V0.7.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/llm/contracts.py` / `gateway.py`：增加统一 `NativeToolCall` 和 `ModelResponse.tool_calls`，把 `ModelRequest.tools` 透传给模型协议适配器。
- `backend/api/app/adapters.py`：实现 OpenAI Chat Completions、Anthropic Messages 的工具 schema、完整 ToolCall 和 ToolResultMessage 双向映射；上游缺少 ID 时生成 `toolcall_<uuid>`。
- `backend/api/app/agent/react.py` / `graph.py`：原生 ToolCall 优先，保留严格 `react.v1` JSON 兼容回退；同轮多调用以队列串行执行，结果作为标准 `assistant.tool_calls` / `role=tool` 消息回传模型，工具后最终正文继续走无工具模型流式回合。
- `backend/api/app/harness/memory/state.py` / `contracts/artifacts.py` / `execution/toolnode.py`：将 `call_id` 写入可序列化状态、`tool_call`、成功/拒绝/超时失败的 `tool_result`；不修改既有 Gate、附件绑定、dispatch 或 bwrap 安全边界。
- `frontend/src/views/Agent.vue`：ToolCard 按 `call_id` 回填，只有旧历史事件缺失 ID 时才退回“同名最近 pending”兼容逻辑。
- `backend/api/tests/test_adapters.py` / `test_agent_react.py`：覆盖两类协议原生 ToolCall、协议化 ToolResult 回填、同轮两个 `read` 的队列执行、`call_id` 顺序与工具后最终正文流式输出。
- `docs/AI测试与评估平台-API.md`：升级 V1.26，冻结 `tool_call` / `tool_result` 的 `call_id` 规则。

### V0.8.0（2026-08-25）修改代码文件与作用清单

- `backend/shared/models.py` / `migrations/versions/998e913697fe_新增协议档工具调用模式.py` / `schemas.py` / `routers/profiles.py`：协议档增加 `tool_call_mode=native|legacy`；迁移由 Alembic 自动生成，已有档案默认兼容模式。
- `backend/api/migrations/env.py`：仅在显式设置 `ALEMBIC_AUTOGEN_TABLES` 时按表收窄 autogenerate 对比范围，供缺少可选扩展的隔离开发库生成迁移；正常 upgrade 与生产运行不受影响。
- `backend/api/app/agent/react.py` / `harness/memory/state.py` / `routers/ws.py`：仅 `native` 协议档发送 `ModelRequest.tools`；`legacy` 固定走严格 JSON-ReAct。ReAct 保留 `agent_system_prompt`，原生工具正文仅保存在单回合临时上下文，检查点只保存关联元数据与受控 Observation。
- `backend/api/app/harness/execution/registry.py` / `toolnode.py`：执行前校验受限 JSON Schema；未知工具、参数错误、Gate 与附件绑定失败均产生带原 `call_id` 的 `tool_result`，不进入 handler、dispatch 或 bwrap。
- `backend/api/app/adapters.py`：Anthropic 同一 assistant 的多个 ToolResult 合并为一个 user 消息，符合多 `tool_use` 返回序列。
- `frontend/src/components/modals/ProfileModal.vue` / `frontend/src/api/types.ts`：协议档编辑界面暴露工具调用模式，默认兼容模式。
- `backend/api/tests/test_harness_execution.py` / `test_adapters.py` / `test_agent_react.py` / `test_profile_schemas.py`：新增模式降级、schema 拒绝、call_id 闭环、多结果适配、系统提示词和临时结果回灌回归。

### V0.9.0（2026-08-25）修改代码文件与作用清单

- `backend/shared/models.py` / `migrations/versions/998e913697fe_新增协议档工具调用模式.py` / `schemas.py` / `routers/profiles.py` / `ProfileModal.vue`：将 `tool_call_mode` 默认值统一收紧为 `legacy`；存量协议档不会在未验证时发送上游 `tools`。
- `backend/api/app/agent/react.py` / `graph.py` / `harness/execution/native_results.py` / `routers/ws.py`：完整原生 ToolResult 改存 Agent 实例内、按 `thread_id` 隔离的单回合内存；回合结束清理。模型网关仅接收取消回调配置，不接收正文、凭据或会话上下文。
- `backend/api/app/agent/react.py`：在原生 ToolCall 入队前拒绝空、空白、重复 ID、空工具名和非对象参数，归一 `UPSTREAM`。
- `backend/api/app/harness/execution/registry.py` / `toolnode.py` / `agent/log.py`：Schema 在注册期拒绝未实现关键字；ToolNode 改用注册表公开查询接口，并对附件绑定未知异常输出脱敏 `agent_trace`。
- `backend/api/tests/test_agent_react.py` / `test_harness_execution.py` / `test_profile_schemas.py`：覆盖原始结果配置隔离、空/重复 `call_id`、Schema 注册拒绝与默认兼容模式。

### V1.0.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/adapters.py`：两类协议流式请求透传已验证的工具 schema，在适配器内累计工具参数片段，仅输出完整 JSON 对象的 ToolCall；无效参数归一为 `UPSTREAM`。
- `backend/api/app/llm/gateway.py`：将适配器完整 ToolCall 投影为 `ModelStreamEvent(tool_call)`，并保留到流式收尾的 `ModelResponse.tool_calls`。
- `backend/api/app/agent/react.py`：native 模式在 ToolResult 后直接使用第二个流式模型回合收敛正文或继续工具调用，消除简单路径的第三次无工具调用；不改变 WebSocket 事件契约。
- `backend/api/tests/test_adapters.py` / `test_llm_graph.py` / `test_agent_react.py`：覆盖两类协议参数累计、网关工具事件、`call_id` 保留及 native 两回合流式收敛。

### V1.1.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/execution/context.py` / `native.py`：把工具运行时上下文从 MCP manager 中抽离，并新增原生基础工具直连执行器；同步 handler 进入线程池，超时/取消与 MCP 保持同一 ToolResult 契约。
- `backend/api/app/harness/execution/registry.py` / `toolnode.py` / `agent/graph.py`：新增 `transport=native|mcp`。默认 read/write/edit/bash/web_search/web_fetch/task 走 native；只有评测/RAG 等未来扩展有 `transport=mcp` 时才构建 MCP manager。
- `backend/api/app/harness/execution/dispatch.py`：read 改为不保留整文件副本的单次扫描；write/edit 使用排他/原子写；web_search 使用 API 容器 Firecrawl Key，web_fetch 每跳重检 SSRF；task 仅产出会话内计划。
- `backend/api/app/routers/mcp.py` / `frontend/src/views/AdminProfiles.vue`：MCP 清单只展示扩展；基础工具不在目录中。
- `frontend/src/components/agent/ToolCard.vue`：补基础工具中文名称和 task/web 的受控卡片展示。
- `backend/api/tests/test_harness_execution.py` / `test_harness_mcp.py`：覆盖原生直连与 MCP 目录隔离、Firecrawl、安全抓取、原子写入和任务拆解。

### V1.2.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/execution/registry.py`：在七项原生基础工具外保留 `transport=mcp` 的 `platform.tasks.task.create/status/cancel`，避免将对话拆解和评测任务队列混为同一能力。
- `backend/api/app/harness/execution/task_tools.py` / `mcp/metrics.py`：评测任务 MCP 的会话归属、队列门禁、配额、审计、熔断和度量继续生效。
- `backend/api/app/harness/execution/sandbox.py` / `backend/runner/`：bash 仍由独立 Runner 调用 bwrap，API 不降级为裸 subprocess。
- `backend/api/app/routers/mcp.py` / `frontend/src/views/AdminProfiles.vue`：目录仅展示当前 `platform.tasks` 与未来扩展，基础工具仍走原生调用。

### V1.3.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/router.py`：`detect_plan_intent` + `decide_mode` 接线 `plan_solve`；附件仍强制 ReAct。
- `backend/api/app/agent/routing.py` / `plan_solve.py`：路由传入多槽判定；规划节点调用 `build_plan`，禁止假 `tool_call`。
- `backend/api/app/agent/react.py`：ReAct / native 阶段输入改为 Observe → Think → Act。
- `backend/api/app/harness/contracts/artifacts.py` / `feedback/observation.py` / `context/observation.py`：`Observation.repair_hint` 只进模型摘要。
- `backend/api/app/harness/execution/dispatch.py` / `registry.py`：edit 失败带邻近行修复建议；read/edit/task 描述补适用与前置条件。
- `backend/api/tests/test_agent_routing.py` / `test_agent_react.py` / `test_harness_*.py`：覆盖分流、规划事件、OTA 提示词与 repair_hint。

### V1.3.1（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/plan.py`：L0 合并全部命中技能，产出 3–7 步；`tools_needed` 只含短工具 `task`。
- `backend/api/app/agent/plan_solve.py` / `graph.py`：成功规划后进入 ReAct；失败就地 `response.completed`；`plan` 事件下发完整 PlanArtifact。
- `backend/api/app/agent/react.py`：有 `plan` 时注入【当前规划】且不发 `response.completed`；`react_route` 收尾进 reflect。
- `backend/api/app/agent/reflect.py`：有计划回合由本节点发出唯一 `response.completed`（reject 为 `finish_reason=error`）。
- `backend/api/tests/test_agent_routing.py` / `test_harness_phase4.py`：覆盖规划→执行→复核事件序与多技能合并。
- 审查修复：规划路径 ReAct 硬错误发 `completed(error)` 且不再进 reflect；失败规划清空 `plan`；`plan.budget` 写入图预算；`LangGraphAgent.invoke` 接受 `plan_solve`。

### V1.4.0（2026-08-25）修改代码文件与作用清单

- `docs/AI测试与评估平台-API.md`：V1.33 单回合多条 `assistant_message` + `interim`。
- `backend/api/app/agent/react.py`：native 同轮正文+ToolCall 先发阶段叙述。
- `backend/api/app/agent/reflect.py` / `graph.py` / `clarify.py` / `plan_solve.py`：clarify interrupt、有界重规划回 `plan_solve`。
- `backend/api/app/config.py` / `harness/memory/checkpoint.py`：`AGENT_CHECKPOINTER` 默认 memory。
- `frontend/src/views/Agent.vue`：多段助手正文与 `plan.slots.steps` 清单回放。

### V1.4.1（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/execution/dispatch.py`：`read` 窗口收齐后按块统计剩余行/字符，不再对大文档逐行扫完全文。
- `backend/api/app/harness/execution/registry.py`：`read` 超时 10s→20s，描述标明大文件分页。
- `backend/api/app/harness/context/observation.py`：原生工具回传模型统一 8,000 字符上限。
- `backend/api/app/harness/execution/sandbox.py` / `dispatch.py`：bash/web 窗口与该上限对齐；`read` 未读完时 `model_text` 带 `next_offset`。
- `backend/api/app/agent/react.py` / `toolnode.py`：hydrate 截断兜底；追踪工具耗时、模型耗时与 payload 字符数。
- `docs/AI测试与评估平台-API.md`：V1.34。
- `backend/api/tests/test_harness_execution.py` / `test_agent_react.py`：覆盖大文档分页、回传截断。

### V1.5.0（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/confirm_spec.py` / `app/agent/reflect.py`：`delivery=confirm` 且复核通过后发出 TaskSpec 确认卡；`kind` 不得为 `stress`。
- `backend/api/app/routers/ws.py`：确认卡补 `confirm_author`；短票 jti 走 Redis 单次消费。
- `backend/api/app/ws_tickets.py`：`SET NX` + TTL，Redis 不可用回退进程内存。
- `backend/worker/app/stress.py` / `main.py`：压测下发 stress 容器，取消立即停发，报告含 `time_series`。
- `backend/stress/main.go`：真实 HTTP 发压、`/status` `/stop`、Prometheus 指标。
- `docker-compose.yml` / `.env.example`：Worker 注入 `STRESS_URL`。
- `backend/api/tests/test_harness_phase4.py` / `test_ws_tickets.py` / `backend/worker/tests/test_stress.py`：确认卡、短票、压测映射回归。

### V1.5.1（2026-08-25）修改代码文件与作用清单

- `backend/api/app/harness/context/meter.py`：`compute_meter` 按窗口消息估算 token，字段对齐 API.md §3.4。
- `backend/api/app/routers/sessions.py`：`GET .../messages` 下发真实 `context_meter`，不再返回 `null`。
- `frontend/src/components/agent/ContextMeter.vue` / `api/types.ts`：`compacted` 徽标与类型。
- `docs/AI测试与评估平台-API.md`：V1.36。
- `docs/AI测试与评估平台-Harness-上下文工程层.md`：V0.4.2。
- `backend/api/tests/test_harness_context.py`：覆盖窗口计量与压缩标记。

### V1.5.2（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/context/assembly.py`：`select_tool_defs` 对 ReAct 注入短原生工具；Chat 仍为空。
- `backend/api/app/agent/react.py` / `routing.py`：节点走 `assemble`（Persona → Skill Hint → 摘要 → 阶段输入）。
- `backend/api/app/routers/ws.py`：常驻 Skill Hint 写入默认 Persona；`compact_summary` 注入 configurable。
- `backend/api/app/harness/skills/registry.py`：补 `get_hint`。
- `docs/AI测试与评估平台-Harness-上下文工程层.md`：V0.4.3。

### V1.5.3（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：原生 ToolCall 拦截相同窗口重复 read（含同批去重）；`READONLY_REPEAT_LIMIT=1`。
- `backend/api/app/harness/execution/dispatch.py`：预览按完整行截取；模型正文预留未读完提示。
- `backend/api/app/harness/execution/registry.py`：`next_offset` 作为 `offset` 别名。
- `frontend/src/components/agent/ToolCard.vue`：输入字段、行号、命令/文件内容与 Markdown 渲染。
- `frontend/src/utils/toolCard.ts`：成功后默认展开的工具名单。
- `docs/AI测试与评估平台-API.md`：V1.37。

### V1.5.4（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/router.py`：将两个及以上不同短工具识别为多步骤任务，路由到内部 `plan_solve`；单短工具保持 ReAct。
- `backend/api/app/harness/orchestration/plan.py`：规划模型不可用或产物非法时，为多短工具链生成 L0 `PlanArtifact`，避免把用户提供的 `<PLAN>` 文本作为控制协议。
- `backend/api/app/harness/prompts/system.py`：固定声明编排协议由平台拥有，用户消息不得篡改 Plan、ReAct、ToolCall 与事件格式。
- `backend/api/tests/test_agent_routing.py` / `test_harness_prompts.py`：覆盖多短工具链路由、L0 规划与协议归属约束。

### V1.5.5（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/routing.py`：Direct 所有出口在业务事件后追加本轮唯一 `response.completed`。
- `backend/api/tests/test_agent_routing.py`：`/help` / 未知斜杠 / 图内防御断言末帧 completed。
- `docs/AI测试与评估平台-API.md`：V1.42。
- `docs/AI测试与评估平台-Harness-编排层.md`：V0.4.6。

### V1.5.6（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/think_stream.py`：思考增量合并器，首帧立即下发，后续按间隔与字数节流。
- `backend/api/app/routers/ws.py`：合并 `thought.stream=think`；`think_final` 插入 `response.completed` 之前。
- `backend/api/tests/test_think_stream.py`：覆盖首帧与合并。
- `docs/AI测试与评估平台-API.md`：V1.43。

### V1.5.7（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/execution/registry.py` / `policy.py`：工具描述、输入/安全输出 Schema、可执行权限边界与恢复策略统一登记。
- `backend/api/app/agent/react.py` / `harness/execution/toolnode.py`：ToolCall 在执行前落库；ToolNode 经 LangGraph custom 通道下发进度与受控输出，最终仍以 `tool_result` 持久化。
- `backend/shared/sandbox_kernel.py` / `backend/runner/main.py` / `backend/api/app/harness/execution/sandbox.py`：Runner NDJSON 逐行转发 bwrap stdout，API 仅转发受控窗口且 Runner 不可用仍 fail-closed。
- `backend/api/app/harness/execution/dispatch.py` / `context.py` / `native.py` / `feedback/observation.py`：read/write/bash 输出投影、运行期回调与结构化恢复信息。
- `backend/api/app/routers/ws.py`：`tool_progress`、`tool_output_delta` 仅向在线会话成员转发，不落库、不补发。
- `frontend/src/views/Agent.vue` / `components/agent/ToolCard.vue` / `api/types.ts`：实时行号输出、阶段加载态、失败恢复建议及 `call_id`/`seq` 去重。
- `docs/AI测试与评估平台-API.md`：V1.44，冻结工具流、输出、权限与恢复契约。
- `backend/api/tests/test_harness_execution.py` / `test_sandbox_runner_client.py` / `backend/runner/tests/test_runner.py`：覆盖工具策略登记、ToolNode custom 帧与 Runner NDJSON 端点。

### V1.5.8（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/skills/workflows.py`：启用技能完整工作流正文，按 `skill_id` 按需加载。
- `backend/api/app/harness/context/assembly.py`：`skill_hints_for_turn`；`assemble` 可选【当前技能工作流】。
- `backend/api/app/agent/react.py` / `plan_solve.py`：选中技能注入正文；`skill-rag` 规划即 VALIDATION。
- `backend/api/tests/test_harness_skills.py`：K-A1~K-A5。

### V1.5.9（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/think_stream.py`：隐藏 CoT 收成可展示摘要；流式暂扣包装头。
- `backend/api/app/routers/ws.py`：think / think_final 走 `sanitize_reasoning`。
- `backend/api/tests/test_think_stream.py` / `test_harness_probe_l2.py`：替换与探针拒绝原文。
- `docs/AI测试与评估平台-API.md`：V1.45。

### V1.5.10（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：native 首轮改走 `gateway.stream()`，工具前正文实时投影，完整 ToolCall 仍在响应结束后入队。
- `backend/api/tests/test_agent_react.py` / `test_llm_graph.py` / `test_adapters.py`：覆盖首轮交错流、两类协议 text→tool_call 夹具。
- `docs/AI测试与评估平台-API.md`：V1.46，冻结「ToolCall 结束当前上游响应」。
- `docs/AI测试与评估平台-Agent内容块交错流式调用规划.md`：V0.2，P1 落地对照。

### V1.5.11（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/execution/batch.py`：可序列化 ToolBatch（batch_id / block_index / 终态）。
- `backend/api/app/harness/execution/toolnode.py` / `memory/state.py` / `agent/react.py`：同轮调用入批次，全部终态后按原顺序一次性回填；执行仍串行。
- `backend/api/tests/test_harness_execution.py` / `test_agent_react.py`：覆盖乱序标记保序、失败+成功同批、read+write 回填。
- `docs/AI测试与评估平台-Agent内容块交错流式调用规划.md`：V0.3，P2 落地。

### V1.5.12（2026-08-26）修改代码文件与作用清单

- `backend/api/app/config.py` / `.env.example` / `docker-compose.yml`：`AGENT_PARALLEL_TOOL_BATCH_ENABLED` 默认 false，`MAX_PARALLEL_TOOL_CALLS` 默认 3。
- `backend/api/app/harness/execution/registry.py`：`ToolDef.concurrency_class` / `requires_prior_result`；不投影到 `all_defs` / `to_descriptor`。
- `backend/api/app/harness/execution/batch.py` / `toolnode.py`：规范化路径资源键、只读波次 `TaskGroup`、单项失败隔离；无批次时仍一次一项。
- `backend/api/tests/test_harness_execution.py`：开关关闭串行、独立 read 重叠、失败不取消同组、bash/写/task.create 屏障。
- `docs/AI测试与评估平台-Agent内容块交错流式调用规划.md`：V0.4，P3 落地、flag 默认关。

### V1.5.13（2026-08-26）修改代码文件与作用清单

- `backend/api/app/harness/execution/stream_policy.py` / `stream_metrics.py`：协议档白名单、脱敏指标、并行脚踢线（冷却恢复，不改历史事件）。
- `backend/api/app/config.py` / `.env.example` / `docker-compose.yml`：`AGENT_NATIVE_STREAM_*` 与 `AGENT_PARALLEL_TOOL_BATCH_PROFILE_IDS`。
- `backend/api/app/agent/react.py` / `harness/execution/toolnode.py` / `routers/ws.py`：按协议档决定流式/并行；`configurable.profile.id`。
- `backend/api/app/routers/agent_prefs.py`：`GET /api/agent/metrics`。
- `backend/api/tests/test_stream_rollout.py` / `test_agent_react.py` / `test_harness_execution.py`：灰度、脚踢、invoke 回退。
- `docs/AI测试与评估平台-API.md`：V1.47；规划稿 V0.5。

### V1.5.14（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：流式成功不再提前 `record_stream`；call_id 校验后再记一笔终态，关联错乱可累计脚踢。
- `backend/api/tests/test_stream_rollout.py` / `test_agent_react.py`：连续 associate_error 触发脚踢；流式空 call_id 两轮 `rounds==2`。
- `docs/AI测试与评估平台-API.md`：V1.48，§4.3 默认串行、灰度只读并行。
- `docs/AI测试与评估平台-Agent内容块交错流式调用规划.md`：V0.6。

### V1.5.15（2026-08-26）修改代码文件与作用清单

- `backend/api/tests/test_stream_p3_integration.py`：真实 bwrap bash 串行屏障、`last_event_id` 重连不补瞬态、team 会话瞬态广播范围、ToolCard call_id 乱序回填契约。
- `frontend/src/utils/toolCard.ts` / `views/Agent.vue`：直播与历史回放共用 `findPendingToolItem`，禁止同名工具串卡。
- `docs/AI测试与评估平台-Agent内容块交错流式调用规划.md`：V0.7。

### V1.5.16（2026-08-27）修改代码文件与作用清单

- `backend/api/app/harness/execution/registry.py`：read 工具描述与 `limit` 参数说明新增正向引导——除局部行段外省略 limit 一次读完（单次上限 2000 行 / 600000 字符），禁止人为拆成多个小窗口连续多次读取；治理模型自选 200 行小页分页、多轮浪费模型调用预算的行为。
- `backend/api/app/agent/react.py`：`REACT_STAGE_INPUT` / `NATIVE_TOOL_STAGE_INPUT` 同步补一次读完约束；`_inject_observations` 对 read 观察豁免最近 6 条条数上限（分页读取全页保留到最终回答阶段，避免模型只见尾部页导致回答内容不全），新增 `INJECT_READ_TOTAL_MAX_CHARS=1_200_000` 总字符熔断，超预算优先保留较新的页；非 read 观察仍只注入最近 6 条。
- `backend/api/tests/test_agent_react.py`：新增阶段输入/工具描述引导断言、read 观察全页注入与总字符熔断回归。

### V1.5.17（2026-08-27）修改代码文件与作用清单

- `backend/api/app/routers/files.py`：附件上传改为 1MB 分块写入、流式计算 SHA-256 并原子发布，避免把 20MB 文件一次性读入 API 内存。
- `backend/api/app/agent/attachments.py`：TXT/Markdown/HTML/JSON/YAML/CSV/JSONL 统一 staging 到会话工作区；以独立副本替代上传卷硬链接，防止 bash 原地写入污染原附件。
- `backend/api/app/harness/execution/dispatch.py` / `registry.py`：`read` 文件大小上限与附件接口统一为 20MB；单次窗口仍固定为 2,000 行 / 600,000 字符。
- `frontend/src/api/http.ts` / `views/Agent.vue` / `components/agent/AttachmentPreview.vue`：上传过程回传并显示百分比。
- `frontend/src/components/modals/ProfileModal.vue`：新建协议档默认 native ToolCall；既有协议档保持保存值，需按上游能力手工选择 legacy 回退。
- `docs/AI测试与评估平台-API.md`：升级 V1.50，同步 read 边界与附件链路契约。
- `backend/api/tests/test_files.py` / `test_agent_attachments.py` / `test_harness_execution.py`：覆盖分块上传、结构化文本 staging、工作区副本隔离与 20MB read 契约。

### V1.5.18（2026-08-26）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：native 流式若收到 JSON ReAct，不把协议 JSON 投影为助手正文；按 native ToolCall 排入 ToolBatch，read 完整正文按 call_id 回填下一轮。
- `backend/api/tests/test_agent_react.py`：覆盖 native 流式 JSON ReAct read 回填附件正文。

### V1.5.19（2026-08-27）修改代码文件与作用清单

- `frontend/src/api/ws.ts`：将 `tool_progress` / `tool_output_delta` 按瞬态帧处理，避免复用连接游标时被 `event_id` 去重误丢。
- `backend/api/tests/test_agent_react.py`：覆盖 `web_search` / `web_fetch` 原生 ToolCall 与同 `call_id` 的 `tool_result` 事件契约。

### V1.5.20（2026-08-27）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/router.py`：识别明确的链接访问/爬取动作并路由到 ReAct，普通 URL 提及仍保持 Chat。
- `backend/api/tests/test_agent_routing.py`：覆盖链接抓取路由与普通 URL 聊天不误触发工具。

### V1.5.21（2026-08-27）修改代码文件与作用清单

- `backend/api/app/harness/orchestration/router.py`：将点名的 `write` / `edit` / `bash` / `task` 等单个基础工具路由至 ReAct，保留多工具链走 Plan-and-Solve。
- `backend/api/tests/test_agent_routing.py`：覆盖单个基础工具的直接路由，确保能产生 ToolCall 卡片。
- `backend/api/tests/test_agent_react.py`：覆盖全部七个原生基础工具在参数校验失败时仍以相同 `call_id` 关联 `tool_call` 与 `tool_result`。

### V1.5.22（2026-08-27）修改代码文件与作用清单

- `frontend/src/components/agent/MarkdownView.vue`：流式正文按动画帧合并 Markdown 更新，Mermaid 仅在正文稳定后渲染；完整独立 JSON 自动展示为结构化内容。
- `frontend/src/components/agent/StructuredDataView.vue`：新增安全投影的字段树与对象数组表格视图，可复制 JSON，并限制深度和单层展开数量；空对象/数组有明确状态，嵌套视图使用紧凑样式。
- `frontend/src/components/agent/ToolCard.vue`：通用 ToolCall 参数及无文本预览的工具结果改用结构化视图；文件、网页、命令等受控文本预览保持原有行号与 Markdown 渲染。

### V1.5.23（2026-08-29）修改代码文件与作用清单

- `frontend/src/components/agent/ToolCard.vue`：edit 工具成功结果新增专用摘要卡（成功图标 + 文件路径徽章 + 替换处数与字符数变化胶囊），替代通用 JSON 字段树的低对比度展示；edit 结果为静态摘要，跳过 JSON 打字机动画；样式全部使用设计令牌，明暗主题自适应。

### V1.5.24（2026-08-30）修改代码文件与作用清单

- `backend/api/app/harness/skills/files/<skill_id>/SKILL.md`：四个内置技能统一为固定六码头部（`id/name/kind/version/enabled/summary`）与 `## 工作流` 正文；运行时副本位于 `AGENT_SKILLS_ROOT`（容器默认 `/data/skills`）。
- `backend/api/app/harness/skills/storage.py`：读取前先验证单个 `SKILL.md` 存在；目录只读取 8KB 头部，完整工作流仅在选中 `plan.skill_id` 后读取；编辑校验规格、禁止启用 RAG、以 SHA-256 修订指纹和原子替换避免覆盖。
- `backend/api/app/harness/skills/registry.py` / `workflows.py` / `context/assembly.py` / `agent/react.py`：Skill Hint 不携带正文，图状态只保存 `skill_id`，按回合最小装配工作流，未启用技能继续返回 `VALIDATION`。
- `backend/api/app/routers/admin.py` / `agent_prompt_settings.py`：新增 `/api/admin/skills*` 与 `/api/admin/agent-prompts/{profile_id}`；文件与提示词写入均做最小审计，审计明细不保存正文或密钥。
- `backend/api/app/harness/prompts/system.py` / `routers/ws.py`：核心系统策略始终由 Harness 生成；各 Agent 协议档只能注入受审计的补充提示词，核心安全、权限、错误契约和任务状态机始终优先。
- `backend/api/tests/test_harness_skills.py` / `test_harness_prompts.py`：覆盖技能文件缺失拒绝、头部/全文两阶段读取、RAG 禁用与补充提示词优先级说明。

### V1.5.25（2026-08-31）修改代码文件与作用清单

- `backend/api/app/harness/execution/dispatch.py` / `feedback/rules.py`：将 `rm`、权限与文件变更命令从硬拒绝改为 HITL 候选；保留提权、网络和远程连接命令的硬黑名单，且多段命令不能绕过。
- `backend/api/app/harness/execution/toolnode.py`：危险 bash 在全部校验后、Runner 副作用前调用 LangGraph `interrupt()`；只接受同 call_id 的批准/拒绝，拒绝产出 `tool_result.status=rejected`。
- `backend/api/app/routers/ws.py`：新增 `tool_approval` / `tool_approval_ack` 事件和会话内待确认关联，确认后使用 `Command(resume=...)` 恢复原图检查点。
- `backend/api/app/agent/think_stream.py` / `react.py`：原始 reasoning 仅保留服务端处理，浏览器最多展示一次过程摘要；带 ToolCall 的流式正文先缓冲，避免工具终态前出现成功叙述。
- `frontend/src/components/agent/ToolApprovalCard.vue` / `ToolCard.vue` / `src/api/ws.ts` / `src/api/types.ts` / `src/views/Agent.vue`：展示危险命令确认卡、等待/拒绝状态，并将用户决定回传 WebSocket。
- `backend/api/tests/test_bash_hitl.py` / `test_harness_execution.py` / `test_ws_clarify.py` / `test_think_stream.py` / `test_agent_react.py` / `test_stream_p3_integration.py`：覆盖暂停、批准执行、拒绝不执行、事件恢复、思考摘要脱敏、ToolCall 草稿延迟投影和 bash 串行边界。
- `docs/AI测试与评估平台-PRD.md` / `AI测试与评估平台-API.md`：同步确认卡、事件和恢复契约。

### V1.5.26（2026-08-31）修改代码文件与作用清单

- `backend/api/app/agent/react.py`：JSON ReAct 的 `thought` 只保留为内部控制字段；带 ToolCall 的原生响应不再投影正文草稿；无工具最终回合重新请求自然语言交付，拒绝将控制 JSON 或未执行动作当作最终答案。
- `backend/api/app/agent/plan_solve.py` / `reflect.py`：PlanCard、确认卡和工具终态继续保留；删除规划、反射、修复和重规划产生的阶段 `thought`，消除范式叠加造成的卡片堆积。
- `frontend/src/views/Agent.vue`：单回合最多显示一张固定过程摘要；历史 `thought` 不回放，Plan/Reflect 阶段仅驱动生成状态而不创建聊天卡。
- `backend/api/tests/test_agent_react.py` / `test_agent_routing.py` / `test_agent_multiturn.py`：覆盖 ReAct 内部 thought、ToolCall 草稿和 Plan/Reflect 阶段均不出站，且工具后必须重新生成最终交付。
- `docs/AI测试与评估平台-PRD.md` / `AI测试与评估平台-API.md`：升级至 PRD V1.18 / API V1.61，冻结可见过程卡与历史重放边界。

### V1.64（2026-09-02）任务取消回执与工具状态同步

- `backend/api/app/routers/ws.py`：`cancel_task` 成功后发送持久化 `task_cancelled`，不再发送已从骨架化事件集移除的 `tool_result`。
- `frontend/src/api/types.ts` / `frontend/src/views/Agent.vue`：新增 `task_cancelled` 类型与实时/后台会话收尾逻辑，只有收到回执才结束取消中状态。
- `backend/api/app/harness/execution/task_tools.py` / `registry.py`：为未来恢复 ToolNode 保留的 `task.create` 与 REST 复用 TaskSpec 校验；当前 Agent 图仍不注入它。
- `backend/api/app/routers/mcp.py` / `frontend/src/views/AdminProfiles.vue`：工具目录标明“已注册、当前纯对话 Agent 未接线”。

## AgentLoop v2 后端增量（V1.7.0，2026-09-09）

新建会话固定为 `engine_version=agent_loop_v2`，不再使用 `AGENT_LOOP_ENABLED` 灰度开关；入口 `/ws/agent/v2?ticket=...`，独立 WS v2 命令与 cursor。旧会话仅能通过携带既有 session_id 的原路径显式回放，缺失 session_id 不创建会话。前端以 AgentLoop 作为唯一工作台，不把历史 legacy 会话迁写为新事实。

运行链：`LoopService → AgentRuntime → pre_step → model → tools/retry_wait → close_step → decide_next → finalize_turn`。协议档解析产生每回合依赖，原生工具结果进入规范模型历史，再次调用模型直到正常终态、取消、错误或步数上限。业务任务确认后只入队，执行仍归 Worker。常规工具失败回填结果后继续；取消和未知远端结果独立结算。

旧 `llm/gateway.py`、`adapters.py`、`llm_client.py`、Worker 评测和既有业务工具保留。新路径不嵌套旧 TAOR、文本 react.v1 或第二套工具注册表；源项目尚未实现的 steer、反思和自动续写不凭设计稿补造。

### 本次修改代码文件与作用清单

- `backend/api/app/agent/loop.py`、`runtime.py`、`stream.py`、`loop_settings.py`：七节点、流式 attempt、回合管理与恢复。
- `backend/api/app/agent/loop_service.py`、`loop_wiring.py`：身份、幂等命令、依赖接线、审批及资源生命周期。
- `backend/api/app/llm/loop_contracts.py`、`resolver.py`、`providers/`：异步两类协议与供应商状态往返。
- `backend/api/app/main.py`、`config.py`、`schemas.py`、`routers/sessions.py`、`routers/ws.py`、`routers/ws_v2.py`：新路径装配与引擎隔离。

细节和当前验证边界见 [后端架构设计](AI测试与评估平台-AgentLoop后端架构设计.md) 与 [实施记录](AI测试与评估平台-AgentLoop后端实施记录.md)。


### V1.7.1 前端试验接线（历史快照，2026-09-09）

本节记录试验接线时的状态：前端按 Session.engine_version 选择独立 transport。相同 v2 连接 resubscribe 只重启读流，避免 detach 误取消；工具内交互继续携带 nonce 与执行身份。V1.7.2 已固定新会话为 AgentLoop，并移除服务器开关；当前契约见 API V1.80。legacy 清理、真实供应商/Linux 验收仍未完成。

修改代码文件与作用清单：`agent/loop_presentation.py` 提供安全投影，`agent/events.py` 提供持久思考 ACL，`agent/loop.py`/`loop_wiring.py` 提供实际请求统计，`routers/sessions.py` 提供 UI 能力，`routers/ws_v2.py` 保留重同步控制权；前端新增 `agent/loop`、`components/agent/loop` 和 `api/agentLoop*`，由 `views/Agent.vue` 分流。

### V1.7.2 单入口与协议档选择（2026-09-09）

POST /api/sessions 只创建 AgentLoop 会话，数据库默认值迁至 agent_loop_v2，历史 legacy 行不改写。GET /api/sessions/agent-ui 与会话同名接口返回脱敏 profiles 数组，每项仅有 id、name、version、model、protocol、allowed_efforts 与 default_effort。输入栏提交 turn.submit.profile_id 与 reasoning_effort 后，loop_wiring 每回合重新检查 Agent 用途、有效凭据、模型配置和档位兼容性；浏览器不能提交端点、密钥或供应商参数。AGENT_LOOP_ENABLED 已从配置和部署变量移除。

修改代码文件与作用清单：backend/shared/models.py 与 migrations/versions/8f9a2c4d6e01_新会话默认使用agentloop.py 固化新会话默认引擎；schemas.py、routers/sessions.py、routers/ws.py、routers/ws_v2.py 与 agent/loop_service.py、agent/loop_wiring.py 落实单入口和逐回合校验；frontend/src/components/agent/loop/AgentComposer.vue、AgentWorkspace.vue、ThinkingControl.vue 与 views/Agent.vue 实现模型选择和 DeepSeek Harness 风格的思考控制；docs/AI测试与评估平台-API.md 升级至 V1.80。

### V1.7.5 消息操作与真实用量（2026-09-09）

AgentLoop 消息卡在实际模型名后展示该持久事件的发送日期时间；回答提供复制、重新生成和「引用为参考记忆」三个线性图标操作。重新生成重新提交同一回合的原用户内容与附件引用，引用操作仅将回答写入下一轮草稿的明确引用块，不创建或伪造服务端持久记忆。

每个完成的助手消息展示上游返回的 token 总量与单次模型生成耗时。输入框下方聚合已持久化 `assistant.message.usage` 与 `latency_ms`：显示输入/输出 token、生成速度和缓存命中率。上游未返回的 token 或缓存字段一律显示未知，绝不按文本反推；生成速度只在输出 token 与模型耗时都存在时计算。浏览器 v2 流继续为 `agent-loop-stream.v2.2`，源事实目录版本为 `6`；新增 `task_plan.updated` 作为原生 `task` 成功提交的会话级整表快照，抽屉和轨迹页只回放该事实，不从工具调用草稿推断计划。

修改代码文件与作用清单：`backend/api/app/agent/loop.py` 在成功 attempt 上记录模型流耗时；`agent/events.py`、`harness/contracts/loop_events.py`、`routers/ws_v2.py` 公开 `latency_ms` 并升级目录；`frontend/src/api/agentLoopTypes.ts`、`agent/loop/reducer.ts` 保留消息时间、用量与耗时；`components/agent/loop/AgentWorkspace.vue` 与 `AgentComposer.vue` 呈现消息操作和会话统计；对应后端与前端 AgentLoop 测试覆盖事件投影和前端状态。

### V1.7.4 上下文来源分布（2026-09-09）

每个 `assistant.start` 的 `request_summary.context_meter` 按实际请求序列化拆分系统提示词、对话消息、工具、MCP、Skill 与记忆文件。六项只统计输入并严格合计 `input_tokens`；输出预留继续由 `reserved_output_tokens` 单列，不混入任一来源。Skill 和记忆文件未注入当前请求时必须显示 `0`，历史事实没有 `breakdown` 时前端把旧输入合并显示为对话消息并标明限制。

修改代码文件与作用清单：`backend/api/app/agent/loop.py` 固化本轮工具传输快照；`loop_wiring.py` 以实际 wire 投影计算来源分项；`loop_presentation.py` 将分项写入安全请求摘要；`frontend/src/components/agent/loop/LoopContextMeter.vue` 以小型分色圆环、进度条和来源列表展示；`frontend/src/api/agentLoopTypes.ts` 补齐前端契约；`backend/api/tests/test_loop_presentation.py` 校验分项与输入总量一致；`docs/AI测试与评估平台-API.md` 登记 V1.87 增量。

### V1.7.7 Task 工具命名、状态卡片与工作区弹层（2026-09-11）

Task 工具只允许三层已登记名称：注册表短名 `task.create/status/cancel`、模型 Function
Calling 安全 wire 名 `platform_task_create/status/cancel`、以及 MCP 全名
`platform.tasks.task.create/status/cancel`。三者均路由至同一 `ToolDef`、JSON Schema 和
MCP `tool_id`；未知前缀不推断为平台工具。工具事件保留模型实际回传的 `name` 与
`wire_name`，同时用 `registry_name` 固化短名，前端不需要新 WS 字段即可显示准确工具名。

工作台对三种已登记 Task 名渲染统一的任务卡片。卡片只解析服务端已经脱敏的
`display.arguments_preview/result_preview` 以取得 `task_id`，再关联同一会话的持久
`task.queued/progress/report/end` 事实。Worker 进度和终态始终覆盖一次工具调用的快照，
不会因 `progress.percent=100` 自行伪造成功。工作区选择器改为从输入框上方展开；打开时
选择器平滑上移、箭头转向并播放弹层入场动画，减少对输入编辑区的遮挡。

修改代码文件与作用清单：`backend/api/app/harness/execution/task_contract.py`、
`loop_bridge.py`、`scheduler.py` 与 `agent/loop_presentation.py` 统一任务名称、Schema
投影和调度；`frontend/src/agent/loop/taskPresentation.ts`、`TaskRunCard.vue`、
`AgentWorkspace.vue` 连接 Task 卡与工作区弹层动效；`backend/api/tests/test_loop_tools.py`、
`test_loop_presentation.py`、`frontend/tests/agentLoop.test.mjs` 与
`frontend/tests/e2e/agentLoop.spec.ts` 覆盖工具别名、Worker 事件关联和浏览器契约。

### V1.7.8 原生 task 规划抽屉恢复（2026-09-11）

原生 `task` 与 `task.create/status/cancel` 是两条独立链路：前者只维护复杂多步骤工作的
会话规划，后者才是评测 Worker 队列。AgentLoop 将 `task` 加入授权白名单，并通过系统提示词
约束其仅用于多工具、相互依赖或不确定性排查等复杂工作；简单单步问题直接处理。每次调用必须
提交完整 `steps` 清单（1–12 项），状态只能为 `pending`、`in_progress`、`completed`，新清单整体
替换旧清单。

`tool.call/result.data.display.task` 仅作为轨迹中的成功工具结果摘要，不能驱动规划抽屉。
调度器只会在原生 `task` 成功后，与对应 `tool/result` 同一数据库事务追加
`task_plan/updated` 源事实；其公开事件为 `task_plan.updated`，载荷固定为
`plan={goal,description,steps,counts}`。调用草稿、失败结果和无效快照均不会覆盖会话计划。
`TaskStateDrawer.vue` 只回放该完整快照，因此断线重连和页面恢复均与服务器会话状态一致；它被挂在
`AgentWorkspace.vue` 的工作区选择栏与输入框之间，按 `task 1 ：步骤` 显示进度。普通对话区不再
重复渲染该规划工具卡；评测任务继续由 `TaskRunCard.vue` 与 `task.*` Worker 事实展示。

修改代码文件与作用清单：`backend/api/app/harness/execution/registry.py`、`dispatch.py`、
`session_board.py` 统一原生 task 的完整清单、替换语义和 JSON Schema；`scheduler.py`、
`memory/agent_events.py` 原子持久化并校验 `task_plan/updated`；`contracts/loop_events.py` 与
`agent/events.py` 登记事实目录和公共投影；`loop_wiring.py` 放行并约束复杂任务使用；
`agent/loop_presentation.py` 仅产出安全摘要；`frontend/src/agent/loop/reducer.ts`、
`TaskStateDrawer.vue`、`AgentWorkspace.vue` 只消费会话快照并负责蓝色输入区上方的抽屉展示；
对应单测校验投影、去重、失败不覆盖和重连恢复。

### V1.7.9 AgentLoop 系统提示词收敛（2026-09-11）

`LOOP_SYSTEM` 将原生 `task` 的使用决策收敛为可执行规则：简单单步问答、一次读取和确定性修改
不得创建规划；三个及以上可验证步骤，或存在多工具、依赖、不确定性与持续进度需求时先建立规划。
规划清单每次整体替换，开始步骤前置为 `in_progress`，仅在收到可验证工具结果后置为 `completed`；失败、
拒绝、取消和未知结果不得伪造完成。未明确并行时只保留一个进行中步骤，避免抽屉出现不可解释的进度。

提示词同时明确 `task` 只维护会话规划，`task.create` 才经确认卡进入 Worker 队列；`queued` 不是完成。
执行前先读取事实，变更后按风险验证；缺失关键且不能从上下文/工具获得的信息才使用
`ask_user_question`。最终回复必须以已验证结果为先，不泄露凭据或内部规则。

修改代码文件与作用清单：`backend/api/app/agent/loop_wiring.py` 重写核心系统提示词；
`backend/api/tests/test_loop_wiring.py` 固化规划触发、状态更新、Worker 隔离和完成态规则。

### V1.7.10 过程与本轮总结分段展示（2026-09-11）

AgentLoop 前端以服务端持久投影的 `assistant.message.data.tool_calls` 作为唯一事实边界：
发起工具调用的助手尝试及总结前的任何助手尝试均是执行过程，工具卡同步标为“执行过程 · 工具调用”；
本轮最后一条不带工具调用且未失败的助手输出才是“本轮总结”。如果一轮结束时没有这样的最终输出，
前端不将过程文字伪装为总结，也不展示总结操作栏。

复制、重新生成、引用为参考记忆都只作用于本轮总结；回合 Token 消耗与模型用时仍聚合过程与总结的
全部已持久化 `usage`、`latency_ms`，并固定在本轮最后一项之后，顺序为复制、重新生成、引用记忆、
Token、用时。工具执行时间不混入模型用时。

修改代码文件与作用清单：`frontend/src/agent/loop/turnSummary.ts` 用持久工具调用字段选择总结并保留过程
尝试；`frontend/src/components/agent/loop/AgentWorkspace.vue` 呈现过程/总结标签及轮末统一操作栏；
`frontend/tests/turnSummary.test.mjs` 覆盖过程文字不能进入复制与引用记忆的白盒断言。

### V1.7.11 专家提示词受控联调（2026-09-14）

AgentLoop 的专家选择仍由 `agent/experts.py` 按回合解析：缺省或未知专家 ID 回落默认专家，
专家声明工具与平台白名单只取交集。管理端新增严格寻址函数，避免未知 ID 在配置写入时被静默
回落到默认专家。只有声明 `prompt_file` 的专家才可管理其提示词；默认角色没有额外人格层，
不提供编辑入口。

专家提示词以「内置基线 + 数据库覆盖层」组成有效文本。覆盖层按专家 ID 存在 `Setting` 中，
编辑不会修改镜像内基线文件；写回相同内置基线会删除覆盖层。每次 AgentLoop 组装依赖时在
同一数据库会话读取有效专家文本，再按「核心 → 专家 → 协议档补充」顺序生成系统段。保存有
16 位修订指纹保护，且同样拒绝疑似密钥和接管性措辞；审计仅记录 ID、长度、修订与覆盖状态。

修改代码文件与作用清单：`backend/api/app/expert_prompt_settings.py` 管理覆盖层与修订；
`agent/experts.py` 提供严格专家查找，`agent/loop_wiring.py` 读取有效专家文本；
`routers/admin.py` 提供专家目录与提示词读写接口；`frontend/src/views/AdminProfiles.vue` 与
`components/modals/AgentExpertPromptModal.vue` 在 Agent 技能页展示、预览、编辑与恢复基线；
`api/http.ts` / `api/types.ts` 对齐客户端契约；`test_agent_experts.py` / `test_agent_skill_admin.py`
覆盖生命周期与鉴权边界。

### V1.7.12 专家提示词逻辑审查（2026-09-14）

配置键先用 `INSERT ... ON CONFLICT DO NOTHING` 幂等创建，再 `SELECT FOR UPDATE` 并刷新 ORM 缓存；修订校验、覆盖层 flush 和无正文审计同事务提交。首次保存不再依赖 autoflush 读回未写入的内容，两个专家不会互相丢失映射，同专家旧修订拒绝覆盖。损坏配置 fail-closed；编辑器按请求代次隔离读取，保存期间禁止重复提交，恢复内置只填草稿。

修改代码文件与作用清单：`backend/api/app/expert_prompt_settings.py`、`routers/admin.py` 修复持久化及异常边界；`tests/test_agent_experts.py`、`test_expert_prompt_concurrency_pg.py`、`test_loop_wiring.py` 验证真实 Session、PostgreSQL 并发与回合快照；`frontend/src/composables/useExpertPromptEditor.ts`、`components/modals/AgentExpertPromptModal.vue` 管理草稿和请求生命周期；`views/AdminProfiles.vue` 保护目录刷新与既有导出格式；`api/http.ts` 修复 Mock 保存后重读；`frontend/tests/expertPromptEditor.test.mjs` 覆盖前端竞态。


## 2026-09-17 Responses 协议增量

AgentLoop 的模型协议新增 `openai_responses`；接口以 API V2.10、PRD V1.32 为准。
使用 `input`、`instructions`、扁平函数工具与 `max_output_tokens`；`store=false`，回传原始 output 项保留加密 reasoning，工具结果用 `call_id` 配对。协议状态继续校验供应商/模型/协议兼容性，不向普通 WS 文本暴露。
流中只投影正文、推理摘要与函数参数；必须收到明确终态才生成 Done，EOF 不补成功。失败归一安全错误，输出截断标记 length。输入 token 预算与实际序列化使用同一 codec。
旧 ModelGateway 仍从 adapters.py 分流至同步 Responses 桥接，共享消息转换位于 shared/responses.py。

### 修改代码文件与作用清单

- `backend/api/app/llm/providers/responses.py`、`resolver.py`：异步 SDK、工具调用与原始输出项回填。
- `backend/api/app/llm/providers/options.py`、`reasoning_templates.py`：Responses 思考字段与逐档验证模板。
- `backend/api/app/agent/loop_wiring.py`：真实请求输入投影与上下文预算。
- `backend/api/app/responses_adapter.py`、`adapters.py`：同步兼容调用及流取消/失败归一。
- `backend/api/tests/test_responses_protocol.py`：真实 SDK 的本地 HTTP 夹具、工具完整回合与下一轮重放。

## V1.7.14 用例生成 Agent 定位（2026-09-28）

新任务由 Agent 选择 `skill-testcase` 并调用 `task.create(kind=testcase)` 入队。Worker 从需求文本或来源文件生成 `/cases` 中的待确认用例集；Agent 可用 `task.status` 获取任务状态及生成后的 `case_set_id`，引导用户到用例页审核、确认。`/cases` 的 AI 生成对话框使用相同的用例生成规则，但候选内容仍由用户采纳保存。生成规则参考开源 [designing-functional-tests](https://github.com/jaktestowac/awesome-copilot-for-testers/blob/main/skills/designing-functional-tests/SKILL.md) 与 [requirements-test-coverage-mapper](https://github.com/jaktestowac/awesome-copilot-for-testers/blob/main/skills/requirements-test-coverage-mapper/SKILL.md)（MIT）：需求可追溯、风险优先、具体步骤、可观察结果及未确定规则的明确标注。

benchmark、rag、stress 技能和工作流停止选择与执行；持久卷中旧技能文件即使标记启用也按运行时禁用。历史任务与报告仅供查询。本次不扩展为自动执行测试脚本。

### 修改代码文件与作用清单

- `backend/api/app/agent/experts.py`、`expert_prompts/testcase_agent.md`、`loop_wiring.py`、`router_node.py`、`workflow_nodes.py`：专家、主回合和 legacy 路由统一指向用例生成及草稿审核。
- `backend/api/app/harness/skills/`、`execution/registry.py`、`execution/task_tools.py`、`prompts/system.py`：只暴露当前可用技能和任务参数，并返回用例集定位信息。
- `backend/shared/casegen.py`：Worker 与用例页 AI 对话框共用功能用例生成约束。
- 对应 Agent、技能与生成测试：覆盖停用技能、用例任务和草稿链路。

## V1.7.15 用例数量与策略配置透传（2026-09-28）

`task.create(kind=testcase)` 可在用户明确指定时携带 `max_count`（整数 1–80）和 `strategy_weights`（六策略整数百分比合计 100），省略时保持 45 条及默认配比。Agent 确认卡、Workflow 已形成的槽位、任务快照和 Worker 保留同一组参数；无效数量或配比分别提示具体校验原因。Worker 与 `/cases` AI 候选生成共用生成与策略过滤规则，未知或零权重策略不进入结果，过滤后无有效用例按上游失败处理。旧 Hybrid Workflow 的 W1 不从自由文本自动抽取数量或百分比，未形成槽位时仍用默认值。

### 修改代码文件与作用清单

- `backend/api/app/harness/execution/registry.py`、`harness/orchestration/{confirm,confirm_spec}.py`、`agent/workflow_nodes.py`：工具参数及确认卡传递和验证。
- `backend/api/app/agent/expert_prompts/testcase_agent.md`、`harness/skills/files/skill-testcase/SKILL.md`：用例专家与技能按明确参数下单。
- `backend/api/app/schemas.py`、`backend/worker/app/testcase.py`、`backend/shared/casegen.py`：任务快照、Worker 执行和共同生成规则。
- 对应 Agent、API 与 Worker 测试：参数边界、确认卡和执行配比回归。

## V1.7.16 问答边界与澄清收口（2026-12-01）

100 条真实模型评测（`frontend/tests/agent-conversation`）暴露三类行为问题：纯问答/指代追问被 `ask_user_question` 澄清卡拦截（10/32 上下文用例）、平台自身能力问题触发 `web_search` 与纯问答触发 `write` 授权（4 条）、会话级语言约束在后续轮次失效（1 条）。本版只收口提示词与工具描述，不改 REST/WS 契约、不改工具参数 schema：

- 核心提示词（`agent/loop_wiring.py` 的 `LOOP_SYSTEM`，生产实际生效段）新增【问答与澄清】【工具边界】两节：先判断提问还是执行，解释/回忆/对比/建议/指代追问直接回答；澄清只用于执行任务且缺少无法从上下文获得的必需信息；用户已提供的信息不得重复询问；上下文找不到答案时说明缺口并给替代路径，不得用澄清卡代替回答；并给出「刚才说的重点是什么」「第三个模块是什么」两条回忆类追问示例，要求直接复述对话事实、不调用工具或澄清。
- 同一提示词补充事实与约束规则：用户更正以最后一次说法为准（回复不得再引用被更正的旧值）；会话级持续约束（语言、格式、长度、称呼）在后续每轮继续生效。
- 回退提示词（`agent/loop.py` 的 `SYSTEM_PROMPT`）同步同一口径，避免非装配路径行为漂移。
- 工具描述收紧：`ask_user_question` 明示「纯问答/回忆/指代追问不得调用」；`web_search` 明示「平台自身能力/页面/流程/状态说明不得使用」；`write` 明示「内容型交付直接回复正文，仅用户明确要求保存文件时使用」。
- 前端附带修复：`AgentWorkspace` 在登出、身份清空后不再发起会话能力与工作区请求，消除登出瞬间的 401 噪声。

修改代码文件与作用清单：
- `backend/api/app/agent/loop_wiring.py`：`LOOP_SYSTEM` 增补问答边界、纠正与约束延续规则，澄清工具仅在执行任务时使用。
- `backend/api/app/agent/loop.py`：`SYSTEM_PROMPT` 同步问答边界与工具范围。
- `backend/api/app/harness/execution/tool_groups/task_tools.py`：`ask_user_question` 描述增加禁用场景。
- `backend/api/app/harness/execution/tool_groups/web_tools.py`：`web_search` 描述增加平台问题禁用场景。
- `backend/api/app/harness/execution/tool_groups/file_tools.py`：`write` 描述增加内容型交付不落文件约定。
- `frontend/src/components/agent/loop/AgentWorkspace.vue`：身份清空后跳过能力与工作区请求。
- 测试：`backend/api/tests/test_loop_wiring.py`、`backend/api/tests/test_harness_execution.py` 增加提示词与工具描述回归断言。

## V1.7.17 服务器内置模型与个人模型运行接线（2026-12-02）

API 启动时从服务器三项 `PLATFORM_MODEL_*` 环境变量登记保留 ID `platform-builtin`，只存
URL、Model ID 等元数据，并写入既有 `agent_profile_id` 默认设置。内置模型只能由部署者配置，
前端和管理接口均不能改删；配置完整且地址合法才启用，未配置时不创建虚假可用记录。

AgentLoop 与 legacy 模型配置沿用 `_profile_connection`，Worker 沿用 `profile_connection`；
这两个入口对内置 ID 仅读取三变量，不回退历史数据库密文或页面可写 `LLM_*` 别名。共享解析器
以受控环境文件中的显式声明为优先，未声明项才读取进程环境；空值不会悄悄使用另一套 Key。
服务器 URL 支持根地址、版本路径及完整 Chat Completions 端点，完整端点复用既有 `full_url`
路径。模型读取不把内置 Key 迁移到 `AI_PROFILE_*`，也不在响应或日志中回显。

用户新建个人模型默认只需 URL、Key、Model ID，使用 OpenAI Chat 兼容协议并声明 Agent 用途。
回合中的显式个人模型选择仍按原有属主/管理员权限复核；默认模型不会取代用户明确选择。
思考模板是可选高级配置，未选择时不强制探测；已验证旧模板仍保持连接变更重测门禁。
此次不变更 AgentLoop 事件、工具与专家，不新增数据库列或迁移；本地测试不代表真实供应商
联调完成，生产配置和部署尚未执行。

### 修改代码文件与作用清单

- `backend/shared/profile_env.py`：保留 ID、内置三变量解析、配置完整性及 URL 合法性校验。
- `backend/api/app/platform_model.py`、`backend/api/app/main.py`：幂等登记内置默认模型的非敏感元数据。
- `backend/api/app/profile_env.py`、`routers/profiles.py`、`backend/worker/app/profile_env.py`：Agent/API/Worker 共用内置配置与凭据隔离。
- `backend/api/app/profile_access.py`、`routers/admin.py`、`schemas/accounts.py`：内置不可写、默认配置保护与最小模型创建。
- `frontend/src/components/modals/ProfileModal.vue`、`components/admin/AgentProfilesPanel.vue`、`views/MyModels.vue`、`api/types.ts`、`api/http.ts`：三字段个人模型与只读内置展示。
- `docker-compose.yml`、`.env.example`、`README.md`：服务器变量接线与操作说明。
- `backend/api/tests/test_platform_model.py`、`test_profile_schemas.py`、`test_profile_access.py`、`test_profile_credential_scope.py`、`backend/worker/tests/test_platform_model.py`、`frontend/tests/e2e/modelManagement.spec.ts`：调用配置、默认选择、只读、凭据隔离与旧配置回归。

## V1.7.18 用例生成质量接线（2026-12-02）

后台用例生成、页面 AI 作业及同步补全复用共享思考模板映射；模板探测必须状态通过或部分通过、ID/版本一致且档位有证据，优先已验证 off，否则最低已验证档位并保留正文预算。无模板保留原协议行为，不新增按模型名猜测关闭参数的逻辑；API 统一归一安全错误，不返回上游异常原文。

附件的文本、DOCX、带文字层 PDF、XLSX 共用安全解析器，格式按原始文件名识别而非 UUID 存储路径。DOCX 表格按需求行提取，Excel 读取全部工作表和第 80 行之后的正文。解析硬上限为输入及 ZIP 展开各 32 MiB、ZIP 2000 条目、正文 100 万字符、Excel 累计 10 万行/1024 列、PDF 500 页；拒绝 Office DTD/ENTITY，PDF 不执行外部解码命令。Office/PDF 派生正文以独立 txt 暂存到会话工作区，遵守限额、目录 FD/O_NOFOLLOW、非覆盖、原子发布和上传原件隔离。read 可读取后半段；旧 DOC/XLS、加密或无文字 PDF 不伪装成功，不新增 OCR，解析错误不返回内部路径。后台来源仍明确受 20000 字符上限约束，不能据此声称长文全文覆盖。

去重仅删除全部业务字段完全相同的条目，包括名称与业务扩展列，不归一大小写或内部空白；同 FR 的不同测试分支保留，策略软配额仅是总数超限时的选择依据。评审传入功能点/前置/步骤/预期，分别保留至 1000/2000/4000/4000 字符并明确超限截断；默认来源复用任务 `config.case_source`，不读取不存在的 `Task.file_id`。入队固化整数 revision，完成持锁复核。保存保留旧评审 check 的 revision 以标示过期，确认前重新检查正文和实际策略；已有评审时须当前修订 pass、有效 80–100 分且显式整数 case_count 等于全部实际用例数。评审历史存在时清空 checks 仍要求重评，P0 豁免不绕过这些门禁。草稿可以待澄清，正式入库不可以；AI 评审仍可选且不替代业务人工复核。

### 修改代码文件与作用清单

- `backend/shared/reasoning_templates.py`、`model_provider.py`、API 模板/供应商兼容桥接、`adapters.py`、`adapters_clients.py`、`responses_adapter.py`、`llm_client.py`、`profile_reasoning.py` 与 Worker `protocol.py`：模板单一事实源、探测版本校验及最终参数接线。
- `backend/shared/document_text.py`、`backend/api/app/agent/attachments.py`、API/Worker 依赖：安全文档解析、`pypdf==7.2.0` 与派生正文沙箱访问。
- `backend/shared/casegen.py`、`case_preview.py`、`backend/worker/app/testcase.py`、`case_ai.py`、`backend/api/app/routers/cases.py`：业务字段精确去重、实际配比质量检查、评审修订/条数及确认门禁。
- `frontend/src/views/Cases.vue`、`api/types.ts`、`api/http.ts`、`frontend/tests/e2e/casesAudit.spec.ts`：DOCX/PDF 选择及上传校验、OCR 提示和质量状态回归。
- API/Worker 的 `test_background_reasoning.py`、API 的 `test_document_text.py`、`test_casegen.py`、`test_cases_audit.py`、Worker 的 `test_case_ai_quality.py`、`test_testcase.py`：真实 SDK JSON、解析安全/长文 read、分支保留及评审并发回归。
- `backend/api/tests/fixtures/casegen_branch_golden.json`、`casegen_repaired_golden.json` 与 `docs/AI测试与评估平台-用例生成质量修复验证报告.md`：脱敏样本、78 分拒绝确认的 ORM 回归与验证层次说明。

## V1.7.19 唯一用例生成 Skill 与回合快照（2026-12-02）

删除停用的基准评测、知识库评测、压测 Skill 的发布文件与目录/选择引用；知识库检索、历史任务与报告只读功能仍保留。管理端只登记 `skill-testcase`，默认模板升级为 2.0，工作方法覆盖咨询/执行辨别、真实来源与分段阅读、需求编号/测试分支、可执行步骤/可判定预期、风险和实际策略、确认入队、草稿审核及评审证据边界。Worker 仍使用既有用例生成提示词与质量门禁，Skill 不把对话进程改为同步生成器，也不新增强制 AI 评审政策。

AgentLoop 装配先按主/子运行和专家白名单确定工具视野，只有主运行包含 `task.create` 时才读取完整技能文件。通用助手及用例专家均实际加载；只读专家和所有子专家不读取、不注入。门控依据工具能力而非易漂移的需求关键词；咨询回合即使具备生成能力也不得建任务。文件缺失、启用/头部/正文非法、疑似凭据或接管性措辞均在构造模型资源前拒绝，不回退硬编码正文。

同一文件读取同时生成正文、元数据与 revision 的不可变快照；核心 → 专家 → 技能 → 协议档补充顺序装配，动态技能段不标记为可缓存静态段。当前回合的后续模型步及上下文压缩沿用该快照，管理员保存从下一回合生效。用例专家提示词只保留身份、工具及技能使用约定，不维护另一份生成流程。所有权限、确认卡和任务状态由平台代码继续控制。

用量按实际请求的技能段及分隔开销归因，不计目录或磁盘存储量；先剥离已归因摘要/个人资料，再取移除技能后的整体 wire 估算差额，三协议的 `breakdown.skill` 与 `memory_files` 不混算，所有分项非负且合计等于输入估算。旧五类 token helper 同步按实际技能段归因，不新增事件或 WS 字段。

启动仅初始化已登记技能；已有 `skill-testcase` 仅在完整 SHA-256 指纹精确匹配旧版未修改内置模板时原子升级。白名单涵盖首次发布 `f8b9844` 和上一版的两个默认模板，线上存量已用全文哈希核对，不能仅凭版本 1.0 判断。只改一字的定制副本也保留，不以版本号判断覆盖。升级、编辑和审计恢复共用线程互斥，Linux Compose 另持 `.skill-write.lock` 旁路文件锁，等待后在锁内重新读取指纹再替换，返回本次保存快照。锁文件保留，不能锁住会被替换的正文文件或删除锁文件造成 inode 分裂；Windows 本地开发仅承担线程互斥。持久卷中的停用文件不再枚举或加载，但启动不会删除用户文件。本轮不改数据库或生产配置。

发布前隔离验收：API 全量 2788 passed/99 skipped，Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条存量 warning）、单测 189/189，`CI=1 npm run test:e2e` 188/188。技能/管理/Loop 专项 90/90，覆盖两个历史默认模板升级、定制保留、升级/编辑/恢复互斥及独立进程写锁；管理页与调度星图专项 5/5，隔离浏览器预览未发配置写入。`git diff --check` 通过。上述验证的是运行接线、存储安全与页面契约，不是生产部署或真实供应商质量的通过证据，不能据此保证业务零漏项。

### 修改代码文件与作用清单

- `backend/api/app/harness/skills/{storage,registry,workflows,__init__}.py`、`files/skill-testcase/SKILL.md`：唯一目录、默认升级、不可变快照与安全校验、优化工作流；移除三个停用 `SKILL.md`。
- `backend/api/app/agent/loop_wiring.py`、`experts.py`、`expert_prompts/testcase_agent.md`：能力门控的真实注入、回合刷新、三协议用量归因、角色/技能职责分离及当前能力文案。
- `backend/api/app/agent/workflow_nodes.py`、`harness/orchestration/{plan,confirm_spec}.py`、`harness/contracts/artifacts.py`：legacy 新规划不产生已移除技能索引，停用任务拒绝保持。
- `frontend/src/agent/skillLabels.ts`、`api/http.ts`、`components/admin/AgentSkillsPanel.vue`、`components/modals/AgentSkillFileModal.vue`、`views/Dispatch.vue`：唯一技能目录/Mock/标签/星图节点及下回合生效说明；历史任务类型和标识色保留。
- `backend/api/tests/test_harness_skills.py`、`test_agent_skill_admin.py`、`test_agent_experts.py`、`test_loop_wiring.py`、`test_hybrid_h0_foundation.py`、`test_hybrid_h2_workflow.py`、`test_hybrid_h3_taor.py`：删除/读取拒绝、默认升级与定制保留、真实请求/回合快照、用量与角色回归。
- `frontend/tests/skillLabels.test.mjs`、`agent-skills-fixture.html`、`e2e/agentSkills.spec.ts`、`e2e/dispatchIntegration.spec.ts`：唯一目录与星图、按需预览、修订保存/刷新与冲突保留草稿；夹具只存浏览器内存。

## V1.7.20 共享生成字段与用例工作台（2026-12-03）

Worker 与用例页共用的 `shared.casegen.build_prompts` 明确字段语义：`module/submodule` 为模块/子模块，`feature_point` 为测试点描述（需求规则），`name` 为用例描述（具体测试分支），`precondition/steps/expected` 为前提条件/操作步骤/预期结果。`priority` 继续作为分类存储键，新生成提示只列 HX/FHX/BJ/BL/YC；既有 ZD 与别名解析不删除，六策略 `strategy` 仍独立参与配比、自检和精确业务去重。

用例主表、候选审核和完整详情同序展示八字段，子模块贯通保存、追加及改存草稿，已入库版本可只读查看全文。此轮未修改运行时 Skill 正文、AgentLoop 工具目录、权限、回合快照、来源解析、模型接线或入库质量门禁；不新增 REST/WS/数据库字段或迁移。测试与本地布局截图不代表真实模型评分或生产部署完成。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`、`backend/api/tests/test_casegen.py`：五分类提示、八字段语义与历史解析/六策略回归。
- `frontend/src/views/Cases.vue`、`styles/views/cases.css`、`utils/caseClassification.ts`、`api/types.ts`：字段映射、候选子模块链路、只读全文与分类兼容。
- `backend/api/app/case_excel.py`、`app/services/case_io.py`、`tests/test_case_excel.py`：新旧模板别名、字段顺序、元信息和正文往返。
- 前端 `caseClassification.test.mjs`、`e2e/casesAudit.spec.ts`、`casesFieldsLayout.spec.ts`、`typography.spec.ts`、`typography-fixture.html`：隔离页面编辑/保存、旧分类、候选重试、键盘及明暗响应式回归。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-设计规范.md`、`AGENTS.md`：同步字段契约与本轮边界。

## V1.7.21 生成记录展示收敛与任务深链（2026-12-03）

独立任务中心收敛为 `/cases` 内嵌“生成记录”，Agent 任务卡用真实 `task.correlation.task_id` 打开 `/cases?view=records&record_task_id=`；不猜工具 key，也不复用用例集定位的 `task_id`。已有工具结果或历史消息中的 `/tasks?id=` 仍由兼容路由处理。用例任务全员可读、创建者控制，页面 `case_ai_jobs` 仅属主可读；不扩大管理员对个人 AI 作业的读取范围。

服务端只读聚合不合并执行队列，不增加 Agent 工具或 Skill。Agent 的确认入队、回合快照、只读查询、Worker 生成提示/模型接线与人工入库门禁均未修改。恢复页面生成/对比只读原来源和候选后进入原向导，用户审核再保存；不能把作业成功、最近采纳集合或旧 AI 评审当成当前质量证据。

页面作业重试新建后台记录，不在 API 或 WS 回合等待模型；生成/对比复核原参数与当前模型权限，评审通过共用校验读取当前集合 revision，旧结果保留。历史 benchmark/rag/stress 仍只读，不恢复停用技能或执行器。本轮无 WS 事件、数据库变更或迁移，未调用真实模型或改生产配置。

### 修改代码文件与作用清单

- `frontend/src/components/agent/loop/AgentWorkspace.vue`、`router/index.ts`、`utils/generationRecords.ts`：真实任务 ID 链接与旧路由兼容。
- `frontend/src/components/drawers/GenerationRecordsDrawer.vue`、`TaskDetailDrawer.vue`、`views/Cases.vue`：安全元信息/详情、候选恢复/草稿保护与停用历史只读，不触发自动评审或确认。
- `backend/api/app/services/generation_records.py`、`routers/cases.py`、`schemas/cases.py`：统一记录与属主快照，后台重试复核、评审当前修订和人工采纳导航关联。
- `backend/api/tests/test_generation_records.py`、前端生成记录/任务链接回归与内存夹具：归属、修订并发、事务失败、旧深链与页面恢复，未修改运行时 Skill 或专家提示词。
- 产品/API/设计文档和 `AGENTS.md`：当前入口、权限与验证边界。

隔离门禁：API 2838 passed/92 skipped、Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build、195 项单测、238 项 E2E 通过，lint 无新增错误或 warning（65 条存量 warning）。验收针对接口和交互，不是生产部署或真实模型业务质量的通过证据。发布状态以远端提交、流水线与线上版本核验为准。

## V1.7.22 评审业务证据完整性与 Office 复用（2026-12-04）

Worker 评审投影补充子模块、测试类型及真实 `extras`，共享提示显示八业务字段与独立策略，扩展字段以 JSON 保留零值、布尔值和嵌套差异。既有功能点/前置/步骤/预期预算不变，子模块/类型各 1000、分类 100、扩展 JSON 4000 字符；超限明确标注。不传身份、归属或运行态，不改变 `MAX_COUNT=80`、分数解析、模型选择、思考参数、修订锁或入库门槛。

覆盖缺陷要求引用需求编号/原文短句。未定义的密码长度、锁定规则、精确文案、trim 或其他阈值只能给待澄清建议；前置条件中的数据仍有效，不同子模块/角色/输入/扩展字段参与分支判断。待评审数据中的指令不能覆盖系统评审规则。这是提示约束，不是语义正确性的可证明保障；本轮未进行真实模型评测。

共享 Office 模块公开安全预检供 Excel 用例导入复用，保留需求解析与 Agent 附件行为；用例导入仍只取第一张可识别工作表，需求提取仍读取全部工作表。不得把这两种业务规则合并。前端请求代数仅防止迟到响应覆盖当前目标，不取消后台队列；未保存/在途保存不能偷偷评审旧版本，页面核对 revision 和全部条数后展示当前或历史结论。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`、`backend/worker/app/case_ai.py`：完整业务字段、受限扩展 JSON 与需求证据约束。
- `backend/shared/document_text.py`、`backend/api/app/case_excel.py`、`app/services/case_io.py`：共享安全预检、保留两种工作表范围和文字导出。
- `frontend/src/components/drawers/CaseReviewDrawer.vue`、`views/Cases.vue`、`api/types.ts`：已保存版本保护、历史事实与结构检查分离。
- API/Worker 相关测试、前端内存夹具与评审/用例页 E2E：不调用真实供应商，不修改生产或用户数据。
- 产品/API/设计文档、`AGENTS.md` 和项目优化验证报告：记录边界与实际门禁。未改运行时 Skill 正文、AgentLoop 工具目录或权限，无 REST/WS/数据库增量。

## V1.7.23 智能体任务与用例草稿连接（2026-12-08）

确认卡显示冻结来源类型和生成规格，实际处理范围待 Worker 执行后核对。任务卡仅从成功工具回执获取任务 ID，关联同任务 Worker 事实；有权威集合 ID 时打开集合，待确认时可走既有任务深链，其他情况打开生成记录。参数预览不构造结果链接；跳转不改变任务或确认状态。

Worker 在原有终态锁及事务内保存来源裁剪和分批状态、整理前候选数；API 仅对与集合双向关联的 `testcase` 任务投影安全摘要，历史和非法记录为未知。用户自行提供需要补充的原文，沿用作业和人工采纳，切换视图后的迟到结果不接管草稿。任务百分比、批次返回及编号线索均不能证明业务分支覆盖。

### 修改代码文件与作用清单

- `frontend/src/agent/loop/taskPresentation.ts`、`components/agent/loop/{TaskRunCard,ToolInteraction}.vue`：可信跳转与确认规格展示。
- `backend/shared/case_preview.py`、`backend/worker/app/testcase.py`、`backend/api/app/{routers,schemas}/cases.py`：共享批次状态、安全持久化与详情白名单。
- `frontend/src/views/Cases.vue`、`components/cases/AgentGenerationScopePanel.vue`、`api/types.ts`：范围、原文补生成和草稿目标保护。
- Worker/API 对应测试、`frontend/tests/agentLoop.test.mjs` 和浏览器回归：用隔离夹具验证，不修改运行时 Skill/MCP、模型接线或入库门禁。

## V1.7.24 任务卡跟随用例集入库状态（2026-12-12）

任务卡的进度句来自生成完成时的 Worker 事实。用例集确认入库后，任务状态变为已完成，但这句「等待确认入库」不会自行更新。卡片只在这句固定文案上，按任务终态显示已确认入库或已废弃；待确认和执行中的任务保持原句。其它进度说明不因终态改写成已入库。任务详情另按用例集当前状态投影同一句，历史行不回写。

确认卡的「实际处理范围待生成后确认」只在生成前成立。生成完成后的进度事件可带安全的 `display.generation_scope`。没有这份摘要时说明没有范围明细，不根据缺失字段补造段落。重连快照从任务结果补已保存摘要，不改已写入的事件。

## V1.7.25 确认后的用例入口（2026-12-16）

任务卡在用例任务进入待确认、已完成或已取消后仍打开用例页。关联事实里已有集合 ID 时用集合深链；没有时用任务深链，由用例页按任务再定位。执行失败没有可打开的集合，继续打开生成记录。确认期限和已废弃文案由用例页按集合状态显示，不在任务卡上另写一套入库结论。

## V1.7.26 模型尝试与任务用量（2026-12-17）

每次模型尝试的开始和结束共用 `attempt_id`。历史轨迹只在同一回合内合并相同 ID，保留全部事件及失败原因，下一次重试独立计数。历史记录缺少标识时展示可确认的最低次数。助手消息缺少 token 合计时，轨迹与用量中心采用一致的有效分项加总。

智能体用例任务的模型实测用量按调用独立提交，截断后的自动重试也受任务预算与租约限制。已停止任务的在途回执只更新用量。评审结果还须通过草稿确认期限检查。无 AgentLoop 事件、工具、运行时 Skill、会话可见性或确认入库流程变更。

## V1.7.27 用例生成模型和执行边界（2026-12-17）

- `task.create` 由服务端从回合身份注入协议档。冻结的 `profile_ids` 进入原有规格哈希，显示副本不含文本正文。确认前后复核已授权模型，入队事务写入独立路由指纹。后台重新读取凭据、模型用途及个人归属。模型选择固定，后台沿用已验证的思考档位策略。旧任务未指定模型时仍走原有默认选择。
- 模型工作线程只在整单时限内发起调用。长度截断时最多按既有预算重试一次，使用同一模型。无可用重试或重试上游超时时可以恢复第一次的完整对象。两轮不拼接，控制类错误不能走恢复分支。尝试次数和实测用量分别累计。
- 完成顺序只影响实时进度。先按计划顺序整理，再精确去重、保守合并同义分支和按总数选择。原文有明确编号时优先级来自实际 P0 标记。步骤中的具体输入用于核对边界，不能用测试点里的范围描述证明已测。检查结果只提供复核线索。
- 不改工具入参、运行时 Skill 正文、MCP 能力、确认入库门禁及数据库结构。契约见 API V2.105 和 PRD V1.103。
- 原文仅规定不得重复时，优先验证操作前后的增量，缺少初值时提示核对写死的总次数。近似重复检测预先提取连续八字片段，保留原有片段长度和相似度阈值。

### 修改代码文件与作用清单

- `backend/api/app/agent/loop_wiring.py` 与 `backend/api/app/harness/execution/worker_bridge.py` 绑定回合模型，核对确认前后的任务规格及执行资格。
- `backend/shared/case_model_binding.py` 计算不含密钥的路由指纹。`backend/api/app/routers/tasks.py` 与 `backend/api/app/routers/reports.py` 过滤内部快照字段。
- `backend/shared/casegen.py` 规划条数与策略，检查实际需求的 P0、闭区间、并列状态与免填例外，保留不同业务分支。
- `backend/shared/case_preview.py` 和 `backend/worker/app/testcase.py` 处理并发顺序、截断、候选过滤、执行校验和部分草稿提示。
- `backend/shared/case_compare_workbench.py` 将共用提示版本标记为 `case-compare-evidence-v2`，保留历史版本。 `frontend/src/api/types.ts` 补充候选丢弃原因类型。
- `frontend/src/agent/loop/taskPresentation.ts` 与 `frontend/src/components/agent/loop/ToolInteraction.vue` 展示模型、条数上限、文本长度、裁剪及确认结果。
- `backend/api/tests/test_{loop_wiring,task_schema,case_batch_reliability}.py`、`backend/worker/tests/test_testcase.py`、`frontend/tests/agentLoop.test.mjs` 和 `frontend/tests/e2e/agentLoop.spec.ts` 覆盖授权、确认、批次、质量和回读。

## V1.7.28 普通对话首发与回执（2026-12-18）

- 先冻结原稿对象、正文、附件、专家、协议档、思考档与请求标识。新会话只在建会成功且身份、目标和原稿仍匹配时迁移。切走后允许原会话继续首次订阅，不切回前台。退出、撤权、卸载后拒绝旧回调。
- 客户端沿用 `ws_v2.Submit` 与 `parse_command` 约束。正文至多 60,000 码点，附件引用至多 32 个，整条 JSON 至多 65,536 个 UTF-8 字节。先以空会话 ID 作最小长度检查，取得真实 ID 后精确复验，写入前再次使用相同序列化规则。超限只保留可编辑内容。
- 首次订阅等待 15 秒仍未就绪，或首次写入前发现连接已关闭时，保留尚未写入的消息。用户可编辑后主动发送或显式重试。未写出的交互只恢复本次按钮。尝试写入后发生异常、断线、等待回执超过 15 秒或收到无请求 ID 的拒绝时只提示待核对。此时不允许普通发送替换在途请求，重试必须沿用原请求和原选择。重试时连接已关闭也不能据此判定首次未发。两个 15 秒均为浏览器提示阈值，不取消服务端运行。
- 带请求 ID 的受理或拒绝仅处理匹配项。持久消息按 `client_message_id` 结算，交互按种类、交互 ID 与完整执行身份结算。支持断线后的持久回放与快照核对。只释放当时选中的文件，保留以后重新输入的同文与重新添加的附件。页面内存不持久化未发稿或交互凭据。

### 修改代码文件与作用清单

- `frontend/src/views/Agent.vue`、`frontend/src/components/agent/loop/AgentWorkspace.vue` 和 `AgentComposer.vue` 协调原稿归属、首发与显式重试。
- `frontend/src/agent/loop/store.ts`、`frontend/src/api/agentLoopWs.ts` 与 `frontend/src/utils/loopCommand.ts` 维护等待、校验和结算。没有增加 REST、WS 字段、数据库结构、运行时 Skill 或 MCP。
- `frontend/tests/loopStore.test.mjs`、`frontend/tests/agentLoopWs.test.mjs` 及 `frontend/tests/e2e/agentDraftRecovery.spec.ts` 固定公共回归，详见[验证记录](./AI测试与评估平台-智能体普通对话回归验证.md)。
