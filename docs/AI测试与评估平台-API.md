# AI 测试与评估平台 — API 契约

> V2.113（2026-12-19）：模型接入增强。协议档新增可选 `custom_headers`（只写不回显，`ProfileOut` 仅返回 `custom_header_names`，值保存在受控环境文件并贯穿目录探测、探活、API/Worker 实际调用；跨源不复用）。新增只读 `POST /api/profiles/model-metadata`（能力登记表优先、models.dev 公共目录降级）与 `POST /api/profiles/{id}/quota`（仅支持固定第一方端点的 DeepSeek 余额和 Kimi Coding Plan 额度，其它供应商返回 `supported=false` 与控制台提示）。用量中心新增 `POST /api/usage/pricing/sync`，`/api/usage/summary` 与 `by_model` 增加参考费用、已定价/未定价 token 和价格目录同步时间；未命中同端点公开单价时保持 `null`，不冒用原厂或其它网关价格。无数据库迁移。

> V2.112（2026-12-19）：`POST /api/profiles/fetch-models` / `POST /api/profiles/models` 增加可选请求字段 `models_url`，用于精确覆盖模型目录地址；必须与 `base_url` 同源，并按完整 URL 执行格式与 SSRF 校验。模型目录探测补充版本段优先、Anthropic 兼容子路径回退、阿里云 `apps/anthropic` 同源 `compatible-mode/v1/models` 目录、Codex `models[].slug` 与 Gemini `models/` 前缀解析，并默认过滤 new-api 声明的图片/视频/向量/重排非对话模型。

> V2.110（2026-12-19）：需求变更影响响应增加用例定位字段 `module/submodule/feature_point/priority`，集合摘要增加 `revision/review_state/expires_at/active_review_request_id/can_request_review`。`can_request_review` 只投影当前草稿、期限与在途评审状态；实际发起仍由 `POST /api/case-sets/{set_id}/review-requests` 在行锁内复验角色、修订和并发。无新增路径、迁移或权限变化。

> V2.109（2026-12-19）：受控试点反馈改为服务端持久化，新增 `GET /api/pilot/feedback/mine`、`POST /api/pilot/feedback`、`GET /api/pilot/feedback/summary` 与 `pilot_feedback` 表；`/api/health` 区分部署目标 `commit` 与复用镜像的 `image_commit`；旧 `/ws/agent` 在短票与账号已通过、但缺历史会话或误用 v2 会话时，先完成握手再返回约定关闭码 4400。

> V2.108（2026-12-18）统一取消任务、成员管理和用例集写回执的可见字段与权限。需求关联受草稿期限约束。明确未指派通知、改派、账号在生成期间失效和数据集导入恢复语义。恢复导入的审计明细新增 `previous_import_id`，Owner 和 Admin 可见。无新增 REST/WS 路径、顶层字段或数据库迁移。

> V2.107（2026-12-17）三端角色开发评审修订：管理概览增加 `users.by_role`（启用/停用分列，未知角色归 `unknown`）；`ProfileOut` 增加 `can_use/can_check`，Admin 查看他人个人模型时只返回名称/模型/归属/状态元数据；Owner 成员审计接口套用 Owner 动作白名单；取消待确认任务联动 `case_set_cancel` 审计与 `case_set_cancelled` 通知；目录工作台补齐导入/重试/拒绝/发布入口并修正受控解析器 ID。既有路径、错误码与数据库结构不变。

> V2.106（2026-12-17）三端角色完整契约（Admin / Owner / User）：新增 Owner 审计与角色灰度观测、评审改派、站内角色/待确认/终态通知、目录治理工作台查询、MCP 健康检查限流审计；新增迁移 `7f3c4d9e2a11`（角色拒绝计数、作业能力码快照与 Owner 查询索引）。`ROLE_ENFORCEMENT_MODE=off/audit/enforce` 默认 `audit`，非法值按 `enforce` fail-closed。接口细节见文末 V2.106。

> V2.105（2026-12-17）智能体用例确认卡可选展示生成模型，明确按回合绑定、部分批次与重试语义，详见文末。

> V2.104（2026-12-17）修正智能体用例任务预算、到期评审、模型尝试次数与 token 统计。历史轨迹及版本列表仅取所需字段。现有 REST/WS 路径、字段、错误码集合及数据库结构不变，详见文末。

> V2.103（2026-12-16）：创始人审计修复批次（无新增 REST/WS 路径、事件 kind、关闭码或数据库迁移；stream schema 保持 `agent-loop-stream.v2.3`）。本批对外可观察契约变化如下：
>
> - **上传并发闸门与有界读取**：`POST /api/datasets/{id}/upload`、`POST /api/case-sets/import`、`POST /api/case-sets/{id}/import`、`POST /api/kb/{id}/documents`、`POST /api/kb/{id}/gold-qa` 共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」（不排队；已有目标资源的归属/发布状态与成员鉴权先于获取名额）；文件读取最多到大小上限 + 1 字节即拒绝，已声明大小超过上限时不读取请求流。数据集 CSV 改为严格语法（未闭合引号、引号后非法字符、坏表头、数据列多于表头、单元格超过 131072 字符均整文件 400 `VALIDATION`），行数超过 20000 在解析中提前拒绝；JSONL 保持 CR/CRLF/LF 换行兼容。
> - **必填字段显式 `null`**：`PUT /api/datasets/{id}` 的 `name`/`metric`/`column_schema`、`PUT /api/case-sets/{id}` 的 `name`、`PUT /api/profiles/{id}` 的 8 个必填字段（`name`/`protocol`/`base_url`/`model`/`usages`/`context_window`/`max_output_tokens`/`tool_call_mode`）显式传 `null` 返回 400 `VALIDATION`；可空字段的既有清空或保留语义不变（`folder_id: null` 仍表示移出目录，`column_schema: []` 仍表示清空扩展列）。
> - **成员目录脱敏**：`GET /api/users` 仍登录可读；非管理员查看他人记录时 `email`、`last_login_at`、`last_login_ip` 返回 `null`（键保留），管理员与本人返回实际值，分页、排序与 `total` 不变。
> - **协议档诊断权限与同步模型名额**：`POST /api/profiles/{id}/check`、`GET /api/profiles/{id}/models`、`POST /api/profiles/models` 与 `/fetch-models` 带 `profile_id` 时仅 admin 或本人个人模型属主可调用；他人个人模型仍按不存在返回 404 `NOT_FOUND`，普通成员对平台模型返回 403 `DENIED`。探活、思考模板探测（`probe-create`/`probe-update`）、模型目录请求与既有同步模型接口、外部 Chat 检索（`POST /api/kb/{id}/query` 的 `kind=external_chat` 分支）共用进程内同步模型名额（`max_inflight_model_calls`），名额耗尽返回 429 `RATE_LIMITED`「当前 AI 请求较多，请稍后再试」。
> - **工作区文本写入配额**：`PUT /api/workspaces/{id}/files/content` 与 `POST /api/workspaces/{id}/files/file` 在 workspace 行锁内按 UTF-8 实际字节核验 `workspace_quota_bytes`（覆盖写入先扣除被替换文件的旧大小），超限 400 `VALIDATION`；错误文案改为可读单位（B/KB/MB），与上传接口共用同一文案格式。SSH 写回不受本地配额约束。
> - **预览种子环境门禁**：仅 `development`/`dev`/`local`/`test`/`testing` 环境启动时自动播种预览数据；`production`/`prod`/`staging`/空值/未知环境不播种；任何环境仍清理保持原名的旧演示 Worker 节点。
> - **评审通知关闭**：评审正文或列定义变更使待审请求失效，以及 `POST /api/case-sets/{id}/review-requests/{request_id}/withdraw` 关闭待审请求时，原 `review_requested` 通知同步改为 `review_closed`（标题「评审请求已关闭」、清空 `link`，保留原 `read_at`）。
> - **WS v2 审批展示与认证版本**：`approval.requested` 新增可选 `permission_tier`、`risk_level` 与按工具字段白名单重新生成的安全 `display`（ToolDisplay v1；仅 `interactions` 授权者可见，未授权仍为 `{restricted:true}`；无 `args` 的旧/手工事实不生成 `display`，历史已持久化审批事实不回填）。`RESTRICTED_TYPES`（`approval`/`question`/`task_confirmation` 的 `requested`/`resolved`）与 `resync.required` 帧发送前实时 `authorize`、不复用 1 秒缓存；`trace.*` 保持逐帧实时授权，普通语义/流式增量仍用短时缓存。握手记录 `auth_version`，`authorize`/`attach`/`snapshot`/`execute_command` 及发送/轮询路径携带并比较；停用、删除或 `auth_version` 变化后命令返回 `command.rejected`（`code=UNAUTHORIZED`，沿用既有权限拒绝文案），读流/发送/运行失败按既有路径关闭 1011。旧版 `/ws/agent` 每条消息解析前用独立短会话复核成员 id、`disabled` 与 `auth_version`，失效关闭 4401「成员不可用」，复核查询异常关闭 1011「成员状态复核失败」；改密、重置密码、停用成员会立即关闭该成员当前进程内的旧协议长连接（4401）。
> - **Worker 消费前账号复查**：Worker 消费页面 AI `generate`/`review` 作业与 `testcase` 任务前复查发起账号仍存在且未停用；缺失或停用以 `NOT_FOUND` 失败且不调用模型（页面 AI 文案「发起账号不可用，作业未执行」，用例任务文案「任务发起账号不可用，任务未执行」；用例任务发起账号行已不存在时不写失败通知，避免用户外键回滚终态）。`compare` 原有校验顺序与文案不变。
> - **用例分批计划**：计划目标总数严格等于 `max_count`（内部封顶 80）；小节数多于目标条数时按原顺序合并相邻小节为恰好 `max_count` 组，合并组不约束 `module`；仅当 `max_count ≥ 6 × 小节数` 时每节目标不少于 6 条。
> - **工具与外部调用时限**：`grep` 改为独立只读子进程执行，总时限 15 秒（超时 `TIMEOUT`「grep 搜索超时，请缩小范围或简化正则」）；跳过含 NUL 的二进制文件，超过 10MB 的文件跳过并置 `truncated=true`，超长行仅匹配前 65536 字符并置 `truncated=true`；外部 Chat 检索与 `web_fetch`/Firecrawl 响应体读取增加墙钟总时限（超时 `TIMEOUT`），响应头与重定向阶段仍只受单次 socket 超时约束。
> - **前端侧（非 API 契约）**：同步模型调用等待统一为 260 秒，协议档探活与模型目录为 45 秒；无响应超时转为中文 `TIMEOUT` 提示，主动取消与普通网络错误保持原样。

> V2.102（2026-12-15）：全项目深度审查修复（无新增 REST/WS 路径、字段或迁移）。`GET /api/sessions/{id}/messages` 的 `pending_confirm`/作者字段只对交互卡作者或历史无作者卡返回，团队其他成员读取为 `null`。`GET /api/usage/summary.recent` 只返回当前成员可见且未删除的会话（本人、团队或管理员）；总量与按模型/成员聚合不变。`POST /api/case-sets/{id}/requirements/link` 拒绝同一 `case_item_id` 重复出现；评审结论仅调整用例顺序不再视为新正文，不能解除「要求修改」。目录 release 的 `manifest.artifacts` 最多 50 个。模型目录探测不跟随重定向（同源重定向也会重新校验端点），并限制响应 5MiB/总时长 30 秒；外部 Chat 与 Worker 协议调用同样不跟随重定向并拒绝链路本地目标。
>
> V2.101（2026-12-15）：历史版本恢复不继承 AI 评分，原评审仍可在原集合与快照查看。恢复稿沿服务端记录的来源链读取生成任务；已知派生来源不可核验时不得按手工草稿放行。恢复稿不联动原任务状态。
>
> `POST /api/case-sets/{id}/ai-review` 可显式传 `source_baseline_id` 选择已确认的共享需求基线，与原文、文件来源互斥；省略时仍优先读取生成来源，无来源时只评审结构。已指定基线为空或未确认时拒绝，重试重新校验并读取同一基线。该选择不修改用例集绑定，`source_job_id` 仍仅作导航。
>
> 覆盖明细增加 `stale_case_ids` 与同序的 `stale_case_names`（当前用例名称，仅供核对）；覆盖率与需求变更影响只计入仍对应已人工核对正文的关联。正文修改后保留旧关联供重新核对，顺序变化不使其失效，历史关系没有核对证据的也按待复核处理。人工保存关联必传 `expected_revision`，与返回的覆盖快照 `case_revision` 一致时才接受；可传 `reverify_only=true` 仅复核指定的现存关联，不替换或删除其他关联。
>
> 评审工作台增加 `confirmation_method`（`human_review` / `direct` / `unknown`，未入库时为 null）。新确认记录实际方式，历史无可核验的修订或确认方式时返回未知。保留 `review_state` 与原看板口径。无新增 REST/WS 路径。

> V2.100（2026-12-14）：导入作业幂等口径与 `reused` 字段说明，不新增路径、字段或迁移。`POST /api/dataset-imports` 的完全相同的请求返回 202 并带回原作业（无论原作业是否已完成）；条件不同的新请求在目标数据集有未完成导入时返回 `CONCURRENCY`。只按 `target_name` 导入时，在全员的数据集里按名称精确匹配已有数据集，`folder_id` 不参与匹配。202 响应的 `reused` 是既有字段，本次补写说明。同时补充 release `metadata` 中 `scenarios`、`language` 的类型口径（提供时必须是字符串列表），登记或修订 release 的请求体含 NaN 或 Infinity 时返回 400 `VALIDATION`。

> V2.99（2026-12-14）：`GET /api/users` 仍按 offset/limit 分页（默认 0/50，limit 最大 200），按创建时间和 ID 倒序稳定排序；响应和鉴权不变。

> V2.98 目录与采纳保存（2026-12-14）：`GET /api/case-sets` 支持 `page`、`page_size`（1–500）与名称 `q`，按创建时间、ID 倒序稳定分页，`total` 为筛选后的总数；旧客户端不同时传两个分页参数时最多返回 500 条。集合与任务深链独立读取，未登录只回跳站内目标。质量看板的旧 `approved_*` 指当前状态为已通过的集合，包含直接入库，不能据此推算人工评审通过数。
>
> 新建候选和批量保存均可传 `save_intent_id`（1–64 位 ASCII 字母、数字、下划线或连字符）。按当前成员和标识唯一保存回执，同标识的操作、目标及规范化内容相同则重放原结果，不同则 `CONCURRENCY`（409）；并发请求等待同一事务，失败回滚不占用标识。`GET /api/case-sets/adoption-intents/{intent_id}` 只查询本人已提交回执，返回 `{operation,case_set_id}`；404 也可能是原请求尚未提交，不能证明失败。已删除集合不通过回执读取。另存应生成新的标识；省略标识的旧客户端保留原行为，不能获得重试去重保证。回执保存原响应快照以支持重放，与用例正文一样应纳入数据库备份和数据保留管理。

> V2.97 评审终态一致性（2026-12-14）：用例集废弃、否决、软删除、关联任务取消或确认超时会在同一事务关闭待审请求，记录关闭原因和时间，清除活动负责人；系统到期的 `decided_by` 为 `null`。已结束的结论与意见保留。对应的原待评审通知改为 `review_closed`，不再指向失效操作；重复处理不新增通知。原有任务状态与进度联动继续生效。只读盘点工具可列出历史终态、删除或到期集合中的 pending 请求，历史修复另行决定。

> V2.96 AI 评审原子提交契约（2026-12-14）：AI 评审仅对可编辑草稿入队；同集合、同修订只保留一个有效在途作业。本人重复请求返回已有 `job_id` 和状态供继续查看；其他成员只收到 `{status: "in_progress"}`，不返回他人作业编号、来源或模型信息。当前修订的评审排队或运行且租约有效时暂缓确认入库。Worker 在模型调用结束后依次锁定用例集和作业，重新核对集合状态、修订、作业身份及有效租约，并在一个事务同时保存评分检查项、评审历史和作业成功结果；过期、失效和已结束作业不得更新评分。本人作业的安全诊断记录执行耗时、每次上游尝试耗时和有原始依据的 token 用量；任一尝试用量缺失时汇总为 `null`，不能填零。成功诊断位于 `result.diagnostics`，失败诊断位于详情的 `diagnostics`；回收后迟到的安全诊断可能稍后补齐。失败作业保留错误原因及可得诊断，不保存模型响应原文，旧评审记录不删除。

> V2.95 人工评审修订契约（2026-12-14）：发起和提交结论都必须传 `expected_revision`，同时校验评审请求绑定的正文修订；旧客户端缺少修订时拒绝写入。请求保存当时的用例与列定义快照，工作台返回当前 `revision`、各请求 `revision` 以及 `outstanding_requests` 中尚未解决的要求修改。正文或列定义变更后旧通过不再适用，旧进行中请求关闭。`GET /api/case-sets/{id}/review-requests/{request_id}/diff` 返回 `available`、`base_revision`、`current_revision`，快照可用时另返回增删改数量、截断标记、行差异及前后列定义；历史快照缺失返回 `available=false`。`POST /api/case-sets/{id}/review-requests/{request_id}/withdraw` 传 `reason` 和 `expected_revision`，可关闭待审请求或撤回未解决的要求修改；操作留审计。已发起的人工评审待完成或明确关闭后才能确认入库，未发起评审的草稿仍可直接确认。重提和空保存不解决要求修改；新内容通过复核或明确撤回才能解除确认门禁。历史请求缺少修订或快照时按未知处理，不能推断已复核。

> ⚠️ **当前接口边界（2026-09-28）**：仅测试用例生成任务可新建和重跑；Benchmark、RAG 评测与压测写入口停用，历史任务和报告只读保留。本文旧评测字段与示例仅用于解释历史数据；冲突时以 §3.8、§3.9、§3.10、§5 当前契约及 V2.34–V2.46 修订为准。
>
> **文档维护提示（2026-09-11）**：部分章节含已删除模块的历史引用（如 `agent/react.py`、`plan_solve.py`）；当前实现与接口以 `AGENTS.md` 状态地图及本文最新修订为准。

| 项目 | 内容 |
| --- | --- |
| 文档版本 | V2.109 |
| 本轮审查日期 | 2026-12-19（试点服务端反馈、部署版本可观测性与旧 WS 关闭码） |
| 上一轮审查 | 2026-12-18（V2.108 任务、成员与集合写回执统一裁剪） |
| WS v2 修订日期 | 2026-09-26（§4A，摘要安全用量元数据与 v2.3 目录） |
| 对应 PRD | V1.110（功能唯一权威） |
| 对应设计规范 | V1.37（用例工作台；确认后仍打开用例集，过期与废弃文案分开） |
| 对应 Agent 说明书 | `AI测试与评估平台-Agent开发文档.md` V1.7.25（AgentLoop 单入口；JSON 仍以本文为准） |
| 对应前端计划 | AgentLoop 前端计划 V0.5 |
| 对应后端计划 | V1.5 |
| 撰写日期 | 2026-08-18 |
| 本轮修订 | 2026-09-26：V2.28 个人长期记忆的主动保存、查看、更正、撤回与私有主会话召回；复用既有 PostgreSQL 记忆表，暂不接向量或自动抽取。 |
| 最近修订 | 2026-09-03：V1.67 混合引擎执行落地（H2 Workflow DAG / H3 Agent TAOR）：恢复持久事件 `tool_call` / `tool_result`（payload 见 §4.3，ToolCard 只渲染脱敏摘要，观察全文不进任何事件）；`response.completed` 的 `engine` 从「分流结论」升级为「真实执行引擎」——`workflow`（H2，W0–W7 硬编码 DAG）与 `agent`（H3，plan→discover→orchestrator⇄tools 单图内 TAOR）均已真实执行，`agent_id` 审计随 Worker 目录（§3.6.3）供归属核验；`thought` / `tool_progress` / `tool_output_delta` / `confirm` / `clarify` 仍不产生。历史 `ws_events` 中的旧工具事件仍不重放。 |2026-09-03：V1.66 混合引擎 H1 Router 审计契约：`response.completed` payload 新增可选 `engine` / `router_confidence` / `router_reason`（仅 `hybrid_engine_enabled=true` 时出现，旧客户端忽略未知字段即可）；新增 `GET /api/agents` Worker 只读目录（§3.6.3）。本版不新增 WS 事件名、不恢复 `thought` / `tool_*`；`workflow` / `agent` 引擎在 H1 阶段降级按 `chat` 执行，`engine` 如实记录分流结论并经 `router_reason` 标注降级。2026-09-02：V1.65 工具契约加固（T1–T3）：JSON Schema 子集新增 `minItems`/`maxItems` 并为 8 处数组参数补上限；`output_schema` 从装饰字段升级为强制契约（注册期拒绝未声明，运行期按声明比对展示投影）；`platform.tasks` 三工具补全 `output_schema`；移除 `/api/mcp/tools/{name}/code` 端点与 `code_snippet` 字段。2026-08-28：V1.53 `web_fetch` 直抓路径接入 trafilatura 正文提取：可读性算法识别文章主体，保留标题层级/链接/图片/表格，未安装或提取失败降级回内置 `_TextExtractor`；提取真实产出 Markdown 时才声明 `format=markdown`（§4.3.1）。V1.52 优化 `web_fetch` 长文完整性与卡片预览：模型正文预算 8,000→60,000 字符，卡片预览与 `read` 同源对齐 `TOOL_PREVIEW_MAX_CHARS` 并随 `web.preview_limit_chars` 下发，直接抓取字节窗口 256KB→1MB（§4.3.1）。2026-08-27：V1.51 新增持久事件 `session_title`（§4.3）与会话标题 AI 生成契约（§4.3.2）：默认标题会话首条消息后由 Agent 协议档弱结构化生成标题并落库广播，修复标题不持久化问题。V1.50 统一 Agent 文本附件 staging 与 `read` 的 20MB 边界；`read` 模型窗口为 2,000 行 / 600,000 字符。V1.49 协议档新增 `max_output_tokens`（256–131072，默认 8192），创建/更新/列表/详情均支持；Agent 模型调用从协议档读取输出上限，长文档总结/导出类任务可调大避免回答被截断。2026-08-26：V1.48 同轮多调用默认串行，灰度开启后仅 `read`/`web_search`/`web_fetch` 可并行，回填按原始 `call_id`。V1.47 新增 `GET /api/agent/metrics`，不含正文/参数，不新增 WS 事件。V1.46 明确 native 一次 ToolCall 结束当前上游响应，结果回填后再请求，不新增事件名。V1.45 思考链只下发可展示摘要，隐藏 CoT（`Here's a thinking process` / `Analyze User Input`）由服务端替换，不原样推给前端。V1.44 ToolCall 在执行前持久化，新增瞬态 `tool_progress` / `tool_output_delta`，并冻结原生工具的输出 Schema、权限边界和失败恢复字段。V1.43 思考增量允许合并下发；有思考链时 `think_final` 在 `response.completed` 之前。V1.42 Direct `/help`、未知斜杠与图内防御提示在业务事件后必须再发 `response.completed`（成功 `stop`，校验/防御 `error`），结束整轮生成态。V1.41 确认卡预填与 `confirm_ack` 入队前丢掉已删除的协议档/数据集/知识库 ID，避免 Worker 再报「协议档不存在或已删除」。V1.40 `/cancel` 与 `/stress` 按 §4.4 解禁（仍走 `user_message`）：`/cancel` 取消本会话非终态任务，`/stress` 发出质量任务确认卡且 `with_stress=true`，禁止 `kind=stress`。V1.39 原生工具卡片收起态副标题统一为 `ToolCall`，不在卡片摘要区回显文件路径、命令或写入内容；详细参数仍在展开区展示。V1.38 明确原生基础 ToolCall 卡片使用英文工具名，展开区统一显示 `ToolCall` 与 `输出`，文件、命令和代码/文档结果使用行号展示；MCP/平台短工具仍按下方中文名映射。2026-08-24：V1.24 修复 Agent 附件上下文链路：服务端校验文件归属并在模型窗口解析文本、PDF、DOCX、XLSX，图片按三协议图文内容块发送；历史消息附件补齐安全元数据，前端可在刷新后继续预览。同步调整输入框内附件按钮与用户消息附件位序。V1.23 扩展 Agent 附件契约，支持图片、Word 文档与多附件拖拽上传；保留 `POST /api/files` 后再以既有 `file_id` 引用的消息链路，补充图片缩略图、PDF/文本预览与 Office 文件打开/下载说明。V1.22 修复 V1.21 遗留：§4.4 标题「仅此三条」改「仅此四条」、§9 禁止清单「第四种」改「第五种」并补四类上行事件枚举、§4.3 `tool_result.source` 语义对齐 M7 `Observation.source`（溯源标识字符串，非 short\|long 枚举）、§4.3 共享流规则补 clarify/plan/confirm 持久化广播说明、§4.4 clarify 多副本限制注明、§9 Ask/Plan 补注非 Harness plan 事件；V1.20 及更早版本沿用历史修订记录。 |
| 适用范围 | V1.0：浏览器 `web/` ↔ `api`；全域 REST + WS 接口规范 |

> V2.94（2026-12-14）：需求变更影响分析的集合和用例总数覆盖全部有效关联；同一用例关联多项变更时只计一次，`cases` 保留各条变更原因。集合明细超过 100 条或原因明细超过 1000 条时 `truncated=true`；恰好达到上限不截断。新增需求、没有关联的需求仍须人工核对。无新路径、字段或迁移。
>

> V2.93（2026-12-13）：全模块审查修复批次，不新增路径/字段或迁移。① `GET/PUT /api/mcp/media-config` 与 `/api/admin/workspace-guards*` 仅管理员可访问，普通成员返回 403 `DENIED`。② `POST /api/case-sets/{id}/ai-review` 对超过 80 条的集合返回 400 `VALIDATION`（Worker 同样拒绝，避免评审覆盖条数小于集合条数导致确认永久失败）。③ `POST /api/case-sets/{id}/confirm` 在 `review_state=changes_requested` 时返回 400；确认/废弃会关闭未完成的评审请求，已确认或废弃的集合不能再提交评审结论。④ 协议档保存、探测、取模与连通检查拒绝链路本地/云元数据地址；`MODEL_BLOCK_PRIVATE_ENDPOINTS=true` 时额外拒绝全部内网/回环地址，`MODEL_ALLOWED_PRIVATE_HOSTS` 可放行显式登记的内网模型主机。⑤ 数据集 staging/版本行不再让来源 `extras` 的 `id/row_no/row_status/warnings/provenance` 覆盖平台稳定字段。⑥ 工具失败日志不再记录 command/content/url 原文；bash 在私有挂载树内只暴露当前工作区 scope。⑦ 活动统计区间最多 92 天；会话列表保持返回全部可见会话（按 500 条分批预取活动任务）；数据集导入 `INTERNAL` 失败可重试；已发布版本行按与投影一致的空文本规则响应 `pending_complete` 筛选；软删除用例集不再出现在搜索、评审与需求绑定路由；版本回滚按统一 `incomplete_case_fields` 重算待补全。⑧ bash 的“总是允许”按权限档隔离，低档授权不再顺带放行高档破坏级命令。⑨ 登录限流不再淘汰已锁定身份；未知/停用账号执行一次 bcrypt 降低枚举时间差；单 IP 失败审计每 5 分钟最多 100 条。⑩ `GET /api/tasks` 列表的 `config.case_source` 只返回 `text_chars`，不再返回来源原文（详情接口仍返回完整快照）；远程目录单层超过 2000 条返回 `VALIDATION`，避免无界读取。以上均为安全与一致性收紧，历史数据不改写。
>
> V2.92（2026-12-13）：不新增路径或字段。`max_running_tasks` 在 Worker 领取时与运行数同一把 PostgreSQL 事务锁生效，运行中的 testcase 与页面 AI 之和不得超过该值；V2.89 里「多副本并发领取不是跨进程原子上限」不再作为现行口径。`default_max_usd` 与已有 `stress.price_per_1k_tokens` 用于用例任务的实测 token 记账，超过上限时任务 `failed` 且 `error_code=BUDGET_EXCEEDED`。用量中心仍只返回 token，不读台账、不返回费用。`max_inflight_model_calls` 覆盖 V2.75 四个同步模型接口的进程内上限；该设置缺失或非法时才回退 `SYNC_MODEL_CONCURRENCY`（默认 8）。名额用尽仍是 429 `RATE_LIMITED`。调度页保存的用例并发阈值仍是 `max_running_tasks`。
>
> V2.91（2026-12-12）：`GET /api/tasks/{id}` 的 `progress.message` 与 `events[].message` 在关联用例集已经确认或废弃时，改写生成当时固定的「用例已生成，等待确认入库」和「已生成 N 条用例，等待确认入库（72h 内有效）」。用例集仍为 `generated` 时保持等待确认。超时取消、任务取消和其它进度句不改写。该投影只出现在响应中，不回写历史任务行。此后的确认、废弃和删除待确认草稿会把新的进度句与一条任务事件写入数据库。无新路径、字段或迁移。`task.status` 返回的 `progress` 使用同一投影。用例生成完成的既有 `task.progress` 可带 `display.generation_scope`：`{source_truncated: boolean, batches: [{status, candidate_count}]}`，`status` 为 `completed/partial/failed/not_run`。不含批次标题、需求正文或未执行段落。没有这份摘要时，确认卡在生成结束后说明没有范围明细，不再写「待生成后确认」。重连快照可从任务结果补上已保存的同一摘要，不回写事件表。
>
> V2.90（2026-12-08）：既有 `GET /api/case-sets/{id}` 详情新增可空 `agent_generation_scope`。仅在关联的 testcase 任务结果明确指向当前用例集且结果范围完整合法时返回 `{source_truncated: boolean, batches: [{status, candidate_count}]}`；`status` 为 `completed/partial/failed/not_run`，`candidate_count` 为整理前真实批次候选数。历史缺失或非法范围返回 `null`，不含原文、标题、模型错误或来源凭据。新 Worker 任务结果仅存安全摘要；任务范围不代表需求分支覆盖，不自动补生成或入库。无新路径、WS 字段或迁移。

> V2.88（2026-12-07）：用例生成仍走既有 `checks`，不新增路径。Worker 与页面候选在精确去重之后，会去掉标题指纹相同、仅措辞或样例日期不同的近似重复，并在既有 `dropped` 对象增加 `dropped_wording_duplicate`。`checks` 增加 warning：`inconsistent_case`（标题/预期/起止日期矛盾）、`near_duplicate`（仍保留的近似重复）、`invented_constraint`（原文没有的复核节点或流水耗尽前提）、`requirement_branch_gap`（必填缺项或「只约束某一类」未见例外）、`wording_duplicate_reduced`（已整理条数）。这些 warning 不阻断确认入库；策略缺项和 P0 编号仍是 error。
>
> V2.87（2026-12-07）：`POST /api/auth/login` 增加可选布尔字段 `remember`，默认 `true`。`true` 或省略时 Set-Cookie 带 `Max-Age`（等于访问令牌有效期，默认 720 分钟）；`false` 时为会话 Cookie，不写 `Max-Age`/`Expires`，关闭浏览器后失效。两种情况的令牌有效期相同。改密接口仍签发持久 Cookie。不保存密码，不新增路径。
>
> V2.76（2026-12-01）：下线能力中心。移除 `GET/POST /api/resources`、`GET/PATCH/DELETE /api/resources/{id}`、`POST /api/resources/{id}/use`、`POST /api/resources/{id}/clone` 与 `GET /api/resources/plaza`；`GET /api/admin/overview` 不再返回 `resources` 分组。能力中心资源只被自身 CRUD 与广场读取，未接入 Agent 运行时；真实能力入口仍为 Agent 专家、管理端 Agent 技能、`/kb` 与 `/mcp`。前端同步删除 `/plaza`、`/agents`、`/skills`、`/scripts`、`/rules`、`/rag`、`/admin/resources`，`/mcp` 页面入口保留并收口为管理端（底层 `GET /api/mcp/*` 仍为登录可读，鉴权不变）。数据表 `resources` / `resource_usage_events` 由迁移 `d2e8f4a1c6b9` 删除（删除前为空）。
>
> V2.75（2026-12-01）：同步调用模型的四个接口（`POST /api/case-sets/ai-coverage`、`POST /api/case-sets/{id}/ai-fill`、`POST /api/datasets/ai-generate`、`POST /api/kb/{id}/gold-qa/ai-generate`）增加进程内并发上限（默认 8，`SYNC_MODEL_CONCURRENCY`）：名额占满且 2 秒内无空出时返回 **429 `RATE_LIMITED`**「当前 AI 请求较多，请稍后再试」，避免模型等待占满 API 的共享请求线程。`POST /api/workspaces/{id}/exec/{approval_id}/confirm` 增加后台执行并发上限（8）：已满时返回 429 `RATE_LIMITED`，审批单不被消费，可稍后再次确认。`DELETE /api/case-sets/{set_id}` 删除仍处于 `generated` 的用例集时，同步把用例集置 `cancelled`，关联的 `awaiting_case_confirm` 任务置 `cancelled`，审计明细增加 `cancelled_task_id`；此前任务要等 72 小时超时扫描才释放，期间同一会话无法再发起生成。请求与响应字段不变。
>
> V2.74（2026-11-30）：前端上下文仪表的展示口径调整，服务端字段不变。最近一次 attempt 的 `usage.prompt_tokens` 大于 0 时，用它替换 `context_meter.input_tokens` 的发送前估算，文案显示「实际占用」；`anthropic_messages` 协议额外计入 `cache_read_input_tokens` 与 `cache_creation_input_tokens`（Anthropic 的 `input_tokens` 不含缓存部分），OpenAI Chat / Responses 的输入总数已含缓存，不重复相加。`breakdown` 仍是发送前估算，按真实输入与估算之比折算，合计等于真实输入。上游未返回用量时继续显示估算。
>
> V2.73（2026-11-30）：用例生成按条数分批。`ai-generate`、`ai-compare` 与 Worker `testcase` 任务共用同一份分批计划：每批不超过 15 条、最多 3 批并发、单批 180 秒；部分批次失败时保留成功批次，候选 `checks` 追加 `partial_generation`（warning），任务时间线写明成功批次数与失败原因；全部失败时按真实原因返回 `TIMEOUT` / `BUDGET_EXCEEDED` / `VALIDATION` / `UPSTREAM`。截断输出里已完整的用例对象予以保留。Worker 协议调用增加墙钟总时限，用例 AI 任务租约延长到覆盖最坏执行时长。请求与响应字段不变。
>
> V2.72（2026-11-29）：`POST /api/kb/{id}/query` 对 `kind=external_chat` 改为调用绑定协议档的 `POST {base}/v1/chat/completions`。响应增加可空 `answer`。上下文来自 `message.contexts`，没有数组时使用 `message.context`。不回退 LightRAG 或本地关键词。未绑定协议档、协议不是 `openai_chat`、地址不合法返回 `VALIDATION`；上游失败返回 `UPSTREAM`，超时返回 `TIMEOUT`。LightRAG 库的 `answer` 为 null，检索行为不变。
>
> V2.71（2026-11-29）：历史数据集增加只读版本对比。`GET /api/datasets/{id}/versions` 返回已发布版本编号与是否当前版，不读行正文。`GET /api/datasets/{id}/versions/diff?left=&right=` 按内容指纹和问句对比两个版本，返回新增、删除、修改和未改计数；明细最多 50 条，`truncated=true` 表示还有未展示的行。不切换 `active_version_id`，不提供回滚。
>
> V2.70（2026-11-29）：`POST /api/case-sets/{id}/confirm` 增加可选 `p0_waiver_reason`。生成来源中的 P0 编号没有出现在用例名称或功能点时，缺少至少 4 个字的豁免原因返回 `VALIDATION`，`fields.missing_p0` 列出缺口。原因写入 `CaseSetOut.p0_waiver_reason` 与确认审计。没有来源的手工用例集不启用该门禁。
>
> V2.69（2026-11-19）：新增 `DELETE /api/case-sets/{set_id}`（204）。用例集此前只能建不能删——「废弃」只改状态、条目仍在列表里。本接口为**软删除**：写 `deleted_at`，列表与详情不再返回，`case_items`、版本快照、评审记录与 AI 作业全部保留供审计回溯；重复删除返回 404。审计动作 `case_set_delete`（含 name/status/confirmed_count）。前端入口在用例集右键菜单「删除用例集」，草稿提示不可恢复、已入库提示仅归档。
>
> V2.69（2026-11-23）：管理端审计补齐服务端筛选。`GET /api/admin/audit-logs` 新增可选 `action`（精确匹配）与 `target_id`（包含匹配、自动转义）参数，响应条目补 `ip`；新增 `GET /api/admin/audit-actions` 返回 `{items:[{action,count}]}`，供筛选下拉使用。原 `GET /api/resources` 的 `visibility` 过滤随能力中心在 V2.76 一并移除。
>
> V2.68（2026-11-19）：协议档增加归属与账号隔离。`protocol_profiles` 增量 `visibility`（`platform|personal`，默认 `platform`）与 `owner_id`（个人模型必填，平台模型为空）；`GET /api/profiles` 只返回平台模型 + 本人个人模型（admin 可见全部），`ProfileOut` 增量 `visibility/owner_id/owner_username/can_manage`。创建时 `visibility` 可选：admin 可建平台/个人，普通成员只能建个人模型（请求平台模型返回 `DENIED`）；平台模型仅 admin 可改删，个人模型仅属主与 admin 可改删；归属创建后不可变。个人模型不写 `LLM_*` 全局别名、不继承平台凭据。Agent 回合（`turn.submit` 的 `profile_id`）、Agent 任务建单与用例 AI 对比均按归属复核。账号侧：`admin` 引导账号角色提升为 `admin`；`/api/admin/*`、成员开户/停用/重置密码/活跃统计/成员审计收口为 admin（普通成员返回 `DENIED`），`GET /api/users` 保持登录可读用于协作指派。前端新增 `/my-models`「我的模型」，管理端「模型管理」与「账号」仅 admin 可见。存量协议档一律回填为平台模型（迁移 `b3d8e1f6a2c4`）。

> V2.64（2026-11-17）：`GET /api/kb/{id}/graph` 增加**空库短路**（§3.9）。库内 0 篇文档时直接返回 `200` + 空 `nodes` / `edges`，不调用 LightRAG；库内有文档但引擎不可用时仍为 `UPSTREAM`(502)。字段、`limit` 与错误码均不变，仅避免把「还没上传文档」误报成引擎故障。

> V2.67（2026-11-19）：工作区名称上限 **60** 字符（原 255）。它只用于左栏与下拉展示，过长会撑坏布局；超限时返回 `400 VALIDATION` 且 `fields.name` 说明原因。工作区内的文件/目录名不受影响（仍旧 255，见 `_FileBody`/`_CreateFileBody`）。
>
> V2.66（2026-11-19）：`400 VALIDATION` 的 `fields` 不再只覆盖业务错误——FastAPI 请求体校验（原 422）归一为 400 时，也会带回 `{字段名: 校验信息}`，前端据此把红字标到具体表单项（§1.3 契约本就要求如此，此前实现只返回通用文案）。同时 `POST /api/users` 的调用方不再传 `role`：全员同权，服务端恒写 `member`，契约外字段会被 `extra="forbid"` 拒绝。前端 `/workspaces` 对远程（`kind=ssh`）工作区收口写入口：新建/重命名/上传/下载原文件改为禁用并说明原因，与 V2.48「远程工作区 upload/files/rename/files/raw 返回 VALIDATION」保持一致。
>
> V2.62（2026-11-16）：`POST /api/case-sets/ai-generate`、`/ai-compare`、`/{id}/ai-review` 改为 `202`，响应 `{job_id, status:"queued"}`。结果用 `GET /api/case-sets/ai-jobs/{job_id}` 取回：`succeeded` 时 `result` 为原先的同步响应体，`failed` 时带 `error.code/message`。Worker 领取执行，候选仍不落库；评审仍写入 `checks` 与 `case_review_runs`。`POST /api/workspaces/{id}/exec/{approval_id}/confirm` 改为 `202 {status:"running", timeout_s}`，执行在请求线程之外；`GET /api/workspaces/{id}/exec/{approval_id}` 取回 `exit_code/stdout/stderr` 或 `failed`。审批单在配置了 Redis 时跨副本共享，否则仍是进程内存。`ssh_host` 白名单口径与 V2.48 一致：留空不限制主机，非空才收紧。远程文件路径上的符号链接直接 `VALIDATION`。

> V2.46（2026-11-02）：知识库接入真实 LightRAG 引擎（§3.9）。**不新增平台 REST/WS 路径与字段**，仅明确既有语义：上传响应与文档列表的 `status` 由引擎异步建索引决定（`indexing | indexed | failed`），`indexing` 会在列表查询时向 LightRAG 回读并收敛；`DELETE` 文档/知识库改为「先删引擎索引、再删库内记录」，引擎已配置但删除失败返回 `UPSTREAM`；Playground 的 `similarity` 允许为 `null`（LightRAG 只给排序不给分数），前端显示占位符而不伪造 0；检索降级口径收紧为「仅不可达/服务端错误才回退本地关键词」，引擎可用但召回为空仍记 `lightrag`。删除与状态回读在服务端按批执行（删除 ≤50/批、状态 ≤200/批），对调用方仍是一次请求；`indexing`/`failed` 文档的删除不强制引擎成功，避免引擎不可用时无法清理。适配服务内部契约（`/documents/index`、`/documents/status`、`/documents/delete`、`/query`）属容器内网，不属于本契约范围，见《AI测试与评估平台-LightRAG接入技术方案.md》。

> V2.51（2026-11-05）：新增 `POST /api/workspaces/ssh/browse`（§3.10）——创建远程工作区前浏览目标主机目录并点选 `remote_root`，只列子目录、返回当前与父路径；密码认证的密码只在本次请求内使用（不入库、不写审计、不落日志）。

> V2.50（2026-11-05）：远程工作区支持**密码认证且密码不落库**（§3.10）：`POST /api/workspaces` 增量 `auth_type`（`key_file` 默认 / `password`），password 模式不要求 `ssh_key_name`、创建时跳过连通性探测；文件与命令请求通过请求头 `X-Workspace-SSH-Password: base64(密码)` 临时提供密码，缺失 `400`、认证失败 `502`；密码不入库、不写日志、不缓存，前端存 `sessionStorage`。

> V2.49（2026-11-05）：远程工作区命令执行改为**两阶段审批**（§3.10）：`POST /api/workspaces/{id}/exec` 只登记待确认请求并返回 `202` + `approval_id` + 预览（host/root/命令/有效期），不执行；新增 `POST /{id}/exec/{approval_id}/confirm`（校验归属与有效期后执行，一条命令只能执行一次）与 `POST /{id}/exec/{approval_id}/reject`。审批单在服务端保存 300 秒，按工作区 + 用户双匹配，重启即失效。

> V2.48（2026-11-05）：用户工作区支持**远程 SSH 目录**（§3.10）。`POST /api/workspaces` 增量可选 `kind`（`local` 缺省 / `ssh`）与 `ssh_host/ssh_port/ssh_user/ssh_key_name/remote_root`；私钥只按**文件名**引用（服务端 `WORKSPACE_SSH_KEY_DIR` 只读挂载），不入库、不回显；默认不限制目标主机——能否连上由「目标机 `authorized_keys` 是否接受该私钥」决定；`WORKSPACE_SSH_ALLOWED_HOSTS` 非空时作为可选收紧（只允许列出的主机）；创建时做连通性探测，失败 `VALIDATION`。新增 `POST /api/workspaces/{id}/exec` 在远程 `remote_root` 下执行单条非交互命令（输出上限 20000 字符、超时 600s、写审计 `workspace_remote_exec`）。远程工作区支持目录列表/树/读/写/删除；`upload`、`files`（建目录/文件）、`rename`、`files/raw` 本轮返回 `VALIDATION`。工作区对象增量返回 `kind/ssh_*` 字段。

> V2.47（2026-11-03）：知识库新增只读知识图谱视图（§3.9）。**新增一个 GET 路径** `GET /api/kb/{id}/graph`，其余路径与字段不变。图谱来自 LightRAG 索引阶段抽取的实体与关系，服务端按文档来源前缀 `{kb_id}__` 过滤，`limit` 1–500（默认 200）为节点上限；`truncated` 标明是否被截断；`external_chat` 库返回 `VALIDATION`，引擎不可用返回 `UPSTREAM`，空数组表示当前库尚未抽出实体，不得用示例数据填充。只读，无写接口。

> V1.86（2026-09-09）：协议档页面 `POST /api/profiles/{id}/check` 的真实 ping 探活上限与通用协议调用统一为 30 秒，避免上游模型冷启动被误判为不可用；响应字段与错误码不变。

> V2.3（2026-09-15）：补齐 Anthropic Messages 兼容供应商的受控思考模板：Kimi K3 使用 `output_config.effort`（`low/high/max`，无 `off`），智谱 GLM 与火山方舟豆包使用 `thinking.type=enabled/disabled` 开关。兼容供应商的无签名 thinking 块可原样回放，原生 Claude 仍要求签名。新模板全部必须经探测同时验证请求完成与思考证据，不能因目录出现就宣称模型支持。

> V2.4（2026-09-15）：供应商快速填充以“供应商 + 协议”为联合键，协议切换同步替换官方 Base URL、建议模型与思考模板。DeepSeek 原厂 Anthropic 使用 `/anthropic` 和 `thinking + output_config.effort`；NVIDIA NIM 的 `/v1/messages` 使用实际部署根地址，不伪造统一公网入口。未公布兼容层的组合仅在官方快速填充中禁用，已有自建兼容网关仍可编辑和真实探测。

> V2.1（2026-09-15，历史记录；模型族限制及超时口径已由 V2.2 替代）：思考模板候选和保存校验新增模型 ID 维度，百炼 DeepSeek 与千问等同端点不同方言不会混用。开启思考的探测必须取得 reasoning 增量或推理用量证据，普通文本完成不再视为通过；各档短请求并发执行，整次探测受单次 30 秒调用超时约束。

> V2.0（2026-09-15）：协议档新模型改为“供应商模板 → 真实验证 → 保存”链路（§3.6）。`GET /api/profiles/reasoning-templates` 返回受控模板目录；`POST /api/profiles/probe-create` 与 `POST /api/profiles/{id}/probe-update` 分别验证后创建、验证后原子更新。探测结果只保存通过档位与安全错误分类，AgentLoop 仅放行这些档位；旧协议档继续使用 legacy 解析。

> V1.89（2026-09-10）：Agent 专家（Expert）选择与附件工作区落地。`turn.submit.data` 新增可选 `agent_id`（专家 ID；缺省或未知值回落默认专家 `general`，服务端按回合解析，不新增会话列）。`GET /api/sessions/agent-ui`（草稿与会话态）响应增量 `agent`（当前选中专家 ID——已有会话按最近一轮 `user/message` 事实的 `extensions.expert_id` 记忆，无记录回落默认）与 `agents[]`（`id,name,description,badge,default` 投影，**不返回**专家提示词与工具视野）。专家为产品内置角色、随代码分发：`general`（默认，无附加提示词、平台全量工具白名单，行为与 V1.88 一致）与 `testcase-agent`（测试用例设计专家：专属提示词 + 工具视野收窄为 `read/write/edit/bash/ask_user_question`）。提示词按「核心 → 专家 → 协议档补充提示词」顺序注入 system 段（专家段 `cacheable=false`，读取时同样拒绝疑似密钥与接管性措辞）；专家声明工具与平台白名单**取交集**（只收窄不扩大，交集为空 fail-closed）；专家不改变权限、错误契约与任务状态机。`user/message` 事实 `extensions` 增量 `expert_id`（审计与跨端一致选择，不参与幂等摘要）。附件落地：`turn.submit` 的文本附件（`.md/.txt/.html/.json/.yaml/.yml/.csv/.jsonl`）随回合 staging 进**会话沙箱根**（与 read/bash 注入根同源），模型收到 `attachments/{file_id}-{name}` 相对路径清单并用 read 读取；行态失效/目录不可得时回退内联注入（与 V1.88 行为一致）。AGENTS.md V2.0 登记的「附件 staging 仍 legacy」在 agent_loop_v2 主链路随之解除。

> V1.93（2026-09-11）：不新增浏览器 WS 字段。AgentLoop 的 `task.create`、`task.status`、`task.cancel` 统一以注册表短名作为权限、Schema 与 MCP 路由事实源；模型请求继续使用无点号的安全 Function Calling 名 `platform_task_create/status/cancel`。调度器仅兼容这三个安全 wire 名、短名和已登记 MCP 全名 `platform.tasks.task.create/status/cancel`，未知前缀一律按未知工具拒绝。三种名称均引用同一 `ToolDef.parameters_schema` JSON Schema（根对象 `additionalProperties=false`），调用事实保留实际 wire 名，同时以 `registry_name` 记录短名，确保轨迹与审计可追溯而不复制字段定义。

> V1.96（2026-09-12）：`question.respond.answers[]` 增加可选 `custom:string<=16000`。`answer` 继续承载 radio 的已选标签或 checkbox 的标签数组，`custom` 单独承载“其他，请填写”的文本；checkbox 可以同时提交已登记标签和自定义文本。服务端仍复用问题 ID、题型、给定选项、必答和交互身份校验，custom 不会伪装成未登记选项；省略 custom 的旧客户端保持原行为。

> V1.97（2026-09-12）：新增受控媒体 MCP 配置 `GET/PUT /api/mcp/media-config`（§3.6.1）：固定 Compose 私网 Streamable HTTP 服务，密钥只写不回显，配置保存写审计 `media_mcp_config_update`；媒体工具目录仅在启用后显示，健康检查真实执行 `initialize → tools/list`，不产生收费内容。视频工具本期仅提交/查询上游任务，不新增浏览器 WS 或平台媒体任务。

> V1.95（2026-09-11）：AgentLoop 原生 `task` 对齐 DeepSeek Harness 的 `todo_write`：它是当前 Agent 会话独占的整表规划工具，与 Worker 队列 `task.create/status/cancel` 严格分离。输入 Schema 为根对象 `additionalProperties=false`，必填 `description` 与 `steps`，每个步骤必填 `title`、`status`（`pending|in_progress|completed`），`steps` 为 1–12 项且顺序执行时最多一项 `in_progress`；每次调用整体替换上一份清单。仅成功的 `task` 与对应 `tool.result` 同事务写入 `task_plan.updated:{plan:{goal,description,steps,counts}}` 持久投影；失败调用、工具调用草稿和旧 `tool.display.task` 都不能改变当前抽屉。重连按该事件回放，简单单步任务不调用该工具；不新增长任务、Worker 事件或浏览器上行字段。

> V1.88（2026-09-09）：浏览器 AgentLoop v2 流 schema 升至 `agent-loop-stream.v2.2`，完整事实目录升至 `catalog_version=5`。`assistant.message.data` 新增可选 `latency_ms`，为单次模型流从建立到完成的真实毫秒耗时，不含工具执行；已有 `usage` 继续仅透传上游返回的 `prompt_tokens`、`completion_tokens`、`total_tokens` 与可选缓存 token。前端聚合统计只能使用已持久化的这些字段：上游没有返回缓存 token 时缓存命中率显示未知，不能补零或估算。

> V1.87（2026-09-09）：`assistant.start.data.request_summary.context_meter` 增量 `breakdown`，键为 `system_prompt`、`conversation_messages`、`tools`、`mcp`、`skill`、`memory_files`，均为非负整数估算 token。服务端按本次实际序列化请求拆分，六项和严格等于 `input_tokens`；工具按本轮注册表快照区分原生工具与 MCP。当前请求未注入 Skill 或记忆文件时对应项为 `0`。`reserved_output_tokens` 不在 breakdown 内，前端可作为中性色与输入分项一起计算预计总占用。旧事实没有该字段，前端须保留合并展示并标注其限制。

> V1.78（2026-09-09）：G6b 磁盘配额与终态契约组（F5 §6.6/M-R3-7）+ G6 评审 M1–M3 合并登记（G6a 升档审批主体已随 #235 于 2026-09-08 合入 main，其 `DENIED` 错误码与 `tool_approval` 升档卡语义见本版事件表与错误码表）。**G6b**：新增配置 `workspace_quota_bytes`（默认 1GiB）与 `sandbox_volume_watermark_bytes`（默认 512MiB）——workspace-write 档写前容量检查（卷水位熔断优先于每目录配额，TTL 缓存 du，VALIDATION 码不触发升档链）；`approval_terminal` outcome 成组扩展 `voided`（ack 行锁内检查点预检缺失作废）/`recovery_failed`（resume 恢复失败）。**评审修订**：审批卡终态按卡型归类（M3）——`approval_terminal` payload 新增可选 `card_type`（`"approval"`|`"clarify"`，缺省 `"approval"`——旧事件与旧客户端按缺省解释，无破坏）：`recovery_failed` 对澄清卡恢复失败同样广播并携带 `card_type="clarify"`（`_start_card_resume` 按发起卡型携带，前端按卡型路由 → ClarifyCard 增 `failed` 终态展示）；`expired`/`voided`/`cancelled` 恒为审批卡（payload 均带 `card_type="approval"`）。错误码 `DENIED`（403）口径收敛为 **bash 只读档拒写**——read-only 只约束 bash 持久写（绑定会话内文件工具仍可写，口径见《工作区与沙箱设计方案》§6.1.1），DENIED 文案不指引升档通道（该通道受 `agent_escalation_approval_enabled` 门控）；磁盘配额卷水位核算失败（disk_usage OSError）改为 fail-closed 拒写（§6.6，不静默放行，核算恢复自动放行）。
>
> V1.81（2026-09-09）：不新增 REST 或 WS 字段。`subscribe` 的 attach 阶段在回放前检查持久开放回合：只有成功取得已释放的 PostgreSQL advisory writer lock，才结算硬重启遗留的 `turn.end(reason="interrupted")`；锁仍被存活实例持有时只订阅，不转移控制权或关闭其回合。每回合按所选 Agent 协议档读取已保存的补充提示词，核心提示词优先、补充段不可缓存，并在读取时再次拒绝疑似密钥或接管性内容。`task.create` 的评测档和裁判档使用全员同权协议档目录，`created_by` 仅为审计字段。CI 同时运行三组 Loop PostgreSQL 夹具和 Runner 回归；真实 cgroup v2 进程树取消仍需部署环境验收。
>
> V1.82（2026-09-09，历史；V2.10 已重新加入 Responses，原有删除迁移不回改、不恢复已删除档案）：协议档只接受 `openai_chat` 与 `anthropic_messages`。删除 OpenAI Responses 的请求适配、模型列表分支和前端选项；迁移执行时删除全部 `openai_responses` 档、其受控环境文件变量及历史数据库密文，并清理指向被删除档位的 `settings.agent_profile_id`，避免 Agent 留下失效默认配置。历史任务与报告的快照不改写；新请求携带已删除协议一律返回 `VALIDATION`。
>
> V1.80（2026-09-09）：AgentLoop 成为**唯一新会话引擎**。`POST /api/sessions` 的 `engine_version` 仅接受且默认 `agent_loop_v2`；历史 `legacy` 行仍可读取，但不能借创建或 WS 入口回退。删除 `AGENT_LOOP_ENABLED` 开关，旧 `/ws/agent` 必须显式携带历史会话 ID，否则关闭 4400；新会话只使用 `/ws/agent/v2`。`turn.submit.data` 新增可选 `profile_id`，只能是平台协议档 ID：服务端每回合重新校验 Agent 用途、连接凭据、模型与 `reasoning_effort`，浏览器不能传模型地址、密钥或供应商参数。`agent-ui` 增量 `profiles[]`，并将 `profile` 扩为同形脱敏投影，供输入栏逐回合选择模型和思考强度。
>
> V1.76（2026-09-07）：会话-工作区绑定（《工作区与沙箱设计方案》V0.5 F3/G5）。`POST /api/sessions` 增量可选 `workspace_id`（工作区 uuid）/`scope_path`（工作区内相对子目录，默认根）——绑定在**创建时固化**（运行期不可变、无换绑端点，需换绑 = 删除重建；前端草稿模式在首条消息随 create 携带）；绑定仅限 `visibility="private"`（BLK-4：写授权不随团队可见性开放），工作区须存在、未软删、属主匹配，scope 逐段 realpath 防穿越 + 目标目录自动就绪；失败一律 `VALIDATION` fail-closed。列表项/响应增量 `workspace_id`/`scope_path`/`workspace_name`（`workspace_name` 服务端按行补查，前端仅展示）；`PUT /api/sessions/{id}/sharing` 对 `workspace_id` 非空会话转 `team` → `VALIDATION`。绑定会话的沙箱根（read/write/edit/bash 数据域）由 `resolve_session_sandbox` 唯一解析为工作区 scope（runner 前缀校验面随 G4 已就绪）；未绑定会话行为与 V1.75 逐字节一致（legacy 自动目录）。附件 staging（`attachments/`）仍落 legacy `{root}/{session_id}/attachments/`——绑定会话附件归属迁移留后续评审。审计新增 `session_workspace_bind`（§3.12.3）。无 WS 事件/上行变化。
>
> V1.74（2026-09-07）：上下文压缩事件化（dsh 借鉴与 Agent Harness 改进 #2 首期落地物）。治理「超长上下文精度衰减」遗留项的可观测性：① 超大 `tool_result` 先裁剪——单回合原生工具结果临时存储（`NativeToolResultStore`）写入前按长度上限（与 read 模型窗口同源 600,000 字符）裁剪并追加截断标注，模型只见带标注的截断结果（禁止假装全文在手），未超限行为逐字节不变；② 窗口裁剪事件化留痕——回合装配模型上下文时若发生窗口裁剪（compact `keep_from` 截断或末 20 条尾窗截断），广播持久留痕事件 `context_trim`（payload 仅元信息 reason/dropped/kept/in_scope_total/keep_from_id/limit，不携带被裁消息原文，观察纪律不变；首期不做 LLM 摘要）。`recent_window` / `compact_keep_from` 窗口算法本身与行为默认不变；新增 kind 按 #4 词汇表纪律版本递增至 `event.v4`（§4.3，`backend/shared/event_vocab.py` 同步）。
>
> V1.73（2026-09-07）：审批终态（dsh 借鉴与 Agent Harness 改进 #3）。审批卡不再无限期悬挂：TTL 常量 `agent_approval_ttl_seconds`（config，默认 3600 秒，禁硬编码）——api 侧后台周期扫描对超龄 `tool_approval` 卡在行锁内二次判定后清卡，广播持久终态事件 `approval_terminal`（payload `{approval_id, outcome:"expired"}`）；`/stop` 放弃悬挂审批卡时广播 `outcome:"cancelled"`（与用户 `reject` 语义区分：`rejected` 仍由 `tool_approval_ack(action="reject")` 回执承载，不回执场景的放弃属 cancelled）。失效判定以卡 `meta.created_at`（UTC ISO）+ 当前时间**幂等兜底，不依赖扫描进程存活性**：过期后任意 ack 先判龄拒绝（清卡 + `expired` 终态 + `error`），绝不触发 resume；卡清后重复 ack 走既有「无待审批卡」拒绝。前端 ApprovalCard 对 expired/cancelled 展示失效态、按钮禁操作（回放只读）。新增 kind 按 #4 词汇表纪律版本递增至 `event.v3`（§4.3 词汇表版本段落、`backend/shared/event_vocab.py` 同步）。
>
> V1.72（2026-09-07）：clarify 问答恢复（dsh 借鉴与 Agent Harness 改进 #1，PRD 契约转正）。`clarify` / `clarify_reply` 自 V1.63 移除、V1.70 标注「待评审恢复」后正式转正：澄清卡由 `engine="agent"` 的 `ask_user_question` 图内 `interrupt()` 产出（≤8 题 radio/checkbox/text 一次作答），卡存储与审批卡同构（B 路线）——落 `sessions.pending_confirm` 单行（`meta.confirm_type="clarify"` + 一次性 `resume_nonce`），三类卡共用行锁互斥；`clarify_reply` 上行 payload 定稿多题结构 `{id, answers:[{id, selected?, custom?}]}`（按行投影的旧单文本结构不再接受）；服务端行锁清卡后以原 `thread_id` 的 `Command(resume={id, answers})` 恢复 ToolNode，resume 至多一次。新增持久回执事件 `clarify_ack`（`{ok:true,id}`，前端乐观盖章、回放一致）；按 #4 词汇表演进纪律**新增 kind → `vocab_version` 递增至 `event.v2`**（词汇表单一事实源同步，见 §4.3）。§9 红线措辞同步为「以 §4.3/§4.4 现行清单为准 + 契约评审」；与 `confirm`（W5）/`tool_approval`（H5）路径零影响的卡互斥回归为合入门槛。
>
> V1.71（2026-09-07）：事件词汇表版本化（dsh 借鉴与 Agent Harness 改进 #4，护栏前置）。§4.2 公共头增补可选 `vocab_version` 字段（取值 `event.v1`，服务端恒发；旧客户端按「忽略未知字段」原则无需改动）；§4.3 明确词汇表版本语义与演进纪律——**增删持久事件 kind 必须递增版本**（`event.v1` → `event.v2` …），演进理由随本节修订记录留档。词汇表单一事实源为 `backend/shared/event_vocab.py`（api/worker 共用，禁止第三份碎片集合）：`PERSISTENT_KINDS` 覆盖 §4.3 现行事件与 api/worker 直产事件（含 `confirm_ack` / `tool_approval_ack` / `task_cancelled` / `session_title`），`NODE_EVENT_KINDS` 为图节点可经 `pending_events` 产出的子集。三条路径护栏：api 图内翻译层对未契约 kind fail-closed（拒绝落库广播）、对版本漂移仅告警并按当前词汇表翻译；api 与 Worker 落库 payload 均内嵌 `event_version` 保留字段（转发/回放剥离，不回显前端；免 `ws_events` 加列/Alembic）；api `_forward_loop` 转发校验——未知 kind / 版本不符按新开关 `event_vocab_strict` 处理：默认 `false` 告警并跳过（灰度），`true` fail-closed 拒收并落 `error`。历史 `ws_events` 无版本行按当前版本解释（只读兼容，不做跨大版本迁移机制）。
>
> V1.70（2026-09-03）：混合引擎 H5 持久化 HITL 批次 1。恢复 `tool_approval`（服务→前端，持久化）与 `tool_approval_ack`（前端→服务，恢复回执）为现行事件。危险 bash 在执行副作用前由图内 `interrupt()` 暂停：ToolCall 已落库后浏览器收到持久化 `tool_approval` 卡，原发起成员可 `approve|reject`；服务端在 `sessions.pending_confirm` 行锁事务内校验 owner/卡种/`id`/action 后清卡提交，再以原中断回合的 `thread_id` 经 `Command(resume=...)` 恢复 ToolNode（resume 至多一次，重复/并发 ack 拒绝且不改变状态）。审批卡 JSONB 带 `meta`：`schema_version=1`、`confirm_type="tool_approval"`、`thread_id`、一次性 `resume_nonce`、`owner_id`、`created_at`；广播 `tool_approval` 事件时剥离 `meta`（前端只见白名单字段）。确认前与拒绝后均不得调用 Runner。该暂停状态与 `clarify` 同为单 API 副本/按 `session_id` 粘性路由前提；`PgCheckpointer` 生产切换、网关粘性路由落地与重启恢复演练属批次 2（未完成前 `worker.sandbox` 的 `bash` 仍不可被 discover 选中，下表 §4.3.1 保留为受控基础设施）。`tool_approval_ack` 上行 payload 为 `{id, action:"approve"|"reject"}`，`id` 必须匹配最近一张待审批卡且仅命令原发起成员可提交；服务端回执 `tool_approval_ack` 持久化事件 payload 为 `{action, approval_id}`。
>
> V1.69（2026-09-03）：混合引擎 H1/H2 审查修复。Workflow 执行动作门禁先排除「什么是 / 如何 / 讲讲」等概念问答，避免动词误发确认卡；只读准备动作仍走 Agent。明确「先评后压 / 成功后压测」时，Router 直接进入 Workflow，W0 归一为 benchmark/rag 质量技能，W4 写 `with_stress=true`，压测仍由 Worker 在成功后派生。`router.v1` 的已启用 `skill_id` 写入 State 并由 W0 直接采用；W1 只提取明确平台短 ID，W4 仅合并白名单槽位。确认 `ok=true` 先抢占会话回合租约，再校验和清卡；**仅** W6 产出真实任务 ID 时发送 `{ok:true,task_id:"uuid",message}`。未入队时恢复同一张 `pending_confirm` 并发既有 `error`，不发送伪成功或 `ok=false` 取消回执；未新增 WS 事件或字段。
>
> V1.68（2026-09-03）：混合引擎 Workflow 确认卡恢复（H2 批次 2）。`confirm`（TaskSpec §5 + 非 TaskSpec 元数据 `confirm_author:{id,username,display_name?}`）与 `confirm_ack`（`{ok,task_id?,message}`）两事件自 V1.63 移除后恢复，语义与 V1.62 一致；产出来源改为 Workflow 子图 W5 `await_confirm`（仅 `hybrid_engine_enabled=true` 且 Router 判定 `engine=workflow` 时可达）。八节点硬编码顺序：`select_skill → prepare_slots → load_skill → validate_gates → build_task_spec → await_confirm → enqueue → summarize`，节点失败就地收尾、不回环。W5 首次到达时**发卡并收尾本轮**（`confirm` + 阶段叙述 + `response.completed(stop)`）；用户确认后服务端在同一 `pending_confirm` 行锁事务内完成 owner 校验、并发检测、patch 深合并、TaskSpec 同源校验与清卡，再以 `workflow_confirm` 注入重放回合，由 **W6 唯一入队**、W7 收尾，`confirm_ack` 携带 W6 写入的真实 `task_id`。未批准/取消只清卡不入队；重复确认或无待确认卡返回 `VALIDATION`（「无待确认卡」），并发已处理为 `CONCURRENCY`，绝不重复入队。`skill-rag` 未接入仍 `VALIDATION` fail-closed，绝不 mock `succeeded`。主开关关闭时全部行为与 V1.66 一致。
>
> V1.66（2026-09-03）：混合引擎 H1（Router 四路分流骨架）审计契约。`response.completed` payload 在混合引擎开启时新增三个可选字段：`engine`（`"direct"|"chat"|"workflow"|"agent"`，Router 分流结论，写入后本轮不可变）、`router_confidence`（0–1 浮点，L0 确定性置信度）、`router_reason`（脱敏分流理由，含降级标注）。`hybrid_engine_enabled=false`（默认）时 payload 与 V1.65 完全一致。L0 为纯函数零模型调用（可复现性 100%）；仅当置信度低于 `hybrid_router_confidence_threshold`（默认 0.7）且 `hybrid_router_cot_enabled=true` 时触发一次 L1 短调用（`router.v1` JSON，计入回合预算），任何失败均回落 L0、L0 无结论回落 `chat`。H1 阶段 `workflow` / `agent` 尚未实现，降级按 `chat` 执行并在 `router_reason` 标注；`direct` 仅承认收包循环既有 `/stop`（图内其余斜杠为防御性拒绝，`finish_reason="error"`，零模型调用）。新增 `GET /api/agents` Worker 只读目录（§3.6.3，登录可见，不含密钥与模型实例）。`engine` 审计为 O2 分流判错信号（立即 `/stop`、`clarify`、门禁失败、重规划计数）的唯一采集载体，信号仅用于样本筛选，不得直接充当阈值优化目标。
>
> V1.65（2026-09-02）：工具契约加固（T1–T3）。T1：JSON Schema 受限子集新增 `minItems`/`maxItems`（注册期与运行期均校验），并为 `web_search.include_domains/exclude_domains`、`web_fetch.allowed_domains/blocked_domains`、`task.steps/tools`、`ask_user_question.questions/options`、`task.create.profile_ids/rag_mode` 等 8 处数组参数补上限。T2：`output_schema` 从装饰字段升级为强制契约——`ToolDef.output_schema` 默认 `None`（未声明）注册期拒绝，显式 `{}` 表示无结构化投影（合法，运行期跳过比对）；`execute_raw` 运行期按声明比对 handler 原始返回的展示投影，失败归一 `INTERNAL` 且不外泄原始返回；`platform.tasks.task.create/status/cancel` 补全 `output_schema`。T3：移除 `GET /api/mcp/tools/{name}/code` 端点与所有 `code_snippet` 字段（后端 `TOOL_METADATA_EXT`、前端 `ToolCodeDetails`/mock/Modal）——原实现为手写示意代码且与真实 handler 不符，违反「禁止伪造」红线；前端「源码实现」Tab 改为引导查看仓库真实文件。
>
> V1.64（2026-09-02）：`cancel_task` 的成功回执为持久化 `task_cancelled`，不再复用已移除的 `tool_result`；payload 为 `{status:"cancelled",kind}`，公共头携带 `task_id`。`task.create` 即使由内部 MCP 触发，也必须通过与 REST 相同的 TaskSpec 校验。
>
> V1.63（2026-09-02）：**Agent 骨架化（breaking）**。Agent 图收敛为单节点纯对话（`START → chat_stream → END`），以下内容整体移除：`thought` / `tool_call` / `tool_progress` / `tool_output_delta` / `tool_result` / `tool_approval` / `tool_approval_ack` / `clarify` / `plan` / `task_state` / `confirm` / `confirm_ack` 事件，`/help` `/compact` `/cancel` `/stress` 斜杠，`/api/slash-commands` 接口，自定义斜杠。下行事件仅保留 `user_message` / `assistant_delta` / `assistant_message` / `response.completed` / `progress` / `report` / `task_cancelled` / `session_title` / `error` / `pong`；上行仅 `user_message` / `cancel_task`（`/stop` 以 `user_message` 文本上行）。历史 `ws_events` 中的旧事件不再渲染（§4.3 事件表标注保留历史兼容，但 Agent 图不再产生）。
>
> V1.62（2026-08-31）：危险 bash 的确认卡以 Composer 上方抽屉呈现，点击确认或取消立即收回；消息流仅显示关联 ToolCard 的等待状态。
>
> V1.61（2026-08-31）：界面只呈现可验证的执行过程：Plan 使用 PlanCard，工具使用 ToolCard，危险 bash 使用确认卡；JSON ReAct `thought`、Plan/Reflect 阶段事件与 ToolCall 前模型草稿一律是内部控制信息。服务端每回合至多发一条固定过程摘要，前端不重放历史 `thought`，`assistant_message` 仅保留工具终态之后的最终交付，避免思考卡堆积和“先报成功、后报工具失败”的矛盾。
>
> V1.60（2026-08-31）：危险 bash 采用 LangGraph `interrupt()` 人在回路：先持久化 `tool_approval` 卡，再由原发起成员上行 `tool_approval_ack` 的 `approve|reject` 恢复同一 `thread_id`。确认前绝不调用 Runner；`sudo`、网络和远程连接仍是硬黑名单。任意上游 reasoning（包括中文）只投影固定过程摘要，工具调用轮次在确认无 ToolCall 前不投影模型正文，禁止出现先报“已完成”后工具失败的矛盾。
>
> V1.59（2026-08-30）：§3.6 的模型目录接口保留上游声明的可选 `parameters`（字段 ID 与可选值）。CursorAPI 等将模型参数编码为方括号后缀的网关，前端据此保存 `model[param=value]`；运行时原样传递该模型标识，不附带 OpenAI `reasoning_effort`。这类端点的原生 Function Calling 仍遵循 `tool_call_mode`；是否向流返回可展示 reasoning 以实际 SSE 为准，禁止伪造。
>
> V1.58（2026-08-30）：§3.6.2 新增管理员受控的 Skill 文件预览/编辑与协议档专属补充提示词接口。Skill 目录只读取 `SKILL.md` 固定头部；本轮选中技能后才读取完整工作流。核心安全提示词只读，补充提示词按 Agent 协议档独立保存、审计并在运行时受核心边界约束。
>
> V1.57（2026-08-29）：§3.12.2 补录管理端工作区接口契约。`GET /api/admin/workspaces` 按 §1.1 分页约定（`offset`/`limit`、`{items,total}`）分页返回会话与工作区文件夹摘要，新增 `keyword` / `folder` / `deleted` 过滤参数与整体聚合 `stats`（会话总数 / 有工作区文件数 / 孤立文件夹数），文件夹扫描仅对当前页会话执行；新增 `GET /api/admin/workspaces/stats` 返回全部工作区磁盘总字节（前端后台加载 KPI）。列表响应由全量数组改为分页对象，前端工作区管理页同步改造。
>
> V1.56（2026-08-29）：§3.7 规定 staging 编辑与发布均由非提报成员完成；发布前拒绝缺少 `question/reference` 或冻结 split 的行、同 split 重复和跨 split 泄漏。`support_status=supported` 的 release 必须使用 Worker 已注册的 parser；不新增接口字段或 WS 事件。
>
> V1.55（2026-08-28）：§3.7 实现目录来源/release 的双人复核、独立 `DatasetImport` 作业的 lease 领取/回收、稳定 staging 行 ID 与 optimistic revision 发布；新建 benchmark 任务写入已发布 `dataset_version_id/version_no` 快照，Worker 只读该版本。所有成员同权，但 release 批准/封禁解除和 staging 发布均不得由提报成员本人完成；不新增 WS 事件。
>
> V1.54（2026-08-28）：§3.7 新增公开基准目录、独立 `DatasetImport` 作业与 staging 行契约。`/datasets` 只能选择受审核的目录 release，下载/解析由 Worker 异步执行；未审核 staging 行不得用于确认卡、评测或基线。本版本不新增 WS 事件。
>
> V1.53（2026-08-28）：§4.3.1 `web_fetch` 直抓路径（未配置 Firecrawl）接入 trafilatura（新增依赖，`requirements.txt` 固定 2.2.0）做正文级提取：可读性算法识别文章主体，丢弃导航/页脚/脚本噪声，保留标题层级、链接、图片与表格；未安装或提取失败降级回内置 `_TextExtractor` 全文本展开。提取真实产出 Markdown 时 `format=markdown`，降级路径仍为 `text`。SSRF 校验、受控字节窗口与正文预算不变，不新增 WS 字段。
>
> V1.52（2026-08-28）：§4.3.1 `web_fetch` 长文完整性与卡片预览优化：模型正文预算 8,000→60,000 字符（`web_fetch` 专属，与全局单条工具结果 8,000 解耦，超限仍带 `truncated` 标记）；ToolCard 预览从固定 500 字符改为与 `read` 同源对齐 `TOOL_PREVIEW_MAX_CHARS`，上限随 `web.preview_limit_chars` 下发；直接抓取路径 HTML 字节窗口 256KB→1MB。不新增 WS 事件名。
>
> V1.51（2026-08-27）：§4.3 新增持久事件 `session_title`（`{"title", "source":"ai"}`），§4.3.2 新增会话标题 AI 生成契约：仅默认标题「新会话」在首条用户消息后触发，弱结构化（提示词约定 JSON + 代码侧强校验）生成，失败降级为消息截断且不发事件；标题先落库 `sessions.title` 再广播，不阻塞对话回合。
>
> V1.48（2026-08-26）：§4.3 同轮多个调用默认串行；仅当并行总开关与协议档白名单命中且脚踢线未触发时，`read` / `web_search` / `web_fetch` 可同波并行。`write` / `edit` / `bash` / `task.create` / `task.cancel` 始终串行。模型回填仍按原始 `call_id` 顺序。不新增 WS 字段。
>
> V1.47（2026-08-26）：§3.4 新增 `GET /api/agent/metrics`（进程内交错流/批次度量，不含正文与参数）；不新增 WS 字段，`segment_id` 仍不进入公共契约。
>
> V1.25（2026-08-25）：细化 ReAct `read` 的 `tool_result.data`，新增受控行范围、文件统计与短预览投影。完整 `content` 仅供服务端下一模型回合使用，禁止写入 WebSocket 事件或 ToolCard。
>
> V1.26（2026-08-25）：原生 ToolCall 为既有 `tool_call` / `tool_result` 增加必填 `call_id`，前端必须以该值关联卡片；不新增事件名，不向浏览器暴露上游协议字段或 MCP 连接信息。
>
> V1.27（2026-08-25）：协议档新增 `tool_call_mode`。仅显式选择 `native` 的 Agent 协议档向上游发送 `tools`；`legacy` 固定走严格 JSON-ReAct，禁止根据一次上游 4xx 静默猜测降级。
>
> V1.28（2026-08-25）：工具调用模式默认改为 `legacy`，存量协议档也以兼容模式迁移；只有人工验证支持 Function Calling 后才可显式切换为 `native`。原生 ToolCall 的空/重复 `call_id` 一律归一为 `UPSTREAM`，不进入工具队列。
>
> V1.29（2026-08-25）：§3.6.1 `GET /api/mcp/tools` 从音频/图像占位清单改为**平台 allowlist 内部短工具目录**（6 项：read/write/edit/web_search/web_fetch/bash），`name` 使用唯一 `tool_id`，新增可选 `tool_id`/`server_id`/`short_name`/`display_name`/`risk_level`/`execution_mode`/`timeout_s`/`requires_confirmation`/`supports_streaming` 字段；仅只读展示，不含任何连接命令或凭据。
>
> V1.30（2026-08-25）：§3.6.1 新增 `platform.tasks` 长任务桥接三工具（`task.create`/`task.status`/`task.cancel`），目录 6→9 项、server 4 组。三工具只入 PG 队列或查询，不等待 Worker 终态；`task.create` 直接入队返回 `queued` + `task_id`，会话/用户归属由平台注入（模型不可传）。
>
> V1.31（2026-08-25）：§3.6.1 新增 `GET /api/mcp/metrics`（admin 只读）——内部 MCP Host 的调用度量（按 tool_id 计数/耗时）与服务器熔断状态（按 server_id，INTERNAL/TIMEOUT/UPSTREAM 连续失败超阈值即 open，冷却自动恢复）。任务创建新增每用户活动任务配额 `max_active_tasks_per_user`（默认 5），MCP 与 REST 同一规则，超限返回 `CONCURRENCY` 并写 `task_quota_rejected` 审计。
>
> V1.32（2026-08-25）：基础 `read`、`write`、`edit`、`bash`、`web_search`、`web_fetch` 与对话拆解 `task` 改为模型原生 Function Calling 直连；仅评测任务桥 `platform.tasks` 继续作为 MCP 扩展。新增 Firecrawl 服务端配置、网页抓取安全投影和原子文件写入边界。
>
> V1.33（2026-08-25）：单回合允许多条 `assistant_message`；`response.completed` 仍为整轮结束。可选 `interim=true` 表示阶段叙述（计划/下一步），不是 Observation 原文，不得结束生成态。清单复用 `plan.slots.steps` 与 `task` 的 `tool_result`，不新事件。
>
> V1.37（2026-08-26）：`read` 预览按完整行截取（最多 4000 字符），禁止半行截断；`next_offset` 可作为 `offset` 别名。相同窗口重复 read 只执行一次。
>
> V1.36（2026-08-25）：`GET /api/sessions/{id}/messages.context_meter` 由服务端按窗口消息计算，不再返回 `null`。字段仍为 §3.4 既有形状（`messages`/`window`/`total_tokens`/`max_tokens`/`compacted` 等）；前端只读，禁止按条数自算。
>
> V1.35（2026-08-25）：对话确认卡由 LangGraph `reflect` 在 `delivery=confirm` 时发出（TaskSpec，`kind` 不得为 `stress`）；WS 短票 jti 用 Redis 单次消费；压测由 Worker 下发 stress 容器，曲线仍只走 `GET /api/tasks/{id}/stress-series`。
>
> V1.34（2026-08-25）：原生工具回传模型的单条结果上限统一为 8,000 字符（`read`/`bash`/`web_*` 对齐）；未读完时模型正文携带 `next_offset`。ToolCard 预览与 WS 投影不变。
>
> V1.44（2026-08-26）：ToolCall 在执行前落库，新增 `tool_progress` 与 `tool_output_delta` 瞬态帧；前者表达校验/执行/收尾阶段，后者仅传输服务端受控窗口内的行级输出。它们不落库、不占 `event_id`、不参与断线补发；`tool_result` 仍是唯一持久化终态。原生工具的输出 Schema、权限边界与恢复策略以 §4.3.1 为唯一契约。
>
> V1.45（2026-08-27）：ToolCard 浏览器预览上限改为可配置（环境变量 `TOOL_PREVIEW_MAX_CHARS`），默认 600,000 字符并与 `read` 模型窗口同源对齐——**ToolCard 所见即模型真实读取内容**。旧 4KB 受控窗可通过设回 4000 恢复；上限值随 `read.preview_limit_chars` 下发，前端提示不硬编码数字。注意：放大后完整文件会随 `tool_output_delta`/`tool_result` 广播给会话全部在线成员并持久化进历史事件。

---

## 0. 文档地位

| 层级 | 文档 | 管什么 |
| --- | --- | --- |
| L0 | PRD V1.6.5 | 做不做、字段语义、状态机、事件名、错误码枚举 |
| L1 | **本文** | 路径、方法、请求/响应 JSON、鉴权、前后端谁调用 |
| L2 | 前端/后端开发计划 | 哪一周实现本文哪一节 |

**冲突裁决**

1. 与 PRD **功能/字段名/事件名** 冲突 → **改本文**，不改 PRD。  
2. PRD 5.9 是摘要：正文已有、5.9 未列的路径，由本文补全，**不算新产品**。  
3. 与前端/后端计划冲突 → **改计划对齐本文**。  
4. 内部 MCP、stress `/metrics` 浏览器 **不得** 直连；仅列在第 7、8 节给后端。

本文冻结此前计划中的「周三待定」：

| 待定项 | 本文裁决 |
| --- | --- |
| 会话 REST | **方案 A**：`/api/sessions` |
| Hit@K 的 K | `run.k`，默认 5，范围 1–20；**不**新增确认卡必填列 |
| Judge 开关 | `run.use_judge`，默认 `false`；裁判档来自协议档用途=`judge` |
| 心跳 | 传输层 WebSocket ping/pong；应用层仅服务端 JSON `pong`。客户端 **不** 发明 JSON `ping` 事件 |

---

## 1. 通用约定

### 1.1 传输

| 项 | 约定 |
| --- | --- |
| REST 前缀 | `/api` |
| WS | `GET /ws/agent?ticket=`（**无** `/api` 前缀，与 PRD 5.9 一致） |
| 协议 | HTTPS/WSS 生产；开发 HTTP + 同域反代 |
| Content-Type | JSON `application/json`；上传 `multipart/form-data` |
| 时间 | ISO-8601 UTC，字段名 `*_at` / `ts` |
| ID | UUID 字符串 |
| 分页 | `offset` 默认 0，`limit` 默认 50、最大 200；列表 `{ "items": [], "total": n }` |

### 1.2 鉴权

- 浏览器会话：登录成功后下发 **HttpOnly** Cookie `aieval_session`，12h，可续（滑动或显式续期由实现决定，对外表现为 12h 内活跃不掉）。  
- **禁止** 把长期 JWT 写入 `localStorage`，**禁止** 长期 token 进 WS query。  
- WS：先 `POST /api/auth/ws-ticket` 得 5 分钟短票，再升级。  
- 除注明外，REST 均需已登录 Cookie。  
- 分享报告：`GET /api/reports/{id}?share={token}` **免登录**，只读。  
- `GET /api/health`、`GET /api/ready` 免登录（前者存活探针、后者就绪探针）。  
- 角色：`admin`（管理员）、`owner`（团队负责人）、`member`（成员 / User），能力 Admin ⊇ Owner ⊇ User。角色收紧规则受 `ROLE_ENFORCEMENT_MODE=off|audit|enforce` 控制（默认 `audit`）；未登录 401 `UNAUTHORIZED`，已登录但角色/归属不足 403 `DENIED` 并带 `details:{scope:"role",required_role}`。敏感操作记录审计。

刷新页面后前端必须能恢复身份 → `GET /api/auth/me`（PRD 2.1 / F-CM-03 补全，5.9 未列）。

### 1.3 成功与错误

成功：HTTP 2xx，body 为资源或 `{ "items", "total" }` 或 `{ "ok": true }`。  
错误：

```json
{
  "code": "VALIDATION",
  "message": "请检查标红字段",
  "fields": { "dataset_id": "必填" }
}
```

| HTTP | code | 前端文案（设计规范 §7.3） |
| --- | --- | --- |
| 401 | `UNAUTHORIZED` | 没有权限做这件事（未登录时跳转 `/login`，可不用此句） |
| 403 | `UNAUTHORIZED` | 没有权限做这件事 |
| 400 | `VALIDATION` | 请检查标红字段 |
| 404 | `NOT_FOUND` | 资源不存在或已删除 |
| 409 | `BUDGET_EXCEEDED` | 已达本任务预算上限 |
| 409 | `CONCURRENCY` | 平台并发已满，任务保持排队（**仍 200 创建 queued 时不要用此码**；仅当实现拒绝创建时才 409。默认超限仍创建 queued，前端用 warning Toast） |
| 403 | `WHITELIST` | 目标不在压测白名单 |
| 403 | `NEED_APPROVAL` | 等待会签后才能发压 |
| 502 | `UPSTREAM` | 被测接口失败，详见样本错误 |
| 504 | `TIMEOUT` | 超时 |
| 500 | `INTERNAL` | 内部错误，请重试或联系平台维护者 |
| 403 | `DENIED` | bash 只读档拒写（V1.77/F5，V1.78 口径收敛；升档审批触发源，一般不直达 REST） |
| 429 | `RATE_LIMITED` | 登录失败次数过多，请 5 分钟后再试（账号 + 来源 IP 维度；成功登录后计数清零）；同步模型/上传接口并发名额已满（稍后重试；上传接口为「当前上传较多，请稍后再试」） |

确认卡 / 表单校验失败：`VALIDATION`，`fields` 给前端卡内红字，**不要**只靠 Toast。  
错误 body **不得** 含 Key、Cookie、stack。  
WS `error` 事件 payload 与上表同一套 `code` + `message`（可带 `fields`），HTTP 状态码只用于 REST。  
**能力未启用**（自定义斜杠、RAG、外部 MCP、页面 AI 未交付等）：一律 `VALIDATION` + HTTP **400**，禁止用 409 冒充（409 只给 `BUDGET_EXCEEDED` / `CONCURRENCY`）。  
业务代码只抛 `AppError`；禁止把未捕获异常的 `str(exc)` 或堆栈写入响应或 WS（见 AGENTS.md §5.2.1）。

### 1.4 枚举

| 名 | 值 |
| --- | --- |
| `role` | `member`（成员 / User）、`owner`（团队负责人）、`admin`（管理员）；非白名单历史值响应归一为 `unknown` 并按无权限处理 |
| `kind` | `benchmark` `rag` `testcase` `stress` |
| `task_status` | `queued` `running` `succeeded` `failed` `cancelled` `awaiting_case_confirm` |
| `protocol` | `openai_chat` `openai_responses` `anthropic_messages` |
| `profile_usage` | `target` `agent` `judge`（被测 / Agent 后端 / 裁判；同一档可多用途，**Agent 后端全局仅一个**，见 settings） |
| `metric` | `exact` `contain` `regex` `rouge_l` `bleu` |
| `rag_mode` | `naive` `local` `global` `hybrid` |
| `stress_env` | `dev` `test` `staging` `prod` |
| `file_kind` 扩展名 | `.md` `.txt` `.html` `.pdf` `.json` `.yaml` `.yml` `.xlsx` `.xls` `.csv` `.jsonl` `.doc` `.docx` `.wav` `.mp3` `.png` `.jpg` `.jpeg` `.webp` `.gif` |

---

## 2. 前后端对应总表

目标态：浏览器前端所有业务图、表与表单均统一经由 API service 调用对应 REST/WS 接口，完成动态拉取与实时落盘。当前原型的真实接入现状与剩余静态视觉资产见 §12；不得把本表当作“后端已实现”清单。

| 模块 / 页面 | 前端功能与图表 | 调用的后端 API 接口 | 请求方法 | 权限口径 |
| --- | --- | --- | --- | --- |
| **登录 (login.html)** | 账号登录 / 自助修改密码 | `/api/auth/login`, `/api/auth/change-password` | POST | 免登录 / 成员 |
| **智能体 (agent.html)** | 会话列表 / 意图识别 / TaskSpec 下单 / 迷你拓扑坞 / 斜杠面板 / 上下文仪表 | `/api/sessions`, `/api/sessions/{id}/messages`, `/api/agent/prefs`, `/api/slash-commands`, `/ws/agent`, `/api/profiles`, `/api/datasets`, `/api/kb`, `/api/tasks` | GET/POST/DELETE/WS | 已知角色按个人域与共享规则；个人模型仅属主可用 |
| **调度中心 (dispatch.html)** | 作业队列 / Worker 心跳 / 领取设置 / 近期事件 | `/api/dispatch/overview`, `/api/dispatch/workers`, `/api/dispatch/workers/{id}`, `/api/dispatch/events`, `/api/dispatch/config`, `/api/tasks?status=queued` | GET/POST/PUT | Owner/Admin 读，Admin 写（受灰度控制）；User 403 |
| **用例生成记录（`/cases` 内嵌）** | 服务端统一筛选分页 / 真实进度与安全失败原因 / 详情 / 候选恢复 / 确认后重试 / 停用历史只读 | `/api/case-sets/generation-records`, `/api/case-sets/ai-jobs/{id}`, `/api/case-sets/ai-jobs/{id}/retry`, `/api/tasks`, `/api/tasks/{id}`, `/api/tasks/{id}/cancel`, `/api/tasks/{id}/rerun` | GET/POST | testcase 任务全员可读；取消限创建者或 Owner/Admin；重跑限创建者；页面 AI 作业仅本人 |
| **报告中心 (report.html)** | 历史评测与压测报告只读查询、Markdown 导出；既有分享链接继续可读 | `/api/reports`, `/api/reports/{id}`, `/api/reports/{id}/samples` | GET | 所有已知角色只读；既有 `?share=` 免登令牌保持 |
| **数据集工作台 (datasets.html)** | 数据集目录树 / 行内即点即改网格 / 自定义列扩展 / AI 数据集生成 / 已发布版本对比 | `/api/dataset-folders`, `/api/datasets`, `/api/datasets/{id}`, `/api/datasets/{id}/rows`, `/api/datasets/{id}/versions`, `/api/datasets/{id}/versions/diff`, `/api/datasets/ai-generate`, `/api/kb` | GET/POST/PUT/DELETE | 全员读；写与未审核 staging 仅 Owner/Admin |
| **用例工作台 (cases.html)** | 6 大策略分布、自检、草稿编辑与审核、72h 倒计时、Excel 导入导出及 AI PRD 用例抽取；旧评测映射入口停用 | `/api/case-folders`, `/api/case-sets`, `/api/case-sets/from-candidates`, `/api/case-sets/{id}`, `/api/case-sets/{id}/cases`, `/api/case-sets/{id}/confirm`, `/api/case-sets/{id}/cancel`, `/api/case-sets/ai-generate`, `/api/case-sets/ai-compare`, `/api/case-sets/import-template`, `/api/case-sets/{id}/import`, `/api/case-sets/{id}/export` | GET/POST/PUT/DELETE | 全员读；草稿编辑/发起评审限本人或 Owner/Admin；确认入库与已入库软删仅 Owner/Admin |
| **知识库 (kb.html)** | 文档目录 / 正文预览、检索验证、参考问答三个工作区 / 按需只读图谱 | `/api/kb`, `/api/kb/{id}`, `/api/kb/{id}/documents`, `/api/kb/{id}/documents/{doc_id}/chunks`, `/api/kb/{id}/query`, `/api/kb/{id}/gold-qa`, `/api/kb/{id}/graph` | GET/POST/PUT/DELETE | 全员读；写仅 Owner/Admin |
| **模型管理 (admin-profiles.html)** | 5 Tab 架构（平台/个人协议档、RAG 全局模型、MCP 工具只读、技能、运行时治理）/ 归属徽标 / 连通性探活 Ping | `/api/profiles`, `/api/profiles/{id}/check`, `/api/mcp/tools`, `/api/admin/*` | GET/POST/PUT/DELETE | 管理端（admin） |
| **我的模型 (my-models.html)** | 成员自助添加/编辑/删除个人模型；平台模型只读展示 | `/api/profiles`, `/api/profiles/probe-create`, `/api/profiles/{id}/probe-update` | GET/POST/PUT/DELETE | 成员（仅本人模型） |
| **压测治理** | 前端页面已移除。新建压测已停用，并发上限在调度中心维护。白名单接口仍保留给历史执行器 | `/api/admin/stress/whitelist` | GET/POST/DELETE | 管理端（admin） |
| **成员与账号 (admin-users.html)** | 4 维 KPI 卡片 / 成员搜索表格 / 24h 登录活动柱状图 / 改密、角色与停用 | `/api/users`, `/api/users/{id}/role`, `/api/users/activity-summary`, `/api/users/{id}/status`, `/api/users/{id}/reset-password`, `/api/users/{id}/audit-logs` | GET/POST/PUT | 目录全员可读并分级脱敏；Admin 管理任意账号与角色；Owner 仅管理 `member`；Owner 活动/审计仅 `member` 范围 |

---

## 3. REST 明细

以下请求/响应为契约。未写的字段前端不得依赖，后端不得当必填。

### 3.1 健康检查

`GET /api/health`  
免登录。存活探针：只返回进程身份，**不做任何 IO**，供编排层判断容器是否需要重启。

```json
{ "status": "ok", "version": "0.0.0" }
```

`GET /api/ready`  
免登录。就绪探针：每次真实执行 `SELECT 1`，数据库不可用时返回 **503**，供编排层决定是否承接流量（`docker-compose` 的 api healthcheck 使用本端点）。

```json
{ "status": "ok", "database": "ok", "redis": "ok", "version": "0.0.0" }
```

`redis` 取值 `ok` / `unavailable` / `disabled`：Redis 属可降级依赖（WS 短票与审批单有进程内回退），**不参与**就绪判定，仅作运维观察。

---

### 3.2 认证

#### `POST /api/auth/login`

```json
{ "username": "admin", "password": "********", "remember": true }
```

`remember` 可选，默认 `true`。省略时与旧客户端相同：Set-Cookie 带 `Max-Age`。`false` 时不写 `Max-Age`/`Expires`，关闭浏览器后登录态消失；浏览器保持打开时仍受访问令牌过期时间约束。

成功 200，Set-Cookie `aieval_session`，body 与 `GET /api/auth/me` 相同。  
失败 401，**不**区分用户不存在 / 密码错误；写 `audit_logs`。  
V1.84 起不再强制首次改密：登录成功直接进入系统，改密走右上角「修改密码」。
失败限流：同账号 + 同来源 IP 在 5 分钟内累计 5 次失败后，锁定期内的登录请求一律返回 **429 `RATE_LIMITED`**（即使密码正确）；成功登录清零计数。内存实现只约束单副本，多副本需换 Redis 计数器。

#### `POST /api/auth/logout`

成功 204 或 `{ "ok": true }`，清除 Cookie。进行中的任务 **不停**。

#### `POST /api/auth/change-password`

```json
{ "old_password": "********", "new_password": "********" }
```

规则：≥8 位，含字母和数字；校验旧密码后更新哈希并递增 `auth_version`，旧登录 Cookie 立即失效；同时立即关闭该成员当前进程内的旧协议长连接（旧 `/ws/agent` 以 4401 关闭；WS v2 在下次授权时发现版本变化并拒绝命令/关闭连接）。

#### `GET /api/auth/me`

```json
{
  "id": "uuid",
  "username": "alice",
  "role": "member",
  "must_change_password": false
}
```

#### `POST /api/auth/ws-ticket`

已登录成员可调用。5 分钟有效，一次性或短期内可重复升级（实现可允许多张未过期票，过期即废）。

```json
{ "ticket": "opaque", "expires_in": 300 }
```

未登录 401。

---

### 3.3 成员与账号管理（三端角色）

平台角色为 `admin`、`owner`、`member`（能力 Admin ⊇ Owner ⊇ User）。Admin 可管理任意账号并任命角色；Owner 仅可创建、编辑、启停、重置 `member` 账号。角色任命与 Owner 账号管理属于新增能力，始终强制，不受 `ROLE_ENFORCEMENT_MODE` 影响。

#### `GET /api/users`

获取成员账号列表。支持 `offset`、`limit` 分页（默认 0/50，limit 最大 200），按创建时间、ID 倒序排列；`total` 为全部成员数量，包含停用账号。

响应字段与分页不变。Admin 与本人返回全部实际值；Owner 查看他人返回实际 `email`/`last_login_at`，`last_login_ip=null`；User（及未知角色）查看他人时 `email`/`last_login_at`/`last_login_ip` 均为 `null`，键保留。

```json
{
  "items": [
    {
      "id": "u-01",
      "username": "alice",
      "display_name": "爱丽丝",
      "email": "alice@company.com",
      "role": "member",
      "disabled": false,
      "last_login_at": "2026-08-18T09:40:00Z",
      "last_login_ip": "10.0.0.12",
      "created_at": "2026-08-01T00:00:00Z"
    }
  ],
  "total": 1
}
```

#### `POST /api/users`

邀请 / 开户。新增可选 `role`（默认 `member`）：Admin 可指定 `member`/`owner`/`admin`；Owner 仅可创建 `member`，合法越级返回 403 `DENIED`，非法枚举返回 400 `VALIDATION`。写 `user_create` 审计（含 `actor_role` 与目标角色）。

```json
{
  "username": "bob",
  "display_name": "鲍勃",
  "email": "bob@company.com",
  "password": "********",
  "role": "member",
  "must_change_password": false  // V1.84 起恒 false（机制废除，仅保留兼容）
}
```

#### `PUT /api/users/{id}/role`

仅 Admin；body `{ "role": "member|owner|admin" }`。不可修改自己的角色（400 `VALIDATION`）；不可降级或停用最后一名活跃 Admin（行锁保护）；同角色幂等返回 200 且不递增版本。成功变更递增目标 `auth_version`、关闭旧 Cookie/WS/短票与在线连接，写 `role_change` 审计（`actor_id/actor_role/target_id/old_role/new_role`）并给目标写 `role_changed` 站内通知。

#### `PUT /api/users/{id}` / `PUT /api/users/{id}/status`

更新成员资料或切换账号启用/停用状态。Admin 可操作任意账号；Owner 仅可操作 `member`，对 `owner`/`admin` 一律 403 `DENIED`。禁止停用系统中最后一名正常账号或最后一名活跃 Admin；停用会递增 `auth_version`、写审计并关闭该成员当前进程内的旧协议长连接。

```json
{ "disabled": true }
```

#### `POST /api/users/{id}/reset-password`

重置指定成员的登录密码（写入安全审计日志）。重置会递增该成员 `auth_version`，使旧登录态失效，并立即关闭其当前进程内的旧协议长连接。

- 重置**本人**密码：仅需 `password`；
- 重置**他人**密码：必须额外提供请求者本人的 `current_password`，缺失或校验失败返回 `VALIDATION`；Admin 与 Owner 同样适用。Owner 只能重置 `member` 账号。审计 `detail.self` 标记是否为本人操作。

```json
{ "password": "********", "current_password": "仅重置他人时必填" }
```

#### `GET /api/users/{id}/audit-logs`

获取指定成员近期的操作审计轨迹（开户、改密、登录、建单等）。Admin 可查全部账号；Owner 仅可查 `member` 账号（对 `owner`/`admin` 返回 403 `DENIED`），不返回 IP 或凭据。Owner 的 `GET /api/users/activity-summary` 同理仅统计 `member` 范围。

#### `GET /api/users/activity-summary?from=&to=`

成员与账号页的 KPI 与登录活动柱状图。数据由 `users`、`audit_logs` 聚合，不能由浏览器用示例日期计算；V1.0 不含异地登录的 AI 风险判定。

```json
{
  "range": { "from": "2026-08-17T00:00:00Z", "to": "2026-08-18T00:00:00Z" },
  "kpis": {
    "active_members": 8,
    "new_members": 1,
    "login_count": 24,
    "login_failed": 2,
    "disabled_members": 0,
    "total_members": 12,
    "total_tasks": 3,
    "shared_reports": 0
  },
  "login_buckets": [{ "ts": "2026-08-17T09:00:00Z", "count": 3 }]
}
```

`login_count` 与 `login_buckets[].count` 只统计成功登录。`login_failed` 是同一区间内审计动作 `login_failed` 的次数。`login_buckets[].ts` 为每个整点的 UTC 时间。`shared_reports` 在报告分享未落地前固定为 0。响应不含异地登录或风险判定。

---

### 3.4 会话（方案 A，M1 团队协作增量）

新会话默认 `visibility="private"`，仅 `owner_id` 可访问。创建者可切为
`team`，表示当前单一内部团队的正常成员均可读写；本期不是邀请制成员表。
`owner_id` 不因协作者发言而改变。会话删除是**软删除**：会话列表、历史和
WS 不再可访问，但 `messages`、`ws_events`、tasks、reports 均保留审计记录。

V1.76（F3/G5）会话可绑定用户工作区（`workspace_id`/`scope_path`）：绑定 =
创建时固化（运行期不可变），仅属主可绑、**绑定会话强制 `private`**（写授权
不随 `team` 可见性开放）；已绑定会话不可转 `team`。绑定后 read/write/edit/
bash 的沙箱根 = 工作区 scope（模型数据域即工作区）。

- `private`：只有 owner 可读写；
- `team`：所有正常成员可浏览、发送消息和连接同一会话；
- 分享设置、取消分享和软删除：只有 owner；
- 确认卡：只有 `pending_confirm_author_id` 对应成员可确认、拒绝或提交 patch；任务
  仍归确认卡作者创建；
- 带 `session_id` 的 `POST /api/tasks` 会锁住会话；存在待确认卡时统一返回
  `CONCURRENCY`，不得绕过该卡抢占活动任务；
- `DELETE` 遇到生成中的 Harness、待确认卡、`queued`/`running`/
  `awaiting_case_confirm` 任务时返回 `VALIDATION`，要求先停止、确认/取消或等待终态。

#### `GET /api/sessions`

```json
{
  "items": [
    {
      "id": "uuid",
      "title": "帮我下一单 Benchmark",
      "owner_id": "uuid",
      "visibility": "private",
      "workspace_id": "uuid" | null,
      "workspace_name": "评测素材" | null,
      "scope_path": null | "cases/round1",
      "can_manage": false,
      "can_delete": false,
      "updated_at": "2026-09-21T12:00:00Z",
      "active_task": { "id": "uuid", "kind": "benchmark", "status": "running" }
    }
  ],
  "total": 3
}
```

`active_task`：该会话当前非终态任务（含压测子任务），无则 `null`。
`can_manage` / `can_delete` 只在当前成员为 owner 时为 `true`。

#### `POST /api/sessions`

请求：`{ "title": "新会话", "visibility": "private" }`；`visibility` 省略时为
`private`。响应包含 GET 列表项的 `owner_id`、`visibility`、权限字段和时间。

V1.76（F3/G5）可选绑定工作区：`{ "title": "…", "visibility": "private",
"workspace_id": "uuid", "scope_path": "cases/round1" }`——`workspace_id`
省略 = 未绑定（legacy 临时工作区，行为与 V1.75 一致）；`scope_path` 省略/
空 = 工作区根。绑定约束：`visibility` 必须 `private`；工作区须存在、未注销且
为当前用户属主；scope 段防穿越校验；任一不满足返回 `VALIDATION`
（fail-closed，不回落 legacy）。绑定创建时固化、运行期不可变，无换绑端点。

空会话，不创建 task。

#### `PUT /api/sessions/{id}/sharing`

仅 owner。请求和响应：

```json
{ "visibility": "team" }
```

将 `team` 改回 `private` 后，服务端立即以关闭码 `4404` 关闭协作者 WS，避免继续接收
瞬态正文流。正在执行的任务不因分享设置变化而取消。V1.76：已绑定工作区的会话
（`workspace_id` 非空）转 `team` → `VALIDATION`（写授权不随团队可见性开放）。

#### `PUT /api/sessions/{id}/title`

仅 owner。修改会话标题，写入安全审计日志（`session_title_update`）。

请求：

```json
{ "title": "自定义会话标题" }
```

规则：`title` 为 1-200 字符非空字符串，成功返回 200 与 `SessionOut` 完整对象。

#### `DELETE /api/sessions/{id}`

仅 owner，成功 `204 No Content`。这是软删除，不级联物理删除历史消息、事件、任务或
报告；已删除或无权访问均返回 `404 NOT_FOUND`，禁止返回“删除成功”的假响应。

#### `GET /api/sessions/{id}/messages`

历史回放（REST）。实时增量只走 WS。  
`messages` item：`id, role: user|assistant|system, content, attachments[], author_id?, author?, client_message_id?, latency_ms?, created_at`。
`attachments[]` 新消息为 `{file_id, filename, size, content_type?, content_url}`；历史存量若文件元数据不可恢复则保留原始 `file_id`，不回传内部存储路径。
其中 `author` 为 `{id,username,display_name?}`；用户消息必填，assistant/system 为 `null`。  
`latency_ms` 仅 `role=assistant` 非空：该交付句从本轮 `user_message` 入 Harness 到交付的墙钟耗时（毫秒），
前端在气泡下方展示「耗时 x 秒」；`user`/`system` 与无耗时历史消息为 `null`。
`events` **必带**（否则刷新丢工具卡 / 思考卡）。  
`pending_confirm`：当前未 ack 的确认卡（TaskSpec）或 `null`；
`pending_confirm_author_id` / `pending_confirm_author` 标识唯一可操作者；前端优先该字段做成可编辑卡，`events` 里的 `confirm` 只作只读回放。
`context_meter`：模型窗口仪表，刷新必须用服务端数字，禁止按 messages 表总条数自己减。`window` 固定 20；`/20` 只约束 `messages` 段；`skills` / `summary` 为 0/1 标志；`compacted` 为 bool 标志当前会话是否已执行 `/compact` 压缩（前端据此展示压缩徽标，与 `compact_summary` 文本字段互补）。

```json
{
  "messages": [
    {
      "id": "uuid",
      "role": "user",
      "content": "/benchmark 对比两模型",
      "attachments": [],
      "author_id": "uuid",
      "author": { "id": "uuid", "username": "alice", "display_name": "Alice" },
      "client_message_id": "browser-uuid",
      "created_at": "2026-08-19T12:00:00Z"
    }
  ],
  "events": [
    {
      "event_id": 1,
      "event": "thought",
      "task_id": null,
      "payload": { "text": "规划：基准评测", "stage": "plan", "skill_id": "skill-benchmark" },
      "ts": "2026-08-19T12:00:01Z"
    }
  ],
  "pending_confirm": null,
  "pending_confirm_author_id": null,
  "pending_confirm_author": null,
  "compact_summary": null,
  "context_meter": {
    "messages": 8,
    "skills": 0,
    "summary": 0,
    "headroom": 12,
    "window": 20,
    "total_tokens": 6720,
    "max_tokens": 200000,
    "messages_tokens": 5520,
    "skills_tokens": 0,
    "free_tokens": 193280,
    "used_percent": 3.4,
    "mcp_tools_count": 2,
    "mcp_tools_max": 28,
    "compacted": false
  }
}
```

实现列（Alembic，不单独 GET 摘要原文，避免把压缩提示词泄漏到浏览器）：
`sessions.visibility`、`sessions.deleted_at`、`sessions.pending_confirm` JSONB、
`sessions.pending_confirm_author_id`、`sessions.compact_summary` TEXT、
`sessions.compact_keep_from`（messages.id），以及 `messages.author_id` /
`messages.client_message_id`。算法见 Agent 说明书 §16.6。

`messages.role=assistant` 只存**已验证的最终交付句**（澄清、闲聊、「已入队」、「已压缩」、「已停止生成」、只读摘要）。Plan、ReAct/reflect 内部控制、工具观察与 `progress` 都不写入 `messages`；Plan、工具和确认分别只由其对应卡片表达。

---

#### `GET /api/agent/prefs`

当前成员的跨会话下单偏好。只读；无 PUT。既有字段表示上次确认入队的配置；v2 写入和私有会话消费以 V2.27 为准（服务端写 `settings` 键 `agent_prefs:{user_id}`），不表示评测已成功或永久偏好。

```json
{
  "last_kind": "benchmark",
  "last_profile_ids": ["uuid"],
  "last_dataset_id": "uuid",
  "last_kb_id": null,
  "last_gold_qa_id": null,
  "last_with_stress": false,
  "updated_at": "2026-08-19T12:00:00Z"
}
```

无记录时各字段 `null`（`last_profile_ids` 为 `[]` 或 `null` 均可，前端当缺失）。失效资产 ID 规划侧当 missing，不得编造。闲聊、取消确认、`/compact` 不写。

---

#### `GET /api/agent/metrics`

进程内只读快照：native 交错流与 ToolBatch 调度度量（登录成员可读，与 `GET /api/mcp/metrics` 同鉴权）。**不含**助手正文、工具参数、Observation、API Key。不落库；多副本各自独立。不新增 WebSocket 字段，`segment_id` 仍不进入公共契约。

```json
{
  "stream": {
    "rounds": 12,
    "invoke_fallbacks": 1,
    "first_delta_avg_ms": 180,
    "tool_call_parse_avg_ms": 420,
    "incomplete": 0,
    "incomplete_ratio": 0.0,
    "cancelled": 1,
    "upstream": 0,
    "associate_errors": 0
  },
  "batch": {
    "count": 4,
    "duration_avg_ms": 90,
    "parallel_waves": 1,
    "wave_size_avg": 2,
    "max_wave_size": 3
  },
  "rollout": {
    "native_stream_enabled": true,
    "parallel_enabled": false,
    "parallel_profile_allowlist": [],
    "parallel_disabled": false,
    "parallel_disable_reason": null,
    "consecutive_incidents": 0,
    "failure_threshold": 5,
    "cooldown_s": 30.0
  }
}
```

`rollout.parallel_disabled=true` 表示进程内脚踢线暂时关闭只读并行（连续 `UPSTREAM` / 关联错乱达阈值）；冷却后自动恢复。运维回滚并行仍关 `AGENT_PARALLEL_TOOL_BATCH_ENABLED` 或清空 `AGENT_PARALLEL_TOOL_BATCH_PROFILE_IDS`；回滚 P1 流式关 `AGENT_NATIVE_STREAM_ENABLED`。关闭开关**不得**改写已落库事件。

---

#### `GET /api/slash-commands`

自定义斜杠（下区「我的命令」）。**系统 15 条命令不走本接口**，前端本地注册表即可。

M2 已交付：成功 200。无命令时返回 `items=[]`（能力已启用，不是未启用桩）。禁止 localStorage 冒充已保存。

```json
{
  "items": [
    {
      "id": "uuid",
      "name": "smoke",
      "hint": "冒烟评测",
      "template": "帮我下一单基准评测，抽样 20 条",
      "created_by": "uuid",
      "created_at": "2026-08-19T12:00:00Z"
    }
  ],
  "total": 1
}
```

#### `POST /api/slash-commands`

body：`{ "name", "hint", "template" }`。  
`name`：`^[A-Za-z][A-Za-z0-9_-]{0,31}$`，且不与系统 15 条重名（禁止中文 name）。  
`template`：1–2000 字符，仅预填用户输入框，永远不当 system。含「跳过确认」「改系统提示词」或去空白后等于 `/bypass` → `VALIDATION`，不保存。  
成功 201，返回创建对象。改删仅 `created_by` 为当前用户。

#### `DELETE /api/slash-commands/{id}`

仅创建者；否则 `UNAUTHORIZED`。系统命令无 id，不可删。

选中自定义命令后展开 `template` 进输入框，发送仍是 WS `user_message`，不能加新工具、不能跳过确认卡。

---

### 3.5 文件

#### `POST /api/files`  multipart

字段 `file`。单文件 ≤20MB；扩展名见 §1.4。磁盘 `./data/files/{id}`，PG 存路径与 sha256。

```json
{
  "id": "uuid",
  "filename": "cases.xlsx",
  "size": 12345,
  "sha256": "...",
  "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
}
```

超限 `VALIDATION`。Agent 附件：先本接口，再把 `id` 放进 `user_message.attachments[]`。

Agent 收到 `user_message` 后会校验每个 `file_id` 属于当前发言人，再将可解析的 Markdown、文本、PDF、DOCX、XLSX 正文以受限长度注入本轮模型上下文；图片按视觉内容块注入。数据库保存的用户 `content` 保持原文，附件解析内容只存在于模型请求中，不回显到用户消息气泡。

#### `GET /api/files/{id}`

元数据，同 POST 响应。不回文件二进制。

#### `GET /api/files/{id}/content`

登录后返回文件二进制（`Content-Disposition: inline`），供浏览器图片、PDF、文本预览，以及 Office/表格/音频打开或下载。未登录 `UNAUTHORIZED`；不存在 `NOT_FOUND`。路径不回显内部存储位置。Agent 音色克隆短工具的 `content_url` 指向本接口。

---

### 3.6 协议档

响应 **永不** 含 Key，即使 PUT 刚写入。空字符串 Key = 不修改。

#### 平台内置模型与简化添加（V2.77，2026-12-02）

平台提供一个服务器配置的 OpenAI Chat 兼容模型，专用环境变量为
`PLATFORM_MODEL_BASE_URL`、`PLATFORM_MODEL_API_KEY`、`PLATFORM_MODEL_ID`。
API 与 Worker 优先读取 `PROFILE_ENV_FILE` 中已声明的值，未声明时读取进程环境；页面写操作不会覆盖这些变量。
三项配置完整且 URL 合法时，API 启动幂等登记固定 ID `platform-builtin` 的平台模型元数据，并设为 Agent 默认模型。
Key 不写入数据库、不迁移到 `AI_PROFILE_*`，不允许个人模型借用；配置缺失时不伪造可用模型，既有模型保持兼容。
该模型的 `ProfileOut.is_builtin=true`、`can_manage=false`，包括管理员在内都不能通过更新、探测更新或删除接口修改它。
配置完整时 `agent_profile_id` 只能保持 `platform-builtin`，更换平台默认模型需修改服务器变量并重启 API / Worker。

新增个人模型默认只需提交 `base_url`、`api_key`、`model`：省略 `name` 时取 Model ID（最多 128 字符），
省略 `protocol` 时使用 `openai_chat`，省略 `usages` 时使用 `["agent"]`，省略 `visibility` 时一律为 `personal`。
URL 可填服务根地址、版本 Base URL 或完整 Chat Completions 地址；常规地址由公共 URL 工具补齐路径。
前端移除供应商选择，基本添加走 `POST /api/profiles`，不要求选择或探测思考模板。
特殊协议、思考模板及输出预算仅在可选高级设置中提供；显式选择模板时才走真实探测流程。
三字段仅代表 OpenAI 兼容调用配置，不宣称任意供应商协议、思考或工具能力已验证。
已有模型、个人隔离、跨源修改必须重填 Key、编辑留空 Key 保留旧值等规则不变。

#### 模型思考模板与预注册验证（V2.2，2026-09-15）

V2.2 修订（替代 V2.1 的模型族硬限制和超时说明）：供应商与协议是模板兼容边界，模型名称只决定候选推荐顺序，未知型号、部署 ID 可以选择同供应商模板验证。分别提供开关、枚举、数值、预算、自适应与固定开启方言；开关仅暴露 off/high（界面显示关闭/开启），可选数值模板的平台 low/medium/high/max 映射为 1/33/67/100（不按具体型号默认启用），枚举模板不制造重复档位。模板版本变化后旧探测失效，ProfileOut.reasoning_probe_status 返回 unverified。预算被上下限夹紧后同参的档位只保留一个（优先默认档），避免重复探测和伪强度。ProfileOut 和 AgentLoop options 的 profile 增量 `reasoning_mode`（none/switch/effort/budget/fixed，legacy 为 null），用于真实显示控件语义。

探测最多五档并发，使用拟保存的输出上限以确保预算参数与正式调用一致（取代 2,048 token 截断），每档有最长 30 秒整体截止时间并取消未完成流，连接清理最多额外一秒。开启必须有推理证据；关闭如仍有推理证据则失败；没有正常完成、仅截断或没有正文也不能算通过。没有推理证据表示本次未确认，不等于供应商不支持。结果只能证明该配置请求成功并取得可观测证据，不能证明供应商没有忽略某个强度字段。

页面按供应商与协议取得受控模板，模型名称只用于推荐排序。后端保持供应商与协议隔离；未知型号也可以选择模板并验证。后端用拟保存的 URL、模型 ID、协议、Key 和输出上限并发探测，最多五档，每档整体截止时间最长 30 秒，清理连接另有最多一秒限时。

关闭思考仅要求请求正常完成。开启思考除正常完成外，必须出现 reasoning 增量或正数推理用量；否则该档位以 `NO_REASONING_EVIDENCE` 失败，不能仅因兼容网关返回普通文本就开放思考强度。探测元数据只保存证据类别（`reasoning_delta`、`reasoning_usage` 或 `request_completed`），不保存任何思考正文或原始上游响应。

`reasoning_template_id`、`reasoning_probe` 是协议档的非敏感配置元数据。`reasoning_probe` 只保存验证时间、模板版本、通过的档位和安全错误分类，禁止保存 API Key、上游正文、思考内容、请求头或请求体。模型、端点、协议、输出上限或模板改变时必须使验证结果失效；此时 AgentLoop 的 `allowed_efforts` 为空，不能用未验证的强度发起请求。旧行没有模板时继续走既有 legacy 解析，避免升级改变已存在模型的行为。

#### `GET /api/profiles/reasoning-templates`

参数：`provider`（供应商标识）、`protocol`（`openai_chat` / `openai_responses` / `anthropic_messages`）和必填 `model`（目标模型 ID）。返回当前组合可选择的静态模板摘要：`id,name,provider,protocol,mode,allowed_efforts,default_effort,description,version`。模板是平台受控的参数适配器目录，不接收任意 JSON 请求覆盖，也不回传密钥。

#### `POST /api/profiles/probe-create`

请求体与 `POST /api/profiles` 相同，另含必填 `reasoning_template_id`。服务端先验证 URL 和模板兼容性，再执行真实验证；返回 `{ok,profile?,probe,message}`。`ok=true` 时 `profile` 是已写入的脱敏协议档；`ok=false` 时 `profile` 为 `null`，不会创建任何协议档或环境变量。前端仅在高级设置显式选择思考模板时调用本接口，基本三字段添加无需探测。

#### `POST /api/profiles/{id}/probe-update`

请求体与 `PUT /api/profiles/{id}` 相同，另含必填 `reasoning_template_id`。使用拟更新的连接配置验证；验证失败时原协议档及环境变量保持不变，成功后原子更新。前端保留或选择思考模板时调用本接口；无模板模型可直接更新，主动移除旧模板需显式传 `reasoning_template_id=null` 并使原验证结果失效。

`POST /api/profiles` 支持不含模板的三字段添加；`PUT /api/profiles/{id}` 保留给无模板模型和非模型字段更新。若上述影响思考验证的字段改变，服务端清空已有验证结果，不能静默沿用旧能力。

协议档的 `base_url`、`model` 和 `api_key` 由 API 后端脚本写入服务器受控环境文件，数据库只保留
协议档 ID、名称、协议、用途和上下文窗口等元数据。每个协议档使用独立变量，变量名为：

```text
AI_PROFILE_<PROFILE_ID_NORMALIZED>_BASE_URL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_MODEL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_API_KEY
AI_PROFILE_<PROFILE_ID_NORMALIZED>_EMBEDDING_BASE_URL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_EMBEDDING_MODEL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_EMBEDDING_API_KEY
AI_PROFILE_<PROFILE_ID_NORMALIZED>_RERANKER_BASE_URL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_RERANKER_MODEL
AI_PROFILE_<PROFILE_ID_NORMALIZED>_RERANKER_API_KEY
```

其中 `PROFILE_ID_NORMALIZED` 将非字母数字字符替换为下划线并转为大写，因此多个供应商可以同时存在，
不会互相覆盖。服务器既有的 `LLM_API_KEY`、`LLM_MODEL`、`OPENAI_BASE_URL`、`ANTHROPIC_BASE_URL`
仅作为旧单模型环境配置兼容别名；切换 Agent 协议档时由后端同步。环境文件由 Compose 挂载给 `api`（可写）
和 `worker`（只读），后端在文件锁保护下原位刷新并 `fsync`，失败时按快照回滚。

#### `GET /api/profiles`

按归属裁剪：平台模型（`visibility=platform`）对全员可见，个人模型（`visibility=personal`）
仅属主可见；`admin` 可见全部模型。除主模型外，Embedding 与 Reranker 端点均为可选；响应只返回
URL、模型标识和 `has_*_api_key` 布尔值，不返回任何 Key。
item：`id, name, protocol, base_url, model, usages[], context_window, max_output_tokens, tool_call_mode,
embedding_base_url, embedding_model, has_embedding_api_key, reranker_base_url, reranker_model,
has_reranker_api_key, visibility, owner_id, owner_username, can_manage, is_builtin, created_at`

#### `POST /api/profiles`  已登录成员

请求体可带 `visibility`：省略时默认 `personal`；admin 为兼容历史可显式建 `platform` 或 `personal`；普通成员只能建 `personal`，
请求 `platform` 返回 `DENIED`。平台模型要求 admin 角色，个人模型写入 `owner_id=当前账号`。
归属创建后不可修改；个人模型不会写入 `LLM_*` 全局别名，也不能复用平台凭据。

```json
{
  "name": "gpt-test",
  "protocol": "openai_chat",
  "base_url": "https://api.example.com",
  "model": "gpt-4.1",
  "api_key": "sk-...",
  "embedding_base_url": "https://embedding.example.com/v1",
  "embedding_model": "text-embedding-3-large",
  "embedding_api_key": "ek-...",
  "reranker_base_url": "https://reranker.example.com/v1",
  "reranker_model": "bge-reranker-v2-m3",
  "reranker_api_key": "rk-...",
  "usages": ["target"],
  "tool_call_mode": "legacy",
  "max_output_tokens": 8192
}
```

`anthropic_messages` 可另存 `anthropic_version`（默认 `2023-06-01`）。变更写审计；API Key 不进入数据库，
`has_api_key`、`has_embedding_api_key`、`has_reranker_api_key` 仅表示环境文件中是否存在对应 Key。
Embedding 与 Reranker 的 URL、模型和 Key 与主模型使用相同的“按协议档隔离、受控环境文件写入、空 Key 保留旧值”规则；
更新时只提交需要修改的字段。三类 Key 仅在各自地址同源（协议、主机、有效端口一致）时允许留空保留；跨源变更且存在旧 Key 时，保存、测试并更新、获取模型列表均返回 `VALIDATION`，要求显式填写新 Key。Embedding/Reranker 未设置独立地址时，以主模型地址作为凭据复用边界。获取模型列表只能读取显式 `profile_id` 对应的可见模型凭据，且仅 admin 或本人个人模型属主可发起；不带 ID 时使用用户填写的 Key；禁止按 URL 扫描其它协议档或全局凭据，即使同一个网关也不能跨账号借用。

`max_output_tokens` 为 Agent 单回合模型输出上限（映射到上游 `max_tokens` / `max_output_tokens`），取值 256–131072，默认 `8192`；仅影响 `usages` 含 `agent` 的对话调用，不影响 benchmark、judge、用例生成等离线调用。

`tool_call_mode` 仅允许 `native` / `legacy`，默认 `legacy`：

- `native`：仅在管理员已验证目标网关支持 Function Calling 后显式选择。API 按 `protocol` 映射并发送原生 `tools`，流式接收正文增量与完整 ToolCall；**一次上游响应在发出 ToolCall 后即结束**，平台执行工具并回填 `tool_result` 后才会发起下一次模型请求。工具结果依赖的正文不可能出现在同一条上游响应中。参数不完整不得进入 ToolNode；
- `legacy`：默认模式。API 不向上游发送 `tools`，仅使用严格 `react.v1` JSON 兼容分支；适用于尚未验证 Function Calling 的兼容网关；
- 切换模式只影响 Agent ReAct 工具路径，不影响 benchmark、judge、Embedding 或 Reranker 调用。

#### `PUT /api/profiles/{id}` / `DELETE /api/profiles/{id}`

修改或删除协议档（正在被 Agent 后端引用的协议档禁止删除，写审计）。平台内置模型始终只读，更新 / 探测更新 / 删除返回 `DENIED`，不能通过页面修改服务器配置。

更新时以下 8 个必填字段显式传 `null` 返回 400 `VALIDATION`（字段中文名写入安全提示）：`name`、`protocol`、`base_url`、`model`、`usages`、`context_window`、`max_output_tokens`、`tool_call_mode`。其余可选字段保持既有清空/保留语义（如 `reasoning_template_id: null`、`anthropic_version: null`、空 `api_key` 不修改、Embedding/Reranker 辅助字段）。

#### `POST /api/profiles/{id}/check`

使用实际对话同一流式适配器发送 ping；复用已保存输出上限、模板及已验证默认思考档。30 秒内收到首个非空正文/思考片段或合法 stop/length 终态即确认连通并关闭流；不再发送 max_tokens=1。该检查不代替完整思考和工具能力验证，超时仅表示本次探测未通过。仅 admin 或本人个人模型属主可调用：他人个人模型仍按不存在返回 404 `NOT_FOUND`，普通成员对平台模型返回 403 `DENIED`；权限校验先于读取凭据、地址校验与占用同步模型名额。探活、思考模板探测（`probe-create`/`probe-update`）与模型目录请求共用进程内同步模型名额，名额耗尽返回 429 `RATE_LIMITED`「当前 AI 请求较多，请稍后再试」。响应：

```json
{ "ok": true, "latency_ms": 120 }
```
或 `{ "ok": false, "code": "UPSTREAM", "message": "401 from upstream" }`（日志与响应严禁携带 API Key）。

环境文件不存在、不可写、格式错误或调用时缺少对应 Key，统一返回 `VALIDATION` / `INTERNAL`，不得把文件内容
或凭据原文返回浏览器。

#### `GET /api/profiles/{id}/models`、`POST /api/profiles/fetch-models` / `POST /api/profiles/models`

`GET /api/profiles/{profile_id}/models` 按已保存协议档直接获取模型目录；`POST` 接口按输入的 `protocol`、`base_url`、可选 `api_key` / `profile_id` / `models_url` / `custom_headers` 获取远程模型目录。`models_url` 非空时必须与 `base_url` 同源，且按完整 URL 执行格式与 SSRF 校验，作为唯一目录候选（可带查询参数）；缺省时按版本段（如 `/v4/models` 优先）、Anthropic 兼容子路径、阿里云 `/apps/anthropic` 同源 `compatible-mode/v1/models`、宿主根和原始地址依次尝试。带 `profile_id` 或走 `GET /{profile_id}/models` 时仅 admin 或本人个人模型属主可调用（他人个人模型 404，普通成员对平台模型 403 `DENIED`），并共用进程内同步模型名额（耗尽 429 `RATE_LIMITED`）；不带 `profile_id` 时使用用户填写的配置与 Key。响应 `{ "ok":true, "models":[...], "total":N }`；每项至少含 `id`、`name`、`owned_by`（支持 OpenAI `data[]`、Codex `models[].slug`、Gemini `models/` 前缀与 Ollama `models[]`，其中 new-api 声明主接口类型为图片/视频/向量/重排的条目默认过滤），若上游声明
可选请求字段则额外返回：

```json
{
  "id": "grok-4.6",
  "name": "Cursor Grok 4.6",
  "owned_by": "cursorapi",
  "parameters": [
    { "id": "effort", "values": ["Low", "Medium", "High"] },
    { "id": "fast", "values": ["false", "true"] }
  ]
}
```

`parameters` 只是端点目录提供的模型规格能力，平台不猜测或硬编码其字段。对 CursorAPI，选择值后保存为
`grok-4.6[effort=Medium,fast=true]` 并在每次请求中作为 `model` 原样发送；`thinking` 仅影响 Cursor
侧推理计算，CursorAPI 当前不会把它的过程映射为 OpenAI 流式 `reasoning_content`，前端不得显示为已支持。

---

### 3.6.1 原生基础工具与 MCP 扩展目录（只读）

#### `GET /api/mcp/all-tools`（既有全量登记接口）

返回 `{ "items": [...], "total": N }`，合并默认注册表原生工具与受控 MCP 扩展目录，不是某个会话已授权或实际调用的完整工具清单。运行时仍按专家、主/子运行、能力开关和会话权限裁剪或补充工具。媒体仅在启用后登记，不接受浏览器新增任意 Server。

每项沿用 `name/desc/permission/enabled/source` 和既有可选 `tool_id/server_id/short_name/display_name/risk_level/execution_mode/timeout_s/requires_confirmation/supports_streaming`，全量接口另含 `transport/category/parameters_schema/output_schema/permission_policy/recovery_policy/code_details/pipeline`。前端整改只展示真实输入/输出/权限/恢复声明，不将 `code_details/pipeline` 中的历史兜底描述当作运行证据，不展示手工源码或补造示例。

`enabled` 只是登记状态，不代表连接、授权或执行已成功；缺失元数据保持未知。完整 Schema 同时可读，顶层摘要不能替代嵌套约束，空 `{}` 不能推断为无参数。页面的数量以本次返回条目计算，若 `total` 不等于条目数则提示差异，不从健康或指标接口补齐。

MCP 中心要求该全量接口，404/405 也如实显示读取失败，不降级成部分目录。其它既有客户端保留旧版兼容，但只在全量端点 404/405 时读取 `/tools`；鉴权、超时和服务故障不得用部分清单掩盖。

#### `GET /api/mcp/health-check`（既有检查接口）

返回既有 `ok/timestamp/total_latency_ms/summary/channels`，`timestamp` 是 Unix 秒。三个 `channels` 键是 `native/internal_mcp/external_gateway`，包含各自 `ok/tools_count/latency_ms` 及登记说明；媒体还含 `status`：`controlled_standby`（未启用）、`connected`（目录发现通过）、`unavailable`（不可达或目录不完整）。

实际检查范围：

| 通道 | 实际操作 | 不能据此声明 |
| --- | --- | --- |
| 原生 | 枚举默认注册项并核对数量 | Runner 可达、命令沙箱可执行、文件/网络工具已成功 |
| 内部 MCP | 枚举 `platform.tasks` 注册项并核对数量 | 数据库已连通、Worker 正在消费、任务/用例质量已通过 |
| 媒体 | 启用时经固定私网地址初始化并 `tools/list`，核对必要工具 | 生图/视频调用成功、上游模型/额度可用 |

不调用计费媒体工具。旧 `bwrap_ready/workspace_access/task_queue_bridge` 文案或字段不等于实际执行探测；中心不将它们展示为健康证据。未启用为中性，缺通道/不一致响应保持未知，错误不显示上游原文。检查与目录/调用指标各自保留时间和快照，不合并不同时间的数量。中心只在用户显式点击健康检查时发起请求。

以上接口及 `/metrics` 仍按现有 `get_current_user` 校验登录，底层鉴权不变；管理页面继续限制为管理员。此次仅补充实际行为说明，没有新 REST/WS 字段或路径。

#### `GET /api/mcp/tools`

获取当前智能体环境中平台 allowlist 的**MCP 扩展目录**（只读）。`read`、`write`、`edit`、`bash`、`web_search`、`web_fetch` 与对话拆解 `task` 不属于目录：模型以原生 Function Calling 生成 ToolCall，ToolNode 完成 Schema、权限、附件门禁后，直接交 `NativeToolExecutor` 在线程池执行，不产生 MCP catalog/provider 路由开销。

默认已挂载的 MCP 扩展为评测任务桥 `platform.tasks`；启用媒体配置后，目录额外出现 `media.generation.image.generate`、`media.generation.video.create`、`media.generation.video.status`。目录只展示元数据，**不展示任何 MCP Server 连接命令、环境变量、工作目录或凭据**，也不展示内部 handler 细节。`code_snippet` 字段与 `GET /api/mcp/tools/{name}/code` 端点已于 V1.65 移除（原为手写示意代码且与真实 handler 不符）；前端「源码实现」视图改为引导按 `source_file`/`handler_function` 在代码仓库中查看真实实现。

`platform.tasks` 三工具只入 PG 队列或查询，**不等待 Worker 终态**：`task.create` 校验通过后直接入队返回 `queued` + `task_id`；`task.status` 只读当前状态不轮询；`task.cancel` 行锁取消非终态任务。真实进度/报告/错误由 Worker 写入 `task_events`/`ws_events` 转发。

```json
{
  "items": [
    { "name": "platform.tasks.task.create", "short_name": "task.create", "permission": "write" },
    { "name": "platform.tasks.task.status", "short_name": "task.status", "permission": "read" },
    { "name": "platform.tasks.task.cancel", "short_name": "task.cancel", "permission": "write" }
  ],
  "total": 3
}
```

未来扩展项的 `name` 为唯一 `tool_id`（`{server_id}.{short_name}`）；必填字段为 `name`、`desc`、`permission`（`read`/`write`）、`enabled`、`source`，可选 `tool_id`、`server_id`、`short_name`、`display_name`、`risk_level`、`execution_mode`、`timeout_s`、`requires_confirmation`、`supports_streaming`。MCP 扩展只能由平台部署和 allowlist 注册，浏览器与模型均不得提供 Server 命令、连接串或凭据。

原生基础函数定义（随 Agent 模型请求的 `tools` 字段下发，不提供浏览器 REST 调用）：

| 函数 | 用途与上限 | 执行/结果边界 |
| --- | --- | --- |
| `read(path, offset?, limit?)` | workspace 相对路径；0-based 分页；最多 2,000 行、600,000 字符、20MB 文件 | 单次流式扫描；模型可见片段 ≤600,000 字符，未读完带 `next_offset`（可回填为下次 `offset`）；ToolCard 显示行号与完整行预览（上限 `TOOL_PREVIEW_MAX_CHARS`，默认与模型窗口对齐，见 V1.45） |
| `write(path, content)` / `edit(path, old, new)` | 新建最多 2MB UTF-8 文件 / 精确单次替换 | `write` 使用 O_EXCL 防覆盖竞争；`edit` fsync 后 `os.replace` 原子提交；不回显写入正文 |
| `bash(command)` | 会话 workspace 内的短命令 | 始终经 bwrap：无网络、唯一可写目录、资源上限、超时整树清理；引擎不可用 fail-closed |
| `web_search(query, limit?)` | 关键词 ≤500 字符、1–10 条 | API 容器用环境变量中的 Firecrawl REST Key；未配置返回 `VALIDATION`，不伪造结果；结果结构化并脱敏 |
| `web_fetch(url, format?)` | 仅公开 http/https 文本页 | 首次和每次重定向均执行 DNS/IP SSRF 校验；优先 Firecrawl Markdown，未配置时降级为安全直接文本抓取；正文不进 WS 持久事件 |
| `task(goal, steps)` | 1–12 个 `pending/in_progress/completed` 步骤 | 只生成当前回合任务清单和 ToolCard；**不创建 `Task` 行、不入队、不调用 Worker、不替代 `confirm_ack`** |

浏览器不能创建、删除或指定任意第三方 MCP Server，也不得请求 `/api/mcp/servers*`。本期唯一远程服务是固定 Compose 私网地址 `http://media-mcp:8002/mcp` 的媒体 MCP；API 以 Streamable HTTP 执行 `initialize → tools/list → tools/call`，上游密钥仅在媒体服务保存。

#### `GET /api/mcp/media-config`

返回媒体 MCP 的脱敏配置：

```json
{
  "enabled": true,
  "compatible_base_url": "https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
  "image_model": "qwen-image-3.0-pro",
  "video_model": "happyhorse-1.1-i2v",
  "request_timeout_s": 180,
  "has_api_key": true
}
```

`has_api_key` 只表示服务端已保存凭据，响应不包含密钥。`enabled=false` 时 AgentLoop 不向模型注入媒体工具。

#### `PUT /api/mcp/media-config`

请求体可增量更新 `enabled`、`compatible_base_url`、`api_key`、`image_model`、`video_model`、`request_timeout_s`。兼容模式地址必须为无用户名、无查询串的 HTTPS `.../compatible-mode/v1`；`request_timeout_s` 为 10–600。`api_key` 留空或省略表示保留现值，不能通过该接口清除。启用前必须已具备兼容模式地址和 API Key。成功后写 `AuditLog(action="media_mcp_config_update")`，当前 API 实例刷新媒体工具目录。

媒体 MCP 工具：`image.generate(prompt, reference_images?, size?, count?, prompt_extend?)` 同步返回临时图片地址；`video.create(prompt, first_frame, resolution?, duration?, watermark?)` 只提交 HappyHorse 图生视频异步任务并返回上游任务 ID；`video.status(upstream_task_id)` 查询状态，成功时含临时视频地址。本期不创建平台媒体 `Task`、不归档结果、不新增 WS 事件，也未实现上游取消。

#### `GET /api/mcp/metrics`

获取内部 MCP Host 的**调用度量与服务器熔断状态**（只读，进程内快照）。按 `tool_id` 记录调用计数与耗时，按 `server_id` 维护失败熔断：`INTERNAL`/`TIMEOUT`/`UPSTREAM` 连续失败 ≥ 阈值（默认 5）即 `open`，冷却期（默认 30s）后自动恢复 `closed`；熔断 open 期间 `tool_call` 以 `VALIDATION`（「服务器工具暂时不可用（熔断）」）快速拒绝，不进入执行器。

```json
{
  "tools": [
    { "tool_id": "platform.tasks.task.status", "total": 12, "success": 11, "failure": 1, "timeout": 0,
      "avg_latency_ms": 8, "last_latency_ms": 6, "last_error_code": null }
  ],
  "circuits": [
    { "server_id": "platform.tasks", "state": "open", "consecutive_failures": 5,
      "failure_threshold": 5, "cooldown_s": 30.0, "opened_at": 1756080000.0 }
  ],
  "summary": { "total_calls": 12, "total_failures": 1, "total_timeouts": 0, "open_servers": ["platform.tasks"] }
}
```

只读展示，不含任何请求参数、工具结果原文或凭据。仅当前 API 进程的 MCP Host 记录，不含原生工具，重启清空、多副本不合并。指标以准确 `tool_id` 关联，不借用同短名工具的计数；无记录不证明未接入智能体，缺计数不补零。熔断只显示读取时快照，页面不自行倒计时推断已恢复。任务创建（MCP `task.create` 与 REST `POST /api/tasks` 共用）受每用户活动任务配额 `max_active_tasks_per_user`（默认 5）约束，超限返回 `CONCURRENCY` 并写 `AuditLog(action="task_quota_rejected")`。

---

### 3.6.2 Agent 技能与 Prompt 编排（V2.79 受控）

平台只登记 `skill-testcase`（用例生成）；停用的基准评测、知识库评测和压测 Skill 已移除文件与目录项，旧 ID 不再允许读取、编辑或运行。知识库检索与历史任务/报告查询不受影响。技能文件统一存放于运行时 `skills/<skill_id>/SKILL.md`（容器默认 `/data/skills`）。文件头部必须恰为 `id`、`name`、`kind`、`version`、`enabled`、`summary` 六个字段，并以 `## 工作流` 开始正文。

目录阶段只读取固定上限的头部生成 Skill Hint。AgentLoop 主运行只有在本轮工具视野包含 `task.create` 时，才读取唯一用例生成 Skill 的完整正文与 revision，并作为不可变回合快照注入模型请求；子专家和不具备用例生成能力的专家不加载。咨询回合仍禁止建单或为任务参数无端澄清。legacy 显式回放继续按本轮规划选中的已登记 ID 加载，不生成已移除 Skill 的索引。技能缺失、禁用、包含疑似凭据/接管性措辞或规格不合法时 fail-closed，不回退硬编码工作流。

核心安全、权限、工具白名单、确认与任务状态机优先于 Skill；Skill 不新增工具、权限、后台任务类型或 WS 字段。管理员更新从下一回合生效，正在执行的回合不重读。`context_meter.breakdown.skill` 只统计实际注入本次模型请求的 Skill 段，未注入为 0，分项合计与输入估算保持一致。启动初始化只创建已登记技能；已有副本仅在完整内容指纹等于旧版未修改内置模板时升级，管理员定制内容原样保留。持久卷中遗留的停用文件不再枚举或加载，不在启动时删除用户文件。

管理端只有已登录管理员可使用下列 `/api/admin/*` 接口；每次写入均写 `AuditLog`，审计明细只记录技能 ID、修订指纹或字符数，绝不保存技能/提示词正文或凭据。会话沙箱中的 `read/write/edit` 只能作用于会话工作区，不能通过这些工具修改运行时 `skills/` 或 Prompt 配置。

#### `GET /api/admin/skills`

返回技能轻量目录，不返回工作流正文：

```json
{
  "items": [{"id":"skill-testcase","name":"用例生成","kind":"testcase","version":"2.0","enabled":true,"summary":"核实需求来源与测试分支，生成可执行、可审核的用例草稿"}]
}
```

#### `GET /api/admin/skills/{skill_id}`

管理员预览单个 `SKILL.md` 完整文本，返回 `{ "id", "content", "revision", "metadata" }`。未登记 ID（包括已移除 ID）或文件不存在返回 `NOT_FOUND`；头部或正文不符合上述统一规格返回 `VALIDATION`。

#### `PUT /api/admin/skills/{skill_id}`

body：`{ "content":"...", "expected_revision":"16位修订指纹" }`。服务端先验证 ID、文件存在、固定头部、`kind` 与平台任务类型、启用状态、正文及疑似凭据/接管性措辞，再以原子写入保存。启动升级、编辑和审计恢复共用写入互斥，在锁内重新读取并复查指纹，Linux Compose 多进程通过保留的旁路文件锁协同。`expected_revision` 不匹配返回 `CONCURRENCY`，前端必须重新预览后再提交，旧修订不能覆盖已保存的内容。写入不改变当前活动回合的 Skill 快照。

#### `GET /api/admin/agent-prompts/{profile_id}` / `PUT /api/admin/agent-prompts/{profile_id}`

每个 `usages` 包含 `agent` 的协议档均预留独立的 Prompt 管理入口。GET 返回只读 `base_prompt`（核心角色、安全、确认卡、长短任务和密钥保护）以及该协议档当前 `overlay`。PUT body 为 `{ "overlay":"..." }`，只可保存 12,000 字符以内、无疑似密钥字段的补充提示词；空字符串清除该协议档补充提示词。核心 `base_prompt` 不可写，运行时始终由 Harness 生成，且它优先于任何 `overlay`。不存在的协议档返回 `NOT_FOUND`，非 Agent 用途协议档返回 `VALIDATION`。

---

### 3.6.3 Agent Worker 目录（只读，V1.66）

`GET /api/agents`：返回混合引擎静态 Worker 目录（H0 `AgentRegistry` 投影）。所有已登录成员可读；目录仅描述同一 LangGraph 图内的工具视野与能力边界，**不代表模型正在调用**，不含 API Key、协议客户端或 LLM 实例；`model_profile_id` 只持有协议档 ID（`null` 表示沿用会话当前协议档）。注册表在启动期完成 `allowed_tools ⊆ ToolRegistry`、`skill_ids ⊆ SKILL_CATALOG` 校验，strict 模式下不通过则进程拒绝启动。

```json
{
  "agents": [
    {
      "agent_id": "worker.general",
      "display_name": "通用助手",
      "capabilities": ["general"],
      "allowed_tools": ["read", "web_search", "web_fetch", "task"],
      "skill_ids": [],
      "max_permission": "read",
      "budget": {},
      "model_profile_id": null,
      "description": "通用对话与只读探索：读文件、联网检索、会话任务看板"
    }
  ]
}
```

H1 阶段该目录仅用于诊断与联调观测；`discover` 收窄工具视野自 H3 起生效，`worker.sandbox`（`code` 权限）在 HITL 就绪前不得被生产路径选中。

---

### 3.7 数据集工作台

#### `GET /api/datasets` / `GET /api/datasets/{id}`

```json
{
  "id": "uuid",
  "name": "smoke-20",
  "version": 3,
  "status": "draft | active",
  "active_version_id": "uuid?",
  "folder_id": "uuid?",
  "row_count": 20,
  "pending_complete_count": 2,
  "metric": "contain",
  "column_schema": [{ "key": "difficulty", "name": "难度", "type": "string", "sort_order": 1 }],
  "created_by": "uuid?",
  "created_at": "..."
}
```

#### `POST /api/datasets`

```json
{ "name": "smoke-20", "metric": "contain" }
```

#### `GET /api/dataset-folders` / `POST /api/dataset-folders` / `PUT /api/dataset-folders/{id}` / `DELETE /api/dataset-folders/{id}`

数据集目录树是业务数据而非前端偏好。folder item：`id, name, parent_id?, sort_order, created_at`；删除非空目录返回 `VALIDATION`，前端必须先移动或删除其中数据集。

#### `PUT /api/datasets/{id}`

可改 `name`、`metric`、`folder_id`、`column_schema`。`column_schema` 为自定义列定义数组（每项 `key,name,type,required?,sort_order`），数据行扩展值保存到对应 key；已有报告不受影响，对比仍看任务快照。`name`、`metric`、`column_schema` 显式传 `null` 返回 400 `VALIDATION`；`folder_id: null` 仍表示移出目录，`column_schema: []` 仍表示清空扩展列。

#### `DELETE /api/datasets/{id}`

删除仅限没有 `active_version_id` 的草稿数据集；已发布数据集返回 `VALIDATION`，以保留版本、导入和历史任务的可追溯关系。

#### `GET /api/datasets/{id}/versions`

只读列出该数据集已发布的不可变版本，按 `version_no` 降序。不读取行正文。没有发布过的草稿返回空列表。

```json
{
  "items": [
    {"id": "uuid", "version_no": 2, "published_at": "...", "content_sha256": "hex", "current": true}
  ],
  "total": 1,
  "active_version_id": "uuid?"
}
```

#### `GET /api/datasets/{id}/versions/diff?left={version_id}&right={version_id}`

只读对比同一数据集的两个已发布版本。`left` 与 `right` 必须不同，且都属于该数据集；否则分别返回 `VALIDATION`、`NOT_FOUND`。

匹配顺序：内容指纹相同计为未改（空指纹不视为相同）；其余按归一化问句配对，参考答案与上下文都相同仍计未改，否则计修改；对不上的左侧为删除、右侧为新增。`counts` 是全量，`added` / `removed` / `changed` 最多各 50 条，超出时 `truncated=true`。本接口不修改 `active_version_id`，不提供回滚。

```json
{
  "left": {"id": "uuid", "version_no": 1, "current": false},
  "right": {"id": "uuid", "version_no": 2, "current": true},
  "counts": {"added": 1, "removed": 0, "changed": 1, "unchanged": 18},
  "added": [{"question": "新问题", "reference": "新答案"}],
  "removed": [],
  "changed": [{"question": "退款", "left_reference": "三日内", "right_reference": "五个工作日", "left_context": "", "right_context": ""}],
  "truncated": false
}
```

#### `POST /api/datasets/{id}/upload`  multipart `file`

JSONL 或 CSV UTF-8；列 `question,reference,context?`；≤50MB、≤2 万行。覆盖后 `version += 1`。上传与手工行保存共用数据集行锁；非法行可拒整文件 `VALIDATION`。已有 `active_version_id` 的数据集返回 `VALIDATION`，必须创建新的受控导入版本。

- 文件读取最多到 50MB + 1 字节即拒绝（声明大小已超限时不读取请求流）；与用例 Excel 导入、KB 文档/黄金 QA 上传共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」（资源存在性与发布状态校验先于获取闸门）。
- CSV 使用严格语法：未闭合引号、引号后非法字符、坏表头、数据列多于表头、单元格超过 131072 字符均整文件拒绝为 400 `VALIDATION`，错误文案不回显解析器原文或单元格内容；超过 20000 行在解析过程中提前拒绝。JSONL 保持 CR、CRLF、LF 换行兼容，单个非空行必须是 JSON 对象。

#### 公开基准目录、独立导入与发布（V1.55）

目录治理采用 **Q-A 方案 B+**：User 可登记本人来源、维护本人 release 草稿并提交复核；紧急封禁任一活跃成员可止损；批准、解除封禁、导入发布仅 Owner/Admin，并严格执行提报人/封禁人/导入发起人隔离，无合格复核人时失败关闭：

- `POST /api/dataset-catalog-entries`、`PUT /api/dataset-catalog-entries/{entry_id}`：登记或修改来源 draft。输入为 `name, upstream_owner, official_project_url, allowed_domains[], purpose?, evidence_refs?`；仅提报成员可改 draft。
- `POST /api/dataset-catalog-entries/{entry_id}/releases`、`PUT /api/dataset-catalog-releases/{release_id}`：登记固定 release draft。`manifest.artifacts[]` 的每项必须有无凭据 HTTPS `url` 和 SHA-256；`source_revision` 不得是 `main/master/latest`；同时提供 `license.status`、`allowed_splits`、`filter_schema:{version:1,fields:{...}}`、固定 `parser_id/parser_version`、`task_family` 和 `support_status`。标记为 `supported` 时，`parser_id` 必须已由 Worker 注册；`review_required` 与 `planned` 仍可登记待实现 parser，但不得批准为可导入。
- `POST /api/dataset-catalog-releases/{id}/submit-review`、`/approve`、`/block`、`/resolve-block`：请求体为 `{note?}`（解除封禁还含 `decision:"approved"|"blocked"`）。批准与解除封禁不能由提报者完成；解除封禁还不能由原封禁者完成。

`GET /api/dataset-catalog` **只**返回 `active` 来源下 `approved` release，绝不在请求时访问 Hugging Face、GitHub 或第三方站点。可选 query 为 `scenario,task_family,language,license_status,test_availability,support_status,q`。release 的 `metadata` 可提供 `scenarios,language,test_availability,estimated_rows`，其中 `scenarios` 与 `language` 可以省略，提供时必须是字符串列表（空列表允许），显式的 `null` 不被接受，否则登记或修订 release 时返回 400 `VALIDATION`；响应同时返回 `license_status`、风险标签、允许 split、固定 parser 及 manifest 哈希。登记或修订 release 的请求体含 NaN 或 Infinity 时返回 400 `VALIDATION`。

`POST /api/dataset-imports` 只接受已批准目录的 ID 与受限筛选，绝不接受任意 URL、Cookie、Header、Token、脚本或路径：

```json
{
  "catalog_entry_id": "uuid",
  "release_id": "uuid",
  "splits": ["test"],
  "filter_schema_version": 1,
  "filters": {"subject": "computer_network"},
  "target_name": "C-Eval-计算机网络-test",
  "folder_id": "uuid?"
}
```

也可用 `target_dataset_id` 指向已有容器，同时传 `target_name` 时名称必须一致。服务端在所有灰度模式下校验导入执行资格，仅 Owner/Admin 可以创建或重试，不具备资格时返回 403 `DENIED`，不创建数据集和作业。创建时复核 release、许可证、任务支持状态、split 和 filter schema，冻结来源、允许域名、parser 版本及筛选条件。

- 以 `manifest_hash + splits + filters + parser_version + dataset_id` 计算初始指纹。按名称提交时在全员范围精确匹配同名数据集，`folder_id` 不参与匹配。未找到相同请求时按名称创建新容器，指定已有 ID 时复用该容器。
- 创建成功返回 202。已有相同请求通常返回原作业的当前状态和 `reused=true`，包括已完成、拒绝和普通失败的作业。新作业返回 `reused=false`。同一目标上存在其他未完成导入时，新建、恢复或重试返回 409 `CONCURRENCY`。
- `failed` 且错误码为 `DENIED` 或 `NOT_FOUND` 的作业不能原地重试。原本可重试但发起账号或能力已失效时同样处理。有权限者可在批准的 release 上再次 `POST /api/dataset-imports`，按原条件和名称或 ID 在原数据集创建新作业。后继指纹由上一个作业 ID 和指纹派生，重发返回已有后继。原作业的发起人、指纹、清单、失败原因和尝试记录均保留。新作业以本次提交者为发起人，`dataset_import_create` 审计通过 `previous_import_id` 关联旧作业。旧作业已有后继时不可再次重试。

`DatasetImport` 独立于评测 `Task`，不写确认卡或报告。状态为 `queued | downloading | validating | parsing | review_ready | failed | rejected | published`。`GET /api/dataset-imports/{id}` 返回 `id,dataset_id,status,stage,attempt,max_attempts,manifest_hash,staging_revision?,summary,error?,creator_id,reviewer_id`。`POST /api/dataset-imports/{id}/retry` 仅允许仍有执行资格、未达尝试上限、尚无后继且错误码为 `UPSTREAM`、`TIMEOUT` 或 `INTERNAL` 的失败作业，保留原发起人。`review_ready` 作业须由发起人以外的复核人处理，包括 `POST /api/dataset-imports/{id}/reject` 与发布操作。无新增 WS 事件。

Worker 按 `FOR UPDATE SKIP LOCKED` 领取导入，写入独立 15 分钟 lease 与 attempt；过期 lease 在尝试上限内重新排队，超过上限以 `TIMEOUT` 收束。当前只支持受控 `jsonl-qa-v1` 和 `csv-qa-v1` parser；每个来源行或制品必须携带可验证 split，下载必须通过 HTTPS、冻结域名/重定向和私网地址检查，并校验单制品 50MB 上限与 SHA-256。

#### staging 行与不可变发布

`GET /api/datasets/{dataset_id}/rows?view=staging&import_id={import_id}` 在 `review_ready`（及只读的 `published/rejected`）状态返回 staging 行。每行都有稳定 `id`、`row_no`、三元组字段、`warnings`、`provenance` 和解析扩展列，响应包含 `staging_revision`。

`PUT /api/datasets/{dataset_id}/rows?view=staging&import_id={import_id}` 的请求体为 `{expected_staging_revision,rows:[{id,q?,r?,c?,...}]}`。仅非提报成员可保存；服务端锁定导入批次，校验 revision 与稳定行 ID，保存后重算行内容哈希并递增 revision；不允许按可变 `row_no` 直接发布。

`POST /api/datasets/{dataset_id}/publish-import` 的请求体为：

```json
{
  "import_id": "uuid",
  "expected_staging_revision": 3,
  "accepted_row_ids": ["stable-row-uuid"],
  "note": "复核通过"
}
```

发布者必须不同于导入提报者。服务端在一个事务中锁定 dataset/import，校验 revision 和选择行；选择行还必须具备非空 `question/reference`、冻结 split，且不得出现同 split 重复或跨 split 泄漏，之后才创建不可变 `DatasetVersion/DatasetVersionRow`，更新 `Dataset.active_version_id`、行数与状态为 `active`，并把 import 标记为 `published`。正式版本只能读取，已有 `active_version_id` 的数据集禁止手工上传、正式行编辑或直接删除；缺省 `GET rows?view=active` 读取 `DatasetVersionRow`。

#### `GET /api/datasets/{id}/rows?pending_complete=true`

```json
{
  "items": [
    { "row_no": 3, "question": "", "reference": "x", "context": null, "pending_complete": true, "source_case_id": "uuid" }
  ],
  "total": 2,
  "version": 3
}
```

`pending_complete=true` 的行 **不进评分分母**。
正式行读取（含 `pending_complete` 过滤）的响应均返回 `version`；前端只用与当前表格行一同读取的版本作为保存基线，数据集列表或元信息更新的版本不能替代该基线。

#### `PUT /api/datasets/{id}/rows?expected_version=<整数>`

批量保存正式表格行与自定义扩展列（如 `tags`、`difficulty`、`precondition` 等）。`expected_version` 必须为读取正式行时响应的 `version`；服务端持行锁比较，版本不一致返回 `CONCURRENCY` (409) 且不改动行。成功保存后版本递增，响应包含 `items,total,version`。`view=staging` 仍使用独立的 `expected_staging_revision`，不传此参数。

```json
{
  "rows": [
    { "row_no": 1, "q": "如何修改结算账户？", "r": "进入设置完成短信验证...", "c": "已绑定手机", "tags": "账户", "difficulty": "中等" }
  ]
}
```

#### `POST /api/datasets/ai-generate`

根据场景描述、种子样本扩写、PRD 文档提取或缺失字段补全，返回**未落库候选行**；前端允许人工删改后，必须再走 `PUT /api/datasets/{id}/rows` 保存。该接口不得暗中写入数据集版本。

```json
{
  "dataset_id": "uuid",
  "mode": "scene | seed | doc | fill_missing",
  "instruction": "生成跨境支付高频问答与边界风控问答",
  "source_text": "可选的 PRD / OpenAPI 文本",
  "seed": "可选的种子样本摘要",
  "rows": [],
  "max_count": 10,
  "model": "gpt-4.1",
  "temperature": 0.5
}
```

`fill_missing` 时 `dataset_id` 和待补全 `rows[]` 必填；其余模式至少提供 `instruction`、`source_text` 或 `seed` 之一。响应固定为：

```json
{
  "items": [
    { "row_no": 1, "q": "问题", "r": "标准答案", "c": "上下文", "tags": "支付", "difficulty": "中等" }
  ]
}
```

---

### 3.8 用例工作台

#### `GET /api/case-sets` / `GET /api/case-sets/{id}`

```json
{
  "id": "uuid",
  "task_id": "uuid",
  "status": "generated | confirmed | cancelled",
  "revision": 0,
  "generated_count": 40,
  "confirmed_count": 0,
  "folder_id": "uuid?",
  "column_schema": [{ "key": "owner", "name": "负责人", "type": "string", "sort_order": 1 }],
  "checks": [
    { "level": "error", "code": "no_core_positive", "message": "无核心正向用例" }
  ],
  "expires_at": "2026-09-24T12:00:00Z",
  "cases": [],
  "agent_generation_scope": { "source_truncated": true, "batches": [
    { "status": "completed", "candidate_count": 8 },
    { "status": "failed", "candidate_count": 0 }
  ] }
}
```

`agent_generation_scope` 仅在详情响应中投影，关联任务和集合必须双向匹配，任务必须为 `testcase`；批次数为 1–80、候选数为非负整数，其他不合法数据或历史缺失为 `null`。字段仅表示生成时的来源裁剪和各批整理前数量，不能证明业务覆盖。列表不附加该字段；`POST /api/case-sets/from-candidates` 的详情结构也包含此字段，固定为 `null`。

`checks` 给确认页红字。`expires_at` = 进入 `awaiting_case_confirm` + 72h。

`checks[].level` 语义：生成阶段（Worker / `ai-generate`）按**本次所选策略配比**判定，缺项为 `error`；编辑、导入或采纳候选后重算时拿不到生成配比，统一降级为 `warning`（提示而不阻断），避免用默认配比否定用户显式选择的策略。两种级别都不阻塞 `confirm`，确认只要求至少一条用例。

case item 包含：`id, strategy, priority, module, submodule, feature_point, name, precondition, steps, expected, test_type, mapped, pending_complete` 及自定义扩展列。页面与 Excel 的前八个业务字段按以下顺序展示，不新增或重命名 JSON 键：

| 展示名称 | JSON 键 | 含义 |
| --- | --- | --- |
| 模块 | `module` | 所属业务模块 |
| 子模块 | `submodule` | 模块内的具体功能 |
| 测试点描述 | `feature_point` | 待验证的需求规则 |
| 用例描述 | `name` | 本条用例的具体测试分支 |
| 前提条件 | `precondition` | 执行所需的账号、状态与测试数据 |
| 操作步骤 | `steps` | 保留换行的操作正文 |
| 预期结果 | `expected` | 可观察、可判定的结果正文 |
| 用例分类 | `priority` | 页面新建选项为 HX 核心、FHX 非核心、BJ 边界问题、BL 遍历、YC 异常 |

`strategy` 仍独立使用六策略，参与生成配比、自检和去重，放在详情/候选的高级信息与策略筛选中，不占主表业务列。已有 ZD 或早期 P0 等记录按原值显示与保存；历史分类只在当前记录的选择器中保留为禁用选项，不自动重分类。编号、测试类型、运行态与扩展列仍保留；已入库版本可查看完整八字段，但不可编辑。

#### `POST /api/case-sets`

创建新用例集。请求可含 `name, folder_id?, column_schema?`；`column_schema` 规则同数据集自定义列。

#### `GET /api/case-folders` / `POST /api/case-folders` / `PUT /api/case-folders/{id}` / `DELETE /api/case-folders/{id}`

用例目录树是业务数据而非前端偏好。folder item：`id, name, parent_id?, sort_order, created_at`；删除非空目录返回 `VALIDATION`。

#### `PUT /api/case-sets/{id}`

更新 `name`、`folder_id`、`column_schema`。整体替换 `column_schema` 时必须在 JSON body 中同时传读取时的整数 `expected_revision`；服务端在用例集行锁内比较，成功后递增并返回新 `revision`，冲突返回 `CONCURRENCY` (409)。仅重命名或移动目录无需修订号。已确认或已废弃的用例集不可修改。`name` 或 `column_schema` 显式传 `null` 返回 400 `VALIDATION`（清空扩展列请传空数组）；`folder_id: null` 仍表示移出目录。

#### `PUT /api/case-sets/{id}/cases`

批量保存当前用例集的完整表格快照与自定义列数据。必须传读取时的整数 `expected_revision`；可同时传 `column_schema`，行与列定义在同一事务保存。服务端持用例集行锁比较修订号，不匹配返回 `CONCURRENCY` (409)，不覆盖他人编辑。已有行必须保留服务端 `id`；新行省略 `id`，响应 `items` 返回服务端生成的 ID。未包含的原有行删除，`cases: []` 表示清空；确认或废弃后的用例集、超过确认期限或关联任务不再等待确认的用例集拒绝保存。保存后重算 `generated_count` 和 `checks`，响应包含 `items / total / checks / revision`。前端只有保存成功后才可继续确认或切换；保存期间的新编辑仍须保留未保存状态。

```json
{
  "expected_revision": 0,
  "column_schema": [{ "key": "owner", "name": "负责人", "type": "string", "sort_order": 1 }],
  "cases": [
    { "id": "c-001", "module": "登录", "submodule": "账号认证", "feature_point": "有效账号可登录", "name": "账密正确时登录", "precondition": "账号正常", "steps": "1. 打开登录页\n2. 输入正确账密并提交", "expected": "进入工作台并显示当前用户名称", "priority": "HX", "strategy": "正向" }
  ]
}
```

#### `POST /api/case-sets/{id}/confirm`

确认当前用例集版本入库，仅在用例域锁定为 `confirmed`；不写入评测数据集。必须传读取时的 `expected_revision`，冲突返回 `CONCURRENCY` (409)；任务状态由 `awaiting_case_confirm` 转换为 `succeeded`。

关联任务的 `case_source.text` 或来源文件里，若有带编号且标了 P0 的需求条目没有出现在任何用例的名称或功能点中，请求必须带 `p0_waiver_reason`（去空白后至少 4 个字，最长 500）。否则返回 `VALIDATION` (400)，`fields.p0_waiver_reason` 为表单提示，`fields.missing_p0` 为缺失编号（最多 8 个，用顿号连接）。没有生成来源的手工用例集不启用这道门禁。豁免原因写入用例集 `p0_waiver_reason`，并进入 `case_set_confirm` 审计明细。没有缺口时该字段可省略。

```json
{ "ok": true, "expected_revision": 0, "p0_waiver_reason": "本轮范围不含撤回，下个版本补用例" }
```

采纳率口径：`confirmed_count / generated_count`。

确认、废弃和 Worker 超时扫描按 `CaseSet → Task` 顺序锁定并复核状态；到达 `expires_at` 后不能确认。关联任务已取消或失败时不能把用例确认成成功。确认后的用例集保持不可编辑，AI 补全也不得绕过该状态检查。

V2.78 入库门禁：服务端重新读取实际用例，拒绝空名称、空步骤、空预期及显式「待澄清/待确认/待补全」的用例（草稿仍允许保留）。返回 `VALIDATION`，`fields.cases` 指出待补全行。已知关联任务策略配比时按该配比重算结构检查：规模足以容纳所选策略时检查缺项，反向与边界占比按用户配比并允许整数条数取整；手工用例没有配比时不套用默认六策略。结构错误返回 `fields.checks`。P0 豁免仅豁免需求编号缺口，不能绕过这些门禁。V2.88 的质量 warning（矛盾、近似重复、臆造前提、分支缺口）会随自检重算并显示在确认页，但 `level=warning` 不进入上述错误列表，不能单独阻断确认。

AI 评审仍是可选操作；一旦存在评审记录，确认须有当前整数 `revision` 的 `verdict=pass` 且有效数值 `80<=score<=100`，并且显式整数 `case_count` 与实际用例总数一致（缺失、布尔值、字符串或只评审部分用例须重评）。失败或过期评审返回 `VALIDATION`、`fields.ai_review`，须修改后重评。`checks` 中 `kind=ai_review` 增量 `revision`（评审所针对的用例修订号）；保存、导入或修改列定义后保留该记录并视为过期，存在评审历史时清空 `checks` 也不能绕过门禁。旧评审无修订号时须重评。异步评审在入队和完成时复核修订号，期间发生编辑则作业以 `CONCURRENCY` 失败，不把旧结果写为新版本评审。

V2.82 评审输入补全：Worker 投影八业务字段、独立 `strategy`、`test_type` 与真实 `extras`，不复制身份、归属或运行态。功能点/前置/步骤/预期仍分别保留至 1000/2000/4000/4000 字符；子模块和测试类型各 1000、分类 100、扩展业务字段 JSON 总计 4000 字符，超限明确标注。覆盖问题要求引用需求编号或原文短句；需求未定义的阈值、锁定、精确文案及 trim 规则只作为待澄清建议，不当作明确需求缺陷扣分。前置数据与不同子模块、角色、输入及扩展业务分支均参与判断。评审输出解析、最多 80 条的既有评审输入上限、分数收敛与入库门槛不变，不能把提示词改进当作真实模型质量保证。

页面评审只针对已保存版本：未保存、加载/保存/确认中或没有有效修订时不发起请求；解除阻塞后由用户手动开始，不自动产生模型费用。成功响应仅在当前目标/请求代数仍有效时展示并同步审核提示；关闭、切换目标与卸载使旧成功、错误和收尾失效，但不取消已经入队的作业。展示评审修订、当前修订及实际条数；缺失/过期修订、条数不一致或本地修改只显示历史结论，不冒充当前通过。缺失维度显示占位，不制造零分；后端真实门禁仍是唯一入库裁决。

#### `POST /api/case-sets/{id}/cancel`

JSON body 必须传读取时的整数 `expected_revision`，可附 `reason`。修订号冲突返回 `CONCURRENCY` (409)；成功后用例集与等待确认的关联任务同置 `cancelled`。

#### `POST /api/case-sets/{id}/map`

旧评测数据集映射已停用；任何请求均返回 `VALIDATION`，不写入基准数据集或黄金 QA。历史映射行只读保留。

#### 用例生成记录（V2.81）

`GET /api/case-sets/generation-records?kind=&status=&q=&offset=&limit=` 是只读聚合入口：读取 `tasks.kind=testcase` 的全员可见记录，以及 `case_ai_jobs.user_id=当前成员` 的生成、对比、评审作业，按 `created_at DESC, source, id` 稳定排序、在服务端统一分页，不在浏览器拼接两页数据。默认 `limit=50`，上限 100；`offset>=0`；`kind` 为 `generate/compare/review`；`status` 为现有六态；`q` 最长 100 字，匹配 ID、创建者账号或关联用例集名称。非法参数统一 `VALIDATION`。

响应 `{items,total}`。item 字段：`id,source,kind,status,created_at,started_at,finished_at,creator_id,creator_name,case_set_id,case_set_name,case_set_status,progress,error,can_cancel,can_retry,has_result`。`source` 为 `task/case_ai`；智能体或 REST 建立的 testcase 任务映射为 `kind=generate`。`progress` 仅承载真实的 `percent/done/total/message`，页面作业没有细分进度时为 null，不估算百分比。`error` 为安全的 `{code,message}` 或 null。列表不回传来源正文、候选正文、提示词、连接或凭据；缺失结果/关联集合为 null 或 false，不制造占位结果。用例集已软删除时不提供可用结果链接。`can_cancel` 对任务创建者本人或 Owner/Admin 的非终态 `tasks` 为 true；`can_retry` 仍只对创建者本人的终态任务为 true；页面 AI 作业的四态和现有数据库约束不变，不新增取消能力。

`GET /api/case-sets/ai-jobs/{job_id}` 仍仅属主可读（越权统一 NOT_FOUND），新增安全的 `request` 投影：仅 `source_text,source_truncated,strategy_weights,max_count,profile_ids,case_set_id,revision` 中实际存在的键；不回显其它载荷字段或凭据。成功作业仍通过 `result` 取回原候选/对比/评审结果，支持重新打开页面后人工恢复候选。来源只保留原来已裁剪到 20000 字的真实快照，截断提示继续保留。

`POST /api/case-sets/ai-jobs/{job_id}/retry` 仅属主可调用，要求旧作业为 `succeeded/failed`，创建新的 `202 {job_id,status:"queued"}`，不复活旧行，也不在 API 内等待模型。生成和对比按原来源快照、条数、策略重试，并复查参数与当前对比模型可用权限；缺少原来源、条数或策略快照时返回 `VALIDATION`，不静默套用默认值。评审通过既有评审入队逻辑复查存在且未删除的用例集，使用当前 revision，不复制旧评审修订。拒绝不产生新作业。前端必须二次确认；重试不自动采纳候选、不确认入库，也不自动切换模型或借用其它成员的凭据。

`POST /api/case-sets/from-candidates` 与 `PUT /api/case-sets/{id}/cases` 可选增加长度 1–64 的 `source_job_id`。仅接受本人已成功的 generate/compare 作业，和用例保存同一事务、持锁校验，失败不留下空草稿或结果关联。人工采纳保存成功后在该作业已有 result JSON 中记录 `saved_case_set_id`（最后一次成功采纳的集合），供记录定位；不改变任务状态机、候选内容、现有来源/质量/修订门禁或评审证据。可选 `save_intent_id` 与回执规则见 V2.98；旧客户端省略该字段时行为不变。

前端 `/tasks` 跳转 `/cases?view=records`，旧 `id/task_id` 映射为 `record_task_id`，直接读取当前分页以外的任务详情；不复用用例集定位的 `task_id` 参数，不清空已有工作台。`/api/tasks` 列表/详情/取消/重跑、停用类型历史任务和历史报告接口保留。成功作业仅表示处理完成，不等于评审通过或已确认入库。

#### `POST /api/case-sets/ai-generate`

根据 PRD / OpenAPI / Excel 文档，按用户指定的六大策略整数百分比智能生成候选用例；未指定时使用正向 40% / 反向 25% / 边界 15% / 等价类 10% / 状态迁移 5% / 场景 5% 的默认配比。

接口返回 `202 {job_id, status:"queued"}`。下面的 `items/checks/dropped` 示例是 `GET /api/case-sets/ai-jobs/{job_id}` 在 `succeeded` 时的 `result`，字段含义不变。

```json
{
  "source_doc_id": "可选，已上传文件 ID",
  "source_text": "可选，PRD / OpenAPI 原文；与 source_doc_id 至少填一项",
  "strategy_weights": { "positive": 40, "negative": 25, "boundary": 15, "equivalence": 10, "state": 5, "scenario": 5 },
  "max_count": 45
}
```

该接口只返回候选，不创建用例集：

- `source_doc_id` 仅接受当前成员上传的文件；越权或不存在统一 `UNAUTHORIZED`。任务创建、重跑与 Worker 消费执行相同来源授权检查。
- 文本、DOCX、带文字层 PDF、XLSX 按上传时的 `filename / kind` 共享解析，存储文件的 UUID 路径不用于判断格式。损坏、加密、纯扫描或不支持的旧 DOC/XLS 返回安全的 `VALIDATION`；不把二进制当 UTF-8 正文，不新增 OCR。
- 需求解析上限：输入 32 MiB、ZIP 展开 32 MiB/2000 条目、正文 100 万字符、Excel 累计 10 万行/1024 列、PDF 500 页。DOCX 保留段落及表格行，Excel 读取全部工作表及第 80 行之后的正文；解析器兼容 XLSM 但不执行宏。Office XML 拒绝 DTD/ENTITY，PDF 禁用外部解码命令。超限明确失败，不把局部提取伪装全文，公开错误不包含磁盘路径或解析器异常原文。这是需求解析限额，不是通用上传接口的文件限额。
- `strategy_weights` 只接受六类已知策略的整数百分比（0–100，合计 100，未提供的键视为 0）；未传时使用默认配比。提示词与结果整理使用同一份配比。总数未超上限时保留所选策略的不同测试分支，不因单策略超过软配额丢弃；超总数上限时才按配比选取并计入裁剪统计。
- `max_count` 为 1–80 的整数；超出上限返回 `VALIDATION`，不静默截成 80。未传时默认 45。规模只由该字段决定，不再接受不生效的 `complexity`。
- 模型不能指定用例 `id / case_set_id / mapped / pending_complete` 等服务端身份或状态；这些字段不会作为模型扩展列透传。
- 来源正文超过 20000 字符时**只使用前 20000 字符**，并返回 `source_truncated=true`；调用方必须提示用户拆分需求，不得当作完整覆盖。
- 新生成提示中的 `priority` 为用例分类，仅列 HX/FHX/BJ/BL/YC，不把分类当成测试策略。模型输出的 `strategy` / `priority` 别名（如 `positive`、`P0`）沿用既有归一规则，历史 ZD 解析兼容保留；仍无法识别的策略按「不符合所选配比」裁剪，并计入 `dropped.dropped_unknown_strategy`。
- 分批生成（V2.73；V2.103 调整分配）：按需求小节与条数拆成每批不超过 15 条，最多 3 批并发（对比时每侧 1 路），单批超时 180 秒，整单墙钟时限 270 秒（前端等待 290 秒）。Worker `testcase` 任务使用同一份分批计划，整单时限 300 秒。计划目标总数严格等于 `max_count`（内部封顶 80），按小节均分（余数分给靠前的小节），每节至少 1 条；小节数多于目标条数时按原顺序合并相邻小节为恰好 `max_count` 组，合并组不约束 `module`。只有 `max_count ≥ 6 × 小节数` 时每节目标才不少于 6 条。无标题需求的子批次各负责一部分需求条目，按长度切出的「第 N 段」不再被当作 `module` 强加给模型。
- Worker 在执行页面 AI `generate`/`review` 作业或 `testcase` 任务前复查发起账号仍存在且未停用；缺失或停用以 `NOT_FOUND` 失败且不调用模型（页面作业文案「发起账号不可用，作业未执行」，用例任务文案「任务发起账号不可用，任务未执行」；用例任务发起账号行已不存在时不写失败通知）。`compare` 作业仍按其既有校验顺序与文案处理。
- 输出预算按**每批**条数计算：`min(16384, max(8192, 2048 + 420 × 本批条数))`，15 条一批约 8.3K，不再出现 45/80 条单批顶到 16384、只够约 34 条的情况。
- 上游终止原因 `length`（OpenAI）/ `max_tokens`（Anthropic）被识别为**截断**：该批先抬预算重试一次（剩余时间不足 30 秒时不重试）；仍截断时保留截断输出里已完整的用例对象，没有完整对象才记为该批 `BUDGET_EXCEEDED`。
- 部分批次失败（超时、截断、上游错误）时，成功批次照常返回，`checks` 追加 `{level:"warning", code:"partial_generation"}` 说明成功批次数与失败原因。全部批次失败才整单失败，错误码按真实原因：全部超时为 `TIMEOUT`，全部截断为 `BUDGET_EXCEEDED`，配置问题为 `VALIDATION`，其余为 `UPSTREAM`（文案带各批错误码）。
- 新生成结果及成功对比侧可附 `generation_scope`；旧作业无此字段时不推断已覆盖。`batches[]` 的 `id/title/status/candidate_count` 对应实际计划顺序，`status` 为 `completed/partial/failed/not_run`；条数为该批解析后、全局去重和配额整理前的数量。未完整处理的批次带 `source_text`（实际关注条目可回查到的原文，否则为所属小节）；不回传模型异常原文或连接信息。`requirements[]` 的 `id/title/evidence/candidate_count` 只给出已读取正文内识别出的最多 80 个原文条目及**整理后**候选的词面/编号关联数，`requirements_truncated` 表示条目索引超限。没有命中不等于业务漏测，有命中不等于分支覆盖或测试通过。`source_truncated` 独立表示未读来源区间，范围明细不会把裁剪尾部当成本次已读取。
- 补生成使用同一个 `POST /api/case-sets/ai-generate`，`source_text` 只包含显式选择/粘贴的片段或已确认基线条目内容。仍适用来源、策略与条数校验。作业只返回可人工审核的候选，不修改原候选、需求关联、修订或入库规则；混合候选保存时原 `source_job_id` 仍只用于记录导航，不作为逐条来源或覆盖证据。

```json
{
  "items": [
    { "strategy": "正向", "priority": "HX", "module": "收银台", "name": "余额支付成功", "expected": "订单核销成功", "precondition": "账户余额充足", "test_type": "核心业务", "pending_complete": false }
  ],
  "checks": [
    { "level": "error", "code": "missing_constraint_negative", "message": "自检未通过：缺少反向（约束/异常）策略用例" }
  ],
  "source_truncated": false,
  "dropped": {
    "dropped_unknown_strategy": 0, "dropped_over_quota": 3, "dropped_duplicate": 2,
    "dropped_missing_name": 0, "dropped_non_object": 0
  }
}
```

- `checks`：按**本次请求的策略配比**计算的自检结果，只检查权重 > 0 的策略（只选正向时不会报「缺少反向」）。
- `source_truncated`：来源是否被截断到 20000 字符。
- `pending_complete`：候选缺 `expected` 或 `steps` 时为 `true`，供审核页与脚本一致识别待补全项。
- 生成提示要求 `steps` 至少两行并使用「1. / 2.」编号，`expected` 写出可核对的提示、跳转、状态、状态码、金额或次数；需求中的编号规则与「必填 / 不可 / 不得 / 必须 / 校验」约束会逐条列入提示，`feature_point` 保留规则原词。服务端会把分号拼在一行的多个操作整理成编号步骤。
- `dropped`：整理统计，用于向用户解释「模型给了 N 条、实际保留 M 条」。`dropped_duplicate` 仅计全部业务字段完全相同的条目（包括名称与业务扩展列，不归一大小写或内部空白；忽略服务端保留身份/状态字段）。仅名称或同一 FR 功能点相似不足以删除。不同角色、状态、输入、预期或策略的分支保留；去重在总数裁剪之前执行。`dropped_missing_name` / `dropped_non_object` 为缺用例名称、非对象条目被丢弃的条数。

#### `POST /api/case-sets/compare-source`

同需求双模型对比的只读准备接口。请求 `{source_text?, source_doc_id?}` 至少提供一项，文档归属、安全解析及 20000 字符裁剪与 `ai-generate` 一致；不调用模型、不新建基线或作业。响应 `{source_text, source_sha256, source_truncated, requirements, requirements_truncated}`。`requirements` 最多 80 条原文候选，每条为 `{id, title, evidence, start, end}`，`start/end` 是返回正文内的 Unicode 码点偏移（与 Python 字符串切片一致，不是浏览器 UTF-16 索引），`evidence === source_text[start:end]`。只抽取原文已有编号规则或明确列表/约束，不补写规则；未提取到条目时用户可选取正文片段手工添加。超出候选上限时 `requirements_truncated=true`，不得声称完整需求覆盖。候选必须经人工选择确认后才作为本轮覆盖检查分母。

#### `POST /api/case-sets/ai-compare`

同一需求、同一策略配比与条数上限，并行交给两个已启用 `agent` 用途的协议档生成候选，并返回本轮结构对比。不创建用例集，不写入任务。

```json
{
  "source_text": "登录需要验证码",
  "profile_ids": ["协议档 A", "协议档 B"],
  "strategy_weights": { "positive": 100 },
  "max_count": 10
}
```

- 来源、配比、`max_count` 与 `ai-generate` 相同。`profile_ids` 恰好两个、互不相同，且都存在并启用 `agent` 用途；缺失返回 `NOT_FOUND`，用途不对返回 `VALIDATION`。
- 两侧同时调用。单侧超时、上游失败或解析失败记在该侧 `runs[].error`，HTTP 仍为 200，以便看到另一侧结果。两侧都失败时 `comparison.winner` 为 `null`。
- 响应不回显 API Key。`runs[]` 含 `profile_id`、`profile_name`、`model`、`ok`、`error`、`elapsed_ms`、`items`、`checks`、`dropped`、`usage`。`items` 与单次生成一样带 `pending_complete`。
- `comparison.scores` 是本轮结构分：字段完整度 0.35、步骤可执行且预期可观察 0.35、策略配比贴合 0.20、自检通过 0.10。分差小于 1 为 `tie`。这不是模型长期排名。
- `shared_points` / `only_a` / `only_b` 按功能点词面重合划分，各最多 8 条。

V2.83 增量（旧请求/结果继续兼容）：

- 可选 `source_sha256` 必须等于本次实际使用正文的 SHA-256，否则 `CONCURRENCY`，防止来源准备与生成之间漂移。可选 `confirmed_requirements` 最多 80 条，每条 `{id, title, evidence, start, end}`，ID 唯一；标题最多 300 字、证据最多 2000 字，所有证据合计不超过 20000 字，证据偏移须严格匹配本次正文。标题为用户确认的摘要，不冒充原文；原文证据永远独立保留。两侧在相同生成提示中获得同一份已确认规则 ID/原文索引，不加载或冒充 Agent 运行时 Skill。
- `snapshot` 记录实际 `source_text/source_sha256/source_truncated/confirmed_requirements/strategy_weights/max_count/prompt_version`，不含连接地址、密钥或模型私有配置。队列沿用 `case_ai_jobs.kind=compare`，历史详情与重试保留来源及确认条目；重试复查当前协议档权限，不自动换模型。历史请求仅投影固定字段，非法、重复编号或证据累计超限的条目直接剔除，不截短证据伪装完整区间；历史投影不证明原清单完整。
- `runs[].generation_config` 记录本轮生成提示版本、固定温度、分批条数/预算策略与实际思考模板/档位（不支持时明确未知），不声称不同协议的同名思考档位计算量相同。`usage_available` 标识供应商是否提供完整用量；缺失或失败时界面显示未知，不用零充当实测。
- `comparison.alignment_rows` 为两侧全部候选的一对一展示建议，使用 `a_index/b_index` 引用原始候选。`kind=exact/possible/a_unmatched/b_unmatched` 只表示相同业务内容、可能对应或尚未找到对应；相似名称不合并用例，不将条件/策略/输入不同的分支自动当作相同。可能对应要求模块、子模块、前提、步骤、策略、分类、测试类型及真实扩展字段一致，再检查测试点词面；业务扩展中的角色/输入不因未知列名被忽略。`expected_diff` 只是预期文字不同，是否业务冲突须查原文并人工判定。
- `comparison.requirement_links` 对每个已确认条目返回两侧候选索引与匹配依据。编号/词面命中均为待人工核对的关联，不自动生成覆盖率或“双方都漏测”的事实结论。页面允许逐条确认两侧覆盖/未覆盖/待判断，并显示明确的人工确认口径；这些判断只属于本次浏览器工作台，不作为入库证据。
- `comparison.quality_findings` 逐条给出字段缺口、步骤结构和模糊预期等确定性检查提示（含侧别、索引、字段、原值和说明），不是 AI 业务裁判。需求外规则或规则冲突只提示人工核对；结构分不作模型排行榜。保存后仍可使用现有 AI 评审，旧分数不能继承给合并稿。
- 逐条选取的两侧候选仍经既有 `POST /api/case-sets/from-candidates` 保存为新草稿（最多选 80 条以适配既有完整 AI 评审上限），使用原 `source_job_id` 关联最近采纳；关联仅作导航。保留八业务字段与真实扩展数据，不发送候选临时身份/选择状态，不自动确认入库；保存失败保留选择并允许重试。

前端审核候选后，可调用下述单次事务接口保存到新草稿；也可将候选追加到当前可编辑草稿并按原有修订号保存。保存失败保留待审核候选，不得显示“创建成功”。

#### `POST /api/case-sets/ai-coverage`

需求覆盖自检：给定需求来源与已生成的候选清单，找出需求中**明确描述但没有任何候选覆盖**的功能点。仅作提示，不修改候选、不落库、不改变用例集状态。

独立请求而非并入生成流程：生成已占 280 秒预算，再叠加模型调用会突破反向代理读超时；这里只做一次轻量复审（超时 120 秒、`max_tokens=2048`）。

```json
{
  "source_text": "退款需在 3 个工作日内到账；超时未到账需自动补偿",
  "source_doc_id": "可选，已上传文件 ID",
  "cases": [
    { "name": "退款申请成功", "strategy": "正向", "module": "退款", "feature_point": "发起退款" }
  ]
}
```

- 来源规则与 `ai-generate` 一致：`source_text` / `source_doc_id` 至少一项，越权或不存在统一 `UNAUTHORIZED`；来源超 20000 字符时只取前 20000 字并返回 `source_truncated=true`。
- `cases` 为 1–80 条，只取 `name`（必填）、`strategy`、`module`、`feature_point` 四个字段，避免因无关字段缺失被拒。
- 成功响应：
```json
{
  "uncovered": [
    { "requirement": "超时未到账需自动补偿", "reason": "候选均为正向退款流程，无补偿校验" }
  ],
  "notes": "退款主流程覆盖较完整",
  "source_truncated": false,
  "case_count": 1
}
```
- `uncovered` 最多返回 20 条，`requirement` ≤80 字、`reason`/`notes` ≤300 字，超出截断；`uncovered` 为空表示未发现明显缺失。
- 模型输出不可解析返回 `UPSTREAM`（不返回空数组伪装成“无缺失”）。
- 该结果**不写入** `case_sets.checks`，也不参与 `confirm` 校验；它回答的是「需求是否被覆盖」，与 `checks` 的「策略结构是否合理」互补。

#### `POST /api/case-sets/from-candidates`

将人工选中并可编辑过的候选一次性保存为待确认用例集，登录后可用。请求为 `{ "name": "登录功能用例", "folder_id": null, "cases": [CaseIn] }`；`name` 长度 1–100，`cases` 须有 1–80 条，每行沿用 `PUT /api/case-sets/{id}/cases` 的 `CaseIn` 字段。客户端传入的用例 `id` 不作为新行身份。成功返回 `201 CaseSetDetailOut`，含真实用例 `id`、`status=generated`、`revision=1`、`generated_count` 与服务端 `checks`。创建用例集、用例行、自检与审计在同一事务中完成；校验或写入失败不会留下空草稿。仍须人工审核并调用 `POST /api/case-sets/{id}/confirm` 才能入库；空用例集不能确认。

#### `POST /api/case-sets/{id}/ai-fill`

行级 AI 补全（原型用例工作台「AI 补全断言 / 补全属性」的落地路径补全，非新产品）。对用例集中**已存在**的用例行补全缺失字段（`expected` 断言、`precondition`、`test_type` 及已声明的自定义扩展列），返回**未落库候选值**；前端人工确认后必须再走 `PUT /api/case-sets/{id}/cases` 保存。已确认（`confirmed`）的用例集拒绝补全，返回 `VALIDATION`。

```json
{
  "case_ids": ["c-001", "c-002"],
  "instruction": "可选，补全侧重点说明",
  "fields": ["expected", "precondition"]
}
```

`case_ids` 必填且必须全部属于该用例集，否则 `VALIDATION`；`fields` 缺省时补全所有缺失字段。响应固定为：

```json
{
  "items": [
    { "id": "c-001", "expected": "进入工作台首页", "precondition": "账号已完成实名认证", "test_type": "核心业务" }
  ]
}
```

#### `GET /api/case-sets/import-template`

下载平台标准列 Excel 模板（`用例集` + `填写说明` 两个工作表）。前八列与页面业务字段同名同序，后附用例编号、策略、测试类型供兼容往返；长正文自动换行并冻结表头。响应文件流。登录后可用。

#### `POST /api/case-sets/import`

新建用例集并导入 Excel 的原子入口。`multipart/form-data` 字段为 `file`、`name`、可选 `folder_id`；文件格式、大小和用例数量限制与现有集导入相同。服务端先解析，再在同一事务中创建用例集、写入用例与审计；任一步失败均不留下空草稿。成功返回 HTTP 201，响应包含 `case_set_id` 以及现有导入结果字段 `ok,format,mode,imported_count,skipped_count,generated_count,checks,revision`。读取上限为 10MB + 1 字节（声明超限不读取请求流）；与其它上传接口共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」。

#### `POST /api/case-sets/{id}/import?mode=append|replace&expected_revision=<整数>`

`multipart/form-data`，字段名 `file`；query 参数 `expected_revision` 必填。服务端解析后持锁比较，冲突返回 `CONCURRENCY` (409) 且不修改用例。仅 `.xlsx` / `.xlsm`；`.xls` 返回 `VALIDATION` 提示另存。单文件 ≤10MB，有效用例 ≤2000 条。读取上限为 10MB + 1 字节（声明超限不读取请求流）；与其它上传接口共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」。已确认或已废弃的用例集拒绝导入。

`mode` 缺省 `append`：追加写入，Excel「用例编号」若属于本集则更新该行，否则插入；`replace` 先清空本集全部用例再写入。

同批重复编号复用本集同一行，以最后一条内容为准；若编号属于其他用例集，本批只新建一个本集副本，保留其他集合原文。`imported_count` 统计处理的有效输入行数，`generated_count` 为去重后本集实际总条数。

表头识别（列顺序不限，可出现在前 20 行）：

1. **platform**：平台导出列（前八列为模块、子模块、测试点描述、用例描述、前提条件、操作步骤、预期结果、用例分类，后附编号、策略、测试类型及运行态）
2. **standard**：testcase-tools 标准列（用例编号、所属模块、用例标题、优先级、用例类型、前置条件、测试步骤、预期结果）
3. **simple**：简化列（模块、名称、步骤、预期）；缺策略默认「正向」，缺分类默认 FHX

只有八业务列、没有策略列的文件也可导入；格式标签沿用现有检测规则，命中名称/步骤/分类时为 `standard`，不影响字段解析。旧表头「功能点 / 用例名称 / 前置条件 / 优先级」及英文键继续识别；旧「测试点」仍映射 `name`，新「测试点描述」才映射 `feature_point`，避免改变旧文件语义。分类与策略的历史别名归一规则不变，ZD 可导入并保留。

无用例名称的数据行计入 `skipped_count`。「已映射」「待补全」列忽略。未识别的额外列写入扩展字段并并入 `column_schema`。

V2.82 安全解析：上传 10 MiB 与 2000 条有效用例限制不变；加载前复用共享 Office ZIP 预检，展开总大小不超过 32 MiB、条目不超过 2000，拒绝重复条目及任何 XML/关系文件的 DTD/ENTITY 声明（含 UTF-16/32）。只读、单遍读取实际工作表行，不信任声明尺寸；累计扫描最多 100000 行、每行最多 1024 列，空行/无名称行同样计入扫描预算。继续忽略「填写说明」、只导入第一张具有可识别表头的工作表，不自动合并后续表。损坏或超限统一 `VALIDATION`，不回显解析器原文；不执行宏或外部链接。

```json
{
  "ok": true,
  "format": "platform | standard | simple",
  "mode": "append | replace",
  "imported_count": 12,
  "skipped_count": 1,
  "generated_count": 13,
  "checks": [],
  "revision": 1
}
```

#### `GET /api/case-sets/{id}/export?fmt=xlsx|xmind`

`fmt` 必填。响应文件流。Excel 8+。xlsx 前八列与页面同序，后附用例编号、策略、测试类型、运行态及扩展列，可再导入做往返；步骤与预期按原换行导出，不因页面四行预览而截断。

V2.82 所有字符串单元格显式保存为文字，包括以 `=` 开头的正文、扩展标题/值及 `#N/A` 等文字。不添加 apostrophe、不改原内容，避免公式执行或往返时被当成公式缓存/错误单元格；数字与扩展布尔值的类型保持原有行为。外来工作簿仍只读取已有公式缓存，不在服务端计算公式，无缓存值按既有空值规则处理。

---

### 3.9 知识库与黄金 QA 工作台

#### `GET /api/kb` / `POST /api/kb` / `GET /api/kb/{id}` / `PUT /api/kb/{id}` / `DELETE /api/kb/{id}`

```json
{
  "id": "uuid",
  "name": "default",
  "kind": "lightrag",
  "doc_count": 12,
  "is_core": false,
  "capabilities": { "projection": false, "rerank_compare": false },
  "owner_id": "uuid"
}
```

`kind`：`lightrag`（原生 query，支持切块）| `external_chat`（外部 RAG 服务本身挂在 profile，仅 `chat/completions`）。
`capabilities` 必含 `projection`、`rerank_compare` 两个布尔值；当前都为 `false`。V2.85 工作台不再显示未启用的原型区域，也不可画示例投影或重排结果；字段保留兼容，并不表示这些能力已交付。`PUT` `{ "is_core": true }` 标为核心库写审计。

#### `POST /api/kb/{id}/documents`  multipart `file`

上传文档建索引，仅用于 `lightrag` 库；外部 Chat 库返回 `VALIDATION`。单文件 ≤20MiB（读取最多 20MiB + 1 字节，声明超限不读取请求流）；与数据集/用例导入、黄金 QA 上传共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」（读取、落盘与正文提取期间持有名额，送入 LightRAG 异步索引前释放）；按原文件名复用共享安全解析，支持 UTF-8/GBK 文本（TXT/MD/HTML/JSON/YAML/CSV/JSONL）、DOCX、文字层 PDF、XLSX/XLSM。保留 DOCX 表格与 Excel 全部工作表；不执行宏、外部命令或 OCR，遵守共享解析器的 ZIP/XML、页数、行列及 100 万字符限制。损坏/超限/无文字层等解析失败保留原文件和 `failed` 记录，不把二进制解码结果送入模型。

后端生成 `doc_id` UUID，并以 `{kb_id}__{doc_id}__{filename}` 作为 LightRAG 文档来源标识（LightRAG 只保留 basename，故用前缀承载 ID），由引擎异步执行分块、向量化与图谱抽取。响应 `{ "doc_id", "filename", "status": "indexing" | "failed", "failure_reason": null | "安全失败说明" }`：

- `indexing`：适配服务已受理，实际状态由 `GET /api/kb/{id}/documents` 回读 LightRAG 后收敛；
- `failed`：正文无法提取（二进制/解码失败），或 LightRAG 未配置/拒绝受理。**不得**把未建索引的文档标为 `indexed`。
- `failure_reason` 仅本次上传可提供安全失败原因，不含解析器/引擎原文、路径或凭据；没有持久化错误字段，列表为 null，前端不能把本次原因推断为其他文档的历史原因。

#### `GET /api/kb/{id}/documents`

返回当前知识库文档及索引状态：`{ "items": [{ "doc_id", "filename", "size", "status" }] }`。`status` 为 `indexing | indexed | failed`；列表不内嵌文本或切块。

列表会向 LightRAG 回读仍处于 `indexing` 的文档并落库收敛：`pending/processing → indexing`、`processed → indexed`、`failed → failed`。引擎不可用或回读失败时保留库内原状态，不猜测结果；若引擎侧的 `pending/processing` 记录已无对应在建任务（进程重启或崩溃残留），该文档按 `failed` 返回，由用户重新上传，避免永久 `indexing`。引擎完全无该 `doc_id` 记录且当前进程没有对应任务时同样按 `failed` 返回，覆盖两种真实情况：内容哈希重复（LightRAG 会把重复正文合并到原文档、不为新 ID 建记录）与索引中途进程中断。回读结果有 3 秒进程内缓存，用于抵消轮询造成的重复查询。

#### `GET /api/kb/{id}/documents/{doc_id}/chunks?chunk_size=512&overlap=64`

返回服务端按请求参数生成的切块预览，供原型的切块流使用：

```json
{ "items": [{ "chunk_id": "uuid#c01", "tokens": 486, "text": "..." }] }
```

该接口只读；调整 `chunk_size` / `overlap` 不得在浏览器用样本文本伪造预览。这是按字符滑窗生成的**正文预览**，最多 200 段，`tokens` 为字符数粗估，不是引擎向量索引的切块或真实 Token；预览 ID 不应与 LightRAG 召回 ID 强行对应，参数不修改索引。

#### `DELETE /api/kb/{id}/documents/{doc_id}`

删除指定文档及其向量切块与图谱索引。实现顺序为「先删引擎、再删库内记录」：LightRAG 已配置但删除失败时返回 `UPSTREAM`(502) 并保持记录存在，避免出现「库里已删、向量库仍召回」的脏数据；引擎未配置时无索引可删，直接完成。对 `indexing` / `failed` 的文档（引擎里可能从未落库）不强制引擎删除成功，否则引擎不可用时用户将无法清理未建成的文档；`DELETE /api/kb/{id}` 同理，按索引状态分组处理。

#### `POST /api/kb/{id}/query`

执行 LightRAG 原生 4 模式检索测试（Playground），返回 Top-K 切块与评测指标。平台只做召回、不生成答案（`only_need_context`），因此不产生额外答案生成费用。`similarity` 由适配服务用与索引一致的 embedding 模型补算（query↔chunk 余弦，0–1），补算失败时为 `null`，前端显示占位符而不伪造 0；分数只用于展示，不改变引擎返回顺序。服务端还会做两件事：同一文档在 Top-K 中默认最多占 3 席（避免长文档的相邻切块挤满结果、让其它文档永远进不了 Top-K），以及按库过滤后不足 K 条时扩大候选窗口重取一次。V1.0 不返回实验性的投影或 rerank 比对结果。

```json
{
  "query": "退款多久到账？",
  "mode": "hybrid | local | global | naive",
  "k": 5
}
```

响应：

```json
{
  "items": [
    { "chunk_id": "d-01#c03", "doc_id": "d-01", "doc_name": "product-manual.pdf", "similarity": null, "text": "...", "hit": true }
  ],
  "engine": "lightrag",
  "degraded": false,
  "evaluation": {
    "match": "exact", "gold_qa_id": "qa-id", "gold_qa_name": "退款问答", "gold_qa_version": 1,
    "question": "退款多久到账？", "expected_doc_ids": ["d-01"], "reference": "1-3 个工作日"
  },
  "metrics": { "hit_rate": 1, "mrr": 1, "recall": 1, "contain": 1 }
}
```

`query` 在服务端去除首尾空白，纯空白返回 `VALIDATION`；`mode` 与 `k` 的已有范围不变。`engine` 为实际执行来源 `lightrag | local | external_chat`，`degraded` 仅本地关键词兜底为 true。服务未配置/不可达/5xx/超时才回退本地；上游 4xx 或畸形响应（包括 2xx 的 JSON null 根）返回 `UPSTREAM`，不能用兜底掩盖授权/请求错误。引擎可用但召回为空仍记 `lightrag`。相似度仅接受有限的 0–1 数值（缺失/非法为 null）；本地的分数是词元命中比例，不是向量相似度。

`doc_id` 为实际来源文档标识；外部上下文没有标识时为 null，不根据 `chunk_id` 在浏览器猜造本地文档。`evaluation.match` 为 `none | exact | contains | ambiguous`：先精确、后包含匹配当前库问答；同一优先级存在不同参考答案/期望文档时为 ambiguous，不任意挑一条评分。匹配结果包含具体集合、版本、问题、参考与期望文档，便于人工核验，包含匹配不等于语义一致。没有有效期望文档时 hit_rate/mrr/recall 为 null，没有有效参考时 contain 为 null；未匹配或歧义时全部为 null，真实零分仍为 0。这是单次检索的参考比较，不是模型、知识库或用例的质量评级。

`kind=external_chat` 不使用 `mode`，也不回退本地文档。服务端向该库绑定的 OpenAI Chat 协议档发送用户问题，默认 60 秒超时；与其它同步模型接口共用进程内并发名额（`max_inflight_model_calls`），名额耗尽返回 429 `RATE_LIMITED`「当前 AI 请求较多，请稍后再试」。响应体读取受墙钟总时限约束（慢速滴流到点返回 `TIMEOUT`），响应头/重定向阶段仍只受单次 socket 超时约束。响应的 `answer` 为模型正文（最长 8000 字）。`items` 为上游 `message.contexts` 中的上下文，缺少数组时用 `message.context` 字符串合成一条；每条 `text` 最长 4000 字，条数不超过 `k`。`similarity` 为 null。命中仅使用上游明确提供的 `doc_id` 对照黄金 QA 的 `expected_doc_ids`；没有来源时 `doc_id=null`、`doc_name=""`，仍正常返回正文，不能把排序标识、切块 hash 或合成的 `context/c01` 当作文档。明确提供的 `source` 名称保留展示，但名称不是文档命中证据。`contain` 在参考答案出现于答案或任一上下文时为 1。未绑定协议档、协议不是 `openai_chat`、地址不是 http/https 返回 `VALIDATION`。调用失败不回显上游正文，不借用其他档凭据。

#### `GET /api/kb/{id}/graph?limit=200`

返回当前知识库的实体关系子图（LightRAG 索引阶段抽取的实体与关系），**只读**。`limit` 1–2000，默认 200，为返回节点上限。本次仅更正既有 API/适配层共同常量的文档漂移，没有修改图谱数量上限或引擎布局算法；V2.47 版本记录的 500 为当时历史口径。

```json
{
  "kb_id": "uuid",
  "nodes": [
    { "id": "退款", "entity_type": "业务", "description": "退款业务对象", "degree": 3, "doc_ids": ["uuid"] }
  ],
  "edges": [
    { "source": "退款", "target": "到账", "description": "退款 1-3 个工作日到账", "weight": 1.0 }
  ],
  "truncated": false,
  "engine": "lightrag"
}
```

- **按库过滤**：单实例多库共享同一图谱，服务端按文档来源前缀 `{kb_id}__` 过滤实体与关系，前端只看到当前库的节点；
- **只读**：不提供实体/关系的编辑、合并、删除接口；
- `truncated=true` 表示节点数量超过 `limit`，前端须显式提示已截断；
- `nodes` / `edges` 为空数组表示该库尚未抽出实体（未索引完成或文档过短），**不得**用示例数据填充；
- **空库短路（V2.64）**：平台侧确认该库一篇文档都没有时直接返回 `200` + 空 `nodes` / `edges`，不调用引擎；引擎侧此时通常还没有该库的命名空间，若照常读取会把「还没上传文档」误报成 `UPSTREAM`(502)；
- `kind=external_chat` 的知识库返回 `VALIDATION`(400)；库内有文档但引擎不可用或读取失败返回 `UPSTREAM`(502)。

#### `POST /api/kb/{id}/gold-qa/ai-generate`

按当前知识库已入库文档摘录生成黄金 QA 候选，**不入库、不创建评测任务**。请求 `{ "max_count": 8 }`（1–20）。响应 `{ "items": [{ "question", "reference", "expected_doc_ids" }], "source_truncated": false }`。没有可抽取正文返回 `VALIDATION`；外部 Chat 库返回 `VALIDATION`；模型输出无法解析返回 `UPSTREAM`。确认后仍用 `POST /api/kb/{id}/gold-qa` 上传入库。单篇摘录最多 2000 字，合计最多 12000 字。模型输出的 `expected_doc_ids` 若不是数组或分号分隔字符串（如数字、布尔或对象），按空列表处理，不丢弃整条候选。

#### `GET /api/kb/{id}/gold-qa` / `POST /api/kb/{id}/gold-qa`

黄金 QA 上传与维护。文件 ≤20MiB（读取最多 20MiB + 1 字节，声明超限不读取请求流）、有效行 ≤10,000，超过限制直接 `VALIDATION`，不静默截断；UTF-8 编码和 JSONL 语法错误明确拒绝。与数据集/用例导入、KB 文档上传共用每 API 进程容量 1 的上传并发闸门，满额返回 429 `RATE_LIMITED`「当前上传较多，请稍后再试」（读取与解析期间持有名额，解析完成后释放）。列 `question, reference, expected_doc_ids[]?`；覆盖上传后 `version += 1`。无 expected_doc_ids 的样本不进 Hit Rate 评估分母。AI 候选确认后才保存，同名覆盖必须明确确认；不恢复停用的 RAG 评测任务。

---

### 3.10 任务

`POST /api/tasks` 当前只接受 `kind=testcase`；JSON 沿用确认卡 payload（§6）并可加 `session_id`。旧 benchmark、rag、stress kind 仅供历史查询，新建和重跑均返回 `VALIDATION`。

```json
{
  "session_id": "uuid",
  "kind": "testcase",
  "case_source": { "text": "登录需求说明" }
}
```

成功：

```json
{
  "id": "uuid",
  "status": "queued",
  "kind": "testcase",
  "parent_task_id": null
}
```

规则：

- 未通过字段校验 → 400 `VALIDATION`，**不入队**（与确认卡未 ack 同等）。  
- 会话存在待确认卡 → 409 `CONCURRENCY`，必须由确认卡作者确认或取消后再创建。
- 会话已有非终态任务 → 400 `VALIDATION`（占槽），前端应已禁用按钮。
- 平台 `max_running_tasks` 满 → **仍** `queued`（3.4），可附 `warning: "CONCURRENCY"` 字段（可选）。  
- `kind=testcase` 必须提供 `case_source.file_id` 或 `case_source.text`，二者恰有其一；来源文件须属于当前成员。
- 可选 `max_count` 为 1–80 的整数；可选 `strategy_weights` 使用 `positive/negative/boundary/equivalence/state/scenario` 六个键，各为 0–100 的整数且合计 100。确认卡和任务快照须保留所选参数，Worker 按快照生成；未传时使用 45 条及默认配比。Worker 消费 `testcase` 任务前复查发起账号仍存在且未停用；缺失或停用以 `NOT_FOUND` 失败（文案「任务发起账号不可用，任务未执行」）且不调用模型，发起账号行不存在时不写失败通知。
- 历史 benchmark、rag、stress 配置仍可在旧任务详情中只读查看，不再用于新建或重跑。

#### `GET /api/tasks?status=&kind=&offset=&limit=`

全员。item：`id, kind, status, progress, dataset_id, kb_id, parent_task_id, creator_id, creator_name?, created_at, report_id?`

`creator_name`：创建者账号名，由服务端按 `users` 表批量回填；详情接口同样返回。前端展示创建者时必须优先使用该字段，`creator_id` 仅用于权限比对，禁止直接展示裸用户 UUID。

`progress`：`{ percent?, done, total, message }`。详情接口的 `message` 见 V2.91：仅改写生成完成时的等待入库句，使其跟随用例集当前状态。

#### `GET /api/tasks/summary?from=&to=`

兼容保留的任务统计接口：24h 趋势、六态计数与可追溯诊断摘要。独立任务页已收敛为用例页的生成记录，不再为该统计单设工作台。`from/to` 均为 ISO 8601；未传时返回最近 24h。服务端从 `tasks/task_events` 聚合，前端不得自行合成趋势或“AI 诊断”。

```json
{
  "range": { "from": "2026-08-17T00:00:00Z", "to": "2026-08-18T00:00:00Z" },
  "status_counts": { "queued": 2, "running": 1, "succeeded": 8, "failed": 1, "cancelled": 0, "awaiting_case_confirm": 0 },
  "series": [{ "ts": "2026-08-18T09:00:00Z", "queued": 1, "running": 1, "succeeded": 2, "failed": 0 }],
  "diagnosis": [{ "code": "UPSTREAM_SPIKE", "message": "上游 5xx 在 10 分钟内升高", "task_ids": ["uuid"] }]
}
```

#### `GET /api/tasks/{id}`

详情 + `config` 快照（确认卡 JSON）+ `events`（`task_events` 时间线：`at, level, message`）。

#### `POST /api/tasks/{id}/cancel`

```json
{ "ok": true, "status": "cancelled" }
```

权限：任务创建者。
评测/RAG/用例：当前样本结束后停。  
压测：**立即**停发。  
前端 Dialog 文案必须按 kind 分流，接口本身一个。

#### `POST /api/tasks/{id}/rerun`

新任务拷 `config`，新 `id`，`queued`。不复活旧行。

#### `POST /api/tasks/{id}/approve-stress`  M4

压测已停用；该旧写入口统一返回 `VALIDATION`，不会批准或启动历史任务。

#### `GET /api/tasks/{id}/stress-series`  M4

`{id}` 为压测任务。

```json
{
  "task_id": "uuid",
  "points": [
    { "ts": "2026-11-20T08:01:00Z", "qps": 12.3, "rt_ms": 210, "error_rate": 0.01 }
  ]
}
```

仅供历史压测曲线只读展示。**禁止**把本数组塞进 WS `progress`。

---

### 3.11 报告中心

#### `GET /api/reports?kind=&task_id=&offset=&limit=`

获取评测报告列表（支持根据评测类型 kind 过滤）。

```json
{
  "items": [
    {
      "id": "r-bm-1",
      "title": "Benchmark 报告 · smoke-20 v3",
      "kind": "benchmark",
      "task_id": "e5f2b8",
      "child_stress_report_id": "r-st-1",
      "created_at": "2026-08-15T06:02:00Z"
    }
  ],
  "total": 1
}
```

#### `GET /api/reports/{id}`

登录 Cookie 或 `?share=` 未过期免登访问。  
`?fmt=md` → `text/markdown` 导出 Markdown 报表。

JSON 公共头：

```json
{
  "id": "uuid",
  "task_id": "uuid",
  "child_stress_report_id": "uuid?",
  "parent_report_id": "uuid?",
  "kind": "benchmark",
  "created_at": "...",
  "snapshot": { "dataset_version": 3, "metric": "contain", "profile_ids": [] },
  "baseline_id": null,
  "degraded": false
}
```

**benchmark** 另含：`scores[]`（每 profile 主指标、exact、rouge_l、fail_rate、latency、judge 得分及分维度 breakdown）、`judge_info`（裁判模型与评语归因）、`sample_items[]`。  
**rag** 另含：`hit_rate_at_k`、`mrr`、`recall_at_k`、`k`、`answer_contain`、`modes[]`、`hit_denominator_note`（无 expected_doc_ids 样本不进分母）、`degraded`（≥5pp 相对基线）。  
**stress** 另含：`qps` `rt` `error_rate` `ttft_ms?` `tpot_ms?` `tokens_per_s?` `sla_p99_ms?` `sla_met?`（未填 SLA 则不出现 `sla_met`）`knee?` `est_cost_usd`、`time_series[]`。

#### `GET /api/reports/{id}/samples?filter=all|diff|fail&offset=&limit=`

获取样本级逐题比对与 Bad Case 归因列表，含 `p1/p2` 模型预测内容、相似度切块、Judge 裁判评语与 Raw 请求/响应报文。

#### `POST /api/reports/{id}/share`

```json
{ "url": "https://.../reports/{id}?share=token", "expires_at": "..." }
```

新分享已停用，该写入口返回 `VALIDATION`。历史已签发且未失效的免登录分享链接继续按原鉴权规则只读访问。

#### `POST /api/reports/{id}/baseline`

基线修改已停用，该写入口返回 `VALIDATION`；旧报告中的基线标记仍可只读查看。下列旧响应及对比规则仅作历史契约留存。

```json
{ "frozen": true, "task_id": "uuid" }
```

Benchmark：同 dataset 版本 + 主指标才能对比 Δ 差值。  
RAG：同 kb + gold 版本。  
解冻 `{ "frozen": false }` 同样写审计。

---

### 3.12 设置与审计

#### `GET /api/admin/settings`

已登录成员可 GET；敏感密钥不回显。

```json
{
  "agent_profile_id": "uuid",
  "agent_reasoning": {
    "enabled": true,
    "effort": "medium"
  },
  "max_running_tasks": 3,
  "max_inflight_model_calls": 8,
  "default_max_usd": 5,
  "stress": {
    "host_whitelist": ["10.0.0.8"],
    "max_qps": 500,
    "max_duration_s": 1800,
    "price_per_1k_tokens": 0.002
  },
  "notify": {
    "wecom": false,
    "email": false,
    "webhook": false
  }
}
```

`agent_reasoning` 由 Agent 新回合读取。`enabled=true` 时请求模型生成 reasoning，并最多投影一条固定过程摘要到 `thought` 折叠卡；助手正文仍只走 `assistant_delta` / `assistant_message`。上游 reasoning 无论中文、英文或包装格式，均不得原样出站：它可能含未执行动作或错误中间判断，服务端统一下发短摘要到 `thought.stream=think` 与 `think_final`。`effort` 支持 `low`、`medium`、`high`、`xhigh`、`max`，具体可用值由上游模型决定；普通不支持推理控制的模型不会发送未知专用字段。Gemini 3.x 通过 OpenAI 兼容接口时，适配器发送 `extra_body.google.thinking_config.thinking_level` 与 `include_thoughts=true`，`xhigh/max` 映射为 Gemini 的 `high`；返回的 `reasoning_content`、`reasoning`、`thought` 或 `thinking` 增量统一归入 `thought`。关闭时网关过滤 reasoning 增量，支持显式关闭的模型同时发送关闭参数；Gemini 3.x 即使关闭展示，也不额外请求 thought summary。该配置不暴露隐藏思维链，不改变公共事件头中的 `session_id` / `task_id`。

`max_running_tasks`、`max_inflight_model_calls`、`default_max_usd` 和 `stress.price_per_1k_tokens` 在执行时读取，不另加接口。用例并发在领取锁内生效。美元上限只熔断带任务行的用例生成，费用不出现在用量中心。同步模型名额优先用 `max_inflight_model_calls`，缺省回退 `SYNC_MODEL_CONCURRENCY`。

`notify` 的 URL/Token 仅 PUT 写入、GET 只给布尔或掩码。M1 可只返回 `agent_profile_id` 与并发默认；其余 M4 补齐。

`GET /api/admin/settings` 还返回 `permission_tier_default`（`tier1`/`tier2`/`tier3`，全局默认权限等级）与兼容字段 `runtime`（`{ws_ping_s, ws_timeout_s, strict_session_slot}`）。其中仅旧版 `/ws/agent` 心跳读取 `runtime.ws_ping_s`；`ws_timeout_s` 与 `strict_session_slot` 无消费方，保留键与校验（`ws_ping_s`/`ws_timeout_s` 为 5–300 整数秒；设置顶层未知字段拒绝）以避免缓存旧前端 PUT 被拒。运行时治理 Tab 仅维护 `permission_tier_default`，不再读写界面已隐藏的 `runtime` 字段。

#### `PUT /api/admin/settings`

仅 Admin 可读写平台设置（部分受控配置字段）；白名单 / 单价 / 密钥相关变更写入审计日志。

#### `GET /api/admin/audit-logs?from=&to=&offset=&limit=`

查询平台合规审计日志。item：`at, actor_id, action, target, detail`（无 Key）。  
action 至少包含：`login_failed` `role_change` `key_change` `baseline_freeze` `baseline_unfreeze` `whitelist_change` `prod_approve` `prod_stress`。

---

### 3.12.1 压测安全治理与白名单

#### `GET /api/admin/stress/settings` / `PUT /api/admin/stress/settings`

维护压测全局安全阈值（默认 QPS 上限、最大发压时长、60s 错误率 ≥ 50% 熔断阈值、Token 计费单价）。

#### `GET /api/admin/stress/whitelist` / `POST /api/admin/stress/whitelist` / `DELETE /api/admin/stress/whitelist/{id}`

维护目标发压 Host 白名单（支持 IP、域名、Port 以及 scope 环境范围匹配：`test / staging / prod`）。

```json
{
  "id": "wl-01",
  "host": "model-gateway.internal",
  "scope": "test,staging,prod",
  "creator": "admin",
  "created_at": "2026-08-14"
}
```

未在白名单中的目标禁止发压，直接返回 `WHITELIST` 阻断错误码。

#### `GET /api/admin/stress/usage`

获取近 7 天峰值 QPS 时序数据、阈值触碰率及月度累计开销。

#### `GET /metrics`

Prometheus 内置可观测性指标端点（内网 HTTP GET），输出前缀为 `ai_eval_stress_`，携带 `env, model, task_id` 标签。

---

### 3.12.2 用户域工作区（V1.75，F1/G1；V1.82 起承接原 §3.12.2 编号）

> **V1.82 功能下线登记**：原 §3.12.2「管理端工作区管理（会话沙箱文件夹，V1.57）」整节移除——
> `/api/admin/workspaces` 五个接口（列表 / 磁盘统计 / 会话文件展开 / 会话沙箱清理 / 孤立目录清理）
> 与前端管理页一并下线，工作区生命周期统一由用户域「我的工作区」承载（会话绑定语义不变）。


用户工作区 = 用户自管数据域（目录 `data/workspaces/<id>`，与 legacy 会话目录同根共存）。V1.76（F3/G5）会话绑定已接线：`POST /api/sessions` 携带 `workspace_id/scope_path` 创建绑定会话（仅 private、创建时固化、无换绑端点；见 §3.4），运行期沙箱根由 `resolve_session_sandbox` 解析为工作区 scope。鉴权：仅属主；写入均写 AuditLog（`workspace_create/rename/delete/purge/folder_create`、解绑 `workspace_unbind` 随 purge、绑定 `session_workspace_bind`）。

#### `GET /api/workspaces?include_deleted=&offset=&limit=`

列出当前用户工作区（默认仅活跃行）。响应 `{items:[{id,name,owner_id,created_at,updated_at,deleted,quota_bytes,folder:{file_count,total_bytes,updated_at}|null}],total}`。`offset` 默认 0；`limit` 默认 100、上限 200；按 `updated_at DESC, id ASC` 稳定排序，`total` 为属主/注销筛选后的总数，只统计当前页目录。前端选择器逐页读取完整目录。

`quota_bytes` 为服务端实际 `workspace_quota_bytes` 配置（默认 1GiB；≤0 表示不限制），创建与改名返回的工作区对象同样携带。旧后端缺此字段时前端仅显示已用容量，不推测上限。

#### `POST /api/workspaces/ssh/browse` body `{host, port?, user, auth_type?, key_name?, path?, password?}`

创建远程工作区前浏览目标主机目录，用于挑选 `remote_root`。只返回**子目录**（不列文件）：

```json
{ "host": "build-01", "path": "/home/deploy", "parent": "/home",
  "entries": [ { "name": "project", "path": "/home/deploy/project" } ] }
```

- `path` 缺省 `/`；浏览阶段以 `/` 为界、不限制深度（真正落库的 `remote_root` 由用户选定）；
- `auth_type=password` 时需在同一请求里带 `password`，**只在本次请求内使用**：不写审计、不落日志、不入库；
- 缺少凭证 → `VALIDATION`(400)，连接或认证失败 → `UPSTREAM`(502)。

#### `POST /api/workspaces` body `{name, kind?, ssh_*}``

新建工作区；`name` 每属主**活跃**唯一（部分唯一索引；软删同名行不占名——复活语义随 F3 的 legacy 导入）。

`kind` 缺省 `local`（表 + `data/workspaces/<id>` 目录原子创建）。`kind="ssh"` 创建远程工作区，需同时传：

| 字段 | 说明 |
| --- | --- |
| `ssh_host` | 主机名或 IP。`WORKSPACE_SSH_ALLOWED_HOSTS` 留空时不限制目标主机（凭据即边界）；非空时必须命中白名单，否则 `VALIDATION` |
| `ssh_port` | 端口，缺省 22 |
| `ssh_user` | 登录用户 |
| `auth_type` | `key_file`（默认，用服务端预置私钥）/ `password`（连接时由页面临时提供密码） |
| `ssh_key_name` | 私钥**文件名**（位于服务端 `WORKSPACE_SSH_KEY_DIR`，平台不保存私钥内容、不回显）；`auth_type=password` 时可不填 |
| `remote_root` | 远程根目录，绝对路径（允许 `/`） |

创建时会做一次连通性探测（连接 + 列根目录），失败返回 `VALIDATION`，不留下连不上的工作区。

`auth_type=password` 时**创建阶段不做探测**（此时还没有密码），工作区的所有文件与命令请求需携带请求头：

```
X-Workspace-SSH-Password: base64(密码)
```

密码**不落库、不写日志、不缓存**，随请求临时传入；缺失时返回 `400 VALIDATION`（提示在页面输入），认证失败返回 `502 UPSTREAM`。前端把它存在标签页的 `sessionStorage`，关闭即失效。响应对象增量 `kind/ssh_host/ssh_port/ssh_user/ssh_key_name/remote_root`（私钥内容永不返回）。

**远程工作区的行为约定**：目录列表/目录树/读取/写回/删除与本地同构（SFTP）；`POST /files/upload`、`POST /files`、`POST /files/file`、`PATCH /files/rename`、`GET /files/raw` 对远程工作区返回 `VALIDATION`（本期不支持）；路径解析以 `remote_root` 为边界，拒绝 `..` 穿越与越界绝对路径。

#### `PUT /api/workspaces/{id}` body `{name}`

改名（活跃行；活跃重名 → `VALIDATION`）。

#### `DELETE /api/workspaces/{id}?purge=`

注销（默认）= 软删（置 `deleted_at`，目录保留并进入 legacy 清理面；未来绑定会话 resolve 按行态 fail-closed）。`purge=true`：须先注销；行锁（全局锁序 workspace → sessions）内先**显式解绑**全部 `sessions.workspace_id` 引用（审计；FK `ON DELETE RESTRICT` 兜底，**禁用 SET NULL**——静默回落违背 fail-closed）再删目录树与行；存在活跃（未软删）绑定会话 → `CONCURRENCY`。非属主 → `UNAUTHORIZED`。

#### `GET /api/workspaces/{id}/files?path=`

一层目录列表（目录/文件/链接分类，不递归不跟随链接）：`{entries:[{name,kind:"dir"|"file"|"link",size,updated_at}],total}`。`path` 为相对 scope，段级校验（拒 `.`/`..`/分隔符）+ 逐段 `realpath` 前缀重验（符号链接逃逸 → `VALIDATION`）。

#### `POST /api/workspaces/{id}/files` body `{path,name}`

在已存在父目录下新建单段文件夹（幂等）；`name` 校验同目录段规则。

#### `GET /api/workspaces/{id}/files/content` / `PUT /api/workspaces/{id}/files/content` / `POST /api/workspaces/{id}/files/file`

`GET /files/content?path=` 读取单文件文本与元信息；`PUT /files/content` body `{path, content}` 写回已有文件；`POST /files/file` body `{path?, name, content?}` 在指定父目录（默认根目录）新建单文件。本地工作区写回/新建在落盘前按 `content` 的 UTF-8 实际字节核验 `workspace_quota_bytes`（默认 1GiB；≤0 不限制）：覆盖写入先扣除被替换文件的旧大小，按修改后的总容量判断是否超限；超限返回 400 `VALIDATION`，文案使用可读单位（如 `工作区容量超出配额上限（上限 1024MB）`，小于 1MiB 时显示 KB 或 B）。本地写入在 workspace 行锁内复核并落盘，并发注销后不再写入；远程 SSH 工作区的写回走 SFTP，不受本地配额约束，远程新建文件返回 `VALIDATION`。本地写回/新建成功响应含 `{ok:true, workspace_id, path, name, size, updated_at}`；远程 SSH 写回响应为 `{ok:true, workspace_id, path, size}`。

#### `GET /api/workspaces/{id}/files/raw?path=&download=`

获取工作区内指定文件的原始二进制/流式内容。
- 参数：`path`（必须，相对路径，段级校验防穿越）；`download`（可选布尔，默认 `false`）。
- 行为：
  - 当 `download=false`（默认）时，`Content-Disposition` 为 `inline`，并根据文件后缀识别准确的 MIME 类型（如 `video/mp4`、`video/webm`、`audio/mpeg`、`image/png`、`application/pdf` 等；未知按 `application/octet-stream`）。支持浏览器内置原生音视频播放器在线播放与 HTTP 206 Partial Content（Range 分段请求，拖拽进度秒开）。
  - 当 `download=true` 时，`Content-Disposition` 为 `attachment; filename="..."`，强制触发浏览器下载。
  - 原始文件响应附带 `Content-Security-Policy: sandbox` 与 `X-Content-Type-Options: nosniff`，隔离 HTML/SVG 文档脚本及平台同源权限；`GET /api/files/{id}/content` 的用户附件响应同样隔离。媒体仍支持 Range，不改变文件字节。
- 权限：仅工作区属主；非属主 → 401/403；文件不存在 → 404；路径越界/符号链接 → 400 `VALIDATION`。

#### `POST /api/workspaces/{id}/exec` body `{command, timeout_s?}` → **202**

登记一条待确认的远程命令，**不执行**。`kind=local` → `VALIDATION`。响应：

```json
{
  "approval_id": "6a6ec0…",
  "status": "pending",
  "expires_in_s": 299,
  "preview": { "host": "build-01", "root": "/srv/app", "command": "ls -la", "timeout_s": 60 }
}
```

审批单在服务端进程内保存 300 秒，按 `workspace_id` + `user_id` 双匹配；重启后全部失效（等价于全部拒绝）。写审计 `workspace_remote_exec_request`。

#### `POST /api/workspaces/{id}/exec/{approval_id}/confirm`

确认并执行，**一条命令只能执行一次**。响应 `{approval_id, workspace_id, exit_code, stdout, stderr, truncated, host, root, timeout?}`；`timeout_s` 缺省 60、上限 600；输出超过 20000 字符截断并置 `truncated=true`；命令超时返回 `exit_code=-1` 且 `timeout=true`。连接失败 → `UPSTREAM`；审批单不存在/已消费/已过期/归属不符 → `VALIDATION`。写审计 `workspace_remote_exec`。

#### `POST /api/workspaces/{id}/exec/{approval_id}/reject`

拒绝待确认命令（不执行）。响应 `{approval_id, status: "rejected"}`，写审计 `workspace_remote_exec_reject`。

#### `POST /api/workspaces/{id}/files/upload`（`multipart/form-data`）

向工作区指定目录下上传文件。
- 表单参数：
  - `file`: 上传的文件二进制（`UploadFile`）。
  - `path`: 目标父目录相对路径（可选，默认为空字符串即工作区根目录）。
- 校验与行为：
  - 路径与文件名安全校验：拒相对越界（`..`、`/`、反斜杠、空文件名），只允许在合法父目录下写入；
  - 配额核验：工作区行锁内统计现存大小，扣除被覆盖文件后加上传字节；超过配置配额（默认 1GiB）以 400 `VALIDATION` 拒绝，错误文案按可读单位显示（B/KB/MB）。序列化同工作区 HTTP 上传与注销，不承诺覆盖 Agent 等其他写入通道的全局磁盘事务；本地文本写入（见上）与上传共用同一配额、行锁与文案格式；
  - 在线程池中每块最多 1MiB 复制到同目录临时文件，按实际累计字节再次检查配额，成功后原子替换；超限或复制失败清理临时文件，保留原文件。此限制针对应用复制阶段，不代表 multipart 接收阶段临时磁盘占用也受工作区配额限制；
  - 记录合规审计日志 `workspace_file_upload`。
- 成功响应：
```json
{
  "name": "demo.mp4",
  "path": "videos/demo.mp4",
  "size": 10485760,
  "updated_at": "2026-09-13T13:40:00"
}
```

---

### 3.12.3 工作区执行隔离（V2.39，2026-11-02）

Agent Loop v2 在执行会改动工作区的工具（`write`/`edit`/`bash` 等）前，会向
`workspace_execution_guards` 写入一条 `active` 隔离记录，正常结束后置 `released`；
若 Runner 崩溃、断连，或旧执行器无法给出可信停止证据，记录改为 `quarantined`。
`quarantined` 期间，同一工作区（含其子目录）的读写与 `bash` 一律以 409 `CONCURRENCY`
拒绝（`工作区存在运行中或结果未知的冲突执行`），从而避免两条执行同时写同一目录。

正常路径下 `quarantined` 只能由 Runner 的可信停止收据自动解除
（`SessionLog.reconcile_execution`，要求 `process_tree_terminated=true` 等证据）。
当 Runner 实例已确定退出、收据永久不可得时，可用下列接口人工解除；**该操作意味着
操作者确认边界外已无进程在写**，解除后同一 scope 的新执行立即放行。

#### `GET /api/admin/workspace-guards?status=&session_id=&limit=`

查询执行隔离记录，默认按 `updated_at` 倒序返回最近 100 条（`limit` 取值 1–500）。

- 查询参数（均可选）：
  - `status`：`active` / `quarantined` / `released`；
  - `session_id`：只看某个会话；
  - `limit`：返回条数上限。
- 成功响应：`200`，数组元素字段如下。
```json
[
  {
    "execution_id": "5f0c…",
    "session_id": "s-1",
    "scope_path": "/data/workspaces/w1/demo",
    "access": "write",
    "status": "quarantined",
    "attempt_id": "a-3f2a…",
    "call_id": "call_7",
    "owner_id": "u-1",
    "evidence": {"turn": 1, "step": 2, "call_seq": 41, "runner_instance_id": "runner-1"},
    "created_at": "2026-11-02T09:12:31Z",
    "updated_at": "2026-11-02T09:13:02Z"
  }
]
```

#### `POST /api/admin/workspace-guards/{execution_id}/release`

人工解除一条 `quarantined` 记录。

- 请求体：
```json
{ "reason": "Runner 实例已重启，确认无残留进程" }
```
  - `reason`：必填，4–500 字符；去除首尾空白后仍需 ≥4 字符。
- 行为：
  - 在同一事务内先取 `pg_advisory_xact_lock(721904)`（与派发/结果提交共用同一把锁），
    再对目标行 `FOR UPDATE`，避免与并发的派发竞争；
  - 仅 `quarantined` 可解除：`active` 返回 409 `CONCURRENCY`（执行可能仍在写），
    已 `released` 返回 409 `CONCURRENCY`（幂等冲突）；
  - `guard.status` 置 `released`，`guard.evidence.manual_release` 追加
    `{actor_id, reason, released_at}`，原派发证据完整保留；
  - 写审计日志，`action="workspace_guard_release"`，`target_type="workspace_execution_guard"`，
    `detail` 含 `session_id`/`scope_path`/`access`/`reason`（不含文件内容）；
  - **不写** `execution/reconciled` 事实：该事件是「可信对账」语义，只由 Runner 收据产生，
    人工解除不篡改历史 `tool/result` 结论。
- 成功响应：`200`，返回更新后的单条记录（字段同上）。
- 错误：`404 NOT_FOUND`（记录不存在）、`409 CONCURRENCY`、`400 VALIDATION`（原因过短）。

---

### 3.13 调度内核与 Worker 节点管理

#### `GET /api/dispatch/overview`

获取调度设置和 Worker 作业状态汇总。调度中心仍沿用已登录成员权限。

```json
{
  "online_workers": 8,
  "total_workers": 10,
  "queue_depth": 3,
  "avg_dispatch_cost_ms": 81,
  "assigned_today": 126,
  "strategy": "负载均衡",
  "max_running_tasks": 4,
  "heartbeat_interval_ms": 500,
  "paused": false,
  "workloads": {
    "testcase": { "queued": 3, "running": 2, "awaiting_confirmation": 1 },
    "case_ai": { "queued": 7, "running": 1 },
    "dataset_import": { "queued": 0, "running": 1 }
  }
}
```

- `workloads` 只按状态计数：`testcase` 过滤停用类型，待确认单列；`case_ai` 涵盖生成、对比和评审；导入的 `downloading`、`validating`、`parsing` 计入运行中，`review_ready` 不计。聚合不返回作业 ID、属主、正文等个人记录。
- 旧字段保持兼容：`queue_depth` 是 Task 表排队总数，`online_workers` 仅计有效心跳且状态为 idle/busy 的节点；`assigned_today` 按 UTC 日期数已记录的 assigned 事件。当前 Worker 不为所有作业生产分配事件或延迟样本，旧 `avg_dispatch_cost_ms` 无样本返回 0，`heartbeat_interval_ms` 为旧原型值。真实页面不使用这些字段推断吞吐、延迟或心跳频率。

#### `GET /api/dispatch/workers`

获取全部 Worker 执行节点池状态列表。

```json
{
  "items": [
    {
      "id": "worker-01",
      "name": "用例 Worker 一",
      "caps": ["testcase"],
      "state": "busy",
      "load_percent": 100,
      "current_task": "bbbbbbbb · testcase",
      "current_task_id": "bbbbbbbb-1111-2222-3333-444444444444",
      "weight": 100,
      "last_heartbeat_at": "2026-12-07T08:00:00Z",
      "heartbeat_alive": true,
      "governance_state": null
    }
  ]
}
```

#### `POST /api/dispatch/workers`

登记新 Worker 节点：`{ "id", "name", "caps": [], "weight": 100 }`。登记后先显示未在线，首次有效心跳才能接管状态；登记不等于设置离线维护。

#### `PUT /api/dispatch/workers/{id}`

修改节点状态或权重（如维护下线、排空 `draining`、更新能力标签）：`{ "state", "weight", "caps" }`。

运行中的 Worker 进程用环境变量 `WORKER_NODE_ID` / `WORKER_NODE_NAME` 登记或刷新自己的一行，约每 10 秒更新 `last_heartbeat_at`。执行中为 `busy` 且 `load_percent=100`，空闲为 `idle` 且 `load_percent=0`。心跳不改管理员设置的权重、能力、`draining`、`offline` 和 `restarting`。这三种状态不再领取新任务；任务选择仍是 `testcase` 队列的 `SKIP LOCKED`，不按权重或策略挑节点。超过 30 秒没有心跳的 `idle` / `busy` 仍按离线展示。预览种子不再插入演示节点；V2.103 起仅 `development`/`dev`/`local`/`test`/`testing` 环境启动时播种预览数据，`production`/`prod`/`staging`/空值/未知环境不播种，任何环境只清理仍保持原名的旧演示 Worker 节点。

`heartbeat_alive` 基于最近一次上报独立计算（约 10 秒上报、超过 30 秒为超时）。`governance_state` 为实际登记的维护、排空或待重启状态，普通领取模式为 null；维护中的进程仍可能有心跳。仅在心跳有效且关联当前 running 的 testcase 任务时，才返回 `current_task_id` 与短摘要。页面 AI 作业和导入不得借此公开私有 ID；`load_percent` 为兼容字段，只表示忙闲信号，不是 CPU 指标。

#### `POST /api/dispatch/workers/{id}/restart`

把已登记节点标为 `restarting` 并写一条调度事件。空闲的 Worker 进程在下一轮循环退出，由容器 `restart: unless-stopped` 重新拉起；正在执行的任务先跑完。节点不存在返回 `NOT_FOUND`。平台不在 API 进程里杀容器。

#### `PUT /api/dispatch/config`

更新旧策略记录、用例并发阈值或暂停领取：`{ "strategy": "负载均衡" | "优先级抢占" | "亲和性", "max_running_tasks": 4, "paused": false }`。Worker 每轮检查暂停设置；检查到 `paused=true` 后停止领取 Agent 用例任务、页面 AI 作业与数据集导入，已领取的作业继续执行。正常领取先检查具有独立容量的导入队列，再在 1–64 的用例并发阈值下优先领取页面 AI 作业；Agent 用例任务按创建时间领取。运行数和这次领取在同一把 PostgreSQL 事务锁里完成，多个 Worker 不能同时越过 `max_running_tasks`。策略标签、节点权重和能力标签均不参与分配；保留兼容字段和既有 PUT 路径。调度页的用例并发阈值就是 `max_running_tasks`，不是 `max_inflight_model_calls`。

#### `GET /api/dispatch/events?after_id=&limit=`

调度中心的分配日志流。按单调 `id` 升序返回，`after_id` 缺省时返回最近记录；轮询只拉增量。真实页面以已有服务端事件为准；当前运行链路主要产生排空/重启等治理事件，不能替代任务状态或完整执行日志。浏览器不得生成或改写真实事件。

```json
{
  "items": [
    {
      "id": 1042,
      "ts": "2026-08-18T10:22:00Z",
      "event": "assigned | started | draining | succeeded | failed",
      "task_id": "uuid?",
      "worker_id": "worker-01?",
      "message": "任务已分配至 GPU-Node-A1"
    }
  ],
  "next_after_id": 1042
}
```

---

## 4. WebSocket（F-AGT-01 / 02）

### 4.1 连接

1. `POST /api/auth/ws-ticket`  
2. `GET /ws/agent?ticket={ticket}&session_id={uuid}&last_event_id={n}`  
   - 首次：前端**先** `POST /api/sessions` 再带 `session_id`；可无 `last_event_id`。无 `session_id` 时服务端可建空会话（兼容），会话列表与 `/new` 仍以 REST 为准。  
   - 重连：必须带 `session_id` + `last_event_id`，服务端从 `ws_events` **补发** `event_id > last_event_id` 的事件。  
3. 关闭码：短票非法/过期 **4401**；会话不存在、已软删除或当前成员无权访问 **4404**；正常断开 **1000**。前端 4401 重新领票，4404 停止重连旧会话并回到会话列表。
4. **禁止** `?token=` 长期 JWT。
5. 握手时记录成员 `auth_version`；之后每条消息解析前都用独立短会话复核成员 id、`disabled` 与 `auth_version`。成员不存在/已停用/版本变化时关闭 **4401**（reason「成员不可用」）；复核查询异常时关闭 **1011**（reason「成员状态复核失败」，日志只记异常类型），不向浏览器返回异常原文。不新增错误码。
6. 改密、重置密码或停用成员会递增 `auth_version`，并立即关闭该成员当前 API 进程内的旧版 `/ws/agent` 长连接（4401「成员不可用」）；位于其他 API 进程的旧连接待其所在进程下次消息复核时关闭。

心跳：30s；传输层 ping/pong。应用层服务端可发 JSON `pong`。前端不发 JSON `ping`。

Harness 回合必须丢到后台 Task，**不得**在 `receive` 循环里 `await` 整轮规划（否则 `/stop` 进不来）。长任务只入队，由 Worker 写 `progress` / `report` / `error`。

### 4.2 公共头（服务 → 前端）

```json
{
  "event": "thought",
  "session_id": "uuid",
  "task_id": null,
  "event_id": 42,
  "ts": "2026-09-21T12:00:00Z",
  "vocab_version": "event.v1",
  "payload": {}
}
```

`event_id` 在会话内单调递增。`task_id` 在入队后才有。`vocab_version`（V1.71，可选字段、服务端恒发）：当前事件词汇表版本（见 §4.3 词汇表版本语义与演进纪律）；旧客户端按「忽略未知字段」原则可安全跳过，**无前端改动**。

### 4.3 服务 → 前端（V1.64 当前事件）

**词汇表版本语义与演进纪律（V1.71 起，V1.75 现值 `event.v5`）**：本节事件表 +
api/worker 直产事件（`confirm_ack` / `tool_approval_ack` / `task_cancelled` /
`session_title` / `clarify_ack` / `approval_terminal` / `context_trim`）的
词汇表唯一事实源为 `backend/shared/event_vocab.py`（api/worker 共用）。当前
版本 `vocab_version = "event.v5"`（公共头 §4.2 恒发）。**增删持久事件 kind
必须递增版本**（`event.v1` → … → `event.v5`），演进理由随本文件修订记录
留档——V1.72 新增 `clarify_ack`（#1 回执）升 `event.v2`；V1.73 新增
`approval_terminal`（#3 审批终态）升 `event.v3`；V1.74 新增 `context_trim`
（#2 窗口裁剪留痕）升 `event.v4`；V1.75 新增 `fabrication`（原生工具 P3
编造对账审计）升 `event.v5`；未经契约评审不得新增/恢复事件 kind。历史
`ws_events` 无版本行按当前版本解释（只读兼容）；服务端转发护栏：未知 kind /
版本不符默认告警并跳过，`event_vocab_strict=true` 时 fail-closed 拒收并落
`error`。

| event | payload | 前端渲染 |
| --- | --- | --- |
| `user_message` | `{id,role:"user",content,attachments,author,client_message_id?,created_at}`；持久化并可回放 | UserBubble |
| `assistant_delta` | `{role:"assistant",text}`；瞬态、不占 event_id | AssistantBubble 流式增量 |
| `assistant_message` | `{id,role:"assistant",text,reply_latency_ms?,created_at}`；持久化并可回放 | AssistantBubble |
| `response.completed` | `{finish_reason:"stop"\|"cancelled"\|"error",role:"assistant"}`；混合引擎开启时额外携带 `engine`（`"direct"\|"chat"\|"workflow"\|"agent"`）、`router_confidence`（0–1）、`router_reason`（脱敏理由）三个可选审计字段；V1.67 起 `engine="agent"` 时另携带 `agent_id`（Worker ID，见 §3.6.3）；持久化并可回放 | 结束流式状态；`engine` 即实际执行引擎（V1.67：workflow=W0–W7 DAG，agent=TAOR） |
| `tool_call` | `{call_id,name,arguments}`；V1.67 恢复：orchestrator 发起 Act 时产出，`arguments` 为脱敏摘要（值截断/路径取末段/对象折叠），**不含敏感全文**；持久化并可回放 | ToolCard：按 `call_id` 关联，展示名称与参数摘要、等待结果 |
| `tool_result` | `{call_id,name,ok,truncated,redacted,data?,error?,source?,latency_ms}`；V1.67 恢复：工具终态受控投影，`data` 仅含 `display_data` 摘要、失败 `error` 为脱敏原因（禁止堆栈/密钥/绝对路径/上游原文），**不含 Observation 全文**（Observation 只作模型输入，不进入 WS 持久事件/消息历史/检查点正文）；持久化并可回放 | ToolCard 终态：成功/失败状态与摘要 |
| `progress` | `{percent,done,total,message}`；Worker 任务进度 | ProgressDock |
| `report` | `{report_id}`；Worker 报告就绪 | ReportCard |
| `task_cancelled` | `{status:"cancelled",kind}`；公共头必须带 `task_id`，持久化并可回放 | 关闭对应 ProgressDock，并结束取消中状态 |
| `confirm` | TaskSpec（§5 / §6）+ 非 TaskSpec 元数据 `confirm_author:{id,username,display_name?}`；持久化并可回放。**V1.67 恢复**：仅混合引擎开启且 `engine=workflow` 时由 Workflow 子图 W5 产出；同一会话同一时刻至多一张待确认卡（落库 `sessions.pending_confirm`） | ConfirmCard 可编辑卡；仅 `confirm_author.id` 成员可确认、取消或提交 patch |
| `confirm_ack` | `{ok:true,task_id:"uuid",message}` 或 `{ok:false,message}`；持久化并可回放（V1.67 恢复） | 更新最近一张 ConfirmCard 的确认/取消状态；`ok=true` 后由 ProgressDock 承接任务进度 |
| `clarify` | `{id,questions:[{id,question,header?,options:[{label,description?}],multi_select,required,type:"radio"\|"checkbox"\|"text"}]}`；持久化并可回放。**V1.72 转正（PRD 既有范围）**：仅混合引擎开启且 `engine=agent` 时由 `ask_user_question` 图内 `interrupt()` 产出（≤8 题三题型，用户一次作答）；`meta`（`schema_version`/`confirm_type="clarify"`/`thread_id`/一次性 `resume_nonce`/`owner_id`/`created_at`）只落库 `sessions.pending_confirm`，**不广播**给前端；与 `confirm` / `tool_approval` 三类卡共用单行互斥（同一时刻至多一张） | ClarifyCard：仅命令原发起成员作答并提交；作答后回合按 `answers[]` 续跑 |
| `clarify_ack` | `{ok:true,id}`；持久化并可回放。**V1.72 新增**：服务端在 `clarify_reply` 清卡提交后的回执（resume 至多一次语义与 `tool_approval_ack` 同构） | ClarifyCard 盖章已提交（乐观态确认），回合随后续事件续跑 |
| `tool_approval` | `{id,call_id,name,command,reason,risk_level,sandbox_scope,allowed_decisions}`；持久化并可回放。**V1.70 恢复 / V1.77（F5）语义收敛**：仅混合引擎开启且 `engine=agent` 时由图内 `interrupt()` 产出——词表与静态裁决删除后（V1.75/G4）无文本型生产者；V1.77 起为 **bash read-only 档拒写升档卡**（read-only 只约束 bash，绑定会话文件工具仍可写——§6.1.1 口径；`reason="escalation"`，`tool_result` 先落 `error_code=DENIED` 帧，approve 后同命令以 workspace-write 重放恰好一次；受 `agent_escalation_approval_enabled` 门控，默认关）；`meta`（`schema_version`/`confirm_type`/`thread_id`/`resume_nonce`/`owner_id`/`created_at`）只落库 `sessions.pending_confirm`，**不广播**给前端；同一会话同一时刻至多一张待审批卡（与 `confirm` / `clarify` 互斥，落同一 `pending_confirm` 行锁）。V1.73：卡 TTL `agent_approval_ttl_seconds`（config，默认 3600）过期后失效，失效判定以 `meta.created_at` 幂等兜底（不依赖扫描进程存活性） | ApprovalCard：仅命令原发起成员可 `approve|reject`，确认前不调用 Runner；expired/cancelled 失效态禁操作 |
| `approval_terminal` | `{approval_id,outcome:"expired"\|"cancelled"\|"voided"\|"recovery_failed",card_type?,reason?}`；持久化并可回放。**V1.73 新增 / F5-G6 扩展 / V1.78 增 `card_type`**：审批卡终态——api 后台 TTL 扫描对过期卡清卡并广播 `expired`；`/stop` 放弃悬挂审批卡时广播 `cancelled`（`rejected` 仍由 `tool_approval_ack(action="reject")` 承载，不新增重复 kind）；**`voided`（检查点缺失作废）**：ack 行锁内预检线程不可恢复 → 清卡 + 作废终态 + error（不静默放行不留卡残留）；**`recovery_failed`**：resume 恢复回合失败 → 终态广播（卡已先行清空）。V1.78：payload 增可选 `card_type`（`"approval"`\|`"clarify"`，缺省 `"approval"` 兼容旧事件）——`recovery_failed` 对澄清卡恢复失败同样广播并携带 `card_type="clarify"`（前端路由至 ClarifyCard `failed` 终态），`expired`/`voided`/`cancelled` 恒为审批卡；卡清后 ack 一律拒绝且不 resume | ApprovalCard 失效态四终态按钮禁操作；ClarifyCard V1.78 增 `failed` 终态（恢复失败只读展示） |
| `context_trim` | `{reason:"compact"\|"tail_window",dropped,kept,in_scope_total,keep_from_id?,limit}`；持久化并可回放。**V1.74 新增（服务端留痕为主，前端不渲染）**：回合装配模型上下文时发生窗口裁剪（compact `keep_from` 截断 / 末 20 条尾窗截断）即落一条；payload 仅元信息，**不含被裁消息原文**（观察纪律） | 不渲染（审计/回放一致性用） |
| `session_title` | `{title,source:"ai"}`；持久化并可回放 | 同步会话标题 |
| `error` | `{code,message}`；异常消息必须脱敏 | ErrorStrip + Toast |
| `fabrication` | `{claim,repairs}`；持久化并可回放。**V1.75 新增（原生工具 P3，服务端审计为主，前端不渲染）**：reflect 编造对账检测——收尾答复声明「发送确认卡/创建入队任务」但本回合无对应工具成功执行记录，提示修正一次后仍复现 → 判 reject 时落一条审计留痕；payload 仅声明类别与已用修复次数，不含答复正文 | 不渲染（审计/对账用） |
| `pong` | `{}`；瞬态 | 不渲染 |

Agent 图（V1.67，H3）产生 `tool_call` / `tool_result`（ToolCard 摘要）；V1.70（H5）起 `engine="agent"` 危险 bash 另产生 `tool_approval`（审批卡）；V1.72 起 `ask_user_question` 另产生 `clarify`（澄清卡，B 路线与审批卡同构）。不产生 `thought`、`tool_progress`、`tool_output_delta`、`plan` 或其确认/回复事件（无生产者）。历史 `ws_events` 中 V1.63 之前的旧事件（含旧 ToolCard 形态与 V1.62 旧澄清卡）仍不由前端渲染，本版起新会话内产生的新 `tool_call` / `tool_result` / `clarify` 正常渲染并随历史回放。`task_cancelled` 是收包循环的任务控制事件，不属于 Agent ToolCall。

Workflow 阶段叙述（V1.68，H2）：`engine=workflow` 时 W5 发卡与 W7 收尾各产出一条用户可读的 `assistant_message` 阶段叙述；单回合多条、`response.completed` 仍为整轮结束。叙述不是 Observation 原文，不得粘贴工具结果。W0 技能零命中或并列命中时以错误提示就地收尾（非法/已禁用技能同路径），**不**恢复 `clarify` 事件、不写 `pending_confirm`、不占任务槽。

Router 审计字段（V1.66 起，V1.67 语义升级）：`response.completed` 的 `engine` / `router_confidence` / `router_reason` 仅在 `hybrid_engine_enabled=true` 时出现，旧客户端忽略未知字段即可，断线补发按 `last_event_id` 原样回放。`engine` 由图内 Router 节点一次性写入、本轮不可变；V1.67 起 `workflow` 与 `agent` 均已真实执行（`engine` 即执行引擎，前端可据此渲染 TAOR 工具卡）；`agent` 分支收尾 payload 另带 `agent_id`。取消 / 异常收尾路径（`finish_reason="cancelled"|"error"`）若 Router 已执行，同样携带三个审计字段。`router_reason` 为脱敏短文本（≤120 字符），禁止包含 Observation、密钥、完整提示词或上游原文。

#### 4.3.1 原生工具契约（V1.62 表结构，V1.67 起 H3 Agent TAOR 重新接线）

V1.67（H3）起，`engine="agent"` 分支经 `discover` 按 Worker 白名单（§3.6.3 `allowed_tools`，仅 ToolRegistry 注册全名）注入工具视野后真实执行下表原生工具，`tool_call` / `tool_result` 事件与 ToolCard 按 §4.3 恢复。工具链固定为 Schema → 门禁 → 权限 → 并发 → 脱敏；`platform.tasks.task.*` 长任务桥不进入任何 Worker 视野（仅 Workflow W6 调用）。`worker.sandbox` 的 `bash`（code 权限）在 H5 批次 2（`PgCheckpointer` 生产切换 + 网关粘性路由 + 重启恢复演练 + 安全评审）完成前不可被 discover 选中，下表保留为受控执行基础设施与未来扩展契约。

| 工具 | 输入 Schema（必填；可选） | 成功 `tool_result.data` 安全投影 | 执行权限边界 | 失败恢复 |
| --- | --- | --- | --- | --- |
| `read` | `path`；`offset?`/`next_offset?`、`limit?≤2000` | `read.path/total_lines/start_line/end_line/next_offset/preview` | 仅会话工作区相对路径；≤20MB；模型正文≤600,000 字符；浏览器预览≤`TOOL_PREVIEW_MAX_CHARS`（默认与窗口对齐） | 仅 `TIMEOUT` 可修复重试；路径/分页错误提示相对路径或 `next_offset` |
| `read_image` | `file_path` | `read_image.path/media_type/size_bytes/width/height` | 仅会话工作区相对路径；仅 PNG/JPEG/GIF/WebP，≤4MB；图片二进制仅作为**当前回合**模型 tool-result 图文块，持久事件、恢复快照与 ToolCard 均只保存元数据摘要 | 不自动重试；格式、大小或路径无效时改用受支持图片或正确相对路径 |
| `glob` | `pattern`；`path?` | `glob.query/count/truncated/preview` | 仅工作区普通文件；不含 `/` 的 pattern 匹配任意层级文件名；排除 `.git/.hg/.svn`、`node_modules`、`__pycache__` 与符号链接；最多 500 条 | 不自动重试；缩小 `path` 或使用更具体 `pattern` |
| `grep` | `pattern`；`path?`、`include?` | `grep.query/count/truncated/preview` | 在独立只读子进程执行（`-I -B`、最小环境、参数经 stdin JSON），总时限 15 秒，超时返回 `TIMEOUT`「grep 搜索超时，请缩小范围或简化正则」；仅工作区普通文本文件；Python 正则，返回 `path:line:text`；跳过含 NUL 的二进制文件、版本库、依赖缓存与符号链接；超过 10MB 的文件跳过并置 `truncated=true`；超长行仅匹配前 65536 字符并置 `truncated=true`；最多 500 条或 60,000 字符；非法正则为 `VALIDATION` | 不自动重试；缩小 `path`/`include`/正则范围；超时后缩小范围或简化正则 |
| `write` | `path`、`content` | `write.path/bytes_written/lines_written/preview` | 仅会话工作区；≤2MB；排他新建 + fsync，绝不覆盖已有文件 | 不自动重试；文件存在时改用新路径或先 `read` 后 `edit` |
| `edit` | `path`、`old`、`new` | `edit.path/replacements=1/old_length/new_length` | 仅会话工作区；原子替换；`old` 必须匹配 | 不自动重跑；不匹配时返回邻近行脱敏建议，先 `read` 再调整 |
| `bash` | `command` | `bash.exit_code/preview/preview_truncated` | 独立 Runner 的一次性 bwrap（档位只声明文件效果）：read-only 档 scope 只读 bind，写入被内核拒（EROFS）→ `tool_result` 错误码 `DENIED` 且自动产生 `reason="escalation"` 升档卡（V1.77/F5，approve 后同一命令以 workspace-write 重放恰好一次；`agent_escalation_approval_enabled` 默认关）；workspace-write 档 scope 可写。无网络、唯一可写工作区、CPU/内存/进程/墙钟限制恒开启 | 仅 `TIMEOUT` 表示可缩小范围后再试；`DENIED` 且升档被拒 → 失败观察；沙箱不可用与档位拒绝绝不降级或自动重跑 |
| `web_search` | `query`；`limit?≤10` | `search.query/results` | 仅服务端配置搜索服务；Key 不入事件/日志；Firecrawl 响应体读取受墙钟总时限约束（工具默认 20 秒，超时 `TIMEOUT`），响应头/重定向阶段仍只受单次 socket 超时约束 | `TIMEOUT`/`UPSTREAM` 可调整关键词后重试一次 |
| `web_fetch` | `url`；`format?=markdown\|text` | `web.url/title/format/preview/preview_truncated/preview_limit_chars` | 仅公开 HTTP(S)；每次 DNS 与重定向都做 SSRF 校验；禁止凭据、内网、回环和保留地址；模型正文≤60,000 字符；浏览器预览≤`TOOL_PREVIEW_MAX_CHARS`（默认 600,000，与 `read` 对齐——卡片所见即模型真实读取内容）；正文提取：Firecrawl（已配置时）→ trafilatura → 内置 `_TextExtractor` 降级链；直接抓取与 Firecrawl 的响应体读取共用墙钟总时限（工具默认 20 秒，慢速滴流超时 `TIMEOUT`），响应头/重定向阶段仍只受单次 socket 超时约束 | 仅 `TIMEOUT`/`UPSTREAM` 可重试；SSRF/非法 URL 不重试 |
| `task` | `goal`、`steps[]` | `task.goal/steps[]` | 仅内存清单，不写库、不入队、不绕过确认卡 | 补齐目标/有限步骤后重试 |

`task.create/status/cancel` 仍是 MCP 长任务桥：会话/用户/任务归属由平台注入，`task.create` 受活动任务占槽和“先评后压”门禁，且只入队/查询/取消，绝不在对话回合等待 Worker 终态。

实时输出规则：`bash` 由 Runner 在 bwrap stdout 产生完整行时逐行转发；`read` 读取时按完整行块转发；`write` 仅在原子写入成功后转发与最终结果相同的受控内容预览。所有瞬态输出按 `call_id` 关联，累计最多 `TOOL_PREVIEW_MAX_CHARS` 字符（默认 600,000，见 V1.45）；浏览器不得把它写入本地历史、持久事件或日志。断线期间的增量不补发，客户端继续等待同一 `call_id` 的最终 `tool_result`。

失败恢复字段：`recovery.retryable` 只表示可在修复参数后再次发起调用，**不代表平台自动重试副作用工具**；`max_auto_repairs` 是 Agent reflect 的有界修复上限；`repair_hint` 必须脱敏，禁止出现堆栈、SQL、密钥、绝对路径或上游原文。

共享流规则：`assistant_delta`、`tool_progress` 与 `tool_output_delta` 仅向同一 `team` 会话内的**在线**成员广播；
`thought.stream="think"` 只发送给本轮发起连接，不向协作者广播，且只能是单条固定过程摘要；不得按推理字词持续推送。工具进度与工具输出增量允许按间隔或完整行合并后再发，避免一字一帧；这些瞬态增量不落库、
不占单调事件号；中途加入/断线重连者从后续增量继续看。若产生 `thought.stream="think_final"`，它只用于服务端审计与当前回合摘要，历史 UI 必须忽略；`response.completed` 仍是整轮结束。
`clarify`、`tool_approval`、`tool_approval_ack`、`plan`、`confirm`、`confirm_ack` 为持久化事件（落库 `ws_events`、占 event_id），向同一会话所有在线成员广播，断线重连按 `last_event_id` 补发。V1.70 起 `tool_approval` / `tool_approval_ack` 由 H5 持久化 HITL 重新产生；V1.72 起 `clarify` 由 `ask_user_question`（engine=agent）重新产生（与 `confirm` / `tool_approval` 三类卡共用 `pending_confirm` 单行互斥，行锁清卡 + 一次性 `resume_nonce` + resume 至多一次）；`plan` 仍无生产者（待后续评审）。
旧客户端可继续识别 `message` / `done`，但服务端不再发送这两个含义不明确的事件名。
当前 Compose 只有单 API 副本，assistant_delta 广播为进程内 Hub；多 API 副本时必须改为进程外
Pub/Sub，不能假定跨进程实时可见。

MCP/平台短工具中文名（ToolCard 标题；原生基础工具 `read` / `write` / `edit` / `bash` / `web_search` / `web_fetch` / `task` 直接显示英文 `name`）：

| name | 标题 |
| --- | --- |
| `model.list` | 列出协议档 |
| `dataset.list` | 列出数据集 |
| `kb.list` | 列出知识库 |
| `task.get` | 查询任务 |
| `report.get` | 读取报告 |
| `task.create` | 创建评测任务 |
| `task.status` | 查询任务状态 |
| `task.cancel` | 取消评测任务 |
| `testcase.confirm` | 确认用例入库 |
| `dispatch.overview` | 调度概览 |
| `audio.speech_recognition` | 语音识别转写 |
| `audio.speech_synthesis` | 语音合成 |
| `audio.voiceclone` | 音色克隆配音 |
| `image.generate` | Qwen Image 生图 |

长工具不由 Agent 进程跑完；前端只收 `progress` / `report` / `error`。

#### 4.3.2 会话标题 AI 生成契约（V1.51）

触发条件（三者同时满足）：会话 `title` 仍为默认值「新会话」、本轮上行 `user_message.text` 非空、
该会话当前没有进行中的标题生成任务。触发后由 API 进程**后台 fire-and-forget** 生成，不阻塞
收包循环与对话回合（标题不是关键路径）。

模型调用复用 Agent 协议档（`Setting.agent_profile_id`），输入为第一条用户消息（截断至 500 字符），
输出采用**弱结构化 + 代码侧强校验**：

- 提示词约定模型只输出单一 JSON 对象 `{"title": "标题"}`（6–20 字、概括意图不逐字复制、跟随用户
  语言、无标点结尾）；不依赖三协议原生 `response_format`/`json_schema`（能力不一致）；
- 代码侧解析管线：剥代码围栏 → 截取首个 `{` 到末个 `}` → `json.loads` → `title` 字段类型校验 →
  压缩空白与成对包裹引号 → 40 字硬截断；
- 任何失败（未配置协议档 / 上游 4xx5xx / 超时 / 契约不符 / 空标题）统一降级为**首条消息压缩空白后
  前 18 字**（与前端乐观占位同规则），仅记服务端日志，不发出 `session_title`、不向前端报错。

成功路径：先落库 `sessions.title`（行锁复查仍为「新会话」，不覆盖用户已改标题），再广播持久事件
`session_title`（§4.3）。前端在事件到达前可继续展示本地乐观截断标题，刷新后以服务端为准。

### 4.4 前端 → 服务（V1.72 当前）

```json
{ "event": "user_message", "payload": { "text": "帮我下一单 Benchmark", "attachments": [ { "file_id": "uuid" } ], "client_message_id": "browser-uuid" } }
```

```json
{ "event": "cancel_task", "payload": { "task_id": "uuid" } }
```

```json
{ "event": "tool_approval_ack", "payload": { "id": "toolcall_xxx", "action": "approve" } }
```

```json
{ "event": "clarify_reply", "payload": { "id": "call_xxx", "answers": [ { "id": "q1", "selected": ["OpenAI"], "custom": "" } ] } }
```

当前上行为 `user_message` / `confirm_ack` / `cancel_task` / `tool_approval_ack` / `clarify_reply` 五类；`/stop` 作为 `user_message.payload.text` 以 `/stop` 开头时由收包循环即时处理。`cancel_task` 成功后服务端发送 `task_cancelled`，前端只能在该持久化回执到达后结束取消中状态。

`confirm_ack`（V1.67 恢复，仅在 `sessions.pending_confirm` 存在时有意义）：

- `ok=false`：不入队，仅清卡并回 `{ok:false,message:"已取消确认"}`。
- `ok=true`：先抢占会话回合租约，`patch` 与 `pending_confirm` 深合并后按 §5 二次校验；通过后清卡并提交，再以 `workflow_confirm` 注入重放回合，**入队唯一经 W6**（`enqueue_long_task`），W7 收尾。仅 W6 写入真实 `task_id` 才发送 `confirm_ack.ok=true`；回放未入队则恢复 `pending_confirm` 并发送 `error`，卡保持可再次确认。
- 权限与重复：仅 `pending_confirm_author_id` 对应成员可提交（他人 `UNAUTHORIZED`）；重复确认或已无待确认卡返回 `VALIDATION`（「无待确认卡」），并发已处理为 `CONCURRENCY`，均不重复入队。
- 前端提交 patch 前必须剥离 `confirm_author` 元数据。

`tool_approval_ack`（V1.70 恢复，仅在 `sessions.pending_confirm` 存在且 `meta.confirm_type="tool_approval"` 时有意义）：

- `action` 仅接受 `"approve"` 或 `"reject"`，`id` 必须匹配最近一张待审批卡；仅命令原发起成员（`pending_confirm_author_id`）可提交，他人 `UNAUTHORIZED`。
- 服务端在 `pending_confirm` 行锁事务内校验 owner / 卡种 / `id` / action 后**先清卡提交**（一次性 `resume_nonce` 消费即失效），再以原中断回合的 `thread_id` 经 `Command(resume=...)` 恢复 ToolNode；**resume 至多一次**——重复 ack / 并发 ack 在清卡后行锁读空 → `VALIDATION`（「无待审批卡」），不再次唤醒图。
- `approve`：ToolNode 放行执行（本机无 bwrap 时工具失败观察，H4 失败阶梯接管）；`reject`：ToolNode 收到拒绝不执行命令，产出 `ok=false` 观察，回合正常收尾。确认前与拒绝后均不得调用 Runner。
- 服务端回执为持久化 `tool_approval_ack` 事件，payload `{action, approval_id}`，向同一会话所有在线成员广播。

`clarify_reply`（V1.72 转正——PRD 前端 → 服务上行清单自始包含澄清问答，属契约恢复而非范围扩张；仅在 `sessions.pending_confirm` 存在且 `meta.confirm_type="clarify"` 时有意义）：

- 多题 `answers[]` 结构（一次作答）：`{id, answers:[{id, selected?:[label…], custom?:string}]}`；`id` 必须匹配最近一张待澄清卡，`answers[]` 逐题对齐澄清卡 `questions[]`（`id` 必须存在；radio/checkbox 的 `selected` 取值须为 `options[].label`；text 填 `custom`）；任一校验失败 → `error`(`VALIDATION`)，卡保留可重答。
- 服务端在 `pending_confirm` 行锁事务内校验 owner / 卡种 / `id` / answers 后**先清卡提交**（一次性 `resume_nonce` 消费即失效），再以原中断回合的 `thread_id` 经 `Command(resume=...)` 恢复 ToolNode 放行（resume 至多一次）；重复/并发 `clarify_reply` 在清卡后行锁读空 → `VALIDATION`（「无待澄清卡」），不再次唤醒图。
- 澄清卡不建任务、不入队、不占任务槽（仅 agent 子图工具提问中断；恢复后按答复续跑，回合终态仍由 `response.completed` 收口）。
- 服务端回执为持久化 `clarify_ack` 事件（payload `{ok:true,id}`），向同一会话所有在线成员广播。

> 下方斜杠规则与 V1.62 示例为历史资料；V1.72 起 `clarify_reply` 已转正为现行上行（见上文 `clarify_reply` 段），旧 `{id, answer}` 单文本结构不再接受（现行结构为多题 `answers[]`，前端按 ClarifyCard 问卷一次作答）。

```json
{ "event": "confirm_ack", "payload": { "ok": true, "patch": { "with_stress": false } } }
```

```json
{ "event": "cancel_task", "payload": { "task_id": "uuid" } }
```

```json
{ "event": "clarify_reply", "payload": { "id": "uuid", "answer": "用户回复文本或所选 option" } }
```

```json
{ "event": "tool_approval_ack", "payload": { "id": "toolcall_xxx", "action": "approve" } }
```

规则：

- `client_message_id` 可选，非空时最长 128 字符；同一会话同一键重复发送只回显已保存消息，不会启动第二轮 Harness。
- 同一会话同一时刻最多一张待确认卡（落库 `sessions.pending_confirm`，禁止只靠进程内字典）；仅 `confirm_author` 可以确认、拒绝或提交 patch，前端提交 patch 必须剥离该元数据。
- `clarify` 与 `confirm` / `tool_approval` 三类卡互斥语义（V1.72 B 路线，替代 V1.62「不写 `pending_confirm`、进程内追踪」历史语义）：澄清卡同样落库 `sessions.pending_confirm`（`meta.confirm_type="clarify"`）单行互斥（同一时刻至多一张），行锁 + 一次性 `resume_nonce` + resume 至多一次与审批卡同一套纪律；澄清卡不建任务、不入队、不占任务槽（仅 agent 子图 `ask_user_question` 提问中断，作答后按 `answers[]` 续跑原回合）。`clarify_reply.id` 必须匹配最近一张待澄清卡，否则清卡后行锁读空 → `error`(`VALIDATION`)。
- `tool_approval_ack` 只接受 `action=approve|reject`，`id` 必须匹配最近一张危险工具确认卡，且仅命令原发起成员可提交。服务端先持久化回执、再以同一 `thread_id` 的 `Command(resume=...)` 恢复 ToolNode；确认前和拒绝后均不得调用 Runner。该暂停状态与 `clarify` 同为单 API 副本/按会话粘性路由前提。（V1.70 恢复为现行上行事件，详见上文 `tool_approval_ack` 段。）
- `cancel_task` 权限与 REST cancel 相同；斜杠 `/cancel` 只取消**本会话**非终态任务。  
- 斜杠（含 `/stop`）走 `user_message`；V1.72 当前上行事件为 `user_message` / `confirm_ack` / `cancel_task` / `tool_approval_ack` / `clarify_reply` 五类。
- Direct 路径（`/help`、未知斜杠、图内防御提示）在业务事件后必须再发 `response.completed`：`/help` 为 `finish_reason=stop`，校验/防御为 `error`。`/cancel` `/stress` `/stop` `/compact` 由 `ws.py` 拦截的真实入口按各自事件收尾，不走 Direct。
- `/stop`：中止本轮 Harness 生成，不取消已 queued/running 任务；abort 为**会话级**（双标签同停）。共享会话仅本轮发起成员可执行。
- `/compact`：会话级上下文副作用，仅会话 owner 可执行。
- 会话已有非终态任务（含压测子任务）：新回合**不得**再发 `confirm`；未 ack 的旧卡确认按钮禁用。  
- 对话路径**不得**发出 `kind=stress` 确认卡。`/stress` = 质量任务卡且 `with_stress=true`。  
- Agent 进程禁止同步执行 `benchmark.run` / `rag.evaluate` / `testcase.generate` / `stress.run`。

---


## 4A. Agent Loop WebSocket v2（V1.81，2026-09-09）

本节按《AgentLoop后端架构设计》V0.6 §11 登记，独立于 §4 legacy 协议。
`SessionOut.engine_version` 仍可返回 `"legacy" | "agent_loop_v2"`，用于历史记录审计；
`POST /api/sessions` 仅接受且默认 `agent_loop_v2`，服务端固定写入该值。禁止通过
WS 或更新接口切换历史会话引擎，也不能创建新的 legacy 会话。
`/ws/agent/v2?ticket=...` 服务 AgentLoop；旧 `/ws/agent` 只允许显式携带既有
legacy 会话 ID，缺失 ID 必须关闭 4400，不能隐式创建会话。
沿用登录 Cookie 换取的单次短票，校验类型、jti、有效期、用户禁用状态与 auth_version；
失败关闭 4401。会话不可见/删除关闭 4404。不接受客户端 actor、凭据、沙箱路径。

V2.103 连接存续期认证：握手时记录成员 `auth_version`，之后的 `authorize`、`attach`、`snapshot`、`execute_command` 以及发送、轮询路径都携带并比较该版本。成员被停用、删除或 `auth_version` 变化后，命令实时授权失败并返回 `command.rejected`（`code=UNAUTHORIZED`，沿用既有权限拒绝文案，不回显内部异常）；读流、发送或运行任务因此失败时按既有路径关闭连接为 1011（会话不可见仍为 4404）。未携带 `auth_version` 的内部调用保持旧兼容。

### 4A.1 上行与协商

连接返回 `hello`、`capabilities`；客户端首个会话操作为 `subscribe`，以
`protocol_version=2` 明确协商。每连接至多订阅一个会话，换会话须先退订。
公共头严格为 `{protocol_version:2,type,request_id,session_id,data}`；
未知字段、旧 last_event_id、非整数游标、版本不匹配均拒绝，不回落旧协议。
request_id/session_id/交互标识为非空字符串，长度不超过 128；nonce 不超过 512。
单帧 UTF-8 上限 64 KiB；JSON 重复键、NaN/Infinity、隐式类型转换均拒绝。
客户端时钟不参与鉴权、TTL 或事件排序。

| type | data（未注明可选即必填） |
| :--- | :--- |
| subscribe | `after_cursor:int>=0=0, view:"semantic"="semantic"` |
| unsubscribe | 空对象 |
| turn.submit | `client_message_id, content`；可选 `attachment_refs:string[]=[], profile_id, reasoning_effort:off/low/medium/high/xhigh/max, agent_id`；`profile_id` 只能是平台协议档 ID，`agent_id` 只能是平台内置专家 ID（缺省/未知回落默认专家，V1.89），附件只接受平台引用，不接受路径、模型地址、密钥或任意供应商参数 |
| turn.cancel | `turn_id` |
| approval.respond | `interaction_id, turn_id, turn:int>=1, attempt_id, call_id, nonce, decision:allow/deny/always` |
| question.respond | 同上交互身份，改为 `answers:[{question_id,answer,custom?:string}]`（非空、问题 ID 不重复；custom 最长 16000 字符） |
| task_confirmation.respond | 同上交互身份，另 `spec_hash, decision:confirm/reject` |
| trace.subscribe | `after_seq:int>=-1=-1, catalog_etag?:string`；事实 seq 从 0 起，与 cursor 不同 |
| trace.unsubscribe | 空对象 |
| ping | `client_time?:string` |

`command.accepted/rejected` 使用 request_id 关联，data 包含接受结果或安全
`code/message`；accepted 不代表模型、工具完成。状态变更回执必须在事实/卡决定提交后发出。
幂等键为服务端 actor_user_id + session_id + request_id，摘要为规范 type/session_id/data
的排序 JSON SHA256（UTF-8，紧凑分隔，无 NaN，算法版本 1）。
同键同摘要返回既有回执，同键不同摘要拒绝；turn.submit 另以 client_message_id 去重。
幂等和接受事实处于同一 PG 事务；WS 不用内存缓存替代数据库唯一约束。
审批/回答/确认必须在事务内验证 owner、当前 turn/attempt/call、nonce、TTL、
spec_hash（任务确认）；重连和回放均不得重做工具或入队。
turn.cancel 只请求指定 Agent 回合停止，最终以 turn.end 确认为准，不能取消 Worker 任务。

### 4A.2 下行与字段隔离

2026-09-09 事实目录补充（catalog_version=3）：登记 Store 实际写入的
`runtime/command`，data 为 `{fingerprint,data,correlation}`；这是持久命令回执，
不是原始命令请求，不产生额外语义 cursor 或回放触发的 command.accepted。
`assistant/attempt_start` 增补可选 `history_selection`（algorithm、indices、
message_count、input_fingerprint）及 `fingerprint_algorithm="dsh-json-v1"`。
indices 为对 `history_upto_seq` 所界定的派生消息列表的零基有序选择，不是事实 seq。
旧事实可省略新增字段；传输版本仍为 2，当时 stream 目录保持 v2.1（当前为 `agent-loop-stream.v2.3`，见 §4A.5）。
上述追踪字段仅供已授权 trace；普通 assistant.start 继续只公开 header/history 引用。
runtime/command 的 trace 仅投影 fingerprint、接受结果身份和关联字段；原始 request、
请求凭据、header、opaque 状态与未登记扩展不得透传。事实目录 schema 本身不含凭据。

V2.103 `approval.requested` 字段登记：`data` 在既有 `interaction_id/nonce/name/expires_at` 基础上，可选增加 `permission_tier`（权限档位，如 `tier1`/`tier2`/`tier3`）、`risk_level`（工具定义级风险 `read/modify/network/code/long`，不表示具体命令一定破坏性）与 `display`。带 `args` 的审批事实按工具字段白名单重新生成安全 `display`（ToolDisplay v1：`version/title/registry_name/wire_name/format/truncated/target/arguments_preview/unavailable_reason` 等，预览最多 12000 字符，不含原始参数全文或密钥）；无 `args` 的旧/手工事实不生成 `display`，历史已持久化审批事实不回填。`approval.requested` 属受限交互类型，`interactions` 未授权时仍只发送 `data:{restricted:true}`。stream schema 保持 `agent-loop-stream.v2.3`，不升版本。

统一信封为 `{protocol_version:2,type,durability,session_id?,ts,correlation,data}`。
persistent 必须有 session_id 与正整数 cursor；transient/control 禁止 cursor。
request_id 仅 command.accepted/rejected 携带。
correlation 只接受 turn_id/turn/step/attempt_id/call_id/call_seq/task_id/source_seq；
source_seq 仅引用 Agent 事实，不替代 session_stream cursor。

| durability | type |
| :--- | :--- |
| persistent | user.message、turn.start/end、step.start/end、assistant.start/message/end/retry、tool.call/dispatch/result、task_plan.updated、approval.requested/resolved、question.requested/resolved、task_confirmation.requested/resolved、execution.quarantined/reconciled、task.queued/progress/report/end、session.updated、context.trimmed、context.usage、runtime.error |
| transient | assistant.text.delta、assistant.reasoning.delta、trace.chunk |
| control | hello、capabilities、schema.catalog、command.accepted/rejected、subscribed、replay.completed、resync.required、pong、trace.event |

语义字段采用白名单投影；工具内容与原始参数保留在事实存储，tool.result 仅发送
name/status/synthetic/display/error_code/exit_code 等展示字段，六态为
succeeded/failed/denied/cancelled/not_started/outcome_unknown。
assistant/message 事实稳定产生 assistant.message 和 assistant.end 两个 projection_kind；
失败/放弃 assistant/attempt 产生 assistant.end，不能依赖瞬态 end。
assistant.message 的工具列表只投影调用身份和名称，不携带 args/arguments_raw。
失败的 assistant.end 可选携带 error_code（平台标准码）和 error_message（固定中文安全摘要）；
额度耗尽为 BUDGET_EXCEEDED，上下文超限为 VALIDATION，限流、鉴权、模型不可用与服务异常为 UPSTREAM。
错误只发送平台标准错误码与固定安全摘要；未知异常不得外发原文、SQL 或 traceback。
system、protocol_state、provider_options、密钥、请求头和原始上下文不进入普通语义或 trace 帧。

每连接发送前重查 ACL；普通语义帧与流式增量可复用短时 ACL（1 秒），`RESTRICTED_TYPES`（`approval`/`question`/`task_confirmation` 的 `requested`/`resolved`）与 `resync.required` 帧发送前实时 `authorize`、不复用缓存；`trace.*` 保持逐帧实时授权，轮询读流时普通订阅复用短时 ACL、trace 订阅每轮实时授权。无权看交互的 persistent 帧以相同 cursor 的 `data:{restricted:true}` 占位；reasoning 字段/增量需独立授权。
trace 需显式订阅和 trace ACL，即使控制者也不自动拥有；发送事实的独立诊断副本，
保留脱敏后的参数形状与 schema/producer/correlation，通用递归凭据脱敏叠加事件敏感路径，
继续剔除 system/protocol_state/raw/header/原始历史/异常原文/nonce；不等于开放内部请求正文。
trace.event 的 `data:{source:"history"|"runtime",event:{seq,type,ts,data}}` 使用 after_seq，
不更新 semantic cursor；撤权立即停止 trace，撤销会话可见性关闭连接。

### 4A.3 快照、背压与运行时边界

attach 在建立回放前检查持久开放回合；只在已成功取得释放的 PostgreSQL writer lock
后补齐 `turn.end(reason="interrupted")`，锁仍被存活实例持有时只回放而不接管。随后注册
瞬态接收，再在一致性快照读高水位 H 和最早保留 cursor。
subscribed 返回 `{cursor:H}`；合法游标只回放 (after_cursor,H]，然后
replay.completed `{cursor:H}`，再发送连续的 >H 已提交前缀。
持久读取按 cursor 排序并校验连续性，重复行去重；不能依通知先后推进 cursor。
不存在、超水位、早于保留窗口的游标返回 resync.required：
`{cursor:H,snapshot:<H对应的授权状态>}`，本次停止回放与写命令；
客户端替换快照后重新 subscribe(after_cursor=H)，不得再追加 <=H 历史。
重放不调用 execute_command；增量丢失由最终 assistant.message 校正。

每连接有界发送队列和分页读取；优先丢瞬态，持久/控制帧仍超限时关闭 4408，
send 超时同样关闭 4408。Runtime 的事实提交不等待网络。
断连/退订调用 detach；仅释放并取消该连接实际控制的活动回合，观察者不取消，
重连/重复命令不自动抢占旧控制权。接收循环只等短事务接受结果，不 await 整轮图。

### 4A.5 前端展示增量（V1.81，2026-09-09）

- `GET /api/sessions/agent-ui` 返回草稿能力；`GET /api/sessions/{id}/agent-ui` 复验会话可见性与 v2 引擎。响应 `version=1, enabled, profile, profiles, agent, agents, allowed_efforts, default_effort, permissions{write,trace,reasoning,interactions,settings}, controller{active,owned_by_actor}, attachments`。`profile` 与 `profiles[]` 同形，均只包含 `id,name,version,model,protocol,allowed_efforts,default_effort`；服务端逐档通过同一 resolver 校验，绝不返回 base_url、API Key 或供应商参数。顶层 `allowed_efforts/default_effort` 保留为默认协议档兼容字段。controller 不授予当前连接控制权。
- V1.89：`agent` 为当前选中的专家 ID（已有会话取最近一轮 `user/message` 事实的 `extensions.expert_id`，无记录回落默认专家 `general`；草稿恒为默认），`agents[]` 为可选专家投影，每项仅 `id,name,description,badge,default`——**不返回**专家提示词正文与工具视野。专家由平台内置（随代码版本分发），`agent_id` 缺省或传未知值时服务端回落默认专家，不因该可选字段失败；专家只收窄工具范围，不改变权限、错误契约与任务状态机。
- 每次 `turn.submit` 都以提交的 `profile_id` 与 `reasoning_effort` 重新解析协议档；协议档不存在、未声明 Agent 用途、无有效凭据或思考档位不支持时返回 `VALIDATION`。前端本地偏好只能辅助预选，不能替代服务端解析。
  - V1.83：省略 `reasoning_effort` 时，若全局思考偏好不被该模型支持，使用经 resolver 验证的 `off`，`agent-ui.default_effort` 和实际请求保持一致。显式提交不支持的档位仍返回 `VALIDATION`。DeepSeek/Qwen 的 Anthropic 兼容请求在 `off` 时实际发送 `thinking.type=disabled`；收到的空签名思考块按兼容模型无损保留，不强套 Claude 非空签名规则，跨模型回放校验仍有效。
  - V1.85：Anthropic 兼容 DeepSeek V4 flash/pro（含日期版本）公开共同有效档位 `off/high/max`，开启时发送 `thinking.type=enabled` 与 `output_config.effort`，不把别名映射伪装成独立强度。Qwen3.6 Flash（含日期版本）使用 `thinking.budget_tokens` 表达五档预算，沿用平台 20%/40%/60%/75%/80% 比例、最低 1024 token；从总输出预留中扣除思考预算后下发正文 `max_tokens`，总预算不增加。输出预留不足时只公开 off。其他模型保持原能力边界；前端仅按服务端候选渲染，只有一个候选时明确显示不可调节。
  - 传输边界：模型配置管理走 REST，浏览器回合走 `/ws/agent/v2`；平台到模型根据协议档使用 HTTP(S) POST + SSE（Anthropic `/v1/messages`、OpenAI Chat `/chat/completions` 等），不将浏览器 WS 地址作为模型接口。思考强度随 `turn.submit` 冻结，经同一 resolver 转成 SDK 请求体。
- `attachments{upload_suffixes,inline_suffixes,image_suffixes,max_bytes,max_image_bytes,content_required}`：上传、模型内联和图片能力分开；模型实际是否支持视觉仍以供应商为准。附件正文不能为空；音频和旧 Office 仅元信息。历史附件按 `file_id` 使用已有 `/api/files/{id}` 和 `/content` 授权接口，不公开磁盘路径。
- `tool.call/result.data.display` 为 ToolDisplay v1：`version,title,registry_name,wire_name,arguments_preview,result_preview,target,format,truncated,unavailable_reason`，预览最多 12000 字符。参数按工具字段白名单生成，失败仅公开错误码；未知工具有明确缺失说明，不开放任意内部结果。V1.94 仅对原生 `task` 追加可选 `task:{goal:string,steps:[{title:string,status:"pending"|"in_progress"|"completed"}]}`；前端抽屉只消费该结构化投影，不能从预览文本猜测或关联 Worker `task_id`。
- V2.103 `approval.requested.data` 可选携带 `permission_tier`、`risk_level` 与结构化 `display`（ToolDisplay v1，含 `target/arguments_preview/truncated/unavailable_reason` 等）。审批抽屉展示权限档位、风险等级、目标与安全参数预览，超长时提示截断，`unavailable_reason` 说明无展示字段；旧形状或非对象 `display` 回退原始 JSON，不因缺字段报错。`risk_level` 仅表示工具定义级风险，不据此推断具体命令是否破坏性；无 `args` 的旧/手工事实不生成 `display`。
- `assistant.start.data.request_summary` 提供实际 `model,provider,protocol,profile_id,profile_version,reasoning_effort,max_tokens,input_fingerprint,tools[{name,description,parameters}],context_meter`。其中 `parameters` 是本次真实发送给模型的受限 JSON Schema 根对象，`description` 是注册工具描述；前端轨迹的 Schema 页直接消费此快照，旧事实中的 `parameters_schema` 仅作只读兼容。context_meter 为实际请求的同源序列化估算，字段 `basis,estimated,profile_version,input_fingerprint,history_upto_seq,capacity,input_tokens,reserved_output_tokens,breakdown`；`basis="serialized_request.v2"` 时 `breakdown` 为 `system_prompt,conversation_messages,tools,mcp,skill,memory_files` 的非负整数映射，六项严格合计 `input_tokens`。Skill/记忆文件未实际注入时必须为 `0`；旧事实缺统计时为 null，不显示为 0。
- `assistant.message.data.reasoning_preview` 为持久思考正文，仅 reasoning ACL 允许时发送。禁止出现在普通 trace 或撤权后的快照里。可选 `usage` 仅保留上游归一化 token 字段；可选 `latency_ms` 是该模型流的真实毫秒耗时，不含工具执行。缺字段表示上游未返回，前端不得补造。`question.resolved` 增 `outcome,answers`（仍受 interactions ACL）。
- 恢复快照增加有序 `timeline`（完整语义信封，受逐帧 ACL）；与 H 和当前用户权限在同一行锁事务读取。旧分组投影保留，记录增 `first_cursor`，新 reader 以 timeline 为权威，禁止重复追加 messages。
- `question.respond.answers[].answer` 接受字符串或字符串数组；多选使用标签数组，包含逗号的标签不切分。旧字符串多选仍兼容逗号编码。数组只允许用于 checkbox，多选规范化后复用 validate_answers。V1.96 新增可选 `custom:string<=16000`：它是“其他，请填写”的独立文本，允许与 checkbox 的已登记标签并存，绝不作为未登记 label 参与选项校验；旧客户端缺省该字段时行为不变。
- 同一连接对相同 session 再次 subscribe 仅重启读取流，保留控制权；跨会话须退订。附件元数据与内容接口复验上传者或可见会话引用权限，未知/无权限统一 NOT_FOUND。

### 4A.4 主服务注入契约

路由从 `app.state.loop_service` 获取 `app.agent.loop_service.LoopService`。
主服务 main.py 已接入 LoopService 生命周期。缺服务关闭 1013，不启用内存回退实现。
WS 类型定义在 `routers/ws_v2.py`：`WsPrincipal(actor_id,auth_version)`、
`WsAccess(write,trace,reasoning,interactions)`、
`StreamSnapshot(cursor,earliest_cursor=1,state={})`、`Command`、
`CommandReceipt(data,correlation={})`。下列方法均 async：

| 方法 | 返回/责任 |
| :--- | :--- |
| authenticate(ticket:str) | WsPrincipal(actor_id, auth_version)；复用旧短票消费及用户校验，返回服务端 actor ID 与握手认证版本 |
| authorize(actor_id,session_id,*,auth_version=None) | WsAccess；复用 session ACL，验证引擎版本；提供 auth_version 时同时比较成员当前认证版本，不一致或停用/删除抛 UNAUTHORIZED「成员不可用」；权限变化实时读取 |
| attach(actor_id,session_id,connection_id,on_transient,*,auth_version=None) | 注册 Callable[[dict],None]；先按 authorize 复验；仅在取得已释放 writer lock 时结算硬重启遗留回合，绝不转移存活控制权 |
| snapshot(actor_id,session_id,*,auth_version=None) | StreamSnapshot；先按 authorize 复验；state 经授权，与 cursor 同一数据库快照 |
| read_stream(session_id,after_cursor,limit) | list[dict]，完整 persistent 信封、按已提交 cursor 升序 |
| read_trace(session_id,after_seq,limit) | list[dict]，规范事实、按 seq 升序 |
| execute_command(actor_id,connection_id,command,*,auth_version=None) | CommandReceipt；先按 authorize 复验；行锁事务幂等接受、校验控制权/交互、调用 Runtime 快速 start_turn/cancel；不 wait 整轮 |
| detach(actor_id,session_id,connection_id) | 幂等注销瞬态订阅；仅 owner connection 请求 Runtime.cancel |

`app.agent.events.project_fact(fact)` 返回除 cursor 外完整 persistent 信封列表（含稳定 projection_kind）；稳定 projection_kind 与源事实 ID 联合去重。
主服务在事实同事务分配 cursor，用
`persistent_frame(session_id,cursor,projection,ts=...)` 形成 session_stream 信封。
非展示事实不投影，trace 另从事实分页读取。状态、消息投影、seq/cursor 由 PG
会话行锁事务统一提交；不新增第二套数据库访问层。

### V1.80 修改代码文件与作用清单

| 文件 | 作用 |
| :--- | :--- |
| backend/api/app/routers/ws_v2.py | 新 v2 严格命令解析、可注入服务、回放、背压、逐连接 ACL |
| backend/api/app/routers/sessions.py | 新会话固定 AgentLoop，并输出脱敏的可选协议档及逐档思考能力 |
| backend/api/app/agent/loop_wiring.py | 每回合按 profile_id 重新校验 Agent 用途、凭据、模型和思考强度 |
| backend/shared/models.py / backend/api/migrations/versions/8f9a2c4d6e01_新会话默认使用agentloop.py | 会话数据库默认值改为 agent_loop_v2，保留历史 legacy 行 |
| backend/api/app/agent/events.py | v2 事实投影、信封、诊断脱敏纯函数 |
| backend/api/tests/test_loop_ws*.py | v2 契约、回放、幂等服务边界、权限与断连回归 |
| backend/api/app/harness/contracts/loop_events.py | 源完整事实目录、schema descriptor、producer、correlation 与缓存 ETag；平台新增事实登记 |
| backend/api/app/harness/security/loop_redaction.py | 源通用递归敏感字段、凭据值和 JSON Pointer 路径脱敏；ordinary 与 trace 分开 |
| docs/AI测试与评估平台-API.md | V1.80 固化 AgentLoop 单入口、协议档安全投影与逐回合模型选择契约 |

### V1.81 修改代码文件与作用清单

| 文件 | 作用 |
| :--- | :--- |
| backend/api/app/agent/loop_service.py / routers/ws_v2.py | 安全重连恢复：释放 writer lock 后结算 interrupted，存活实例不被接管 |
| backend/api/app/agent/loop_wiring.py | 所选协议档 overlay 的核心优先、动态缓存边界和读取期安全校验 |
| backend/api/app/harness/execution/task_tools.py | Agent task.create 与 REST 的共享协议档使用口径一致 |
| backend/api/tests/test_loop_wiring.py / test_loop_integration_pg.py / test_loop_tools_task_prepare.py | 恢复锁竞争、后续回合、overlay 与共享协议档回归 |
| .github/workflows/ci.yml | 三组 Loop PostgreSQL 夹具与 Runner Ubuntu 回归 |


## 5. 任务规格 TaskSpec（`POST /api/tasks` 与内部 `task.create` 共用）

当前新建仅支持用例生成；旧评测与压测字段保留在历史任务快照中，不再作为可下单能力。

```json
{
  "kind": "testcase",
  "case_source": { "file_id": "uuid" }
}
```

| 字段 | 必填 | 校验 |
| --- | --- | --- |
| `kind` | 是 | 当前固定为 `testcase`；其他值返回 `VALIDATION` |
| `case_source` | 是 | `{file_id}` 或 `{text}`，二选一；文件须属于当前成员 |
| `max_count` | 否 | 用例生成数量，整数 1–80；缺省 45 |
| `strategy_weights` | 否 | 六类策略整数百分比，各 0–100，合计 100；缺省 40/25/15/10/5/5 |
| `session_id` | 否 | 可见的有效会话；同一会话内任务串行 |

REST `POST /api/tasks` 与 Agent 的内部 `task.create` 均受同一用例生成门禁约束。旧压测会签、手动发压及质量任务成功后派生压测均已停用。

---

## 6. 内部 MCP 执行基础设施（浏览器只读）

`platform.tasks` 当前注册 `task.create` / `task.status` / `task.cancel`，用于未来恢复 ToolNode 时的受控任务队列桥。V1.64 Agent 不调用 MCP 或原生工具；`GET /api/mcp/*` 只展示已注册基础设施和健康状态，不能表示浏览器或当前 Agent 可执行。`task.create` 与本节 TaskSpec 共用 Pydantic 校验，`task.cancel` 对终态幂等返回现状。

> 下表其余工具为历史扩展规划，当前未挂载，不能伪装为可调用。

| 工具 | 类型 | 入参 | 出参 | 阶段 |
| --- | --- | --- | --- | --- |
| `model.list` | 短 | — | `{items:[{id,name,protocol,model}]}` 无 Key（`model` 仅供展示） | M1 |
| `dataset.list` | 短 | — | `{items:[{id,name,version,row_count}]}` | M2 |
| `kb.list` | 短 | — | `{items:[{id,name,doc_count}]}` | M3 |
| `task.status` | 短 | `task_id` | 当前 `status`、`progress`、`report_id`（只读，不等待终态） | M1 |
| `report.get` | 短 | `report_id` | 摘要 + 下载路径 | M2 |
| `task.create` | 短 | TaskSpec（`kind` 必填） | `{status: queued, task_id, kind}`；经门禁直接入队，会话/用户归属平台注入 | M1 |
| `task.cancel` | 短 | `task_id` | 取消非终态；终态幂等返回现状 | M1 |
| `dispatch.overview` | 短 | — | Worker 数 / 队列 / 策略（与 `GET /api/dispatch/overview` 同源摘要） | M1 迷你轨 |
| `audio.speech_recognition` | 短 | `file_id`（本轮 wav/mp3 音频，由系统绑定）；`language?`（`auto|zh|en`，默认 `auto`） | `{transcript, language, model, file_id, filename, content_type, size}`；禁止回传音频 Base64 | 对话同步 |
| `audio.speech_synthesis` | 短 | `text`（必填；模型未给时从用户原话剥离「帮我输出音频」等命令前缀/引号/冒号后抽取朗读稿）；`mode?`（`preset|voicedesign`）；`style?`；`model?`；`voice?` | `{file_id, filename, content_type, size, model, mode, content_url}`；`content_url` 为 `/api/files/{id}/content`，禁止回传音频 Base64 | 对话同步 |
| `audio.voiceclone` | 短 | `text`（朗读稿，必填）；`file_id`（本轮 wav/mp3 参考音，缺省取本轮最后一段音频附件）；`style?`（可选语气） | `{file_id, filename, content_type, size, content_url}`；禁止把音频 Base64 写入 `tool_result` | 对话同步 |
| `image.generate` | 短 | `prompt`（文本或本轮图片附件） | `{file_id, filename, content_type, size, content_url}`；禁止回传图片 Base64 | 对话同步 |
| `testcase.generate` | 长 | `file_id` 或 `text` | `case_set_id` | M2 |
| `testcase.confirm` | 短 | `case_set_id, edits?` | 状态 succeeded | M2 |
| `benchmark.run` | 长 | TaskSpec 评测段 | `report_id` | M2（M1 mock） |
| `rag.evaluate` | 长 | TaskSpec RAG 段 | `report_id` | M3 |
| `stress.run` | 长 | `parent_task_id` + `stress` | `report_id` | M4 |

V1.64 Agent 不调短工具：原生 `task` 与 MCP `task.create/status/cancel` 均为已注册但未接线的执行基础设施。恢复 ToolNode 前，任务只能通过 REST 控制面或 WS `cancel_task` 管理；长工作仍仅由 Worker 执行，API 进程不得同步运行 benchmark、RAG、testcase 或 stress。

JSON Schema 冻结点：短工具 M1 W4；音频工具输入以本节为准，结果只回安全文本/文件元数据；评测长工具 M2 W6；RAG M3 W10；stress M4 W13。禁止新增 REST 代理或浏览器直连上游音频服务。

---

## 7. 压测进程指标（浏览器不调用）

`GET {stress}/metrics`  
内网；Basic 或 IP 白名单；**不**暴露公网；**不**走 Cookie。

- 前缀 `ai_eval_stress_`  
- label：`env,model,task_id`  
- Prometheus `job=ai-eval-stress`  
- 任务结束后 10min 停止该 `task_id` 序列  

前端曲线只用 `GET /api/tasks/{id}/stress-series`。

---

## 8. 按里程碑必须可联调的接口

| 阶段 | 必须就绪 | 门禁相关 |
| --- | --- | --- |
| M0 | `GET /api/health` | Compose |
| M1 | 认证、me、users、files、profiles、check、sessions（含 messages+events+pending_confirm+context_meter）、tasks CRUD/cancel/rerun、WS 全事件、settings（agent_profile_id）、`GET /api/agent/prefs` | 对话下单 mock；断线补发；协议档 |
| M2 | datasets、rows、case-sets confirm/export/map(dataset)、reports、share、baseline、budget 停、slash-commands 完整 CRUD | 对比报告；待补全；表单 POST /tasks；自定义斜杠 |
| M3 | kb、docs、gold-qa、map(gold_qa)、RAG 报告字段、Judge 可选 | Hit Rate@5 |
| M4 | settings.stress/notify、approve-stress、stress-series、解读只读 report_id | 先评后压；Grafana 同 task_id |

---

## 9. 明确不提供的接口（V1.0）

| 不要做 | 原因 |
| --- | --- |
| 对外 Open API / 长期 API Token | F-CM-08 V1.1 |
| `/api/chat/completions`、把 LightRAG 伪装成 Chat | F-RAG-01 |
| 改系统提示词、外部 MCP 管理、Ask/Plan（指产品级 Ask/Plan 功能，非 Harness 内部 `plan` 事件/PlanArtifact 下发） | PRD 4.2 |
| 未经契约评审新增 WS 上行或事件 kind（斜杠必须走 `user_message`；V1.72 上行事件为 `user_message` / `confirm_ack` / `cancel_task` / `tool_approval_ack` / `clarify_reply` 五类，新增/恢复以上行须先经契约评审并在 §4.4 留档） | F-AGT-02 |
| 删除会话 | PRD 未要求 |
| 独立审计页对应的写操作以外的产品 UI | 仅 `GET /api/admin/audit-logs` |
| 浏览器直连 MCP 或 `/metrics` | 安全边界 |
| Postman / Markdown 接口解析专用上传类型 | 用例输入 P1 |

---

## 10. 前端实现约束（对应设计规范）

1. `frontend/src/api/http.ts` 只封装本文 §3 路径；`ws.ts` 只封装 §4。  
2. 确认卡 / TaskSpec 默认值仅由 `backend/api/app/agent/defaults.py` 维护，语义对齐 §5；前端直接按服务端下发的 confirm / TaskSpec 渲染，不再另存 `schemas/confirmCard.ts` 副本，也不得在组件中另备第二套默认值。
3. 错误码文案用 §1.3，不硬编码第二套。  
4. 不发明本文没有的 query 参数来「先用着」。缺字段提 PR 改本文。  
5. ContextMeter 只读 `GET .../messages` 的 `context_meter`；自定义斜杠只打 `/api/slash-commands`，禁止 localStorage / admin settings 冒充。

## 11. 后端实现约束

1. OpenAPI（内部）从本文生成或手写，但 **对外不发布**（非 F-CM-08）。  
2. Worker 与 Agent 调同一 MCP，不另做一套 REST 给 worker 跑评测（worker 可进程内调）。  
3. 协议档 URL、模型 ID、API Key 写入按 profile 隔离的受控环境文件；GET 不回显；日志与 `agent_trace` 不落 Key / Cookie / 密码。
4. 状态机与取消语义见 PRD 3.3；先评后压由 worker 创建子任务，不要求前端二次 `POST /api/tasks` kind=stress（`prod` 除外走会签）。  
5. 业务失败只抛 `AppError`（十码）；WS 与 REST 同一错误体。未捕获异常归一 `INTERNAL`，堆栈只进日志。  
6. `api` 进程禁止 `time.sleep` 评测、禁止同步跑长 MCP、禁止在 `confirm_ack` 里等到 Worker 终态；Harness 不得阻塞 WS `receive` 循环。  
7. 待确认卡落 `sessions.pending_confirm`，禁止只靠进程内 `_PENDING_CARDS`。

---

## 附录 A  一致性检查记录（V1.3）

检查对象：PRD V1.6.3、设计规范 V1.2、总计划 V1.0、前端计划 V1.3、后端计划 V1.3、本文。

### A.1 PRD 5.9 摘要 vs 本文

| 5.9 原文 | 本文 | 一致？ |
| --- | --- | --- |
| login/logout | §3.2 | 是 |
| GET/POST users | + PUT、status、reset-password、activity summary | 补全（F-CM-03 停用/重置密/活动聚合） |
| GET/POST files | + GET `{id}` | 补全 |
| CRUD profiles | + check | 补全（规范连通性） |
| CRUD datasets / case-sets / confirm | + upload/rows/map/export | export 在 5.4.1；map 在 5.4.2 |
| CRUD kb / documents / gold-qa | + 删文档、gold upload、is_core | 补全（PRD 2.1） |
| tasks POST/GET/cancel/rerun | + approve-stress、stress-series | 补全（F-ST） |
| reports GET/share | + fmt=md、baseline、share query | md/基线在功能表 |
| admin settings GET/PUT | 字段分 M1/M4 | 是 |
| ws-ticket + GET /ws/agent | §4 | 是 |

5.9 **未列**、本文有、且计划已承认的补全：`/api/health`、`change-password`、`/api/auth/me`、`/api/sessions*`、`audit-logs`。均为正文已有能力的落地路径，不是新产品。

### A.2 WebSocket vs PRD 5.1.3 / 规范 §7

事件名集合完全一致。上行仅三条。`progress` 四字段，不扩展曲线。心跳 30s、短票、`last_event_id` 补发：一致。

### A.3 TaskSpec vs PRD 5.1.2 / 规范 §6

必填列一致。本文仅 **增加可选** `run.k`、`run.use_judge`（计划已声明冻结方式），不改必填语义。

### A.4 错误码 vs PRD 5.5 / 规范 §7.3

十个 code 一致；文案与规范一字对齐。

### A.5 前端计划 §3.1 vs 本文 §2

原前端表有、本文保留。本文多出并需回写计划的：

- `GET /api/auth/me`  
- `PUT /api/users/{id}`、`POST /api/users/{id}/reset-password`（计划写“停用/重置密”未写路径）
- 会话方案 A 从「周三二选一」改为冻结  
- `POST /api/datasets/{id}/upload`、`GET .../rows`  
- `POST /api/case-sets/{id}/map`  
- `POST /api/kb/{id}/gold-qa`
- `DELETE /api/kb/{id}/documents/{doc_id}`
- `GET /api/files/{id}`  
- `GET /api/files/{id}/content`  

后端计划多出的 `GET /api/admin/audit-logs`、`GET /api/health`：前端不强制调用，一致。

### A.6 角色 vs PRD 2.1

单一 `member` 可访问 V1.0 工作台与配置；分享免登录仅只读报告；`prod` 须非创建者会签；任务取消限创建者：一致。

### A.7 内部边界

MCP 浏览器不调：与 PRD 3.1、前端计划「禁止把 MCP 当 REST」一致。  
`/metrics` 浏览器不调：与 F-ST-04、前端 F-ST-04「正确不排」一致。

### A.8 发现的文档间隙（检查时已在本文冻结，计划需回写）

1. 登录后刷新身份：PRD 未写 `GET /api/auth/me`，SPA + Cookie 必需 → 本文补全。  
2. 用户停用/重置密：5.9 只有 GET/POST users → 拆 PUT 与 reset-password。
3. 会话 REST：计划二选一 → 冻结方案 A。  
4. 数据集覆盖上传、待补全行、用例映射：功能有、5.9 无独立路径 → 本文给出。  
5. `CONCURRENCY`：PRD 超限保持 queued，与「错误码」并存 → 本文规定默认仍创建 queued，不把该码当创建失败。

检查结论：本文与 PRD 功能无冲突；与 5.9 的差异均为已声明补全。前端计划 / 后端计划已回写为「以 API V1.3 为准」（会话方案 A、`run.k`、`run.use_judge`、`GET /api/auth/me`、目录/摘要/调度事件）。

### A.9 V1.4 Agent 增量（相对 V1.3）

自 Agent 说明书 V1.1 回写，**不是**新产品范围（仍是 F-AGT-01/02/03/04/06 的落地路径与可选 payload）：

| 增量 | 本文位置 |
| --- | --- |
| `GET .../messages` 必带 `events`，增 `pending_confirm` `context_meter` | §3.4 |
| `GET /api/agent/prefs`（只读，ack 后服务端写） | §3.4 |
| `GET/POST/DELETE /api/slash-commands`（M2 CRUD） | §3.4 |
| `thought`/`tool_result` 可选 `latency_ms`；`thought` 可选 `stage` `skill_id` | §4.3 |
| WS 关闭码 4401/4404；`/stop` 走 `user_message` | §4.1 / §4.4 |
| 对话不得发 `kind=stress` 确认卡；短工具含 `dispatch.overview` | §5 / §6 |
| 能力未启用 = `VALIDATION` 400，禁止 409 冒充 | §1.3 |

---

## 12. 原型数据源与真实联调约定（V1.3，开发前必读）

本节以 `Web-Prototype/` 现状为准，解决原型中“页面看起来有数据”与“浏览器确实调到了 API”混在一起的问题。它不改变 PRD 功能范围，也不要求本次修改业务项目代码。

### 12.1 三类数据必须分开

| 类型 | 可以包含 | 存放/使用规则 | 不可以包含 |
| --- | --- | --- | --- |
| 静态 UI 配置 | 路由、导航、状态/指标枚举、文案、颜色令牌、表头、表单默认约束 | `assets/app.js` 的枚举和页面布局；随前端包发布 | 业务实体、KPI、任务、报告、用户、协议档、白名单 |
| 显式 Mock | `MOCK_SEED` 中的示例业务实体和 Mock 响应 | 仅 URL `?data=mock` 或 `localStorage.ae_data_mode=mock` 时载入；仅用于走查/视觉验收 | 作为 API 失败后的自动回退；用于演示“已联调” |
| 实时 API 数据 | 所有业务实体、列表、详情、图表序列和可写表单 | 默认模式；统一经 `assets/api.js` → `/api`；响应写入页面缓存后渲染 | `localStorage` 长期 token、将失败替换为假成功 |

`Web-Prototype/assets/api.js` 的默认模式是 `live`。网络失败、非 2xx、未登录均向调用页抛出结构化错误；不得退回 `MOCK_SEED`。顶栏的“实时 API / 示例 Mock”标识是验收证据，不是可随意隐藏的装饰。

### 12.2 原型启动与接口地址

| 场景 | 地址/操作 | 预期 |
| --- | --- | --- |
| 同域开发 | `http://<web-host>/...`，反代 `/api` 到 API 服务 | 默认实时调用，Cookie 使用 `credentials: include` |
| 分离开发 | 页面 URL 加 `?apiBase=http://localhost:8000/api`（或启动前设置 `window.AE_CONFIG.apiBase`） | REST 指向该服务；后端须允许准确 Origin 和凭据 CORS |
| 视觉走查 | 页面 URL 加 `?data=mock` | 仅加载 `MOCK_SEED`；顶栏显示“示例 Mock” |
| 不可接受 | 直接双击 `file://` 后把异常吞掉 | 页面必须显示加载失败；不能声称已接 API |

临时兼容说明：当前后端已有的 `GET` 列表有些直接返回数组，而本契约冻结 `{items,total}`。原型客户端会把“顶层数组”归一为列表对象，避免阻塞本轮走查；这不是后端长期豁免。M1 完成后所有列表必须按 §1.1 返回分页对象。

### 12.3 当前实现审计（2026-08-18，只读检查）

下表是对当前 `backend/api/app/routers/` 的实现覆盖检查，不代表目标契约已经完成；本次未修改这些项目代码。

| 域 | 已有实现 | 与 V1.3 的关键缺口 | 首个阻塞里程碑 |
| --- | --- | --- | --- |
| 健康、认证 | health；login/logout/me/ws-ticket | 改密接口、Cookie 名/12h 口径、续期与统一错误体未对齐 | M1 |
| 成员 | 无 `users` router | 成员列表、状态、重置密码、审计查询全部缺失 | M1 |
| 会话/Agent | WS 会建立会话并发最小确认卡 | `/api/sessions` 及消息回放缺失；WS 事件/重放/上行协议未完整对齐 | M1 |
| 协议档 | profiles 的 list/create/delete | get/update/check、用途/密钥不回显、审计与统一列表响应缺失 | M1 |
| 任务 | create/list/get/cancel/rerun | TaskSpec 校验、分页对象、events、worker 状态机与权限口径未完整对齐 | M1–M2 |
| 数据集 | list/create/delete | 详情、版本上传、行 CRUD、AI 生成、统一响应缺失 | M2 |
| 用例、报告 | 无对应 router | 全部接口与实体缺失（2026-08-18 起用例域按 §3.8 落地，含行级 `ai-fill` 补全） | M2 |
| KB/RAG | 独立 LightRAG `/health`、`/query` 骨架 | 平台 `/api/kb*`、文档、黄金 QA、报告关联缺失 | M3 |
| 调度 | `dispatch` router（overview/workers/config/events）已按 §3.13 落地 | 调度事件由 worker 执行侧写入；压测治理白名单/会签/曲线缺失 | M1/M4 |
| MCP、Skills | `GET /api/mcp/tools` 只读清单已落地 | 外部 MCP 与自定义技能按 §3.6.1/§3.6.2 保持能力未启用 | M1 |

结论：原型的接口名称此前大部分已列出，但不能视为“已接入”。本节与后端计划的 M0–M4 清单共同作为实现差距清单。

### 12.4 原型 API 客户端冻结项

| 项 | 冻结处理 | 后端配合 |
| --- | --- | --- |
| 任务重跑 | `tasks.rerun(id)` → `POST /api/tasks/{id}/rerun`；不得在浏览器拼造旧任务配置 | 后端从旧任务快照复制并生成新 ID |
| 会话删除 | owner 调 `DELETE /api/sessions/{id}`，成功 204；只软删除 | 有生成、待确认卡或非终态任务时返回 `VALIDATION`，历史任务/报告仍在用例页生成记录的只读历史入口保留 |
| 上传 | `FormData` 不设置 JSON Content-Type；数据集走 `/datasets/{id}/upload`，KB 走 `/kb/{id}/documents` | 返回文件/版本/异步处理状态，不能只返回 `{ok:true}` |
| WS | 从 REST 短票换取连接；支持 `session_id` 与 `last_event_id` | 不接受长期 token；按 §4 补发事件 |
| 缓存 | `AE.DB` 只是一页内响应缓存，实时模式初始为空 | 写操作成功后返回资源或前端重新拉取；禁止依赖原型样本 ID |

### 12.5 页面联调最小验收

| 页面 | 首次真实读 | 最小真实写 | 通过条件 |
| --- | --- | --- | --- |
| login | `GET /auth/me`（刷新后） | login / change-password | Cookie 生效，刷新仍能识别身份 |
| agent | sessions、profiles、datasets/KB | 创建会话、确认卡 `POST /tasks` | 断线重连后按 event_id 补发，不伪造任务成功 |
| tasks | `GET /tasks` | cancel / rerun | 筛选、详情、状态均来自服务器；重跑 ID 改变 |
| datasets / cases | 各自列表和详情/行 | 上传、保存、确认/映射 | 刷新后版本和编辑结果仍存在 |
| report | reports、samples、stress-series | share / baseline | 无报告时显示空/错误态，不能用静态报告顶替 |
| kb | KB、文档、黄金 QA | 上传、查询、黄金 QA 覆盖 | 检索结果中的 doc ID 可追溯 |
| 管理与调度 | profiles/settings/workers/whitelist | check、更新治理、白名单 | 敏感字段不回显；变更可审计 |

### 12.6 原型逐页还原新增契约（V1.3）

以下接口和字段补齐的是原型已经可见、但此前未被明确为真实数据的状态。它们的实现批次、表和测试以两份开发计划的 §11.7 / §12.7 为准。

| 页面状态 | 冻结契约 | 实时模式规则 |
| --- | --- | --- |
| 调度分配日志 | `GET /api/dispatch/events?after_id=&limit=` | 只增量读取调度器写入的事件；无事件即空日志，不显示示例流 |
| 任务趋势与诊断 | `GET /api/tasks/summary?from=&to=` | 后端聚合状态趋势与可追溯规则诊断；不返回无来源的生成式文案 |
| 数据集目录/扩展列 | `/api/dataset-folders*`；dataset `folder_id,column_schema` | 目录、列和行值写后必须刷新仍存在；候选生成结果不属于资源 |
| 用例目录/扩展列 | `/api/case-folders*`；case set `folder_id,column_schema` | 目录、列、72h 与确认状态由服务端返回；不得用前端倒计时决定终态 |
| KB 实验区 | KB item `capabilities.projection/rerank_compare` | 当前返回 `false`；工作台隐藏未启用区域，不能用 Mock 散点或重排对照补位 |
| 协议档四 Tab | `GET /api/mcp/tools`；profiles/settings | 仅内置工具清单可读；外部 MCP 和自定义技能/Prompt 的写操作在 V1.0 返回 `VALIDATION` 的能力未启用说明 |
| 成员活动 | `GET /api/users/activity-summary?from=&to=` | KPI/活动由审计聚合；异地登录 AI 风险不在 V1.0 返回范围 |

能力未启用使用 HTTP **400**，错误体遵循 §1.3：`{ "code": "VALIDATION", "message": "该能力未纳入 PRD V1.0", "fields": { "feature": "disabled" } }`。禁止用 409。前端将其渲染为页面内受控说明，不显示为成功 Toast，也不回退 Mock。

---

## 13. 本次修订代码文件与作用清单（2026-08-21）

**V1.14（2026-08-21）— 语音合成朗读稿抽取与 TTS 意图词表扩充**

`audio.speech_synthesis` 当模型未显式给出朗读稿时，从用户原话剥离「帮我输出音频 / 朗读一下」等命令前缀与引号、冒号后抽取播报文本，避免把整句命令当朗读稿；`SPEECH_SYNTHESIS_HINTS` 扩充「输出音频 / 生成音频 / 读出来 / 念出来 / 帮我朗读」等中文表达。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/mimo_audio.py` | 新增 `extract_tts_text` 朗读稿抽取（引号/冒号/命令前缀剥离）；`arguments_for_speech_synthesis` 模型未给朗读稿时从原文抽取 |
| `backend/api/app/agent/plan.py` | `SPEECH_SYNTHESIS_HINTS` 扩充「输出音频/生成音频/输出语音/转成音频/读出来/念出来/帮我朗读」等词 |
| `backend/api/tests/test_mimo_audio.py` | 新增朗读稿抽取与参数绑定单测 |

| 文件 | 作用 |
| --- | --- |
| `backend/api/app/agent/harness.py` | 保存完整 `think_final` 思考快照；确认/取消确认卡写入 `confirm_ack` 事件 |
| `backend/api/app/agent/context.py` | 从持久化事件恢复技能与短 MCP 工具计数，刷新 ContextMeter 不归零 |
| `backend/api/app/routers/sessions.py` | 历史接口返回 `compact_summary`，恢复压缩后的模型上下文 |
| `frontend/src/views/Agent.vue` | 回放思考快照、确认回执与历史工具资产，并修正确认卡状态 |
| `frontend/src/api/types.ts` | 补齐 `confirm_ack` 事件和 ContextMeter 扩展字段类型 |
| `backend/api/app/profile_env.py` | 按 profile 生成环境变量名，在 bind mount 文件上加锁刷新/删除/回滚 URL、模型 ID、API Key |
| `backend/api/app/routers/profiles.py` | 协议档 CRUD 改为环境文件存储，旧密文迁移，连通性检查读取环境参数 |
| `backend/api/app/routers/admin.py` | 切换 Agent 协议档时同步兼容 `LLM_*` 环境别名 |
| `backend/api/app/llm/` | Agent 调用优先读取 profile 环境变量，兼容旧全局 LLM 环境变量 |
| `backend/worker/app/profile_env.py` | Worker 只读共享环境文件并隔离多供应商配置 |
| `backend/worker/app/benchmark.py` / `backend/worker/app/testcase.py` | 评测与用例生成调用改读环境文件参数 |
| `docker-compose.yml` / `.env.example` | API 可写、Worker 只读挂载服务器 `.env`，新增 `PROFILE_ENV_FILE` |

**V1.8（2026-08-20）— 助手回复耗时展示**

| 文件 | 作用 |
| --- | --- |
| `backend/shared/models.py` | `messages.latency_ms` 字段：assistant 交付句回复耗时（毫秒） |
| `backend/api/migrations/versions/cf9e2d5b7a01_助手消息增加回复耗时字段.py` | Alembic 迁移：新增 `messages.latency_ms` 列 |
| `backend/api/app/agent/harness.py` | 回合计时：`_ROUND_STARTED_AT` contextvar 记录回合起点，`_deliver_sentence` 计算耗时并写入 Message，交付 thought 终帧带 `reply_latency_ms` |
| `backend/api/app/routers/sessions.py` | `GET /sessions/{id}/messages` 返回 `messages[].latency_ms` |
| `frontend/src/api/types.ts` | `SessionMessage` 补 `latency_ms` 字段 |
| `frontend/src/views/Agent.vue` | 历史回放/实时交付帧把 `latency_ms` 落到助手气泡，气泡下方展示「耗时 x 秒」 |
| `frontend/src/styles/base.css` | 新增 `.reply-latency` 耗时角标样式 |

**V1.8（2026-08-20）— 用例 Excel 导入导出**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/case_excel.py` | Excel 三种表头解析与模板生成 |
| `backend/api/app/routers/cases.py` | `import-template` / `import`；映射回写 context 与 source_case_id |
| `backend/api/tests/test_case_excel.py` | 导入解析与模板往返单测 |
| `frontend/src/components/modals/ImportCasesExcelModal.vue` | 用例工作台 Excel 导入弹窗 |
| `frontend/src/views/Cases.vue` | 导入导出入口、目录持久化、72h 按 expires_at 展示 |
| `frontend/src/api/http.ts` / `frontend/src/api/types.ts` | 导入、模板、目录树客户端 |

**V1.9（2026-08-20）— 音色克隆短工具**

对话附件上传 wav/mp3 后，Agent 调用内部短工具 `audio.voiceclone`（MIMO `mimo-v2.5-tts-voiceclone`，OpenAI `chat/completions` 兼容）。合成音频落盘，`tool_result` 只回 `file_id` 与 `content_url`，浏览器经 `GET /api/files/{id}/content` 播放。环境变量 `MIMO_TTS_BASE_URL` / `MIMO_TTS_API_KEY` / `MIMO_TTS_MODEL` 注入 API 容器，禁止把 Key 写入仓库或日志。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/voiceclone.py` | MIMO 调用、参考音校验、规划注入 |
| `backend/api/app/agent/mcp_tools.py` / `defaults.py` / `routers/mcp.py` | 短工具名单与执行 |
| `backend/api/app/agent/plan.py` / `react.py` / `harness.py` | 注入工具、传入本轮附件、独立线程执行、交付句 |
| `backend/api/app/routers/files.py` | 允许 wav/mp3；实现 `GET /{id}/content` |
| `backend/api/app/config.py` / `.env.example` / `docker-compose.yml` | MIMO TTS 环境变量 |
| `backend/api/tests/test_voiceclone.py` | 规划注入与假上游落盘单测 |
| `frontend/src/views/Agent.vue` | 附件白名单、工具卡播放器 |

**V1.10（2026-08-20）— 独立 Qwen Image MCP 工具中心可见性**

独立 Qwen Image stdio MCP 曾作为 `/api/mcp/tools` 注册项展示；V1.11 起，平台改为直接在 API Agent Host 的内部 `mcp_tools` 中执行 `image.generate`，不再依赖额外 stdio MCP 进程。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/mcp.py` / `backend/api/tests/test_dispatch.py` | 注册并校验 `image.generate` 的工具中心可见性 |
| `frontend/src/api/mockData.ts` / `frontend/src/views/AdminProfiles.vue` | 增加图像生成领域与工具中心展示 |
| `frontend/src/components/modals/McpToolModal.vue` | 增加图像生成工具契约详情 |

**V1.11（2026-08-20）— Qwen Image 内部短工具接入**

Qwen Image 通过与 `audio.voiceclone` 相同的 Agent 内部短工具链路执行：规划阶段识别图像生成意图，React 阶段在独立线程中调用上游，参考图只从本轮图片附件选择，生成结果落盘到 `files` 表并通过同源 `content_url` 返回。URL、Key、模型 ID 和超时从环境变量 `QWEN_IMAGE_API_URL`、`QWEN_IMAGE_API_KEY`、`QWEN_IMAGE_MODEL`、`QWEN_IMAGE_TIMEOUT_SECONDS` 注入。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/imagegen.py` | Qwen Image 请求、图文 content 组装、响应解析、图片落盘与规划注入 |
| `backend/api/app/agent/defaults.py` / `mcp_tools.py` / `react.py` / `plan.py` / `harness.py` | 注册、线程隔离执行、自然语言规划注入和交付句 |
| `backend/api/app/config.py` / `docker-compose.yml` / `backend/api/app/routers/files.py` | 环境变量注入和图片附件白名单 |
| `frontend/src/views/Agent.vue` / `frontend/src/styles/base.css` | 图片附件上传、工具结果预览与下载 |
| `backend/api/tests/test_imagegen.py` | 图文请求、规划注入、落盘和线程执行单测 |

**V1.12（2026-08-21）— 协议档 Embedding / Reranker 配置**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/schemas.py` | 增加 Embedding / Reranker 的 URL、模型标识与 API Key 输入字段；响应只返回配置公开值和密钥存在性布尔值 |
| `backend/api/app/profile_env.py` | 为两类附加模型生成隔离环境变量，沿用加锁、fsync、回滚和只写不回显规则 |
| `backend/api/app/routers/profiles.py` | CRUD 写入和读取两类附加端点配置，更新时保留未提交的既有密钥 |
| `backend/worker/app/profile_env.py` | Worker 只读解析 Embedding / Reranker 环境变量 |
| `frontend/src/api/http.ts` / `frontend/src/components/modals/ProfileModal.vue` / `frontend/src/views/AdminProfiles.vue` | 协议档新增 Embedding / Reranker 可选配置表单、列表标识，并按空值保留规则提交；客户端请求类型同步收紧 |
| `frontend/src/api/types.ts` | 补齐协议档附加模型配置与脱敏状态字段 |
| `backend/api/tests/test_profile_env.py` / `backend/api/tests/test_profile_schemas.py` | 覆盖多端点环境变量隔离、删除回滚及请求校验 |

**V1.15（2026-08-22）— Agent 骨架重置**

旧 Agent、Harness、模型调用层和 Runtime 实现已清空，避免旧实现与新设计并存。`/ws/agent`、Agent 偏好、MCP 工具清单以及数据集/用例 AI 候选入口暂由 API 保留路径但返回统一的 `VALIDATION` 能力未启用错误；核心 CRUD、Worker、数据库模型与迁移不受本次重置影响。后续实现边界以 [`AI测试与评估平台-Agent重设计工作区.md`](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E9%87%8D%E8%AE%BE%E8%AE%A1%E5%B7%A5%E4%BD%9C%E5%8C%BA.md) 为准。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/`、`harness/`、`llm/`、`runtime/` | 仅保留包边界文件，等待模型调用层、Harness 与 Agent 范式重新评审 |
| `backend/api/app/routers/ws.py` | 拒绝旧 Agent WebSocket 会话，防止新旧运行时并存 |
| `backend/api/app/routers/agent_prefs.py` / `mcp.py` | 保留路由形状，返回重建设计占位 |
| `backend/api/app/routers/datasets.py` / `cases.py` | 暂停模型生成入口，不调用旧模型客户端 |
| `backend/api/tests/` | 移除依赖旧 Agent/Harness/MCP 实现的测试，保留平台核心测试 |

**V1.16（2026-08-23）— LangGraph Agent 与 WebSocket 最小链路**

在 V1.15 清空旧运行时的基础上，新增唯一的 LangGraph 单轮 Agent 图和 WebSocket 桥接。`/ws/agent` 重新支持短票鉴权、会话创建/可见性校验、`last_event_id` 事件补发、`user_message` 后台回合、`message` / `thought` / `error` / `pong` 事件；正文与推理增量分别使用 `thought.stream=chunk|think`，回合结束保存 `think_final` 和助手交付句。`confirm_ack`、`cancel_task`、MCP、人工确认和长任务仍返回 `VALIDATION` 能力未启用错误，不在本期恢复。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/graph.py` | LangGraph 单轮 Agent 图，仅组合 `ModelGateway` |
| `backend/api/app/routers/ws.py` | WebSocket 短票、会话事件、后台 Agent 回合和流式投影 |
| `backend/api/app/session_connections.py` | 单 API 副本下的持久化事件与正文增量广播 |
| `backend/api/app/llm/gateway.py` | 保持流式取消异常的受控传播 |
| `backend/api/tests/test_agent_graph.py` | Agent 图非流式与流式回归测试 |

**V1.18（2026-08-23）— 标准 response 生命周期事件**

用户回显不再复用 `message`，回合结束不再使用语义模糊的 `done`。服务端统一发送
`user_message`、`thought`、`assistant_delta`、`assistant_message`、`response.completed`、
`error`、`pong`；旧 `message` / `done` 仅由前端兼容历史事件，不再由服务端新写入。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/ws.py` | 发送独立用户回显和 `response.completed`，保留公共头中的 `session_id` / `task_id` |
| `frontend/src/api/types.ts` | 增加新事件类型并保留历史事件兼容 |
| `frontend/src/views/Agent.vue` | 分离用户、思考、助手增量、最终消息和完成状态 |
| `backend/api/tests/test_ws_protocol.py` | 回归验证用户回显事件与完成事件公共头 |

**V1.20（2026-08-23）— Gemini 思考摘要兼容**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/adapters.py` | 为 Gemini OpenAI 兼容流式请求发送 `thinking_config.include_thoughts`，映射思考强度，并归一化 `thinking` 思考增量 |
| `backend/api/tests/test_adapters.py` | 回归验证 Gemini 思考参数与思考增量分类 |

**V1.19（2026-08-23）— Agent 思考摘要与强度设置**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/admin.py` | 增加 `agent_reasoning.enabled/effort` 默认值与校验；不涉及数据库迁移 |
| `backend/api/app/routers/ws.py` | 每个 Agent 回合读取思考设置并写入 `ModelConfig` |
| `backend/api/app/llm/contracts.py` / `gateway.py` | 扩展模型调用契约，并在关闭时过滤 reasoning 流 |
| `backend/api/app/adapters.py` | 映射 OpenAI Chat/Responses、Mimo 和 Anthropic 的思考参数 |
| `frontend/src/views/AdminProfiles.vue` / `frontend/src/api/types.ts` / `frontend/src/api/mockData.ts` | 增加管理页思考开关、强度选择和类型夹具 |
| `backend/api/tests/test_adapters.py` / `backend/api/tests/test_llm_graph.py` | 回归验证思考参数映射与关闭过滤 |

**V1.23（2026-08-24）— Agent 多附件上传与预览**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/files.py` | 扩展 Agent 附件白名单，允许图片与 DOC/DOCX 文件；沿用 20MB 限制和同源内容接口 |
| `backend/api/tests/test_files.py` | 覆盖图片、Markdown、PDF、Word、Excel 扩展名校验及非法格式拒绝 |
| `frontend/src/api/http.ts` | 文件上传响应类型补充可选 `content_type`，用于本地预览识别 |
| `frontend/src/components/agent/AttachmentPreview.vue` | 新增图片缩略图、PDF/文本预览、Office 类型卡片和打开/下载入口 |
| `frontend/src/views/Agent.vue` | Agent 输入区支持多附件选择、拖拽上传、上传状态、附件移除与消息内预览卡片 |

**V1.24（2026-08-24）— Agent 附件上下文与历史预览修复**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/attachments.py` | 校验附件归属、补齐历史预览元数据，并解析文本、PDF、DOCX、XLSX 与图片模型内容块 |
| `backend/api/app/routers/ws.py` / `backend/api/app/routers/sessions.py` | 将附件注入模型窗口，用户消息保存安全元数据，历史回放返回可预览字段；支持附件-only 用户消息 |
| `backend/api/app/adapters.py` | 将内部图文内容块分别转换为 OpenAI Chat、Responses 与 Anthropic Messages 格式 |
| `frontend/src/views/Agent.vue` / `frontend/src/components/agent/AttachmentPreview.vue` | 将附件按钮与待发送预览放入输入框，用户气泡中把附件置于提示词上方并保持紧凑预览 |
| `frontend/src/components/ProviderLogo.vue` / `frontend/src/api/types.ts` | StepFun 图标对齐图二，历史附件类型支持安全元数据 |
| `backend/api/tests/test_agent_attachments.py` | 覆盖文档正文注入、图片内容块和三协议图文转换 |

**V1.32（2026-08-25）— 原生基础工具直连与 MCP 扩展收敛**

基础工具从内部 MCP Host 迁回模型原生 Function Calling 的受控直连路径：
`read`、`write`、`edit`、`bash`、`web_search`、`web_fetch`、`task` 均不经 MCP
catalog/provider；`GET /api/mcp/tools` 只保留评测/RAG 扩展目录，当前展示
`platform.tasks.task.create/status/cancel`。既有 WebSocket `tool_call`、`tool_result`、`call_id` 与错误码不变。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/execution/context.py` / `native.py` | 抽离运行时上下文，新增基础工具直连的异步、超时与取消边界。 |
| `backend/api/app/harness/execution/registry.py` / `toolnode.py` / `agent/graph.py` | 以 `transport=native|mcp` 分流；默认图不再构建基础工具 MCP Host。 |
| `backend/api/app/harness/execution/dispatch.py` | 流式 read、排他/原子写入、Runner/bwrap 命令链检查、Firecrawl 搜索、安全网页抓取和会话内 task 清单。 |
| `backend/api/app/config.py` / `.env.example` / `docker-compose.yml` | 新增仅 API 容器可见的 `FIRECRAWL_API_URL` / `FIRECRAWL_API_KEY`。 |
| `backend/api/app/routers/mcp.py` / `frontend/src/views/AdminProfiles.vue` | MCP 清单只展示 `platform.tasks` 与未来扩展，不混入原生基础工具。 |
| `frontend/src/components/agent/ToolCard.vue` | 基础工具中文标题与 read/web/task 的受控结果投影。 |
| `backend/api/tests/test_harness_execution.py` / `test_harness_mcp.py` | 覆盖基础直连不进 MCP、Firecrawl、SSRF、任务拆解、原子读写和扩展 MCP 回归。 |

**V1.33（2026-08-25）— 单回合多条 assistant_message**

同一回合可落多条阶段叙述与最终交付句；`response.completed` 仍为整轮结束。
可选 `interim=true` 不结束生成态。清单复用 `plan.slots.steps`，不新增事件名。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §4.3 `assistant_message` 允许多条 + `interim` |
| `backend/api/app/agent/react.py` | native 同轮正文+ToolCall 先发阶段叙述 |
| `frontend/src/views/Agent.vue` | 按事件序另开助手气泡；渲染 plan 步骤清单 |

**V1.34（2026-08-25）— 原生工具模型可见结果上限**

所有原生 ToolCall 回传模型的单条正文统一 ≤8,000 字符，避免大文档/长 bash/网页正文拖垮下一轮预填充。`read` 字符窗口与该上限对齐；未读完时 `model_text` 携带 `next_offset`。浏览器 `tool_result.data` 预览仍 ≤500 字符。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/context/observation.py` | 冻结 `MODEL_TOOL_RESULT_MAX_CHARS=8000` |
| `backend/api/app/harness/execution/dispatch.py` / `sandbox.py` / `registry.py` | read/web/bash 窗口对齐；read 大文件按块统计剩余行 |
| `backend/api/app/agent/react.py` / `toolnode.py` | 回传截断 + 工具/模型耗时与 payload 字符数追踪 |

**V1.35（2026-08-25）— 确认卡、短票 Redis、真实压测下发**

LangGraph `reflect` 在规划 `delivery=confirm` 且复核通过后发出确认卡（默认 `sample_size=1000` / `temperature=0` / `max_tokens=1024`），对话路径不得 `kind=stress`。WS 短票 `jti` 使用 Redis `SET NX` + JWT 剩余 TTL，进程重启后未过期票据不可复用；Redis 不可用时回退进程内存。压测由 Worker HTTP 下发 `stress` 容器，取消立即停发，报告 `time_series` 供 `GET /api/tasks/{id}/stress-series`。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/orchestration/confirm_spec.py` / `app/agent/reflect.py` | 从规划拼装 TaskSpec 并在 reflect 发出 `confirm` |
| `backend/api/app/ws_tickets.py` / `app/routers/ws.py` | 短票单次消费与确认卡作者元数据 |
| `backend/worker/app/stress.py` / `backend/stress/main.go` | Worker 下发真实发压、可取消、写曲线 |
| `docker-compose.yml` | Worker `STRESS_URL=http://stress:19090` |

**V1.36（2026-08-25）— ContextMeter 服务端计算**

`GET /api/sessions/{id}/messages` 的 `context_meter` 按 `recent_window`（末尾 20 条 user/assistant）+ 协议档 `context_window` + 常驻 Skill Hint + `compact_summary` 计算 token 与窗口占比。不再返回 `null`；前端圆环只读该对象。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/context/meter.py` | `compute_meter` / `estimate_tokens` |
| `backend/api/app/routers/sessions.py` | 历史接口下发真实 `context_meter` |
| `frontend/src/components/agent/ContextMeter.vue` | 已压缩徽标；圆环底色略加深 |
| `docs/AI测试与评估平台-Harness-上下文工程层.md` | V0.4.2 校准计量已接线 |

**V1.37（2026-08-26）— read 防重复与 ToolCard 行级预览**

相同 `path+offset` 的 `read` 只执行一次（JSON ReAct 与原生 ToolCall 同一守卫）。预览按完整行截取，上限 `TOOL_PREVIEW_MAX_CHARS`（默认与模型窗口对齐）；`next_offset` 可作为下次 `offset` 别名。ToolCard 展示输入字段、行号与 Markdown 渲染。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/react.py` | 原生路径 OR-4；`READONLY_REPEAT_LIMIT=1`；`next_offset` 归一 |
| `backend/api/app/harness/execution/dispatch.py` / `registry.py` | 完整行预览、内容预算预留、`next_offset` 别名 |
| `frontend/src/components/agent/ToolCard.vue` | 字段/行号/命令/文件内容 + MarkdownView |
| `frontend/src/utils/toolCard.ts` | 成功后默认展开的工具名单 |
| `docs/AI测试与评估平台-API.md` | §4.3 `read` 预览契约 |

**V1.39（2026-08-26）— 下单偏好与自定义斜杠落地**

`GET /api/agent/prefs` 改为读取 `settings.agent_prefs:{user_id}`；仅 `confirm_ack.ok=true` 且任务已入队后写入。`GET/POST/DELETE /api/slash-commands` 完成 M2 CRUD（按用户存 `settings.slash_commands:{user_id}`），空列表表示已启用无命令。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/memory/preference.py` | 偏好投影、入队后抽取允许字段 |
| `backend/api/app/harness/memory/slash_store.py` | 自定义斜杠校验与存取 |
| `backend/api/app/routers/agent_prefs.py` / `slash_commands.py` | REST 入口 |
| `backend/api/app/harness/orchestration/confirm.py` | 入队成功写偏好 |
| `frontend/src/components/agent/SlashPalette.vue` | 添加/删除我的命令 |

**V1.40（2026-08-26）— `/cancel` / `/stress` 解禁**

斜杠仍全部走 `user_message`，除 `tool_approval_ack` 外没有第五种上行事件（V1.70 上行四类：`user_message` / `confirm_ack` / `cancel_task` / `tool_approval_ack`）。`/cancel` 由 `ws.py` 拦截后取消本会话非终态任务（权限同 REST cancel），下发 `task.cancel` 的 `tool_result`。`/stress` 发出质量任务确认卡且 `with_stress=true`，`kind` 不得为 `stress`；空槽用偏好预填。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/ws.py` | `/cancel` `/stress` 收包循环拦截 |
| `backend/api/app/harness/orchestration/confirm_spec.py` | `build_slash_stress_spec` |
| `backend/api/app/agent/routing.py` | HELP_TEXT 与图内防御提示 |
| `frontend/src/agent/slashRegistry.ts` | 解禁 `/cancel` `/stress` |
| `frontend/src/components/agent/ConfirmCard.vue` | 以内联卡为事实源合并确认卡 |

**V1.41（2026-08-26）— 确认卡丢掉已删除资产 ID**

`/stress` 与偏好预填可能带上已硬删除的协议档 ID，chip 列表没有对应项，用户点不掉；`confirm_ack` 入队后 Worker 报「协议档不存在或已删除」。发卡与入队前按现网表过滤；前端选项加载后再滤一遍未 ack 卡。不新增对外字段。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/orchestration/confirm.py` | `drop_stale_asset_ids`：入队前丢掉已删除资产 |
| `backend/api/app/routers/ws.py` | `/stress` 发卡前同样过滤 |
| `frontend/src/views/Agent.vue` | 现网列表过滤偏好/规划预填的失效 ID |

**V1.42（2026-08-26）— Direct `/help` 补 `response.completed`**

`response.completed` 仍是整轮结束（§4.3）。Direct 不经 reflect，此前 `/help` 只发 `assistant_message`，协议探针与等待 completed 的客户端会超时。Direct 所有出口在业务事件后追加本轮唯一 completed：`/help` 为 `stop`，未知斜杠与图内防御提示为 `error`。不新增对外字段。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/routing.py` | Direct 出口追加 `response.completed` |
| `backend/api/tests/test_agent_routing.py` | `/help` / 未知斜杠 / 图内防御断言末帧 completed |
| `docs/AI测试与评估平台-Harness-编排层.md` | V0.4.6：Direct 收尾对齐 Chat/ReAct |

**V1.43（2026-08-26）— 思考链合并与 completed 收尾顺序**

上游 reasoning 按字增量时，`thought.stream=think` 允许按间隔合并后再发。有思考链时持久事件顺序为交付句 → `think_final` → `response.completed`。不新增对外字段。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/think_stream.py` | 思考增量合并器 |
| `backend/api/app/routers/ws.py` | 合并下发 think；think_final 插入 completed 之前 |
| `backend/api/tests/test_think_stream.py` | 首帧立即下发、后续按间隔合并 |

**V1.44（2026-08-26）— ToolCall 真实流式、权限与恢复契约**

`tool_call` 必须先持久化，随后才允许同 `call_id` 的 `tool_progress`、`tool_output_delta` 出现；两个增量事件只给在线会话成员，不落库、不补发。`tool_result` 保持唯一持久化终态，失败结果携带脱敏 `recovery`。浏览器输出只来自注册表定义的安全投影，单次调用最多 `TOOL_PREVIEW_MAX_CHARS` 字符（默认与模型窗口对齐），禁止回传模型上下文之外的内容（如未脱敏错误、密钥、绝对路径）。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/execution/registry.py` / `policy.py` | 声明并校验工具描述、输入/输出 Schema、权限边界与恢复策略。 |
| `backend/api/app/agent/react.py` / `harness/execution/toolnode.py` | 先创建 ToolCall，再经 custom 通道下发进度与安全输出，最终写入 ToolResult。 |
| `backend/api/app/routers/ws.py` | 将工具瞬态帧仅广播给在线同会话成员。 |
| `backend/api/app/harness/execution/dispatch.py` / `sandbox.py` / `backend/runner/main.py` / `backend/shared/sandbox_kernel.py` | read/write/bash 的安全投影及 bash Runner NDJSON 转发。 |
| `frontend/src/views/Agent.vue` / `components/agent/ToolCard.vue` / `api/types.ts` | ToolCard 阶段加载、行级实时输出、恢复建议和 `call_id`/`seq` 关联。 |
| `backend/api/tests/test_harness_execution.py` / `test_sandbox_runner_client.py` / `backend/runner/tests/test_runner.py` | 覆盖契约登记、ToolNode 流、Runner NDJSON 转发。 |

**V1.45（2026-08-26）— 思考链不暴露隐藏 CoT**

`thought.stream=think` / `think_final` 只承载可展示摘要。上游英文隐藏思维链由服务端替换为短中文摘要；中文思考原文保留。不新增对外字段。

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/think_stream.py` | `sanitize_reasoning` / `ReasoningDisplayFilter` |
| `backend/api/app/routers/ws.py` | 流式与 think_final 走摘要过滤 |
| `backend/api/tests/test_think_stream.py` / `test_harness_probe_l2.py` | 隐藏 CoT 替换与探针拒绝原文 |

**V1.46（2026-08-26）— native 内容块交错流：ToolCall 结束当前上游响应**

不新增事件名或字段。`native` 首轮与回填后回合均流式推送 `assistant_delta`；完整 `tool_call` 只在该次上游响应结束后持久化。一次 ToolCall 终止当前上游响应，结果回填后才发起下一请求。同轮多调用仍串行；`legacy` 行为不变。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §3.5 `tool_call_mode`、§4.3 `call_id` 规则补充响应结束语义 |
| `backend/api/app/agent/react.py` | native 首轮改走 `gateway.stream()` |
| `backend/api/tests/test_agent_react.py` / `test_llm_graph.py` / `test_adapters.py` | 首轮交错流与三协议 text→tool_call 夹具 |

**V1.47（2026-08-26）— Agent 交错流灰度度量**

新增 `GET /api/agent/metrics`：进程内首 delta / ToolCall 解析延迟、批次并发、取消与不完整流比例。不含正文与参数。不新增 WS 事件或 `segment_id`。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §3.4 `GET /api/agent/metrics` |
| `backend/api/app/harness/execution/stream_metrics.py` / `stream_policy.py` | 脱敏计数、协议档白名单、并行脚踢线 |
| `backend/api/app/routers/agent_prefs.py` | 只读度量入口 |
| `backend/api/tests/test_stream_rollout.py` | 白名单、脚踢冷却、快照不含载荷 |

**V1.48（2026-08-26）— 同轮多调用默认串行，灰度只读并行**

覆盖 V1.46「同轮多调用仍串行」的绝对表述。默认仍串行；灰度开启后仅 `read` / `web_search` / `web_fetch` 可同波并行。模型 `role=tool` 回填始终按原始 `call_id` 顺序。关联错乱与 `UPSTREAM` 每模型回合只记一笔终态，避免成功流把脚踢计数清零。不新增 WS 事件。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §4.3 `call_id` 规则：默认串行 + 灰度只读并行 |
| `backend/api/app/agent/react.py` | 每回合只记一笔流式终态；关联错乱可累计脚踢 |
| `backend/api/tests/test_stream_rollout.py` / `test_agent_react.py` | 连续 associate_error 触发脚踢；流式空 call_id 两轮 rounds=2 |

**V1.49（2026-08-27）— 协议档新增 max_output_tokens 输出上限**

协议档新增 `max_output_tokens`（256–131072，默认 `8192`，存量数据回填 8192 保持既有行为）。WS Agent 模型调用从当前 Agent 协议档读取该值作为 `max_tokens`，不再硬编码 8192；长文档总结/导出类任务可调大，避免回答在输出上限处被上游截断。不影响离线评测、裁判与用例生成调用。不新增 WS 事件。

| 文件 | 作用 |
| :--- | :--- |
| `backend/shared/models.py` / `migrations/versions/e7a1c3f52b48_*.py` | `protocol_profiles.max_output_tokens` 列与迁移 |
| `backend/api/app/schemas.py` / `app/routers/profiles.py` | 创建/更新/响应支持新字段 |
| `backend/api/app/routers/ws.py` | Agent 模型配置从协议档读取输出上限 |
| `frontend/src/components/modals/ProfileModal.vue` / `src/api/types.ts` | 协议档表单与类型支持新字段 |


**V1.51（2026-08-27）— 会话标题 AI 生成与 session_title 持久事件**

修复会话标题不持久化：此前前端仅在首发消息后本地截断改标题，服务端永远是「新会话」，刷新即丢。
现在默认标题会话在首条用户消息落库后，由 Agent 协议档后台生成标题（弱结构化输出，见 §4.3.2），
先落库 `sessions.title` 再广播持久事件 `session_title`，团队协作成员实时同步。失败统一降级为
消息截断，不阻塞对话回合。无数据库迁移。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §4.3 `session_title` 事件、§4.3.2 标题生成契约 |
| `backend/api/app/agent/title.py` | 标题生成提示词、结构化输出解析管线、截断兜底 |
| `backend/api/app/routers/ws.py` | 首条消息后 fire-and-forget 触发、行锁落库、广播事件 |
| `backend/api/tests/test_agent_title.py` | 解析契约、降级链路与触发编排单测 |
| `frontend/src/api/types.ts` | `WsServerEvent` 联合类型新增 `session_title` |
| `frontend/src/views/Agent.vue` | 事件同步侧边栏标题（实时 + 后台会话两入口） |


**V1.52（2026-08-28）— web_fetch 长文完整性与卡片预览优化**

修复 `web_fetch` 抓取知乎专栏等长文时正文被截半、卡片仅显示 500 字符预览的问题：
模型正文预算 8,000→60,000 字符（`web_fetch` 专属 `WEB_FETCH_MAX_CHARS`，与全局单条
工具结果 8,000 解耦，超限仍带 `truncated` 诚实标记，`web_search` 拼接摘要维持 8,000）；
ToolCard 预览从固定 500 字符改为与 `read` 同源对齐 `TOOL_PREVIEW_MAX_CHARS`（默认
600,000，按完整行截取），上限随 `web.preview_limit_chars` 下发，前端提示不硬编码数字；
web_fetch Markdown 结果卡片新增「渲染/源码」双视图。直接抓取路径 HTML 字节窗口
256KB→1MB。不新增 WS 事件名。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §4.3.1 `web_fetch` 安全投影字段与正文/预览预算契约 |
| `backend/api/app/harness/execution/dispatch.py` | 新增 `WEB_FETCH_MAX_CHARS` 正文预算；`WebFetchResult` 预览对齐 `preview_char_limit()` 并下发 `preview_limit_chars`；直抓字节窗口 1MB |
| `backend/api/app/agent/react.py` | Observation 注入层为 `web_fetch` 分配 60,000 字符预算（`_observation_inject_budget`） |
| `backend/api/tests/test_harness_execution.py` / `test_agent_react.py` | 长文预算不截半、超限诚实标记、预览上限下发与注入预算回归 |
| `frontend/src/components/agent/ToolCard.vue` | 预览上限提示兼容 `web.preview_limit_chars`；web_fetch Markdown「渲染/源码」切换 |


**V1.53（2026-08-28）— web_fetch 直抓路径接入 trafilatura 正文提取**

优化爬虫脚本：直抓路径（未配置 Firecrawl 时的降级）此前用朴素 HTML 全文本展开，
导航、页脚与脚本噪声全部混入正文，且链接图片尽失。现接入 GitHub 开源库
[adbar/trafilatura](https://github.com/adbar/trafilatura)（`requirements.txt` 固定 2.2.0，
懒加载）：以可读性算法识别文章主体，丢弃噪声并保留标题层级、链接、图片与表格，
Markdown 输出与 Firecrawl 对齐。提取真实产出 Markdown 时才声明 `format=markdown`，
降级路径诚实保持 `text`。未安装依赖、提取失败或无正文时降级回内置 `_TextExtractor`，
全部失败仍报 `UPSTREAM`。SSRF 校验（入口 + 每次重定向）、1MB 受控字节窗口、
60,000 字符正文预算与卡片预览契约均不变。不新增 WS 字段。

| 文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §4.3.1 web_fetch 正文提取降级链契约 |
| `backend/api/requirements.txt` | 新增 `trafilatura==2.2.0` 依赖 |
| `backend/api/app/harness/execution/dispatch.py` | `_load_trafilatura` 懒加载、`_extract_article_with_trafilatura` 正文级提取与 `_fetch_direct` 降级链 |
| `backend/api/tests/test_harness_execution.py` | stub 路径/未安装降级/异常降级/真实提取集成四类用例 |


**V1.54（2026-08-28）— 基准数据集目录与异步导入契约**

数据集页新增“导入公开基准”的受控目录入口。页面只查询已审核目录并提交固定 release、允许 split 和受限过滤条件；服务端创建独立 `DatasetImport` 作业，下载、制品校验、解析、去重和 staging 写入由 Worker 执行。作业完成后 staging 行自动在目标数据集表格展示，只有审核发布才生成可评测版本。该版本不新增 WebSocket 事件，未修改运行时代码或数据库。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | §3.7 新增目录查询、异步导入、作业查询/重试、staging 行和审核发布契约 |
| `docs/AI测试与评估平台-PRD.md` | V1.14 新增 Benchmark 目录导入、staging 表格与 M3 验收要求 |
| `docs/AI测试与评估平台-测试数据集与黄金集采集技术方案.md` | V2.1 补充页面场景、内容筛选、首批目录、Worker 与表格保存设计 |

**V1.55（2026-08-28）— 目录治理、导入租约与不可变发布实现**

目录与 release 增加提报、不同成员复核、封禁和封禁解除 API；导入作业在独立队列领取，使用 `SKIP LOCKED`、短 lease、attempt 与回收策略。staging 读写使用 `import_id + stable row id + staging_revision`，发布使用同一 revision 和非提报成员门禁，原子创建 `DatasetVersion`。benchmark 创建时冻结版本，Worker 仅读取冻结行；不新增 WS 事件。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/dataset_catalog.py` | 目录/release 治理、导入/重试/拒绝、原子发布 API |
| `backend/api/app/routers/datasets.py` | staging 表格读写和已发布数据集的不变性保护 |
| `backend/worker/app/dataset_import.py`、`backend/worker/app/main.py` | 独立导入领取、租约回收、受控下载/解析、staging 写入 |
| `backend/api/app/routers/tasks.py`、`backend/worker/app/benchmark.py` | 任务版本冻结与正式版本读取 |
| `backend/api/app/schemas.py`、`backend/api/app/main.py` | V1.55 请求模型和路由注册 |

**V1.56（2026-08-29）— 收紧 staging 审核与发布质量门禁**

staging 保存改为仅允许非提报成员执行，并写入最小审核审计。发布前校验必填
`question/reference`、冻结 split、同 split 重复和跨 split 泄漏。目录中只有 Worker
已注册 parser 的 release 才可标记为 `supported`，避免目录展示与实际执行能力漂移。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/shared/dataset_import.py` | API 与 Worker 共用的受控 parser 注册表 |
| `backend/api/app/routers/dataset_catalog.py` | supported parser 准入与发布行质量校验 |
| `backend/api/app/routers/datasets.py` | staging 独立审核人门禁与审核保存审计 |
| `backend/worker/app/dataset_import.py` | 缺少来源 split 的行 fail-closed，并冻结 split 溯源 |
| `backend/api/tests/test_dataset_import_governance.py`、`backend/worker/tests/test_dataset_import.py` | 审核隔离、发布校验、parser 准入与 split 缺失回归 |

**V1.57（2026-08-29）— 管理端工作区分页与磁盘统计**

`GET /api/admin/workspaces` 接入 §1.1 分页约定（`offset`/`limit`、`{items,total}`），新增
`keyword` / `folder` / `deleted` 服务端过滤与整体聚合 `stats`；文件夹扫描仅对当前页会话执行，
避免会话与文件过多时全量 `os.walk` 拖慢首屏。新增 `GET /api/admin/workspaces/stats` 返回全部
工作区磁盘总字节，由前端在列表渲染后异步加载 KPI。列表响应由全量数组改为分页对象，
前端工作区管理页同步改为服务端分页筛选。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/workspaces.py` | 列表分页 / 过滤 / 聚合与 `_match_session`、`_paginate_entries` 纯函数；新增 `/stats` 磁盘总字节端点 |
| `backend/api/tests/test_admin_workspaces.py` | 过滤与分页切片单测、未登录 401 回归 |
| `frontend/src/api/types.ts` | `WorkspaceOverview` 增加 `total/offset/limit/stats`，新增 `WorkspaceStats` |
| `frontend/src/api/http.ts` | `admin.listWorkspaces` 透传分页与过滤参数，新增 `admin.workspaceStats` |
| `frontend/src/views/AdminWorkspaces.vue` | 服务端分页筛选（n-pagination + 防抖搜索），KPI 改读聚合统计与后台磁盘统计 |
| `docs/AI测试与评估平台-API.md` | V1.57：§3.12.2 补录工作区接口契约 |

**V1.58（2026-08-30）— Agent Skill 文件与协议档 Prompt 管理**

`GET /api/admin/skills` 只返回统一 `SKILL.md` 的固定头部；单文件预览与编辑通过
`/api/admin/skills/{skill_id}` 完成。读取前验证文件存在，编辑必须带回修订指纹，并由服务端验证
ID、任务类型、启用状态与工作流格式后原子保存。`GET/PUT /api/admin/agent-prompts/{profile_id}`
为每个 Agent 用途协议档提供独立补充提示词入口；核心系统提示词只读，补充层不记录正文且不能覆盖核心规则。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/admin.py` | 新增受审计的 Skill 文件目录/预览/编辑和协议档 Prompt 读写接口 |
| `backend/api/app/harness/skills/storage.py` | 技能文件存在校验、头部解析、全文按需加载、修订指纹与原子写入 |
| `backend/api/app/agent_prompt_settings.py` / `harness/prompts/system.py` | 协议档补充提示词持久化与核心策略优先级 |
| `frontend/src/api/http.ts` / `frontend/src/api/types.ts` | 对应管理端请求与类型契约 |

**V1.59（2026-08-30）— CursorAPI 模型请求字段适配**

模型目录接口保留并返回端点声明的 `parameters`。管理端在选择模型后提供动态字段选择，值编码为
`model[param=value]` 保存；这是 CursorAPI 的模型参数协议，不能改写为 OpenAI 请求体字段。模型标识含该
规格时，适配器不再附带 `reasoning_effort`。原生 Function Calling 维持既有 `native` 模式；仅在上游实际
发送摘要/思考增量时才投影思考卡。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/adapters.py` / `backend/api/tests/test_adapters.py` | 保留模型参数目录并确保 CursorAPI 规格不混入 OpenAI reasoning 字段 |
| `backend/api/tests/test_fetch_models.py` | CursorAPI 目录参数回归测试 |
| `frontend/src/api/types.ts` / `frontend/src/api/http.ts` | 模型目录参数类型与请求响应契约 |
| `frontend/src/components/modals/FetchModelsModal.vue` / `ProfileModal.vue` | 展示可选字段并生成 `model[param=value]` |
| `frontend/src/components/ProviderLogo.vue` | 使用 xAI 官方 Grok Logomark 原始路径 |

**V1.60（2026-08-31）— LangGraph 危险 bash 人工确认与过程卡收敛**

危险 bash 在执行器副作用前调用 LangGraph `interrupt()`：ToolCall 已落库后，浏览器收到
持久化 `tool_approval` 卡，原发起成员可确认或拒绝；确认回执以同一 `thread_id` 恢复原
ToolNode，拒绝不执行命令并返回可识别的 `tool_result.status="rejected"`。同时任何模型
reasoning 都只投影固定过程摘要，原生工具轮次在确认没有 ToolCall 前不再流出模型正文。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/execution/dispatch.py` / `feedback/rules.py` | 定义 bash 风险判定、保留提权/网络/远程连接硬拒绝（含嵌套 shell 与包装写法），并将工作区删除/修改纳入 HITL |
| `backend/api/app/harness/execution/toolnode.py` | 在 bwrap Runner 前暂停、校验 approve/reject 后恢复或安全拒绝 |
| `backend/api/app/routers/ws.py` | 持久化确认卡/回执、校验原发起成员并恢复同一 LangGraph 检查点 |
| `backend/api/app/agent/react.py` / `agent/think_stream.py` | 禁止工具前草稿正文与原始 reasoning 出站，避免假性成功和思考卡泛滥 |
| `frontend/src/components/agent/ToolApprovalCard.vue` / `ToolCard.vue` / `views/Agent.vue` | 展示风险命令、确认/拒绝操作及 ToolCard 等待确认/已拒绝状态 |
| `frontend/src/api/ws.ts` / `api/types.ts` | 定义 `tool_approval_ack` 上行与两个新增持久化事件 |
| `backend/api/tests/test_bash_hitl.py` / `test_ws_clarify.py` / `test_harness_execution.py` / `test_think_stream.py` / `test_agent_react.py` / `test_stream_p3_integration.py` | 覆盖中断、确认恢复、拒绝不执行、WS 鉴权、过程摘要和 ToolCall 草稿延迟投影回归 |

**V1.61（2026-08-31）— 混合范式过程投影收敛**

Plan-and-Solve、ReAct 和 reflect 均保留在同一 LangGraph 图内，但其内部控制不得竞争
对话呈现：Plan 只产生 PlanCard，工具只产生 ToolCard，危险 bash 只产生确认卡；JSON
ReAct 的 `thought`、Plan/reflect 阶段事件和含 ToolCall 响应的模型正文草稿均不写事件、
不写消息。每回合最多显示一条无业务结论的固定过程摘要；历史重放忽略 `thought`。工具
终态之后才允许持久化 `assistant_message` 最终交付。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/agent/react.py` | 删除 JSON ReAct `thought` 事件与 ToolCall 前阶段正文；`done=true` 必须另取自然语言最终答案，不能复用内部 `thought` |
| `backend/api/app/agent/plan_solve.py` / `reflect.py` | 删除 Plan/reflect 的阶段 thought，仅保留 Plan、确认、工具终态与最终结果 |
| `frontend/src/views/Agent.vue` | 历史回放跳过 `thought`；实时阶段仅更新生成状态，单回合最多一张过程摘要卡 |
| `backend/api/tests/test_agent_react.py` / `test_agent_routing.py` / `test_agent_multiturn.py` | 回归验证三种范式不泄漏内部过程、工具前无草稿、工具后再生成最终交付 |
| `docs/AI测试与评估平台-PRD.md` / `AI测试与评估平台-Agent开发文档.md` | 同步 PRD V1.18、Agent 文档 V1.5.26 与事件边界 |

**V1.62（2026-08-31）— 工具确认抽屉**

危险 bash 的 `tool_approval` 保持持久化与可重放，但浏览器只将最新未确认项渲染为
Composer 上方抽屉；点击确认或取消即收回，消息流只保留关联 ToolCard 的“等待确认”状态。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `frontend/src/views/Agent.vue` | 将危险命令确认移至 Composer 上方抽屉，确认/取消后立即收回，历史重放同步恢复未处理抽屉 |

**V1.64（2026-09-02）— 任务工具契约收敛与取消回执**

`platform.tasks.task.create` 先使用 REST 同源的 `TaskCreate` 校验 TaskSpec，再执行会话占槽、配额与父任务状态门禁；避免缺少 `run`、协议档或 `stress` 段的任务进入 Worker。WS `cancel_task` 成功后持久化 `task_cancelled`，前端据此结束取消中状态；REST 与 MCP 的终态取消均幂等返回当前任务。纯对话 Agent 仍不注入工具定义，工具中心只表示已注册的执行基础设施。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/execution/task_tools.py` / `registry.py` | MCP TaskSpec 同源校验，并补齐 run/stress/case_source Schema。 |
| `backend/api/app/routers/tasks.py` / `routers/ws.py` | 统一终态取消幂等语义，WS 改发 `task_cancelled`。 |
| `frontend/src/api/types.ts` / `views/Agent.vue` | 接收 `task_cancelled` 并可靠收尾任务进度坞。 |
| `backend/api/app/routers/mcp.py` / `frontend/src/views/AdminProfiles.vue` | 明示工具已注册但当前纯对话 Agent 未接线。 |
| `backend/api/tests/test_task_tools.py` / `test_task_permissions.py` | 覆盖 MCP 完整 TaskSpec 门禁与终态取消幂等。 |

**V1.66（2026-09-03）— 混合引擎 H1 Router 审计契约**

`response.completed` payload 在 `hybrid_engine_enabled=true` 时新增可选 `engine` / `router_confidence` / `router_reason` 审计字段：`engine` 为 Router 分流结论（本轮唯一写入点、不可变），H1 阶段 `workflow` / `agent` 降级按 `chat` 执行并经 `router_reason` 标注；取消 / 异常收尾路径在 Router 已执行时同样携带。L0 纯函数零模型调用、可复现性 100%；L1 CoT 仅在置信度低于阈值（默认 0.7）且开关开启时触发一次 `router.v1` JSON 短调用（计入回合预算），任何失败回落 L0、L0 无结论回落 `chat`。`direct` 仅承认收包循环既有 `/stop`，图内其余斜杠为防御性拒绝（`finish_reason="error"`、零模型调用）。新增 `GET /api/agents` Worker 只读目录（§3.6.3）。不新增 WS 事件名，不恢复 `thought` / `tool_*`；主开关关闭时 payload 与 V1.65 完全一致。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | 本版契约：§4.3 事件表与 Router 审计字段说明、§3.6.3 Worker 目录、头部版本与变更记录 |
| `backend/api/app/agent/router_node.py` | 新增 Router 节点壳：L0 确定性打分纯函数、L1 `router.v1` 短调用与全量回落链、direct 防御节点 |
| `backend/api/app/agent/graph.py` | `hybrid_engine_enabled` 双拓扑：关闭保持 `START → chat_stream → END`；开启接入 `router` 条件边四路分流（H1 降级）；新增 `router_audit_from_update` |
| `backend/api/app/agent/routing.py` | `chat_stream` 收尾 `response.completed` 在 `engine` 存在时附带三个审计字段 |
| `backend/api/app/harness/memory/state.py` | `GraphState` 新增 `engine` / `router_confidence` / `router_reason` / `agent_id` / `allowed_tools` / `workflow_step`（既有 `mode` 不重命名不驱动） |
| `backend/api/app/harness/prompts/protocols.py` / `prompts/__init__.py` | 新增 `router.v1` 协议 Schema 与 `parse_router` 严格解析并导出 |
| `backend/api/app/routers/ws.py` | 取消 / 异常收尾路径携带 Router 审计三元组（O2 信号采集载体） |
| `backend/api/app/routers/agents.py` | 新增 `GET /api/agents` 只读目录（静态注册表脱敏投影） |
| `backend/api/app/main.py` | 注册 `/api/agents` 路由 |
| `frontend/src/api/types.ts` | `ResponseCompletedPayload` 类型同步（可选审计字段） |
| `backend/api/tests/test_hybrid_h1_router.py` | L0 五次一致性、阈值两侧、L1 回落矩阵、S1 零工具、开关关闭快照回归、direct 零模型调用、目录端点投影 |

**V1.69（2026-09-03）修复代码文件与作用清单：**

| 文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/orchestration/router.py` | 收窄工作流意图识别，避免概念问答误入队；识别“先评后压”复合意图。 |
| `backend/api/app/agent/router_node.py` | 保留带本地读取前置步骤的 Agent 路径；将已启用的 L1 `skill_id` 传入 Workflow。 |
| `backend/api/app/agent/workflow_nodes.py` | 优先采纳 L1 技能、只提取显式资源标识，并生成 `with_stress=true` 的质量评测任务规格。 |
| `backend/api/app/routers/ws.py` | 确认重放在清卡前预占回合；仅 W6 真实入队后发送成功回执，失败时恢复确认卡。 |
| `backend/api/tests/test_hybrid_h1_router.py`、`test_hybrid_h2_workflow.py`、`test_hybrid_h2_confirm_card.py`、`test_hybrid_e2e_h0_h3.py` | 覆盖误路由、L1 技能传递、显式槽位、先评后压与确认卡恢复的回归场景。 |

**V1.68（2026-09-03）— 混合引擎 Workflow 确认卡恢复（H2 批次 2）**

`confirm` / `confirm_ack` 事件自 V1.63 骨架化移除后恢复（语义与 V1.62 一致，产出来源改为 Workflow 子图 W5 `await_confirm`，随批次 1 的 `workflow_nodes.py` 落地）；`confirm_ack` 上行恢复接受（§4.4 三类上行，§9 同步）。W5 首次到达时发卡并收尾本轮（`confirm` + 阶段叙述 + `response.completed(stop)`），用户确认后在同一 `sessions.pending_confirm` 行锁事务内完成 owner 校验、并发检测、patch 深合并、TaskSpec 同源校验与清卡，再以 `workflow_confirm` 注入重放回合——**入队唯一经 W6**（`enqueue_long_task`），W7 收尾并回 `confirm_ack{ok,task_id,message}`。未批准/取消只清卡不入队；重复确认或无待确认卡返回 `VALIDATION`（「无待确认卡」），并发已处理为 `CONCURRENCY`，绝不重复入队。仅 `hybrid_engine_enabled=true` 且 `engine=workflow` 时可达，主开关关闭时行为与 V1.66 完全一致。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | 本版（V1.68）契约：§4.3 恢复 confirm/confirm_ack 事件行与 Workflow 阶段叙述说明、§4.4 恢复 confirm_ack 上行语义、§9 上行枚举同步、头部版本与变更记录（V1.67 为 H3 工具事件契约） |
| `backend/api/app/agent/workflow_nodes.py` | W5 扩展：无确认上下文时发卡（confirm 事件 + 叙述 + completed）并以 `workflow_failed` 短路 W6；回执缺失必填时补 completed(error)；抽 `_completed_payload` 与 W7 共用 |
| `backend/api/app/agent/graph.py` | 新增 `enqueued_task_id_from_update`（供 ws 层回执带回 W6 入队结果） |
| `backend/api/app/routers/ws.py` | `_run_turn` 注入 `db_factory`/`session_id`/`user_id`/`session_probe`/`workflow_confirm`；confirm 事件落 `pending_confirm`（行锁 + confirm_author）；`confirm_ack` 上行经行锁事务后派生重放回合（入队唯一经 W6） |
| `frontend/src/components/agent/ConfirmCard.vue` | 从 V1.62 历史恢复确认卡组件（字段与 `agent/defaults.py` / §5 双端同步） |
| `frontend/src/api/ws.ts` / `api/types.ts` | `confirm_ack` 上行与 confirm/confirm_ack 事件类型恢复 |
| `frontend/src/views/Agent.vue` | 确认卡渲染、ack 交互、历史回放与 `pending_confirm` 覆盖、选项预装 |
| `backend/api/tests/test_hybrid_h2_confirm_card.py` | 新增 10 例：W5 发卡收尾、默认值对齐、confirm_id 互斥、回执重放入队、必填缺失不回环、ack 行锁事务（owner/重复/校验保留卡/深合并清卡/取消） |

**V1.70（2026-09-03）— 混合引擎 H5 持久化 HITL 批次 1（契约先行）**

`tool_approval`（服务→前端，持久化）与 `tool_approval_ack`（前端→服务，恢复回执）自 V1.63 骨架化移除后恢复为现行事件。危险 bash 在执行副作用前由图内 `interrupt()` 暂停，ToolCall 已落库后浏览器收到持久化 `tool_approval` 卡；服务端在 `sessions.pending_confirm` 行锁事务内校验 owner/卡种/`id`/action 后**先清卡提交**（一次性 `resume_nonce` 消费即失效），再以原中断回合的 `thread_id` 经 `Command(resume=...)` 恢复 ToolNode，**resume 至多一次**。审批卡 JSONB 带 `meta`（`schema_version=1`/`confirm_type="tool_approval"`/`thread_id`/`resume_nonce`/`owner_id`/`created_at`），广播 `tool_approval` 时剥离 `meta`。`tool_approval_ack` 上行 payload `{id, action:"approve"|"reject"}`，服务端回执 payload `{action, approval_id}`。确认前与拒绝后均不得调用 Runner；该暂停状态为单 API 副本/按 `session_id` 粘性路由前提。**批次 2（`PgCheckpointer` 生产切换 + 网关粘性路由落地 + 重启恢复演练 + `worker.sandbox` 安全评审）未完成前，`worker.sandbox` 的 `bash` 仍不可被 discover 选中**。本版为契约先行，仅修改 API.md；对应代码与测试在 H5 批次 1 PR（#211）已合入，批次 2 代码待后续 PR。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `docs/AI测试与评估平台-API.md` | 本版（V1.70）契约先行：§4.3 新增 `tool_approval` 事件行、§4.4 恢复 `tool_approval_ack` 上行语义与四类上行枚举、§4.3.1 `worker.sandbox` 注释更新为批次 2 前置、§9 上行枚举同步、头部版本与变更记录 |

**V1.78（2026-09-09）— 审批卡终态按卡型归类 + 配额/文案评审修订（G6 评审 M1–M3）**

`approval_terminal` payload 增可选 `card_type`（缺省 approval 兼容旧事件）：`recovery_failed` 对澄清卡恢复失败同样广播并携带 `card_type="clarify"`；`expired`/`voided`/`cancelled` 恒为审批卡（payload 统一带 `card_type="approval"`）。错误码 `DENIED`（403）口径收敛为 bash 只读档拒写（read-only 只约束 bash，§6.1.1 口径）；配额卷水位核算失败 fail-closed 拒写。G6b（配额/终态）与 M1–M3 合并登记于本版（V1.78）；G6a 升档审批主体此前随 #235 合入 main（其契约见错误码表与事件表，此处不重复登记）。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/ws.py` | `_start_card_resume` 增 `card_type`（approval/clarify），recovery_failed 广播携带；expired/voided/cancelled 终态 payload 统一带 `card_type="approval"` |
| `backend/api/app/harness/execution/quota.py` | 卷水位核算失败返回 -1 哨兵 → fail-closed 拒写（原 fail-open 放行，M2） |
| `backend/shared/sandbox_kernel.py` / `backend/api/app/errors.py` / `backend/api/app/harness/execution/toolnode.py` | DENIED 消息与升档卡 `sandbox_scope` 文案口径收敛（bash read-only 档；去开关依赖的升档指引，M1） |
| `frontend/src/views/Agent.vue` / `frontend/src/components/agent/ClarifyCard.vue` | approval_terminal 按 `card_type` 路由（实时 + 历史回放）；ClarifyCard 增 `clarifyDone='failed'` 终态展示；canActClarify 排除 failed |
| `backend/api/tests/test_approval_terminal.py` / `test_workspace_quota.py` | 新增 recovery_failed 卡型归类（clarify/approval 各一）与水位核算失败 fail-closed 用例 |
| `docs/AI测试与评估平台-API.md` | 本版（V1.78）契约修订 + V1.77 追溯登记（头部引用块、错误码表、§4.3 事件表） |

### V1.79 修改代码文件与作用清单（2026-09-09）

`agent/loop_presentation.py`、`agent/events.py`、`agent/loop.py`、`agent/loop_wiring.py`：安全预览、持久思考与实际请求统计；`agent/loop_service.py`、`routers/ws_v2.py`：问答标签数组与重同步控制权；`harness/memory/agent_events.py`：授权有序快照；`harness/contracts/loop_events.py`：目录 v4；`routers/sessions.py`：草稿/会话 UI 能力；`routers/files.py`：上传者或可见会话引用访问；`frontend/src/api/agentLoop*` 与 `agent/loop`/`components/agent/loop`：新前端 reader 与命令接线。完整阶段状态见前端重写计划 §11。

**V1.82（2026-09-09）— 管理端工作区下线 + 智能体新建工作区**

管理端「工作区管理」整体下线（产品决策，无迁移路径——legacy 目录遗留由运维按数据卷直接处置，
不再提供在线孤儿清理）；用户域工作区契约不变并重编号为 §3.12.2。智能体草稿会话绑定面板新增
「新建工作区」入口（即建即绑）。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/routers/workspaces.py` | 删除（管理端 `/api/admin/workspaces` 路由整文件下线） |
| `backend/api/app/main.py` | 移除 `workspaces.router` 注册与导入 |
| `backend/api/app/workspace_service.py` | 删除 `orphan_direct_children`，头注同步 |
| `backend/api/tests/test_admin_workspaces.py` | 删除（随路由下线） |
| `backend/api/tests/test_user_workspaces.py`/`test_sandbox_review_fixes.py` | 移除 admin 导入与孤儿/管理端目录定位测试 |
| `frontend/src/views/AdminWorkspaces.vue` | 删除（管理端工作区页面） |
| `frontend/src/router/index.ts`/`frontend/src/layouts/MainLayout.vue` | 移除 `/admin/workspaces` 路由与侧边栏菜单 |
| `frontend/src/api/http.ts`/`frontend/src/api/types.ts` | 移除 `api.admin.*` 工作区接口与专属类型（保留 `WorkspaceFolder`） |
| `frontend/src/views/Agent.vue` | 草稿绑定面板新增「新建工作区」（`createDraftWorkspace` 即建即绑） |
| `docs/AI测试与评估平台-API.md` | V1.82：§3.12.2 下线登记、原 §3.12.3 重编号、版本与清单更新 |

**V1.83（2026-09-09）— Agent 消息链路兼容修复**

无新增 REST/WS 字段与数据库迁移。默认思考偏好不支持时解析到 off；显式选择仍严格校验。DeepSeek/Qwen Anthropic 流按兼容模型接收空签名，off 显式下发。具体证据与验证边界见 [消息链路兼容修复](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E6%B6%88%E6%81%AF%E9%93%BE%E8%B7%AF%E5%85%BC%E5%AE%B9%E4%BF%AE%E5%A4%8D.md)。

| 修改代码文件 | 作用 |
| --- | --- |
| `backend/api/app/agent/loop_wiring.py` | 默认偏好与显式档位分开校验 |
| `backend/api/app/llm/providers/anthropic.py`、`options.py` | 兼容空签名的收流/回填与真实 off 参数 |
| `frontend/src/utils/requestId.ts`、`api/agentLoopWs.ts`、`components/agent/loop/AgentWorkspace.vue`、`AgentComposer.vue` | HTTP 消息/附件/命令标识，超时与原请求重试 |
| `frontend/vite.config.js`、`frontend/.env.example` | REST/WS 同源开发代理配置 |
| `backend/api/tests/test_loop_profile_selection.py`、`test_loop_llm.py`、`test_loop_llm_sdk.py`；`frontend/tests/requestId.test.mjs`、`agentLoopWs.test.mjs`、`e2e/agentLoop.spec.ts` | 回归配置、真实 SDK/Runtime、HTTP 浏览器与超时场景 |

**V1.84（2026-09-09）— 废除首次登录强制改密机制**

产品决策：移除「首次登录强制改密」全链路。开户、重置密码与引导成员不再置 must_change_password=true；登录不再被强制改密 Modal 拦截；users.must_change_password 列与响应字段保留（恒 false，兼容历史行与请求体）。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/shared/models.py` | User.must_change_password 默认值 true → false（列保留） |
| `backend/api/app/schemas.py` | UserCreate.must_change_password 默认 true → false（字段保留兼容） |
| `backend/api/app/routers/users.py` | 开户恒 false；reset-password 不再置 true |
| `backend/api/app/routers/auth.py` / `app/main.py` | change-password 不再维护标记；bootstrap 恒 false |
| `frontend/src/views/Login.vue` | 删除强制改密弹窗/状态/拦截分支/提交函数 |
| `frontend/src/layouts/MainLayout.vue` / `frontend/src/stores/auth.ts` | 改密弹窗收敛普通形态；移除 mustChangePassword getter |
| `docs/AI测试与评估平台-API.md` / `docs/AI测试与评估平台-PRD.md` / `AGENTS.md` | V1.84 契约与产品语义登记 |

**V1.85（2026-09-09）— 思考滑块与兼容模型请求参数**

无新增 REST/WS 字段。`allowed_efforts` 与实际调用继续共用 resolver；DeepSeek V4 开放 off/high/max，Qwen3.6 Flash 开放预算档位。传输边界、厂商依据和线上验证限制见 [消息链路兼容修复 V1.1](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E6%B6%88%E6%81%AF%E9%93%BE%E8%B7%AF%E5%85%BC%E5%AE%B9%E4%BF%AE%E5%A4%8D.md)。

| 修改代码文件 | 作用 |
| --- | --- |
| `backend/api/app/llm/providers/options.py`、`llm/loop_contracts.py` | 兼容 effort/预算映射，限制 output_config 结构 |
| `frontend/src/components/agent/loop/ThinkingControl.vue` | 单候选明确不可调节 |
| `backend/api/tests/test_loop_profile_selection.py`、`test_loop_llm.py`、`test_loop_llm_sdk.py`、`frontend/tests/e2e/agentLoop.spec.ts` | 验证 UI 候选、WS 档位、SDK HTTP 参数与换档后的工具回填 |

**V1.89（2026-09-10）— 工作区图片与文件搜索工具**

`read_image`、`glob`、`grep` 为 AgentLoop 已接线的原生只读工具。它们只访问会话绑定的工作区：
搜索跳过版本库、依赖缓存与符号链接；图片只支持≤4MB 的 PNG/JPEG/GIF/WebP，图片数据只在
当前模型回合传递，绝不写入 WS、ToolCard、事件日志或恢复快照。

| 实际修改文件 | 作用 |
| :--- | :--- |
| `backend/api/app/harness/execution/registry.py` | 注册三项工具、字段 Schema、只读权限、输出投影与恢复提示 |
| `backend/api/app/harness/execution/dispatch.py` | 统一 realpath 工作区边界；实现图片头解析和受限图文块、glob/grep 遍历与结果上限 |
| `backend/api/app/harness/execution/loop_tools.py` / `scheduler.py` | 将图片图文块仅回填给当前模型请求，持久终态仍保存安全文字摘要 |
| `backend/api/app/agent/loop_wiring.py` / `harness/execution/loop_bridge.py` | 将三项工具加入 AgentLoop 白名单与只读并行调度集合 |
| `backend/api/tests/test_harness_execution.py` / `test_loop_tools.py` | 覆盖注册、图片字节不落日志、工作区/VCS 边界与无效输入 |
| `docs/AI测试与评估平台-API.md` | V1.89：§4.3.1 原生工具契约与本清单 |

**V1.90（2026-09-10）— 原生工具输出 Schema 闭合校验**

工具注册期进一步约束受限 JSON Schema：同层 `required` 中每个字段必须在同层
`properties` 声明，拼写错误或不可满足的 Schema 一律以 `VALIDATION` 拒绝登记。运行期
`output_schema` 校验对象统一为浏览器对外的 `display` 投影；含 `model_text`、图文块、
溯源等内部字段的外层包装不属于输出契约。`read_image`、`glob`、`grep` 的成功展示投影均
设为闭合对象，固定字段缺失、类型不符或多余字段均归一为 `INTERNAL`，不向浏览器泄露内部结果。

| 修改文件 | 作用 |
| --- | --- |
| `backend/api/app/harness/execution/registry.py` | 校验 `required ⊆ properties`，闭合三项原生工具的展示输出 Schema |
| `backend/api/app/harness/execution/dispatch.py` | 按 `to_tool_data().display` 执行输出 Schema 校验，隔离模型内部回填字段 |
| `backend/api/tests/test_harness_execution.py` | 覆盖无效 required、图片图文外层与闭合展示投影 |
| `docs/AI测试与评估平台-API.md` | V1.90：登记 Schema 闭合校验规则 |

**V1.91（2026-09-10）— 工具 Schema 轨迹快照**

`assistant.start.data.request_summary.tools[]` 对齐 DeepSeek Harness 的原生工具定义：
`name`、`description`、`parameters`。`parameters` 为 JSON Schema 根对象，不再把
`parameters_schema` 暴露为新的 v2 轨迹字段；前端轨迹页默认在工具记录打开 Schema 标签，
以工具描述和可折叠 JSON Schema 展示本轮真实快照。为保证历史回放可读，旧快照仍接受
`parameters_schema` 作为仅前端的兼容回退。

| 修改文件 | 作用 |
| --- | --- |
| `backend/api/app/agent/loop_presentation.py` | 生成 DSH 外形的工具请求快照 |
| `backend/api/tests/test_loop_presentation.py` | 固化 `name/description/parameters` 轨迹契约 |
| `frontend/src/components/agent/loop/TraceWorkspace.vue` | 优化事件时间线、工具详情与 Schema 面板，并兼容旧快照 |
| `frontend/tests/agent-loop-style-preview.html` | 使用新工具快照格式提供轨迹样式预览 |
| `docs/AI测试与评估平台-API.md` | V1.91：§4A 字段契约与本清单 |

**V1.93（2026-09-11）— AgentLoop 任务工具命名兼容与状态卡片**

`task.create`、`task.status`、`task.cancel` 的注册表短名、模型 Function Calling
安全 wire 名和 MCP 目录全名由同一后端命名契约统一。模型请求保持
`platform_task_create/status/cancel`，调度器仅接受该名称、注册表短名或已登记的
`platform.tasks.task.create/status/cancel`，并始终使用同一个 `ToolDef` 的输入/输出
JSON Schema 与 MCP `tool_id`；未知别名不得推断为平台工具。调用事实的 `name` /
`wire_name` 保留模型原始回传，`registry_name` 固定为短名。前端 Task 卡片读取这些已
脱敏工具展示字段，再按返回的 `task_id` 关联持久 `task.queued/progress/report/end` 事实；
Worker 事实覆盖一次调用快照，不新增浏览器 WS 字段。

| 实际修改文件 | 作用 |
| --- | --- |
| `backend/api/app/harness/execution/task_contract.py` | 固化任务工具三层名称与只读归一函数，不复制 JSON Schema。 |
| `backend/api/app/harness/execution/loop_bridge.py` / `scheduler.py` | 为本轮模型注册安全 wire 名，受控接纳三种既有名称并保持原始 wire 审计。 |
| `backend/api/app/agent/loop_presentation.py` | 三种任务名称投影同一字段白名单与安全展示短名。 |
| `frontend/src/agent/loop/taskPresentation.ts` / `components/agent/loop/TaskRunCard.vue` | 从安全预览和 Worker 事实构建实时 Task 卡片。 |
| `backend/api/tests/test_loop_tools.py` / `test_loop_presentation.py` / `frontend/tests/agentLoop.test.mjs` | 覆盖 Schema 同源、三名称路由、脱敏展示及前端状态关联。 |

**V1.95（2026-09-11）— 原生 task 会话规划快照**

原生 `task` 采用 DeepSeek Harness `todo_write` 的会话规划语义：模型每次提交完整
`steps` 列表，成功写入的最后一个 `task_plan.updated` 即为该 Agent 会话当前计划。该事件
包含 `plan:{goal,description,steps,counts}`，与同一 `tool.result` 在一个事务提交；它必须引用
同一回合、步骤、attempt、调用和 `tool.call` 序号，且快照必须逐字等于成功 `task` 的规范参数。
因此失败调用或 `tool.call` 草稿不会覆盖已生效计划。浏览器只消费该持久事件构建
`TaskStateDrawer`，断线重连和状态快照均按事件流回放；工具轨迹保留展示价值，但不是计划状态源。

| 实际修改文件 | 作用 |
| --- | --- |
| `backend/api/app/harness/execution/{dispatch,scheduler}.py` | 规范任务快照、限制顺序规划单活跃步骤，并把 task 成功结果与快照作为一组提交。 |
| `backend/api/app/harness/memory/agent_events.py` / `harness/contracts/loop_events.py` / `agent/events.py` | 登记、校验并投影 `task_plan/updated` 事实。 |
| `frontend/src/{api/agentLoopTypes.ts,agent/loop/reducer.ts,components/agent/loop/AgentWorkspace.vue}` | 只按权威规划事件更新和恢复抽屉，不再读取工具调用草稿。 |
| `backend/api/app/routers/mcp.py` | 修正工具目录中已过期的 task handler、字段与管线描述。 |
| `backend/api/tests/test_loop_tools_pg.py` / `test_loop_presentation.py` / `frontend/tests/agentLoop.test.mjs` | 覆盖原子提交、失败不覆盖、重连回放及前端投影。 |

**V1.98（2026-09-13）— 用户工作区音视频流式预览播放与文件上传**

用户工作区新增影院级音视频播放器与全格式文件上传能力：
`GET /api/workspaces/{id}/files/raw` 引入 `download: bool = false` 参数与完整音视频 MIME 映射，默认 `inline` disposition 配合 Starlette FileResponse 提供的 HTTP 206 Range 支持，实现音视频在浏览器端秒开拖拽与流式播放；
新增 `POST /api/workspaces/{id}/files/upload` 端点与前端拖拽/工具栏上传，支持多格式文件直接写入工作区，受目录防穿越与磁盘配额检查约束并记录审计日志。前端新增 `WorkspaceVideoViewer` 影院级播放器，支持时间轴拖拽、倍速播放（0.5x–2.0x）、音量记忆、全屏、画中画（PiP）、快进/快退快捷键与错误容错回退。

| 实际修改文件 | 作用 |
| --- | --- |
| `backend/api/app/workspace_service.py` | 新增 `save_workspace_file_bytes` 写入函数，封装目录规范化、安全校验与文件写入 |
| `backend/api/app/routers/user_workspaces.py` | `get_raw_file` 增加 `download` 参数与 MIME 映射支持 inline 播放；新增 `upload_workspace_file` 端点 |
| `backend/api/tests/test_user_workspaces_files.py` / `test_user_workspaces.py` | 覆盖文件上传工具函数、raw/upload 未认证安全阻断与单测用例 |
| `frontend/src/api/http.ts` | 新增 `getRawFileUrl` (带 download 参数) 与 `uploadFile` API 客户端方法 |
| `frontend/src/components/workspace/WorkspaceVideoViewer.vue` | 新增影院级视频播放器组件，支持进度控制、音量记忆、倍速、全屏与元数据展示 |
| `frontend/src/views/UserWorkspaces.vue` | 接入视频播放器、音视频文件图标识别、工具栏上传按钮及文件树拖拽上传能力 |
| `docs/AI测试与评估平台-API.md` | V1.98：§3.12.2 接口契约更新与修订清单 |

## 2026-09-09 协议档供应商与完整 URL 优化

详见 [协议档供应商思考适配](AI测试与评估平台-协议档供应商思考适配.md) V1.0：十个供应商新建入口、真实模型品牌图标、只读能力投影及 `full_url` 字段以该节定义为准。管理页和编辑弹窗删除思考强度设置，仅在对话输入框选择；AgentLoop 按供应商能力初始化，不再继承 legacy 全局思考偏好。完整 URL 开启后不追加版本或协议后缀，后台主模型调用使用同一规则。

**V1.99（2026-09-13）— AgentLoop 模型错误安全摘要**

模型 SDK 的结构化状态码和错误类别只用于服务端分类，不透传上游正文。失败的
`assistant.end` 可选增加 `error_message`，与已有 `error_code` 一起显示在对应模型
回复下方：额度或余额耗尽为 `BUDGET_EXCEEDED`，输入超过模型上下文限制为
`VALIDATION`，限流、认证失败、模型不可用、连接失败与服务端异常为 `UPSTREAM`。
每类场景只发送固定的中文处理建议；API Key、供应商错误正文、请求参数和堆栈不进入
事实、回放或浏览器事件。该字段为既有事件的可选增量，旧客户端可以忽略。

| 实际修改文件 | 作用 |
| --- | --- |
| `backend/api/app/llm/loop_contracts.py` | 从安全结构化错误字段识别额度、上下文、限流、认证与模型状态，并生成平台码和固定摘要。 |
| `backend/api/app/agent/loop.py` / `agent/events.py` | 将模型内部分类收敛为平台错误码，并在失败 `assistant.end` 白名单投影 `error_message`。 |
| `frontend/src/components/agent/loop/AgentWorkspace.vue` | 在失败的模型回复下展示错误码和安全中文处理建议。 |
| `backend/api/tests/test_loop_llm.py` / `test_loop_ws_protocol.py` / `frontend/tests/agentLoop.test.mjs` | 覆盖分类、脱敏投影与前端回放状态。 |
| `docs/AI测试与评估平台-API.md` | V1.99：记录失败 `assistant.end` 的错误字段和映射口径。 |



### V2.2 修改代码文件与作用清单（审查日期：2026-09-15）

| 文件 | 作用 |
| --- | --- |
| backend/api/app/llm/providers/reasoning_templates.py、llm/loop_contracts.py | 按供应商方言编码并允许受控整数强度；模型名称只作推荐 |
| backend/api/app/profile_probe.py、profile_reasoning.py | 正反向证据、结束状态、总截止时间、同参去重及模板版本失效 |
| backend/api/app/schemas.py、routers/profiles.py、routers/sessions.py | reasoning_mode 与待验证状态、安全失败原因 |
| frontend/src/api/types.ts、api/agentLoopTypes.ts | 对应增量字段类型 |
| frontend/src/components/agent/loop/ThinkingControl.vue、AgentComposer.vue | 按真实模式展示控件 |
| frontend/src/components/modals/ProfileModal.vue | 模型变更与批量推荐 |
| backend/api/tests/test_reasoning_templates.py、test_loop_profile_selection.py | 参数与探测回归、响应字段边界 |

完整实现边界及官方来源见[模型思考模板自动继承实施方案 V1.3](./AI测试与评估平台-模型思考模板自动继承实施方案.md)。

### V2.4 修改代码文件与作用清单（审查日期：2026-09-15）

本次不改变 REST 或 WS JSON 字段，只扩充协议档目录数据及其受控模板。新建协议档按
供应商和协议分别填充 Base URL；NVIDIA NIM 的 Anthropic 地址必须填写实际部署根地址。

| 文件 | 作用 |
| --- | --- |
| `frontend/src/utils/profileVendors.ts`、`components/modals/ProfileModal.vue` | 登记供应商协议矩阵，切换协议时同步 URL、模型与模板，并禁用官方未提供的组合 |
| `backend/api/app/llm/providers/reasoning_templates.py`、`anthropic.py`、`catalog.py` | 增加 DeepSeek/NIM Messages 模板、兼容思考块回放和 MiniMax 中国区域名识别 |
| `frontend/tests/profileVendors.test.mjs`、`backend/api/tests/test_reasoning_templates.py` | 覆盖官方 URL、协议支持、模板请求字段与托管服务识别 |
| `docs/AI测试与评估平台-PRD.md`、`AI测试与评估平台-协议档供应商思考适配.md` | 固化 V1.26 产品规则和 V1.1 官方依据 |

## V2.5 专家协作 P0 内部契约登记（2026-09-15）

对应 PRD V1.27。以下是原生 AgentLoop 的内部扩展接缝，**未新增可调用的 REST/WS 命令、模型工具或前端事件**。`agent.list/spawn/status/wait/result/cancel` 仍待 P1 契约冻结与实现，不能依据方案名称尝试调用。

### 身份与日志

| 概念 | 内部契约 |
| --- | --- |
| `FactLog` | `session_id`、`append(kind, data)`、`read()`；追加返回含 `seq/ts/type/data` 的已提交事实；序号和历史仅属于本日志 |
| `RuntimeLog` | 在事实端口上增加 `actor_id`、`command_context`；持久日志可继续通过 `begin_turn` 原子接收输入；主 `SessionLog` 保持原实现 |
| 子运行日志 | 另有不可变的非空 `run_id`；P0 只有测试替身，生产存储与事务守卫未实现 |
| 授权身份 | `session_id` 始终为真实所属会话，工具 ACL 不得用运行键代替 |
| 执行身份 | 内部审批/图命名空间按 `session_id + run_id` 分离；运行缓存采用二元组；主运行不带 `run_id`，保持旧键 |
| 子运行发布 | Runtime 的进程内订阅携带 `run_id`；不直接进入主会话 WS 流，后续须经过持久 outbox 和主写者投影 |

### 生命周期与预算

- `TurnDependencies.children` 是可选的回合所有权对象，非客户端字段。为空时保留既有行为；非空时，图正常终态与 Runtime 取消/异常收尾均先收拢子任务。
- `TurnChildren.start` 先检查是否收尾及累计创建上限，再构造协程。关闭幂等，重复取消不跳过子任务的异步清理。任务已结束不代表业务成功，最终运行结果仍须由 P1 状态机验证。
- `BudgetedAdapter` 包装已授权、冻结配置的原适配器，保留唯一 AgentLoop 的重试策略。每个运行必须使用服务端分配的稳定身份，并共享同一个 `ModelCallBudget` 对象；未装配该对象的既有会话不受新限额影响。
- 额度耗尽使用内部 `collaboration_call_budget`，对外仍为既有 `BUDGET_EXCEEDED`；协作关闭后禁止新请求，使用 `CONCURRENCY`。这些错误不可重试，不能新增第十一种平台错误码。
- 当前计数在进程内有效，进程重启后不能据此恢复调用或重新分配预算；后续持久预留、未知用量处理、总金额上界及权限相交需另行冻结和验收。

### 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/api/app/harness/contracts/fact_log.py` | 抽出日志端口与独立运行命名空间 |
| `backend/api/app/agent/loop.py`、`runtime.py`、`collaboration_scope.py` | 同一图中的回合归属、审批域和取消收尾 |
| `backend/api/app/agent/model_budget.py` | 共享调用次数/并发限制，无新的重试循环 |
| `backend/api/app/harness/execution/scheduler.py`、`approval.py` | 工具执行身份透传和审批路由隔离 |
| `backend/api/tests/test_subagent_foundations.py` | P0 并发与取消实验；验证状态详见技术方案 §22 |

## V2.6 专家协作 P1 契约（2026-09-16）

### 模型调度工具

主回合选择 `general` 专家且 `agent_subagents_enabled=true` 时，模型可见以下六个工具。模型 wire 名由平台把点号转为安全名称（如 `agent.spawn` → `platform_agent_spawn`），事实中的 `registry_name` 保留短名。子运行不注入这些工具，因此 P1 最大委派深度固定为 1。

| 工具 | 必填输入 | 语义 |
| --- | --- | --- |
| `agent.list` | 无 | 返回可调度专家的公开摘要 |
| `agent.spawn` | `expert_id,goal,output_contract` | 原子创建实例和首次运行，立即返回 `collaboration_id/instance_id/run_id/status` |
| `agent.status` | `run_ids[1..8]` | 按输入顺序返回状态与结果可用性 |
| `agent.wait` | `run_ids[1..8]` | `mode=any\|all`，`timeout_seconds=0..30`；等待不占模型请求槽 |
| `agent.result` | `run_id` | 返回终态成果；未终态时 `available=false` |
| `agent.cancel` | `run_id,reason` | 先持久化取消请求与回执，再停止本地运行 |

`agent.spawn` 与 `agent.cancel` 使用服务端注入的 `caller_run_id + call_id` 作为幂等身份。同一身份和相同参数返回原回执；不同参数返回 `CONCURRENCY`。首期每协作最多 8 个实例、3 个并发模型流、80 次模型调用、每个专家 20 次调用；主 Agent 与子 Agent 共用调用账本。该硬限制只针对调用次数，不表示 token 或金额硬预算。

子运行权限取主会话、平台白名单和专家声明交集，且因 P1 没有子运行人工审批通道，只注入当前档位可以自动执行的工具：tier1 为文件/图片只读与 glob/grep，tier2/tier3 才可按既有档位规则获得写改和公开网页能力。不开放 `bash`、人工交互、Worker 任务或继续委派。每个运行使用会话沙箱下 `.subagents/<run_id>` 独立目录。子日志只写 `agent_run_events`，不会把专家历史合并进主会话模型历史。

### REST 查询与停止

| 方法与路径 | 返回/输入 | 权限 |
| --- | --- | --- |
| `GET /api/sessions/{session_id}/collaborations?limit=20` | `{items: AgentCollaborationSummary[]}` | 沿用会话可见性 |
| `GET /api/collaborations/{collaboration_id}` | 协作、预算和 `runs[]` 安全投影 | 沿用父会话可见性 |
| `GET /api/agent-runs/{run_id}/events?after_seq=-1&limit=100` | 独立运行事实分页 | 沿用父会话可见性 |
| `POST /api/collaborations/{collaboration_id}/cancel` | `{reason}` → `{accepted,run_ids}` | 仅父会话创建者 |
| `POST /api/agent-runs/{run_id}/cancel` | `{reason}` → `{accepted,run_id}` | 仅父会话创建者 |

协作状态为 `running/succeeded/failed/cancelled`；运行状态为 `queued/running/succeeded/failed/cancelled`。页面通过持久 REST 投影恢复并在活动期短轮询，因此刷新或 WS 重连不会生成重复实例。P1 仍是前台同进程执行：主回合终态前会停止并等待未完成子任务；跨进程租约恢复、后台续跑、信箱和共享工作项属于 P2/P3。

### V2.6 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/shared/models.py`、`backend/api/migrations/versions/f70e5a53bd54_新增专家协作与子运行事实表.py` | 五类持久实体及 Alembic 自动生成迁移 |
| `backend/api/app/agent/{collaboration.py,subagent_log.py,subagent_tools.py}` | 调度器、独立事实日志与六工具契约 |
| `backend/api/app/agent/loop_wiring.py`、`harness/execution/loop_bridge.py` | 主回合工具装配、权限交集、共享预算和协作回调 |
| `backend/api/app/routers/collaborations.py` | 会话可见投影、事实分页与停止入口 |
| `frontend/src/components/agent/loop/CollaborationPanel.vue`、`AgentWorkspace.vue`、`api/{http.ts,types.ts}` | 协作面板、轮询恢复、成果和停止操作 |
| `backend/api/tests/test_subagent_collaboration.py` | 并行实例、幂等回执、日志隔离与工具目录回归 |

## V2.7 专家协作 P1 审查修复（2026-09-16）

- `agent_subagents_enabled=false` 同步移除模型可见 `agent.*`，默认助手仍可使用既有工具与普通对话。
- `agent.spawn` 创建事务锁定协作行；整组取消锁存或本回合资源已关闭时，新请求返回 `CONCURRENCY`，不创建实例/运行。已有调用身份先按 V2.6 校验并返回原回执，不因取消破坏幂等。
- P1 协作状态为当前已创建运行的汇总，不等于父回合终态。同一主回合分批调度时，允许的新运行与协作 `running/finished_at=null` 原子提交；有活动运行时保持 `running`。整组取消禁止后续新派发，单个专家取消不锁存整组。
- 主回合正常、取消及异常收尾在运行时 drain 后冻结调用账本并写入最终快照，包含最后一次主模型汇总调用；查询字段保持 V2.6 不变。

### V2.7 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/api/app/agent/loop_wiring.py` | 开关白名单与当前回合资源接线 |
| `backend/api/app/agent/collaboration.py` | 行锁取消门禁、分批状态恢复与预算结算 |
| `backend/api/tests/test_loop_wiring.py`、`test_subagent_collaboration.py` | 六项装配、取消、状态、正常/取消预算回归 |

## V2.8 专家交付与评测计划连接契约（拟议，2026-09-16）

对应 PRD V1.30、[专家协作方案 V0.8 §13.7–§13.11](AI测试与评估平台-专家Subagent与多Agent协作技术方案.md)和[基准测试方案 V0.5 §15.5–§15.6](AI测试与评估平台-大模型基准测试方法与榜单建设方案.md)。以下仅冻结设计方向和字段语义，尚未实施；**不新增 REST/WS 路径，不修改现有 `agent.spawn`、`agent.result`、`task.create` 输入/输出 schema 或 `tasks.kind` 枚举**。实施时先补传输绑定、完整 JSON Schema、字段上限、鉴权、迁移与错误用例，再开放调用。

### V2.8.1 共用引用与身份（拟议）

受控制品引用采用 `{kind,id,version,hash}`：`kind` 为登记的制品类型，`id` 为服务端稳定身份，`version` 为明确版本字符串，`hash` 为固定规范化算法计算的内容摘要；不接受 `latest`、任意 URL/服务器路径或纯展示标题。种类、版本和 hash 必须与服务端登记对象一致，不能信任模型自报。正式数据仍沿用 `evaluation_asset_manifest.v1` 的 case/资产/用途身份，引用只是定位包装，不替换其中的稳定任务身份。

制品服务负责实际内容保存、规范化编码和 hash 算法登记；嵌套大清单使用可读取的受控引用，不能只传摘要与条目数。每次解引用复验用户、父会话、材料用途和消费阶段；不存在与不可见统一使用现有 `NOT_FOUND` 语义。未知 schema、缺必需字段、引用版本/hash 不符或不支持能力返回 `VALIDATION`；参数身份冲突使用 `CONCURRENCY`。旧回执可回放但内容读取仍需当前授权，不能用 hash 代替访问控制。

`collaboration_id/run_id` 标识专家准备或分析，`plan_id` 标识评测计划，`task_id` 标识 Worker 业务执行，`report_id + revision` 标识报告修订，必须分别存储关联，不能彼此冒用。身份与验证/审批元数据由服务端注入。

### V2.8.2 expert_deliverable.v1（拟议内部对象）

| 字段 | 类型/语义 |
| --- | --- |
| `schema_id` | 固定字符串 `expert_deliverable.v1` |
| `deliverable_id`、`revision` | 服务端稳定 ID 与正整数修订号；内容修改生成新修订，不覆盖旧正文 |
| `kind` | `benchmark_blueprint / data_manifest_candidate / scoring_policy_draft / report_analysis` |
| `producer` | `{collaboration_id,run_id,expert_id}`，从真实执行身份注入；不能用模型传参冒充其他专家 |
| `scope` | `{evaluation_mode,scenario_ids}`；模式取 `model/rag_system/agent_system`，仅登记已实现适配器的模式才可执行 |
| `based_on_refs` | 上游交付、用户需求制品、已发布资产或报告的精确引用数组；生产前校验允许范围 |
| `content_ref` | 正文受控引用；服务端按 `kind` 对解引用正文进行结构、类型与证据完整性校验 |
| `validation` | 服务端记录 `{status,validator_version,issues}`，status 为 `pending/validated/rejected`；只是交付校验，不代表数据发布、用户批准或入榜 |

正文分型要求：蓝图包含测量目标/模式/场景/能力/指标候选/预算/排除项；候选数据清单包含蓝图引用、来源/许可/用途、条目/来源组、独立验证与覆盖缺口；评分草案包含评分器或 rubric、分档/转换/证据/缺失/复核/校准；报告分析包含固定报告引用、指标与样本引用、结论及不确定性。必须落实对应的严格正文 schema 后才将验证状态设为 `validated`，不能仅凭合法 JSON、专家 `succeeded` 或一句“已完成”通过。

数据专家只产生候选；发布资产由采集侧按其审核策略形成。报告分析只产生解释制品；正式原分、复核分和人工改判保留独立评分记录。专家作者不能自己写服务端验证状态、审核者或批准时间。

### V2.8.3 evaluation_plan.v1（拟议内部对象）

| 字段 | 类型/语义 |
| --- | --- |
| `schema_id` | 固定字符串 `evaluation_plan.v1` |
| `plan_id`、`revision`、`digest` | 服务端稳定 ID、正整数修订、规范化摘要；批准与执行绑定同一三元组 |
| `session_id`、`created_by` | 从当前授权会话和操作者注入；计划/任务关联必须处于同一允许范围，不能通过替换模型参数转移归属 |
| `evaluation_mode`、`suite_ref` | 被测对象模式与冻结套件版本；系统评测不混入纯模型榜 |
| `asset_manifest_ref`、`sample_manifest_ref` | 已发布资产和实际样本身份/顺序/重复安排的制品引用；不能以行号或数量替代稳定样本清单 |
| `target_snapshot_refs` | 授权目标安全配置引用数组，含实际模型/协议/版本及运行参数；不包含密钥，使用用途为 `target` |
| `execution_policy_ref` | 提示、适配器版本、上下文/工具、采样、输出/思考、重试/重复、超时与停止策略 |
| `scoring_policy_ref` | 评分器/rubric、裁判安全配置与 `judge` 用途、原始量纲/转换、证据、校准、复核和无效分处理 |
| `aggregation_policy_ref` | 场景权重、分母、失败/缺失处理、统计方法、业务验收与入榜资格；不得临时重分配缺失权重 |
| `budget_policy_ref` | 分阶段、分资源的额度/soft-hard 模式/可证明上界与停止语义；未知费用明确标记 |
| `lineage_refs` | 已验证专家交付精确版本数组；直接表单创建的合法计划可为空，不能为凑字段伪造专家运行 |
| `approval` | 服务端的批准人、批准时间和批准对象摘要；用户确认后生成，不由模型填写 |

计划 `digest` 覆盖 schema、计划身份/修订及除 `digest/approval` 外全部执行相关内容和精确引用；审批元数据单独审计，避免摘要自引用。规范化算法随 schema 注册，制品正文以被绑定 hash 校验。修改任何被覆盖内容都产生新修订，旧批准不迁移到新版本。

### V2.8.4 确认、提交、取消与报告（拟议行为）

1. 计划服务检查交付、发布资产、执行与评分能力、用途权限及预算配置，生成待确认的不可变版本。用户确认绑定 `plan_id/revision/digest`，沿用既有交互授权与互斥机制；具体传输字段待实现登记，不将这些字段提前塞入现有工具请求。
2. 入队前复验必要条件。计划版本的提交回执、业务任务和关联在同一事务提交，唯一约束防重复确认产生两个任务；会话已有活动任务仍受既有并发限制。计划—任务持久模型/迁移尚未创建。
3. 第一批只编译已实现的文本能力到 `kind=benchmark`；模式、评分、重复或取样未支持时拒绝，不降级为默认行为。目标凭据运行时受控解析，已撤销授权不因计划获批而绕过。
4. 准备协作终止不取消已创建 Worker 任务；取消业务任务使用既有 `task.cancel`。取消锁存与旧回执重放沿用 V2.7，不用旧协作重新派发。
5. Worker 记录执行、评分、统计与报告引用；准备回合不等待任务结束。后续用户回合从固定报告版本启动新的分析协作，刷新只恢复状态；自动后台唤醒不在本契约内。
6. 仅评分规则改变且满足复用条件时，新评分修订可引用原执行输出；目标输入或执行约束改变必须重跑。正式排名还须 B3 的同组条件、完整性与资格门禁。

### V2.8 修改代码文件与作用清单

本次只修改说明文档：本文件登记拟议语义，PRD 登记目标范围，专家协作方案说明调度/隔离/交付，基准方案说明执行/统计/验收。未修改代码、请求 schema、数据库、运行提示词或既有报告口径。

## V2.9 评测准备专家与受控成果（2026-09-16）

本节落实 V2.8 的准备阶段子集：新增 `benchmark-designer`（`benchmark_blueprint`）、`benchmark-data-curator`（`data_manifest_candidate`）、`benchmark-scoring-designer`（`scoring_policy_draft`）。只起草 `evaluation_mode=model` 的文本评测；不发布数据，不批准计划，不执行评分。报告专家、报告版本引用和计划入队仍待 J2/J3。

### V2.9.1 调用与持久化

- 保留六个 `agent.*` 工具。`agent.spawn` 增量可选 `input_refs`（默认 `[]`，最多 4 个，不可重复），每项严格为 `{kind:"expert_deliverable",id,version:"1",hash}`；`id` 长度 1–128，hash 格式 `sha256:` 加 64 位小写十六进制。其余参数仍按 V2.7。普通专家不接受非空引用；数据、评分专家至少需要一份蓝图。
- 只读取**当前父会话**内 `succeeded` 且交付 `validated` 的成果；跨会话或不可见统一 `NOT_FOUND`。派发、实际消费和成果终态落库前复验会话访问、引用种类、版本、摘要与用途。不接受文件路径、URL、数据集、隐藏答案、正式报告引用；这些类型为 `VALIDATION`，不是静默忽略。
- `AgentRunEvent` 内部 `preparation/contract` 事件在创建 run/回执的同一事务写入服务端交付 ID、角色、引用和有效专家提示词快照。事件详情接口不投影快照正文。子运行通过服务器构造的独立用户消息读取完整材料，不读取父/兄弟工作目录。有效专家提示词的 SHA-256 在 `expert.prompt_version` 可见，实际运行使用冻结的同一文本；协议档 overlay 仍遵循现有运行时解析。
- 不新增表或列。每次准备运行最多生成一个独立交付，独立 UUID 存于既有 `AgentRun.result`。本批 `revision=1`；返工生成新运行、新交付 ID，可引用旧成果但不覆盖旧正文。**稳定 ID 下的递增修订链尚未实现**，不对外接受其他版本。
- 主 Agent 从 `agent.result` 取得 `result.reference` 后传入下一位专家。不得自行拼装 hash。只接受阶段为准备、模式为 model 的这三种交付；输入总量最多 64 KiB（规范化 UTF-8），超限明确拒绝，不截断。用户消息中的原始文本不获得“已校验引用”的身份。

### V2.9.2 模型提交与服务端验收

准备专家最终回复必须是单个 JSON 对象 `{scope,body}`，不得带代码围栏或额外字段。输入/输出正文均以 Pydantic 严格 schema 校验（类型不转换，所有对象 `extra=forbid`）；精确 JSON Schema 由 `agent.list` 返回的 `submission_schema` 和子运行的系统约束提供，唯一来源 `agent/preparation.py`。通用限制：文本去除首尾空白后非空、短文本不超过 2,000 字、长文本不超过 8,000 字、列表不超过 32 项（候选最多 100 项），最终回复最多 64 KiB；拒绝重复 JSON 键、非有限数、重复身份和未知字段。

| 对象 | 必需正文与语义校验 |
| --- | --- |
| scope | `evaluation_mode="model"`，`scenario_ids` 为 1–16 个唯一场景 ID（字母/数字/下划线/短横线，1–64 字符）；后续交付场景须被输入蓝图覆盖 |
| blueprint body | `measurement_goal,capabilities,metrics,budget,exclusions,assumptions`；指标包含唯一 `id,description,direction(higher/lower)`；预算包含 `max_samples(1–10000),max_target_calls(1–100000),max_judge_calls(0–100000),cost_limit_usd(非负有限数或null)`；未知成本使用 null，目标调用额度不得小于样本数 |
| data body | `sources,candidates,coverage_gaps`；来源包含唯一 `source_id,uri,license,provenance,intended_use(development/candidate)`；候选包含唯一 `case_id,source_id,group_id,scenario_id,input,evidence_locator,verification_plan`，来源/场景必须能匹配；URI 只记录 http(s) 来源，不自动下载、不证明许可有效；不接受标准答案、已审核或已发布字段 |
| scoring body | `scorer(exact_match/regex/llm_rubric),dimensions,normalization,evidence_requirements,missing_policy(zero/review),review_triggers,calibration_plan`；每个维度 `id,weight,anchors`，权重为 (0,1] 且总和为 1，锚点必须恰好覆盖 `score=0,0.5,1` 及非空 description；这是草案，不能据此声称 Worker 已支持该评分策略 |

`validated` 只表示结构、内部引用和声明的证据定位字段完整；不代表来源真伪、许可审核、答案正确、rubric 已校准、用户批准或入榜合格。主 Agent 不得把该标记解释为事实审核结论。

### V2.9.3 结果投影与错误

旧 `result.content/finish_reason/complete` 保留。准备专家在模型正常结束且结构验收通过时追加：

- `deliverable`：V2.8 `expert_deliverable.v1` 信封；`producer` 和 `based_on_refs` 来自派发快照，`scope` 经过校验，`validation={status:"validated",validator_version:"preparation.v1",issues:[]}`。
- `body`：校验后的正文；`deliverable.content_ref={kind:"expert_deliverable_body",id:deliverable_id,version:"1",hash}`，仅由结果一并读取，不能作为 `input_refs` 类型。
- `reference`：`{kind:"expert_deliverable",id:deliverable_id,version:"1",hash}`。正文 hash 覆盖 body；交付 hash 覆盖 `{deliverable,body}`。算法为 `preparation-json.v1`：Python JSON `sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False` 后编码 UTF-8 再 SHA-256，无时间戳参与。该算法不是跨语言 RFC 8785 声明。

验收失败：run 为 `failed`、`error_code=VALIDATION`、`complete=false`；`result.validation={status:"rejected",validator_version:"preparation.v1",issues:[{path,code}]}`，最多 20 项，不回显异常栈/校验输入；不产生 `reference`。取消/运行失败也不能发布可复用成果。终态写入只执行一次，迟到结果不能改写。

`agent.list` 的准备专家增量返回 `deliverable_kind` 和 `submission_schema`；网页目录仅返回 `deliverable_kind`。已有协作详情与 `agent.result` 投影增量字段；前端显示“结构校验通过（草稿）/交付校验失败”、类型、交付 ID、引用数量和问题路径。页面刷新只读取数据库，不重新派发。

### V2.9 修改代码文件与作用清单

- `agent/experts.py`、`expert_prompts/benchmark_*.md`：三类准备专家与最小工具范围。
- `agent/preparation.py`：严格正文 schema、受控引用、规范摘要、服务端成果验收与交付投影。
- `agent/collaboration.py`、`agent/subagent_tools.py`、`agent/loop_wiring.py`：派发契约、材料投影、冻结专家提示与终态验收。
- `frontend/src/api/types.ts`、`components/agent/loop/CollaborationPanel.vue`：草稿验收状态和可追溯引用展示。
- `backend/api/tests/test_benchmark_preparation.py`：真实持久化与调度链路、越权/篡改/伪造/取消回归；供应商调用使用替身，真实模型试点另行验收。


## 2026-09-17 Responses 协议与 New API / Ollama 供应商

- 协议枚举增加 `openai_responses`，适用于协议档创建/更新、模型发现、验证、Agent、Judge、被测模型和派生压测。默认路径为 `POST {base}/v1/responses`；已有版本段不重复追加，完整 URL 保留路径与查询串。
- 请求使用 `input`、`instructions`、`max_output_tokens` 和扁平函数工具，默认 `store=false`；工具结果以 `function_call_output.call_id` 配对。平台持有完整历史，Responses 的原始 output 项（含加密 reasoning）按现有协议状态兼容边界回填，不依赖 previous_response_id。
- 流式文本/思考摘要/函数参数映射到既有 Agent 事件，不增加 WS 事件名。失败/缺少终态不视为成功；截断以 length 收尾，非流式评测拒绝截断响应。input_tokens/output_tokens 归一用量，保留缓存与推理明细。
- 新建供应商增加 New API 与 Ollama。New API 可选 Chat、Responses、Messages，地址和模型由用户填写；实际通道支持以真实探测为准。Ollama 提供 Chat 和 Responses，默认地址 http://localhost:11434/v1，必须改为 API/Worker 可访问地址（容器中的 localhost 指容器自身），模型从服务获取或手填。
- Ollama 本地服务可用 `ollama` 作为 SDK 所需的非空占位 Key，受认证代理应填写真实 Key；不放宽其它协议档凭据校验。供应商仍沿用现有预设/端点/名称识别，不新增持久供应商字段。
- Responses 受控思考模板使用 reasoning.effort；各档位必须真实验证通过后才保存为可选能力。

### 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/shared/responses.py`、`model_urls.py`、`models.py` | 共享编解码、端点及协议约束 |
| `backend/api/migrations/versions/*responses*.py` | 扩展协议 CHECK 约束，回退前拒绝存在 Responses 档 |
| `backend/api/app/llm/providers/responses.py`、`options.py`、`reasoning_templates.py`、`resolver.py` | 原生 Responses 流、历史回填与思考模板 |
| `backend/api/app/adapters.py`、`schemas.py`、`routers/profiles.py`、`agent/loop_wiring.py` | 旧调用路径、接口枚举与输入预算 |
| `backend/worker/app/protocol.py`、`stress.py` | Worker 评测及派生压测 |
| `frontend/src/utils/profileVendors.ts`、`providerLogo.ts`、`components/modals/ProfileModal.vue`、`api/types.ts` | 供应商预设、协议选择与类型 |

协议依据：[OpenAI Responses 迁移指南](https://developers.openai.com/api/docs/guides/migrate-to-responses)、[Ollama OpenAI 兼容接口](https://docs.ollama.com/api/openai-compatibility)。


### V2.11 Responses 工具与供应商思考兼容审查（2026-09-17）

Ollama Responses 增加 `ollama-responses-effort-v1` 模板，将统一档位映射到 `reasoning.effort` 的 none/low/medium/high/max。OpenAI Chat 与通用 Responses 模板版本升至 3：早期推理型号最高映射 high，GPT-5.1-Codex-Max 及后续型号/未知兼容端点验证 xhigh 候选，探测对相同参数去重。旧模板版本的探测不能继续授权档位，需要重新验证；REST/WS 字段及事件不变。供应商保存前探测只验证文本/思考能力，不保证实际模型的工具支持。详细范围及官方依据见《协议档供应商思考适配》V1.3。

修改代码文件与作用清单：`backend/shared/reasoning.py` 共用最高档映射；`backend/api/app/llm/providers/{reasoning_templates,options}.py` 提供 Ollama Responses 模板与版本校验；`backend/api/app/responses_adapter.py` 同步映射；`backend/api/tests/test_responses_protocol.py` 覆盖多工具回填、异常禁止调度与 SDK 参数；`frontend/src/components/ProviderLogo.vue` 与 `assets/providers/{newapi,ollama}.svg` 补齐完整供应商图标。


### V2.12 协议档原生工具往返验证（2026-09-17）

`POST /api/profiles/probe-create` 和 `POST /api/profiles/{id}/probe-update` 在思考验证通过且 usages 包含 agent 时，选模板默认的已通过档位（否则首个通过档位）执行最多两次模型调用：请求固定的无副作用探测函数、回填随机结果并要求准确复述。必须有完整调用身份、合法参数、可回放的推理状态和成功终态；文本自称支持工具不算成功。两次请求共用 30 秒上限；文本/思考阶段仍为最多五档并发及 30 秒上限。探测总时限为 55 秒（工具阶段使用剩余时间，另预留资源清理），低于 REST 代理默认的 60 秒；前端探测请求超时调整为 70 秒。

`probe` 增加 `tool_probe: {status: passed|failed|skipped, effort?: string, error_code?: string}`，沿用 reasoning_probe JSON 存储；只存安全状态，不存模型正文、随机值或密钥。未选择 Agent 用途或思考验证失败时为 skipped。工具验证失败不抹去已通过的思考档位，不阻止保存评测用协议档；message 明确警告原生工具未通过，前端用警告反馈。此结果不是运行时授权或全档位能力保证，不修改工具装配开关。

ProfileOut 新增只读 `tool_probe_status: unverified|passed|failed|skipped`，默认 unverified。旧配置和已失效思考验证不能显示工具已通过；更换 API Key 或 anthropic_version 同样使旧探测失效；编辑页显示状态以支持重新验证。工具模式 legacy 也不跳过检测，它并非原生 tools 的运行时禁用开关。

修改代码文件与作用清单：`profile_tool_probe.py` 实现无副作用工具往返；`profile_probe.py` 调度与安全结果；`routers/profiles.py`、`schemas.py` 投影状态和提示；前端 `api/{types,http}.ts`、`components/modals/ProfileModal.vue` 显示结果及超时；相关测试验证真实 SDK 和错误路径。


## New API 网关思考适配修复（2026-09-17）

New API 使用独立、可持久化的协议模板，不再按模型品牌推荐原厂请求扩展：`newapi-chat-effort-v1` 发送 `reasoning_effort`，`newapi-responses-effort-v1` 发送 `reasoning.effort`，`newapi-messages-effort-v1` 发送 `thinking.type=adaptive` 与 `output_config.effort`。Messages 另提供 `newapi-messages-budget-v1`，用于不支持自适应转换的通道。关闭分别发送 `none` / `thinking.type=disabled`；普通模型可选择 `newapi-no-reasoning-v1`，不发送思考字段。

统一五档仍为 off/low/medium/high/max；Chat/Responses 的已知 GPT/o 系列最高档沿用 OpenAI high/xhigh 映射，其它模型及未知别名验证 max 候选。Chat 使用 max_tokens，Responses 使用 max_output_tokens，Messages 使用 max_tokens。网关负责向上游转换；网关版本、别名、通道与模型决定实际有效档位，只有收到思考证据且完成探测的档位才能出现在对话强度选择中。模板声明不代表已验证支持。

显式 New API 模板可用于任意部署地址，并用于恢复编辑时的供应商和管理页品牌分组；运行时模型供应商继续用于各模型的内容回放。旧档需重新编辑并验证 New API 模板后更新已保存能力，不自动沿用旧探测结果。New API Chat 保留工具轮次的 reasoning_content；Messages 兼容无签名的网关转换思考块，原生 Claude 签名要求保持不变。

图标采用与官方公开 logo.png 一致的青紫／粉色渐变版，使用现有 MIT 图标包 newapi-color.svg；图标来源：[官方公开标志](https://github.com/QuantumNous/new-api/blob/69a50029819a26c53e6babd276d49cfe2f8880ad/web/public/logo.png)。参数依据：[Chat 接口文档](https://docs.newapi.pro/en/docs/api/ai-model/chat/openai/createchatcompletion)、[网关统一思考意图与七档解析](https://github.com/QuantumNous/new-api/blob/69a50029819a26c53e6babd276d49cfe2f8880ad/relaykit/relayconvert/reasoning/intent.go)、[Claude 转换](https://github.com/QuantumNous/new-api/blob/69a50029819a26c53e6babd276d49cfe2f8880ad/relaykit/relayconvert/reasoning/claude.go)。文档仅列 low/medium/high，而当前源码接受更多值，因此最高档必须真实探测。

修改代码文件与作用清单：
- `backend/api/app/llm/providers/reasoning_templates.py`：New API 专用目录、三协议字段和普通模式。
- `backend/api/app/llm/providers/{openai,anthropic}.py`、`backend/api/app/agent/loop_wiring.py`：网关思考内容回放与上下文计量一致。
- `frontend/src/utils/{providerLogo,profileVendors}.ts`、`frontend/src/components/modals/ProfileModal.vue`：保存模板恢复供应商与品牌分组。
- `frontend/src/assets/providers/{newapi.svg,README.md}`：渐变品牌图标与来源说明。
- 后端 New API 回归与前端供应商测试：三协议、多模型别名、档位投影与重新编辑。


### 添加失败的诊断修复（2026-09-17）

保存前探测的 `attempts[].error_code` 增补安全分类：`AUTH_FAILED`（密钥或权限）、`MODEL_OR_ENDPOINT_UNAVAILABLE`（模型或接口）、`RATE_LIMITED`（限流）、`UPSTREAM_UNAVAILABLE`（上游服务）、`CONNECTION_FAILED`（连接）、`PARAMETERS_REJECTED`（协议或参数）、`INVALID_RESPONSE`（流格式）、`INCOMPLETE_RESPONSE`（未正常结束）。额度不足继续使用 `BUDGET_EXCEEDED`。这些是探测明细分类，不改变 REST 十大错误码；不回显上游错误正文、密钥或提示词。任何验证全部失败的档仍不保存。

修改代码文件与作用清单：`backend/api/app/profile_probe.py` 保留 SDK 已脱敏的具体故障类别；`backend/api/app/routers/profiles.py` 显示可操作的修正提示；`backend/api/tests/test_newapi_reasoning.py` 通过真实 SDK 注入错误状态，核对分类及秘密不外泄。


## 连通检查与 New API Responses 一致性修复（2026-09-17）

列表连接测试沿用实际对话的 build_adapter / resolve_request，不再走旧非流式 call_protocol，不再把输出上限强设为 1，也不丢失保存的思考模板。使用 profile_reasoning 投影的已验证默认档位与实际输出上限；模板未验证或失效时返回 VALIDATION 并要求重新测试。探活等待首个有效正文、思考片段或合法终态，整段上限仍为 30 秒并关闭流及连接池。探活成功只说明本次模型接口可响应，不写回思考档位或工具能力。失败前端显示服务端安全 message，状态文案改为“测试未通过”，避免把参数拒绝、等待超时统称网络断开。

GPT-5.6（含 sol/terra/luna 及快照）的统一最高档发送原生 max；已知旧型号继续 high/xhigh。New API Chat/Responses 模板版本升至 3，OpenAI Chat/通用 Responses 模板升至 4，旧探测结果须重新验证后开放档位，避免使用旧 xhigh 回执宣称 max 已验证。依据：https://developers.openai.com/api/docs/models/gpt-5.6-terra 。

Responses 识别 response.reasoning_text.delta 与已有摘要增量，保留供应商返回的协议状态，不生成或推断隐藏推理。工具调用、加密推理回放与正常结束规则不变。依据：https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_reasoning_text_delta_event.py 。

修改代码文件与作用清单：
- backend/api/app/profile_check.py、routers/profiles.py：复用运行时适配器的单次流式探活与清理。
- backend/shared/reasoning.py、backend/shared/responses.py、backend/api/app/llm/providers/{options,reasoning_templates}.py：原生 max 映射、版本失效与增量识别。
- frontend/src/api/{types,http}.ts、views/AdminProfiles.vue、components/modals/CheckResultModal.vue：保留并展示安全诊断。
- API 探活/Responses 回归测试：真实 SDK 请求、连接清理、档位映射与安全诊断；前端类型检查验证诊断字段贯通。

## 协议档审查修复（2026-09-17）

- 凭据复用限定同源（协议、主机、有效端口）。主模型、Embedding、Reranker 跨源编辑均需显式提供新 Key；保存前探测与模型列表获取使用相同规则。模型列表只从已绑定端点选择环境凭据，不再按域名子串或协议向陌生主机兜底。只有 Key、没有配套地址的旧第三方环境配置需补充 BASE_URL 或显式输入凭据；原生 OpenAI/Anthropic 专属 Key 可匹配其官方默认地址。
- 首批五档探测仍并发，RATE_LIMITED 档位在首批结束后串行重试一次，最多十次实际思考请求（单并发触发场景为九次）。重试和工具探测共用 55 秒总预算；不重试认证、参数或模型错误，不因限流推断模型不支持思考。回执仍按唯一档位保存，无新增 REST 字段。
- Responses 完成快照按 output_index/content_index 校验正文与拒绝文本。可追加的缺失后缀补齐一次；正文冲突、回退、缺失或不能追加的错序返回响应协议错误，不能宣布成功。用户正文与持久回放快照保持一致。
- 不透明协议状态以服务器 HMAC 绑定端点、模型协议、档案版本及凭据身份，不持久化原始地址/凭据或普通密钥哈希。切换连接时使用既有消息迁移流程清理旧状态；旧版兼容键会在首次续聊时清理，正文及工具调用历史保留。修改思考档位不改变连接身份。

Responses 事件字段依据：[OpenAI 官方流式响应示例](https://developers.openai.com/api/reference/typescript/resources/beta/subresources/responses/methods/create)。

修改代码文件与作用清单：
- `backend/shared/model_urls.py`、`backend/api/app/{profile_env.py,routers/profiles.py}`：同源判断、环境凭据绑定及编辑/探测/模型列表防护。
- `backend/api/app/{security.py,llm/resolver.py}`：受保护的协议状态连接作用域。
- `backend/api/app/profile_probe.py`：限流串行重试及剩余总时限。
- `backend/shared/responses.py`、`backend/api/app/llm/providers/responses.py`：正文终态核对、补齐与安全错误分类。
- `frontend/src/components/modals/ProfileModal.vue`：跨源变更重新填写密钥的提示。
- `backend/api/tests/test_{profile_credential_scope,replay_connection_scope,reasoning_templates,responses_protocol,newapi_reasoning,fetch_models}.py`：凭据边界、连接迁移、限流预算与正文一致性回归。


本轮验证：API 全量 1918 passed / 78 skipped；随后补充端口 0 边界并重跑凭据安全测试。Worker 51 passed，前端 99 passed；Ruff、typecheck、生产构建通过。所有新增供应商用例使用虚构凭据及本地替身，未使用生产密钥。


## V2.16 New API Responses 空终态兼容（2026-09-18）

部分兼容网关会按流式事件发送 `response.output_text.done` 或 `response.refusal.done`，却在 `response.completed.response.output` 返回空数组。平台只在完成状态为 `completed`、终态 `output=[]`、没有工具调用、正文恰为一个 `(output_index=0, content_index=0)` 内容块，并且完成正文严格覆盖此前全部增量时，以完成正文重建最小助手消息快照。该快照仅用于文本续聊和持久回放；不生成、推断或保存隐藏推理。

工具调用、多个正文/拒绝块、非空终态、缺少完成正文、完成正文与增量不一致、`incomplete` 终态及工具状态缺失都继续返回响应协议错误。工具能力仍须通过独立的原生工具往返验证，不能因文本兼容而显示为已支持。该限制与 [OpenAI Responses 流式事件契约](https://developers.openai.com/api/reference/typescript/resources/beta/subresources/responses/methods/create) 对终态输出和正文完成事件的要求保持一致。

修改代码文件与作用清单：
- `backend/shared/responses.py`：记录并核验正文完成事件；仅在严格限定的单文本空终态下重建助手输出。
- `backend/api/tests/test_responses_protocol.py`：覆盖完成正文重建、缺少完成正文拒绝、工具状态拒绝及 SDK 流式回归。

## V2.17 Responses 终态完整性审查修复（2026-09-18）

空终态补齐前核验流中全部已观察到的输出项与内容块，包括 `output_item.added/done` 和 `content_part.added/done`。额外消息、推理项、工具项或内容块不能被静默丢弃；正文完成事件必须与消息项及内容块的完成快照一致。非空终态同样复核这些证据。重复完成事件只允许相同内容，消息身份或类型漂移、正文完成后的增量均拒绝，不发布成功终态或回放状态。

缺少供应商消息 ID 时，补齐快照不再生成 `responses-fallback-0`。回放阶段将无 ID 的文本消息转为普通助手消息，同时兼容已持久化的旧固定 ID，避免多轮请求携带重复的伪造身份。真实供应商 ID、工具及推理快照保持原样回放；不新增 REST/WS 字段或数据库迁移。

修改代码文件与作用清单：
- `backend/shared/responses.py`：跟踪并校验输出项、内容块和身份；禁止冲突完成事件覆盖；补齐消息不伪造 ID。
- `backend/api/app/llm/providers/responses.py`：无 ID 及旧固定 ID 历史转换为普通助手消息。
- `backend/api/tests/test_responses_protocol.py`：覆盖额外输出、快照冲突、重复完成、身份变化及真实 SDK 连续三轮新旧历史回放。

## V2.18 Responses 完整工具输出项兼容（2026-09-18）

扩展 V2.16/V2.17 的空终态兼容：New API 可能已发送完整 `response.output_item.done` 工具项，却在 `response.completed.output` 返回空数组。工具或推理响应仅在全体已观察项都有完成快照、索引从零连续、成功终态无错误时恢复原始输出数组。工具必须具有真实 `id/call_id/name` 和合法 JSON 对象参数；调用身份不能重复。推理项必须具有可回放的 `encrypted_content`，不从摘要或增量推断私有状态。消息项必须为完整助手消息。

`response.function_call_arguments.done` 与已收参数、完成工具项及终态互相核对；冲突、重复完成参数变化、完成后新增参数均拒绝。恢复后仍经过既有输出项、内容块和正文一致性校验；非空终态不修补，断流、失败、截断及缺少完整项仍不能调度工具。只具备单文本完成证据时继续使用原先受限文本兼容。

协议档工具探测继续执行真实两次模型调用，只有正确调用测试工具并准确消费随机结果才标记 passed，不自动改变旧档的失败回执；部署后需重新测试更新。真实网关验证确认关闭思考档可完成工具往返，不据此宣称所有思考档位已支持。依据：[OpenAI 函数调用与流式工具事件](https://developers.openai.com/api/docs/guides/function-calling)。

修改代码文件与作用清单：
- `backend/shared/responses.py`：从完整工具/推理项恢复空终态，核验参数完成事件与调用身份。
- `backend/api/tests/test_responses_gateway_tools.py`：SDK 工具往返、加密项回放、交错工具以及缺项/冲突拒绝测试。
- `backend/api/tests/test_responses_protocol.py`：真实 Agent 图空终态工具往返、续聊与异常禁止调度回归。


## V2.19 Responses AgentLoop 展示与文件交付（2026-09-18）

- `assistant.text.delta` 增量与 `assistant.message` 持久事实可携带 `text_parts`：按输出顺序排列的 `{output_index, phase, text}` 完整展示快照。`phase` 为 `commentary`、`final_answer` 或 `null`（供应商未声明）。旧客户端继续读取 `text/content`；该字段不包含原始协议项、加密思考或工具参数，不改变工具调度与回合终态。
- 正文瞬态增量可携带 `output_index` 与 `phase`，前端据此按项追加；仅校正/完成时发送 `text_parts` 完整快照，避免每个 token 重传全文。瞬态快照可被最终持久快照替换；重连按持久 `text_parts` 恢复分段。仅 `final_answer` 内容进入有阶段声明的最终总结复制/记忆；无阶段声明沿用现有判断，不能把只有 commentary 的响应展示成最终答案。
- Responses 公开思考文本从增量、完成事件及输出快照核验补齐，重复一致完成幂等，冲突或回退报协议错误；不解密、不展示 encrypted_content。思考区渲染安全 Markdown。
- `tool.result.display.file_path` 是成功且非 synthetic 的 write 回执路径，来自实际结果而非模型文本。当前绑定工作区内成功且非 synthetic 的 write 结果可展示下载入口；从真实结果 path 与会话 scope_path 生成现有 `/api/workspaces/{id}/files/raw?path=...&download=true` 请求。无绑定、失败、绝对路径及越界路径不生成链接。模型 sandbox 链接仅能映射本轮真实成功产物的精确相对路径；下载仍校验登录、工作区属主、存在性与路径边界。

修改代码文件与作用清单：`shared/responses.py` 和公开推理辅助模块补齐摘要与阶段；`llm/providers/responses.py`、`agent/{stream,loop,loop_service,events}.py` 传递展示快照；前端 AgentLoop 分段、思考渲染与工作区文件链接；对应解析、事件、浏览器和路径回归测试。


## V2.20 修订：取消阶段持久化与协议隔离（2026-09-18）

取消时 `assistant/message` 与 `assistant.message` 使用已有可选字段 `text_parts` 保存已显示的正文阶段；只保存公开正文，不把半成品工具、签名或加密状态作为可回放协议状态。Responses 的阶段可在输出项完成时补报，实时与重连展示保持一致；普通 Chat/Messages 仍为 `text_parts=null`。字段结构不变，事实目录版本保持 7。

Responses 空终态兼容与无 ID/旧兼容 ID 消息回放必须保留同一输出项已核验的 `phase`。补字段仅允许已观测的值，冲突阶段继续拒绝；正文、身份、工具参数和完成性校验继续生效。跨协议不透明状态仍按现有兼容键校验，不透传到其他协议。

### 修改代码文件与作用清单

- `backend/api/app/agent/{stream,loop}.py`：累积定位增量并持久化取消时的展示分段。
- `backend/shared/responses.py`、`backend/api/app/llm/providers/responses.py`：保留已核验阶段、及时投影完成项补报阶段，无身份消息回放保留 phase。
- `backend/api/tests/{test_loop_llm_sdk,test_responses_protocol,test_responses_presentation}.py`：三协议 SDK 取消、六向协议状态隔离及多轮阶段回放回归。
- `frontend/tests/responsePresentation.test.mjs`：三协议实时/重连与下一轮隔离回归。

## V2.21 步骤预算收尾与部署回合保护（2026-09-18）

AgentLoop 的 `dsh_max_steps` 仍为每轮硬上限（默认 16），最后一次模型请求保留给总结，保留工具定义并设置原生 tool_choice=none（Messages 为 {type: none}），且禁止调度供应商违规返回的新调用；前面至多三次回复附带剩余预算提示。总结读取真实历史与最后工具结果，要求交代已完成、文件路径、未完成/未验证事项及下一步，不新增模型调用次数或自动续轮。到达该步骤的正常终态仍为 `max_steps`，模型错误、输出截断与用户取消保留其真实原因。窗口预检额外预留 256 个估算 token 给动态系统提示，`context/trimmed` 元信息增加 `reserved_step_notice_tokens`；实际请求头仍记录完整系统段，并以可选 tool_choice 字段记录收尾约束；下一轮恢复普通请求策略。参数依据：[OpenAI](https://developers.openai.com/api/docs/guides/function-calling) 与 [Anthropic](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools) 官方工具选择文档。

`turn.end.data.reason` 增加 `service_restart`：服务正常关闭时终止的活动回合使用此原因，已受理的用户取消仍为 `cancelled`；强杀后恢复仍为 `interrupted`。不新增事件类型、REST 路径或数据库字段，事实目录版本保持 7。公开前缀和已完成工具结果继续持久化，前端区分提示，不承诺后台自动恢复。

Linux Compose 部署使用共享 `/data/.agent-deploy.lock`：`turn.submit` 持共享锁完成 `turn/start` 提交；部署持排他锁后统计 `agent_runtime_state.active_turn`，全部为空才更新任何容器。现有回合及其交互回复可继续，新回合拒绝码为 `CONCURRENCY`，文案为“服务正在部署，当前回合可继续，请稍后发起新回合”。准入锁不可用时同码返回“部署状态不可用，请稍后重试”。等待期限 `DEPLOY_AGENT_DRAIN_TIMEOUT` 默认 600 秒；单次活动计数查询最多 15 秒。失败或超时退出并释放锁，不强制取消回合、不推进成功部署基准。窗口保护要求全部 Agent 入口经当前 LoopService，并使用同一 Linux 本机共享数据卷；Windows 本地开发不启用此部署文件锁。

首次从旧版本升级时，脚本仅在确认 `app.agent.deploy_guard` 模块缺失后进入兼容流程；能力探测失败仍拒绝部署。脚本先取得共享数据目录排他锁，再在旧 API 容器内对 `agent_runtime_state`、`agent_runs` 取得 PostgreSQL `EXCLUSIVE` 表锁，统计主活动回合和 queued/running 专家运行。非零时立即释放数据库屏障让现有工作继续，按同一等待期限重试；零计数时保持屏障直到旧 API 停止，防止检查空闲后又提交新回合。此时开始短暂维护窗口，标准更新流程自动启动本次主动停止的 API；手动停止的服务仍保持原状。停机后更新失败且旧容器尚未被替换时恢复原容器。新 API 的准入模块与健康版本检查通过后才能推进成功基准。连接、锁定、查询失败或超时均不得清空活动字段或绕过等待；只支持单 API 容器及上述运行表已存在的版本。

### 修改代码文件与作用清单

- `backend/api/app/agent/{loop,loop_wiring}.py`、`llm/loop_contracts.py`、`llm/providers/options.py`：预留收尾回复、预算提示和上下文空间，按协议关闭新工具调用并保持历史配对。
- `backend/api/app/agent/{runtime,loop_service,deploy_guard}.py`、`routers/ws_v2.py`：区分服务关闭与用户取消；锁住新回合持久提交，拒绝信息安全透传。
- `deploy/{deploy,drain-agents}.sh`、`.github/workflows/ci.yml`：容器更新前等待回合完成，失败关闭及 CI 语法/隔离数据目录检查。
- `frontend/src/agent/loop/workspaceDerived.ts`、`frontend/src/components/agent/loop/AgentWorkspace.vue`：服务更新中断的独立状态与续聊提示。
- `backend/api/tests/{test_loop_runtime,test_loop_wiring,test_loop_llm_sdk,test_deploy_guard}.py`、`deploy/tests/test_drain_agents.py`、`frontend/tests/workspaceDerived.test.mjs`：预算、协议历史、取消竞态、准入锁和部署失败路径回归。

## V2.22 项目审查：文件与工作区一致性（2026-09-19）

工作区列表实际执行分页，仅扫描当前页目录并返回筛选后总数；新增只读 `quota_bytes`，容量显示来自服务端。原始文件与附件响应增加 CSP sandbox/nosniff，保留媒体 Range 能力。上传由整文件内存读取改为线程池分块复制、行锁内配额核验与临时文件原子替换，超限使用既有 `VALIDATION` 错误码。

前端确认后才切换工作区；文件/目录请求使用序号和工作区身份拒绝迟到响应，关闭/卸载使旧请求失效。保存绑定提交快照并防重复请求，后续编辑继续标为未保存；批量上传固定目标工作区，下载交由浏览器文件流处理。

### 修改代码文件与作用清单

- `backend/api/app/routers/user_workspaces.py`：分页、配额投影、上传行锁及线程池接线、原始响应隔离。
- `backend/api/app/workspace_service.py`：有界读取、临时文件清理与原文件保全。
- `backend/api/app/routers/files.py`：共享附件同源脚本隔离。
- `frontend/src/api/{http,types}.ts`：列表逐页读取、配额类型契约。
- `frontend/src/views/UserWorkspaces.vue`：切换确认、读取/保存/上传归属、容量与下载修复。
- `backend/api/tests/{test_workspace_audit,test_user_workspaces_files,test_native_tools_p1}.py`：新增 14 项文件/分页/配额回归、旧文件流测试迁移、熔断时钟确定化。
- `backend/runner/tests/test_kernel_cancellation.py`：为已模拟的 POSIX 进程测试补齐 Windows 缺失的信号常量。
- `frontend/tests/workspace-audit-fixture.html`、`frontend/tests/e2e/workspaceAudit.spec.ts`：真实工作区页面、隔离 HTTP 夹具与 5 项浏览器回归。
- `docs/AI测试与评估平台-项目审查与修复记录.md`：审查边界、问题分级、验证证据与未验证事项。

## V2.23 用例生成与任务执行修复（2026-09-26）

用例工作台恢复既有 `source_text / strategy_weights / max_count` 请求契约；表格编辑保留服务端 ID、前置条件和扩展列，只有保存成功才能确认或切换。加载与保存绑定目标用例集，迟到响应不能覆盖当前视图，保存期间的新编辑继续标记未保存。Excel/XMind 导出实际调用文件接口。

六策略统一使用规范名称，读取时兼容旧“等价/状态”别名；用例 AI 生成和补全的客户端等待、API 代理读取等待调整为 130 秒，覆盖现有 120 秒模型请求预算。

任务来源文件仅允许当前创建者上传的文件，普通创建、Agent 准备、入队、历史重跑和 Worker 消费均复核。重跑受个人配额与会话待确认卡限制。所有新生产压测任务重新设置 `need_approval=true` 并移除历史 `approved_by`，Worker 执行前要求非创建者会签，保持既有 Host 白名单限制。

Task 使用已有 `claimed_by_worker_id / claim_expires_at / attempt` 字段记录领取，独立心跳续租。过期或升级前无租约的 `running` 任务以 `TIMEOUT` 明确失败、释放占槽并写入任务事件；迟到执行器不得覆盖失败终态。该规则不自动重放未知完成的供应商请求，也不新增 Agent 专家后台恢复能力。本轮不新增数据库字段或迁移。

回收提交后对失联压测尽力发送停止请求；失败终态不表示外部引擎已确认停止，需核查外部执行结果后决定重跑。配额计数使用成员行 `FOR NO KEY UPDATE` 锁，兼容其他资产写入用户外键时的引用锁。

### 修改代码文件与作用清单

- `backend/api/app/task_policy.py`、`routers/tasks.py`、`harness/execution/{task_tools,worker_bridge}.py`：统一来源授权、配额与新任务会签。
- `backend/api/app/routers/cases.py`、`schemas.py`：来源解析、用例保存与状态锁、幂等映射及已发布数据集保护。
- `backend/shared/casegen.py`：策略百分比校验与同源裁剪、模型保留字段过滤。
- `backend/worker/app/{main,task_state,benchmark,testcase,stress}.py`：领取续租与故障收尾、停止后续批次、超时确认锁、消费授权和生产会签兜底。
- `frontend/src/views/Cases.vue`、`frontend/src/api/{http,types}.ts`、`frontend/nginx.conf`：真实生成、完整编辑保存、并发状态、策略名称、请求等待与实际导出。
- `backend/api/tests/{test_task_creation_audit,test_cases_audit,test_casegen,test_cases_schema,test_batch_save_delete}.py`、Worker 租约与用例测试、`frontend/tests/e2e/casesAudit.spec.ts`：对应缺陷回归。
- `docs/AI测试与评估平台-用例生成审查修复记录.md`：本轮验证证据与未验证边界。

## V2.24 AgentLoop v2 自动摘要与上下文回放（2026-09-26）

本节仅适用于 `agent_loop_v2`，与历史 `sessions.compact_summary`、`/compact` 或 legacy ContextMeter 契约分开。无需新增 REST 路径或数据库表列；摘要与覆盖边界写入当前运行的既有持久事实日志，原始消息和工具结果保持不变。

### 摘要触发、输入与失败语义

- 每次主模型调用前按同源序列化估算检查请求输入；可用输入预算扣除输出上限与已有步骤收尾提示预留。达到该预算的 85% 时自动摘要，压缩后目标为预算的 65% 以内。最新用户输入和最近完整消息/工具单元优先保留；不拆分工具调用与结果、不截断用户原文。
- 摘要模型读取已有摘要和新覆盖的原始历史，源内容超预算时分批，每回合最多 3 次摘要调用。摘要调用复用当前已授权协议档与共享调用预算，计入真实调用次数；不执行工具、不注入内部推理、不透明协议状态或图片 base64，图片只给出未解读的占位说明。
- 摘要必须收到完整成功终态且正文非空才可提交；取消、异常、截断、空输出或意外工具调用不得推进已覆盖边界。摘要失败时，若原请求仍在硬预算内则继续使用原文；否则返回 `BUDGET_EXCEEDED`，不得静默删除旧消息以继续调用。已提交原始事实始终保留。
- 成功摘要注入非缓存的系统补充段，`request.messages` 仍为持久原始历史的有序子集；请求头和历史选择元信息应能重建实际输入。后续回合与运行时重建恢复相同摘要及覆盖边界。本期不提供跨会话长期记忆抽取或检索。

### 内部事实与公开投影

新增内部事实 `context/compacted`，持久保存摘要、覆盖源边界及生成/预算元信息；该事实不是公开 WS 事件名。前端继续接收既有持久事件 `context.trimmed`，`data.reason="summary"`，只投影 `dropped`、`kept`、`in_scope_total`、`limit` 等既有窗口元信息。摘要正文、摘要请求源、推理与供应商协议状态不得随该通知外发。

事实目录版本增至 8。`context/compacted.data` 的 `version=1`、`summary`、`covered_messages`、`source_fingerprint`、`history_upto_seq` 为必需字段；`previous_summary_seq` 指向上一份摘要，`usage` 保留实际供应商用量。来源指纹以持久事实派生消息为准，不能使用 `read_image` 仅驻当前图的图像块计算。`context/compaction_failed` 仅保存安全失败分类与已知用量，不保存未完成摘要。共享预算为摘要所属运行预留一次正常回答，并在正常调用时消费、取消或回合关闭时释放；其他并发专家不能占用该预留。

`assistant.start.data.request_summary.context_meter` 新增可选 `compacted: boolean`，表示**该次实际请求**是否注入会话摘要；旧事实缺失该字段时不推断已经压缩。`breakdown.memory_files` 保留兼容键名，改为包含本次实际注入会话摘要的估算 token；前端标签为“会话记忆”。同一摘要占用不能重复计入 `system_prompt`，六项仍严格合计 `input_tokens`。未注入摘要或记忆内容时该项为 `0`；`reserved_output_tokens` 仍在 breakdown 之外。

### 修改代码文件与作用清单

- `backend/api/app/agent/compaction.py`：摘要预算、源窗口选择、模型流完整性校验和持久摘要投影。
- `backend/api/app/agent/{loop,loop_wiring,loop_presentation}.py`：异步模型前准备、摘要系统段、共享调用预算及真实仪表来源。
- `backend/api/app/harness/contracts/loop_events.py`、`backend/api/app/agent/events.py`：内部事实目录与安全 `context.trimmed` 投影。
- `backend/api/tests/test_loop_compaction.py`：成功/失败摘要、历史恢复、工具配对、预算、取消及多协议输入回归。
- `backend/api/app/agent/model_budget.py`：共享并发下的主回答额度预留与释放。
- `backend/api/tests/test_loop_compaction_pg.py`、`test_loop_wiring.py`、`test_loop_ws_protocol.py`：真实 PG 句柄恢复/会话隔离（需显式测试库）、装配预检与事实目录契约回归。
- `frontend/src/api/agentLoopTypes.ts`、`frontend/src/components/agent/loop/LoopContextMeter.vue`：兼容类型、会话记忆 token 标签与压缩状态。
- `docs/AI测试与评估平台-PRD.md`：当前会话摘要范围、失败行为与长期记忆未交付边界。

## V2.25 摘要失败回退的共享额度预留（2026-09-26）

摘要供应商异常或内部超时后，若原请求仍可容纳并回退继续回答，必须保留该运行的正常回答额度，排队专家不得抢占。仅在正式请求准入时消费，或压缩准备最终失败、外部取消、回合资源关闭时释放；已派发的失败摘要仍计入真实调用次数。正式请求等待模型槽位期间失败或取消，也释放尚未消费的预留。

### 修改代码文件与作用清单

- `backend/api/app/agent/model_budget.py`：摘要流异常不再提前释放主回答预留，正式请求异常清理保持生效。
- `backend/api/app/agent/compaction.py`：明确准备终止与摘要失败回退的预留生命周期。
- `backend/api/tests/test_loop_compaction.py`：新增供应商异常、真实内部超时与排队专家竞争回归，并覆盖回退后关闭和硬预算超限终止释放。

## V2.26 摘要有效性、分批与用量统计（2026-09-26）

Responses 原生 `message.content[].type=refusal` 表示拒绝，不能因其正文非空且响应正常结束就提交摘要。拒绝按既有摘要失败流程回退原文或返回预算错误，覆盖边界保持不变；普通助手回复的拒绝展示不变。旧回合与当前回合均可在完整消息或已闭合工具组之间分批，不拆分并行工具调用和结果，不截断用户原文，始终保留最新用户输入及最近完整单元。

新增公开持久事件 `context.usage`，由 `context/compacted` 和 `context/compaction_failed` 的已知供应商用量投影。`data` 仅包含 `usage` 与可选 `latency_ms`，不包含摘要、历史正文或拒绝内容；`usage` 仅允许现有 `prompt_tokens`、`completion_tokens`、`total_tokens`、`cache_read_input_tokens`、`cache_creation_input_tokens`、`cached_tokens` 六个非负有限数值字段。未取得任何已知用量字段时不生成该投影，不将缺失字段伪造为零。成功摘要继续生成独立的 `context.trimmed` 通知，失败不生成成功压缩通知。

两类内部摘要事实新增可选 `turn`、`step`、`latency_ms`；真实图生成的新事实记录当前回合和步骤，公开事件通过 `correlation.turn/step/source_seq` 归属与去重，不伪造 `attempt_id`。事实目录版本升至 9，公开目录为 `agent-loop-stream.v2.3`。已有旧事实缺少回合信息时仍可计入会话总量，不推断回合或耗时；已持久化的旧公开流不回填事件。

前端以会话身份与 `source_seq` 保存摘要用量，重放及快照恢复不重复累计，也不生成额外助手消息。会话累计输入、输出及缓存指标和回合末尾 token 统计均包含已知摘要用量；仅有已知耗时的样本参与生成速度分子与分母，摘要耗时按既有模型请求耗时口径计入可归属回合。

### 修改代码文件与作用清单

- `backend/api/app/agent/compaction.py`：结构化拒绝检测、旧回合完整组分批、摘要回合归属与耗时。
- `backend/api/app/agent/events.py`、`backend/api/app/harness/contracts/loop_events.py`：安全用量投影及目录兼容扩展。
- `backend/api/app/routers/ws_v2.py`、`frontend/src/api/agentLoopWs.ts`：握手版本与目录同源，客户端支持 v2.3 并保留旧版连接兼容。
- `frontend/src/agent/loop/{reducer,workspaceDerived,turnSummary}.ts`、`frontend/src/api/agentLoopTypes.ts`、`frontend/src/components/agent/loop/AgentWorkspace.vue`：摘要用量去重恢复、会话和回合累计。
- API 摘要拒绝、分批、用量投影测试与前端 reducer/用量测试：覆盖失败回退、完整配对、脱敏、重放和快照恢复。

## V2.27 摘要证据、历史回读与配置偏好（2026-09-26）

### 会话摘要来源与请求准备

摘要仍采用 V2.24 的自动压缩、持久原始事实和完整工具组边界。摘要提示固定区分目标约束、已验证事实、未完成与失败、来源；正文可使用 `[m:N]` 引用当前运行规范消息历史的零基索引，源消息携带 `source_id=m:N`。索引属于绑定的运行日志，不是全局消息或事件 ID，也不能用于读取其他会话或专家运行。显式引用必须属于已覆盖原始历史，非法引用沿用失败回退，不提交新摘要。

内部 `context/compacted` 新增可选 `source_ids`（正文引用去重列表）及 `user_evidence`（`{source_id,content}` 列表）。后者最多保留三条完整纯文本用户原文，总估算不超过 `min(512, 可用输入预算/10)`；从最近已覆盖用户消息向前收集，按历史顺序注入。遇超容量或多模态用户消息即停止向前收集，不越过可能含更正的新消息去强调旧要求；原文不截断，必要时整条退让给请求硬预算。它是有界补充证据，不保证覆盖全部历史约束；原文优先于派生摘要，后来的明确更正优先。恢复时复验来源、角色和正文；旧事实缺少增量字段仍可恢复。事实目录版本为 10，公开流目录仍为 v2.3；摘要及原文证据不经压缩通知或诊断投影公开。

单次请求准备复用同一历史快照及同候选估算；后续准备重新读取，不能跨请求复用失效历史。摘要、原文证据、工具和偏好均计入实际序列化请求预算。确定性测试只证明来源、保留规则、边界与恢复，不能替代真实供应商的摘要语义质量验收。

### 原生工具 `history.read`

仅 AgentLoop v2 主运行开放，使用现有 ToolRegistry、权限复验、调度与工具结果持久化。wire 名称为 `platform_history_read`。参数：`source_ids` 为 1–3 个唯一 `m:N`；`offset` 为非负整数，默认 0；`max_chars` 为 1–8000 的整数，默认 2000。禁止额外的会话、运行或用户身份参数。

工具仅读取当前绑定日志中、本次工具调用所属助手消息之前的原始消息，缺少当前未结算调用、无效索引或越界索引均拒绝。返回 `{notice,items:[{source_id,text,offset,next_offset,total_chars}]}`；`text` 是公开消息投影的 JSON 字符片段，分页位置按此文本计，`next_offset=null` 才表示已读完。整份结果共用 2048 估算 token 上限，不能将局部片段冒充全文。投影保留正文和工具调用／结果信息，工具结果的 `tool_call_id` 公开为 `id`，工具调用仅保留 `id/name/args`；剔除内部推理及供应商不透明状态，图像和未知非文本块仅给占位，凭据沿用传输脱敏规则。它不承诺返回私有字段或原始字节全文；历史内容是资料，不产生新指令或权限。工具调用本身仍受回合步骤与模型调用预算限制。

### 已确认配置偏好

v2 `task.create` 在用户确认、规格复验并成功入队的同一事务中写入既有 `settings.agent_prefs:{user_id}`，取消、失败或回滚不更新。同用户的首次写入按用户行锁串行，避免不同会话竞争创建同一偏好键；锁顺序沿用会话到用户。仅保存既有字段，表示上次确认的配置，不表示永久偏好、任务完成或新的执行授权；`GET /api/agent/prefs` 响应不变。

仅本人拥有的私有主会话可消费偏好。注入前复验协议档、数据集、知识库及金标引用是否存在且可用；当前明确要求优先，偏好只提供默认建议。共享会话和专家子运行不直接加载个人偏好。首次实际注入前以会话行锁复验可见性并持久化不含偏好正文的审计标记；已消费个人偏好的会话不得转为团队共享，避免已持久化模型请求及派生回答泄露。该检查与共享切换使用同一会话行锁，取消后保守保留标记。

### 修改代码文件与作用清单

- `backend/api/app/agent/compaction.py`：来源标识、原文证据、恢复复验与请求内快照和估算复用。
- `backend/api/app/agent/history.py`、`backend/api/app/harness/security/permission_tier.py`：绑定当前日志的只读分页回读及档位裁决。
- `backend/api/app/agent/loop_wiring.py`、`backend/api/app/harness/memory/preference.py`：工具接线及偏好写入、筛选和实际请求注入。
- `backend/api/app/routers/sessions.py`：已消费个人偏好会话的共享限制。
- `backend/api/app/harness/contracts/loop_events.py`：可选证据字段与敏感字段目录。
- `backend/api/tests/test_loop_compaction_fidelity.py`、`test_loop_history.py`、`test_loop_preferences.py`、`test_loop_preferences_pg.py` 及既有装配／协议回归：连续压缩恢复、证据更正、分页、运行隔离、确认事务及共享限制；真实 PG 并发测试仅连接显式隔离测试库。

## V2.28 个人长期记忆管理与召回（2026-09-26）

### 本人记忆 REST

新增路径全部要求登录，属主由登录身份决定，请求不得指定用户、ACL、来源版本或向量。记忆仅通过用户主动页面操作保存，不解析自然语言作为自动写入授权。无 PUT 偏好的旧 `/api/agent/prefs` 契约不变。

| 方法与路径 | 输入 | 成功响应 |
| :--- | :--- | :--- |
| `GET /api/agent/memories` | 可选 `q`（≤200 字符）、`workspace_id`（≤128 字符）、`limit`（1–200，默认 50）、`offset`（≥0，默认 0）；范围参数省略为本人全部，空串为全局，ID 为指定工作区 | `{items:MemoryOut[],total:number}` |
| `POST /api/agent/memories` | `{title,content,category?,workspace_id?}` | `MemoryOut` |
| `PUT /api/agent/memories/{id}` | `{title,content,category,workspace_id,version}`；完整替换可编辑字段 | `MemoryOut`，版本递增 |
| `DELETE /api/agent/memories/{id}?version=N` | 读取时取得的正整数版本 | HTTP 204 |

`MemoryOut={id,title,content,category,workspace_id,workspace_name,version,source_id,created_at,updated_at}`。标题去除首尾空白后 1–80 字符、正文 1–2000 字符；`category` 为 `preference`（常用偏好）或 `fact`（用户保存的事实资料，默认）；范围为 null（本人全局）或本人活跃工作区 ID。列表按更新时间及 ID 稳定排序，搜索对标题／正文作转义子串匹配，不把 `%` 和 `_` 当作通配符。失效工作区记录仍可由本人管理，`workspace_name=null`；运行时不得将其退化为全局记忆。

越权 ID、其他记忆类型、已撤回记录或写入时不可用的工作区统一 `NOT_FOUND`；版本冲突 `CONCURRENCY`；空正文、超长、非法类别及数量超限使用 `VALIDATION`。新增返回 HTTP 201，更新返回 200，删除返回 204。每人至多 200 条有效记录，写入在用户行锁下校验数量与版本；绑定工作区时先锁工作区，再锁用户与目标记忆，避免与工作区清理锁序冲突。已知凭据值不能写入，错误和审计不含提交正文；普通的 token 预算等词语不应被当作凭据拒绝。

### 存储、来源与撤回

复用既有 `KnowledgeMemory`：`tenant_id=personal:<登录用户ID>` 是内部个人命名空间，`acl=private`、`acl_user_ids=[该用户]`；`meta` 包含 `kind=personal_memory`、`schema_version=1`、标题、类别和工作区范围。`source_id=manual:<记忆ID>` 表示用户主动保存，`source_version` 对应公开版本，`embedding=null`。不读取旧宽范围知识记录，不把手动输入伪装为某条对话或工具的已验证结论；无需新增模型或数据库迁移。

创建为版本 1，更正递增；删除置 `memory_revoked=true` 并清空正文和标题、递增版本。以后检索排除撤回记录，重新保存需新建；审计只记录标识和版本等元数据。撤回不删除原始会话事实、已生成回答或既有请求审计，已经发出的请求不可追溯撤回。

### 私有主运行召回

每次实际模型请求均重新获取最新有效记录，不缓存旧正文或旧版本。仅本人拥有的私有主会话可用，子运行和团队共享会话不加载。个人全局记录可用于本人私有会话；工作区记录必须与当前绑定一致且工作区仍属于本人、未注销。SQL 先过滤个人命名空间、私有 ACL、类型与撤回状态，再从最多 200 条本人候选中进行有界关键词评分。

`preference` 可作为默认建议，`fact` 必须匹配当前最新用户输入的关键词；匹配采用英文词和中文双字，不发额外模型请求，不使用向量或 LightRAG。按相关度／更新时间／ID 稳定选择，最多五条完整记录、共用 2048 估算 token，超预算整条跳过。以非缓存系统资料段注入，包含 ID、版本和手动来源，明确不覆盖当前指令、不改变权限、不证明任务成功。旧对话中的历史引用不是本次有效召回。

配置偏好和长期记忆在同一私有范围复验与审计事务中准备，双方读取及使用标记提交成功后才发布新请求段；失败不能沿用之前的缓存。摘要网络等待结束后再次读取最新资料，重建已提交摘要请求并复验硬预算；刷新后超限返回 `BUDGET_EXCEEDED`，不启动第二轮摘要循环。实际长期记忆段纳入上下文 `memory_files` 类别和硬输入预算。沿用 V2.27：已消费个人上下文的会话不能改为团队共享。

### 修改代码文件与作用清单

- `backend/api/app/harness/memory/personal.py`：个人命名空间 CRUD、版本冲突、凭据过滤、工作区检查、撤回与关键词召回。
- `backend/api/app/routers/agent_memories.py`、`backend/api/app/main.py`：登录身份约束与 REST 注册。
- `backend/api/app/harness/memory/preference.py`、`backend/api/app/agent/loop_wiring.py`：共享的私有范围校验、使用审计及每次请求的记忆准备和计量。
- `frontend/src/api/agentMemories.ts`、`frontend/src/views/UserMemories.vue`、路由与布局：管理页、显式范围选择、版本冲突处理。
- 个人记忆 API／运行时及浏览器回归：存储生命周期、越权、失效范围、撤回刷新、数据提交失败与 UI 操作闭环。

## V2.29 记忆审查修复（2026-09-26）

原文证据遇已知凭据值（如 `sk-`、Bearer、私钥头或明确凭据赋值）整条停止保留，不越过较新的敏感消息去保留更旧约束。恢复已有证据先核对全部来源及逐字内容，再仅保留最后一条敏感证据之后的安全后缀；不改写原始事实或已保存记录。普通 token 预算等说明不因关键词本身被拒绝。新生成摘要若含已知凭据，沿用摘要失败回退和用量记录，不提交候选正文。

`history.read` 对所有可选主专家开放，包括测试用例及三类基准准备专家；沿用专家声明与平台白名单的交集，子运行仍无此工具。原有运行内来源、权限复验和分页预算不变。

记忆保存返回 `NOT_FOUND` 时，前端若提交了工作区范围，先刷新本人工作区目录。已失效范围明确提示改选，并保留草稿和原选择，不自动转为全局；真正的记忆不可访问或 `CONCURRENCY` 继续禁止旧版本覆盖。新建与更正都执行此处理，REST 路径、状态码和响应结构不变。

### 修改代码文件与作用清单

- `backend/api/app/harness/security/loop_redaction.py`、`backend/api/app/harness/memory/personal.py`：统一已知凭据识别，个人记忆沿用原拒绝规则。
- `backend/api/app/agent/compaction.py`：新证据选择、旧证据恢复过滤及敏感摘要候选拒绝。
- `backend/api/app/agent/experts.py`：补齐四类显式主专家的回读白名单，子运行交集保持隔离。
- `frontend/src/views/UserMemories.vue`：区分范围失效与版本冲突，保留草稿以便明确改选。
- `backend/api/tests/test_loop_compaction_credentials.py`、`test_loop_history.py`、`test_loop_wiring.py` 和 `frontend/tests/e2e/userMemories.spec.ts`：凭据边界、恢复验真、全专家实际回读及动态范围失效回归。

## V2.30 回读与记忆编辑故障修复（2026-09-26）

`history.read` 在既有传输脱敏基础上共用个人记忆凭据规则：正文及参数内文本若包含明确密码／密钥赋值或私钥头，整段字符串替换为 `[已脱敏]` 后再序列化分页。`offset`、`next_offset` 和 `total_chars` 始终基于过滤后的公开文本，原始事实不变；不增加工具参数或返回字段。

记忆编辑期间工作区目录请求失败时，在原弹窗显示错误与重试入口。重试只刷新目录并保留草稿、版本和范围；后续保存仍按既有版本校验与显式范围选择处理。REST 路径、状态码及 JSON 契约不变。

### 修改代码文件与作用清单

- `backend/api/app/agent/history.py`、`backend/api/tests/test_loop_history.py`：分页前过滤已知凭据及无损公开分页回归。
- `frontend/src/views/UserMemories.vue`、`frontend/tests/e2e/userMemories.spec.ts`：编辑期间目录故障提示、重试及草稿保留回归。

## V2.31 旧 API 首次升级修复（2026-09-26）

补齐首次部署准入保护时的升级路径，详见 §4A 部署契约：在数据库屏障内等待主回合和专家运行清空，然后停止旧 API，自动启动新 API 并验证健康。已支持文件锁的 API 继续使用原有准入流程；REST/WS 路径与 JSON 字段不变。

### 修改代码文件与作用清单

- `deploy/legacy_agent_barrier.py`：旧容器内真实 PostgreSQL 表锁、活动计数和有界生命周期。
- `deploy/drain-agents.sh`：能力探测、屏障内停机、失败恢复与首次升级健康检查。
- `deploy/deploy.sh`：登记本次停机责任、自动更新 API，检查成功后才推进基准。
- `deploy/tests/test_drain_agents.py`：空闲/繁忙、能力与查询故障、停机与后续更新失败、子进程退出和不健康回归。
- `backend/api/tests/test_deploy_legacy_barrier.py`：隔离 PostgreSQL 验证真实写入/行锁竞争、主回合和专家计数、异常释放。

## V2.32 部署探测冷启动修复（2026-09-26）

能力探测和首次升级健康检查按文件加载独立 `deploy_guard.py`，验证 `turn_admission` 可调用，不再触发 `app.agent.__init__` 的完整 LangGraph/供应商依赖初始化。首次升级健康探测进程上限为 15 秒，HTTP 请求仍为 3 秒；模块损坏、健康异常或版本不符继续拒绝成功，不改变回合保护条件。

### 修改代码文件与作用清单

- `deploy/drain-agents.sh`：轻量能力检查与首次升级健康探测，避免冷启动导致误报。
- `deploy/tests/test_probe_agent_guard.py`：直接执行脚本中的 Python 命令，覆盖 Agent 初始化隔离、模块缺失/损坏、健康状态与版本校验。

## V2.33 合并功能复查修复（2026-09-26）

Excel 导入在本批缓存已写入但尚未 flush 的用例，重复编号按既有更新语义处理，避免主键冲突；跨集编号仍隔离为本集副本。工作区刷新、新建文件或新建工作区后保留当前未保存草稿及其工作区，用户可通过既有切换确认进入新资源。REST/WS 路径、状态码及字段不变。

### 修改代码文件与作用清单

- `backend/api/app/routers/cases.py`、`backend/api/tests/test_cases_audit.py`：追加/替换导入的批内编号复用，以及新编号、本集编号、跨集编号六种回归。
- `frontend/src/views/UserWorkspaces.vue`、`frontend/tests/e2e/workspaceAudit.spec.ts`：刷新和创建后的草稿保护，验证保留内容并保存到原工作区。

## V2.34 测试用例生成与评测停用（2026-09-28）

- `POST /api/tasks` 仅接受 `kind=testcase`；旧评测与压测任务的重跑、会签请求返回统一 `VALIDATION` 错误。`GET /api/tasks`、任务详情、事件、历史报告和旧分享链接继续按原鉴权只读返回。新报告分享与基线修改停止。
- Worker 仅领取 `queued` 的用例生成任务。部署后的轮询会取消现有 `queued/running` 的 benchmark、rag、stress 任务，并停止正在运行的压测引擎；不再派生压测子任务。旧任务状态保留为可查询的 `cancelled`。
- Agent 工具 `task.create` 的模型可见参数仅允许 `kind=testcase` 并要求 `case_source`；`task.status` 在用例任务结果可用时增加 `case_set_id: string | null`，其余历史状态字段不变。旧技能文件即使持久化头部 `enabled:true`，评测与压测技能在运行时也不可调用；`skill-testcase` 是当前可用的生成技能。
- `/cases?task_id=<任务ID>` 与 `/cases?set_id=<用例集ID>` 为前端定位入口。任务创建后可先按任务 ID 打开用例页；Worker 保存草稿后按任务结果中的用例集 ID 打开并审核，确认接口沿用 `POST /api/case-sets/{id}/confirm`。`POST /api/case-sets/ai-generate` 与 Worker 用例生成共用生成规则，候选用例仍需人工采纳保存。

### 修改代码文件与作用清单

- `backend/api/app/task_policy.py`、`routers/tasks.py`、`routers/reports.py`：新建/重跑及旧报告写操作门禁。
- `backend/worker/app/main.py`、`task_state.py`、`stress_spawn.py`：领取过滤、旧活动任务取消、停止压测派生。
- `backend/api/app/harness/execution/registry.py`、`task_tools.py`、`harness/skills/`、`agent/`：Agent 用例任务参数、结果定位与能力目录。
- `backend/shared/casegen.py`、`frontend/src/views/Cases.vue`：统一用例生成规则和草稿定位。
- 对应 API、Worker 与前端测试：验证停用与草稿审核链路。

## V2.35 用例审核与停用链路缺陷修复（2026-09-28）

- `GET /api/case-sets` 与 `GET /api/case-sets/{id}` 的用例集投影增加持久整数 `revision`。`PUT /api/case-sets/{id}/cases` 必须携带读取时的 `expected_revision`，可同时携带 `column_schema`；服务端在用例集行锁内比较，并在同一事务保存用例行与扩展列定义。冲突返回 `CONCURRENCY` (409)，不删除或覆盖任何用例和列定义。保存成功后返回新 `revision`，客户端继续以它保存后续修改。其他会改动用例行的入口也推进修订号。
- `POST /api/case-sets/{id}/confirm` 同样要求 `expected_revision`；审核者确认时若用例集自其读取后已变化，返回 `CONCURRENCY` (409)，不将未复核的新版本标为已入库。
- `POST /api/case-sets/{id}/cancel` 在 JSON body 中要求 `expected_revision`；`PUT /api/case-sets/{id}` 修改 `column_schema` 时在 JSON body 中要求该字段；`POST /api/case-sets/{id}/import` 的 append/replace 均要求 query 参数 `expected_revision`。服务端持锁校验，防止旧页面废弃或覆盖新版本。导入成功返回新 `revision`；重命名等不改用例快照的元信息更新沿用原契约。
- `POST /api/case-sets/{id}/map` 是已停用的基准数据集映射写入口，拒绝新请求；历史映射行保留。取消 `awaiting_case_confirm` 任务时同步将关联草稿置为 `cancelled`，用例页按终态显示。
- `POST /api/reports/{id}/share` 继续拒绝新分享，前端移除该操作；历史报告及已存在的分享凭证仍可只读查询。全新数据库启动不播种虚假的 benchmark、RAG 或 stress 任务和报告。Worker 对旧运行中压测的外部停止失败保留可恢复重试，直至引擎接受停止请求；压测服务的 `POST /run` 恒返回 410，不再接受旧 Worker 的迟到请求。停止回执不等于全部在途请求已完成。

### 修改代码文件与作用清单

- `backend/api/app/routers/{cases,tasks}.py`、`schemas.py`、`backend/shared/models.py` 与迁移：乐观锁、审核状态和旧映射关闭。
- `backend/api/app/{main,seed}.py`：停止伪历史任务播种。
- `backend/worker/app/{task_state,stress}.py`、`backend/stress/main.go`、`backend/stress/main_test.go`：外部压测停止重试与停用发压入口回归。
- `frontend/src/views/{Cases,Tasks,Report}.vue`、`frontend/src/api/`：修订字段与只读/终态展示。
- 对应 API、Worker 和前端测试：覆盖冲突、取消、失败停止与页面回归。

## V2.36 用例导入与数据集并发保存修复（2026-09-28）

- `POST /api/case-sets/import` 在单事务中新建并导入 Excel；解析或写入失败均不保留空用例集。已有集的 `POST /api/case-sets/{id}/import` 契约不变。
- 正式行读取返回 `version` 作为所见行的保存基线；行保存要求该 `expected_version`，持锁比较上传或上次保存推进的版本。过期草稿返回 `CONCURRENCY` (409)，成功返回新 `version`。上传与保存共用行锁；staging 保存契约不变。

### 修改代码文件与作用清单

- `backend/api/app/routers/{cases,datasets}.py`：原子创建导入、数据集行保存版本校验与上传互斥。
- `frontend/src/api/http.ts`、`frontend/src/components/modals/{ImportCasesExcelModal,UploadDatasetModal}.vue`、`frontend/src/views/Datasets.vue`：一次请求导入新集，按已加载行的版本保存，并保护上传期间及外部删除后的草稿。
- `backend/api/tests/`、`frontend/tests/e2e/`：覆盖失败导入无副作用、过期版本拒绝与上传/保存交错。

## V2.37 用例生成与审核工作台闭环（2026-09-28）

- `POST /api/case-sets/ai-generate` 只返回候选，`max_count` 限 1–80；按所选策略配额过滤后若没有有效用例，返回 `UPSTREAM`，不以空列表表示生成成功。未知策略和零权重策略不会进入候选结果。
- API 与 Worker 共用模型输出预算：目标 1–45 条时请求 8192 tokens，46–80 条时请求 16384 tokens。`max_count` 是候选上限，不保证模型返回足量；协议档或模型无法满足预算、输出不可解析时按上游失败处理，不补造用例。
- `POST /api/case-sets/from-candidates` 以一次事务保存新草稿、已审核候选和服务端自检，返回修订号与真实行 ID；失败不保留空集。对现有可编辑草稿的采纳仍通过带 `expected_revision` 的 `PUT /api/case-sets/{id}/cases` 完成。确认空集返回 `VALIDATION`；需求缺少确定结果时允许草稿用例标注待澄清，由人工审核后决定是否确认。
- `POST /api/tasks` 和 Agent `task.create` 的 `kind=testcase` 可选 `max_count`（整数 1–80）及 `strategy_weights`（六类策略整数百分比，各 0–100、合计 100，省略键视为 0）。参数随任务快照交给 Worker；省略时沿用 45 条和默认 40/25/15/10/5/5 配比。其他任务类型不能携带这两个参数。
- Hybrid Workflow 确认卡保留已形成的数量与配比槽位，并对无效值分别提示；旧 W1 不从自由文本自动提取数量或百分比，未形成槽位时仍使用默认值。该灰度路径不承诺自然语言参数抽取。
- `/cases` 展示服务端自检、缺项摘要和完整用例字段；生成向导允许调整六类策略的整数百分比（合计 100，零权重不生成），并在提交前校验。AI 候选审核后可选择新草稿或当前可编辑草稿，保存成功后才提示采纳完成。来源文档上传使用现有文件接口并传 `source_doc_id`，与粘贴文本共用生成规则；已确认用例集保持只读。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`、`backend/api/app/routers/cases.py`、`schemas.py`：策略裁剪、分段输出预算、空候选错误、原子采纳及任务参数校验。
- `backend/api/app/harness/execution/registry.py`、`harness/orchestration/{confirm,confirm_spec}.py`、`agent/workflow_nodes.py`、`agent/expert_prompts/testcase_agent.md`、`harness/skills/files/skill-testcase/SKILL.md`、`backend/worker/app/testcase.py`：Agent 可见参数、确认卡与 Workflow 透传及 Worker 按任务快照和输出预算生成。
- `frontend/src/views/Cases.vue`、`frontend/src/api/http.ts`：候选审核、来源文档、六策略百分比配置、草稿采纳、完整编辑及自检展示。
- 对应 API、Worker 与前端测试：验证失败无副作用、策略与数量传递、保存冲突和人工审核流程。

## V2.38 安全加固：RAG 探活密钥外发与重置密码二次确认（2026-10-29）

- `POST /api/admin/rag-models/check` 只有在目标与已保存配置**同源**时才复用平台 Embedding/Reranker 密钥；请求方临时指定的其它地址不再携带平台密钥（需显式传 `api_key`）。临时目标与配置不同源时出站前做内网/回环校验（失败返回 `VALIDATION`），已保存配置按可信目标处理以兼容自建内网服务。
- 探活失败只返回上游状态码，不再回显上游响应正文（原实现回显前 120 字符，可能带出内部错误页或回显的请求头信息）。
- `POST /api/users/{id}/reset-password` 新增可选 `current_password`：重置他人密码时必须提供请求者本人的登录密码，缺失或校验失败返回 `VALIDATION`；重置本人仍只需 `password`。审计 `detail.self` 标记本人/他人操作。全员同权模型不变，该字段是接管他人账号前的二次确认，不替代角色隔离。
- 接口路径、其它字段与状态码均不变；前端 `ResetPasswordModal` 在重置他人时展示「你的登录密码」输入框。

### 修改代码文件与作用清单

- `backend/api/app/routers/admin.py`：探活目标的同源密钥复用、SSRF 前置校验、失败响应脱敏。
- `backend/api/app/routers/users.py`、`backend/api/app/schemas.py`：重置他人密码的本人密码二次确认与审计标记。
- `frontend/src/api/http.ts`、`frontend/src/components/modals/ResetPasswordModal.vue`：透传 `current_password`，重置他人时要求输入。
- `backend/api/tests/test_security_hardening.py`：覆盖密钥不外发、同源复用、内网拒绝、失败脱敏、非 http(s) 拒绝及重置密码四种分支。

## V2.39 工作区执行隔离人工解除通道（2026-11-02）

- 新增 `GET /api/admin/workspace-guards`：按 `status` / `session_id` 查询执行隔离记录，默认返回最近更新的 100 条（`limit` 1–500）。
- 新增 `POST /api/admin/workspace-guards/{execution_id}/release`：人工解除 `quarantined` 记录。`reason` 必填 4–500 字符；`active` 与已 `released` 均返回 409 `CONCURRENCY`，不存在返回 404 `NOT_FOUND`。解除在 `pg_advisory_xact_lock(721904)` 下对目标行 `FOR UPDATE` 完成，`guard.evidence.manual_release` 记录操作人、原因与时间，并写 `AuditLog(action="workspace_guard_release")`。
- 该接口**不写** `execution/reconciled` 事实：可信对账仍只接受 Runner 停止收据，人工解除不篡改历史 `tool/result` 结论。解除后同一 scope 的新执行立即放行，因此仅在确认边界外无进程在写时使用。
- 背景：`quarantined` 此前只有 `reconcile_execution` 一条解除路径，且 Runner 崩溃场景拿不到收据，会话工作区被永久拒绝读写。本次补齐可审计的人工出口，不改变自动对账语义。

### 修改代码文件与作用清单

- `backend/api/app/routers/workspace_guards.py`（新增）、`backend/api/app/main.py`：查询与人工解除路由注册。
- `backend/api/tests/test_admin_workspace_guards.py`（新增）：未登录拒绝、`active` 拒绝、解除保留证据、重复解除冲突、未知执行 404。
- `backend/api/app/harness/execution/{workspace_guard,scheduler,quota}.py`、`harness/memory/agent_events.py`、`harness/context/compact.py`、`agent/{loop_service,runtime,loop}.py`、`routers/ws.py`：关闭期 fail-closed、取消 drain 终态、`DENIED` 记拒绝、后台任务持引用、`turn.cancel` 参数校验、配额缓存淘汰、`/compact` 切片、历史高水位读取与锁外等待 cleanup。
- `frontend/src/naive-ui-components.ts`（新增）、`frontend/src/main.ts`：Naive UI 改为按需注册（vendor-naive 1436 KB → 702 KB，gzip 393 KB → 202 KB）。
- `frontend/src/api/http.ts`：生产构建默认禁用 Mock 数据源，需显式 `VITE_ENABLE_MOCK=1`。
- `frontend/src/styles/tokens.css`、`styles/base.css`、`naive-theme.ts`、`App.vue`、`stores/theme.ts`：令牌单一来源、深色主题接入 Naive UI、首访跟随系统配色。
- `frontend/src/router/index.ts`、`views/NotFound.vue`（新增）、`layouts/MainLayout.vue`：404 兜底、`document.title` 同步、标题单源、角色文案。
- `frontend/src/views/{Login,Agent,Report,AdminProfiles,Cases,Datasets,UserWorkspaces}.vue`、`components/agent/loop/{AgentWorkspace,InteractionDrawer}.vue`：登录错误分类、会话键盘可达、报告骨架屏、硬编码色值改令牌与深色补漏。

## V2.40 用例生成质量闸门（2026-11-02）

- 来源截断可观测：`POST /api/case-sets/ai-generate` 新增 `source_truncated`；Worker 任务在来源超过 20000 字符时写入 `progress` 事件提示拆分需求。此前两条路径都静默 `[:20000]`，长 PRD 后半段不参与生成且用户无从得知。
- 裁剪可解释：`POST /api/case-sets/ai-generate` 新增 `dropped{dropped_unknown_strategy,dropped_over_quota}`；Worker 任务在发生裁剪时写入 `progress` 事件。未知策略（模型自创或英文键）不再无声消失。
- 自检按配比：`shared.casegen.selfcheck` 支持 `weights`，只检查权重 > 0 的策略；用户选择「只生成正向」时不再误报「缺少反向」。编辑/导入路径拿不到生成配比，重算级别降为 `warning`（不阻断确认）。
- 枚举归一：模型输出的策略/优先级别名（`positive`/`negative`/`P0`/`P1` 等）在 `parse_cases` 归一为六策略中文名与 `HX/FHX/BJ/YC/ZD/BL`，避免被配比裁剪误判为未知策略、避免自检误判核心正向。
- 候选阶段可自检：响应返回 `checks`，前端在采纳前即展示缺项。
- 超时对齐：候选生成的模型调用超时由 120 秒改为 280 秒（与 Worker 预算一致），前端 axios 超时同步 290 秒。
- 移除从未生效的 `complexity` 请求字段（规模只由 `max_count` 决定），并修正响应示例中错误的 `priority: "P0"`。
- 未改动：`len(cases) > 80` 时 Worker 整单失败的既有口径（PRD 5.4.1「禁止灌水」），以及 80 条的 16384 token 输出预算。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`：新增 `clip_source` / `normalize_case` / 别名表 / `rebalance_with_stats`；`selfcheck` 支持配比。
- `backend/worker/app/testcase.py`：来源与裁剪留痕、按配比自检、裁剪统计事件。
- `backend/api/app/routers/cases.py`：候选返回 `checks`/`source_truncated`/`dropped`，超时对齐，编辑自检降级为 warning。
- `backend/api/app/schemas.py`：移除 `complexity`。
- `frontend/src/api/{http.ts,types.ts}`、`frontend/src/views/Cases.vue`：候选结果结构、超时、步骤 2 的截断/裁剪/自检提示。
- `backend/api/tests/test_casegen.py`：新增截断、枚举归一、按配比自检、裁剪统计四组断言。

## V2.41 用例生成第三批：去重、覆盖自检与解析统一（2026-11-02）

- 同名去重：生成结果在配额裁剪**之前**按「策略 + 去空白小写名称」去重，`dropped.dropped_duplicate` 返回条数；Worker 任务写入对应 `progress` 事件。此前重复项会按配额挤掉真正不同的用例。
- 需求覆盖自检：新增 `POST /api/case-sets/ai-coverage`（§3.8）。独立请求、独立超时（120s / 2048 tokens），返回需求中疑似未被候选覆盖的功能点；不落库、不写入 `case_sets.checks`、不参与 `confirm` 校验。前端在候选步骤按需触发，避免与生成共用同一条代理超时预算。
- 解析器统一：容错 JSON 数组提取收敛到 `shared.casegen.extract_json_array`，`api/app/llm_client.extract_json_array` 改为委托实现（错误码与文案不变），用例生成、用例补全、数据集合成共用同一份规则。
- 提示词补示例：系统提示词加入一条结构化示例（明确禁止照抄取值），降低字段名漂移（`expected_result` / `preconditions`）。
- 代理超时对齐：`frontend/nginx.conf` 的 `/api/` `proxy_read_timeout` 由 130s 调整为 320s。**这是 V2.40 超时改动的必要配套**：后端 280 秒预算必须在反向代理放行后才生效，否则长输出仍会被 nginx 以 504 截断。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`：`extract_json_array`、`dedupe_cases`、`build_coverage_prompt`、`parse_coverage`，提示词示例。
- `backend/api/app/llm_client.py`：解析委托到 shared，保持 `UPSTREAM` 语义。
- `backend/api/app/routers/cases.py`、`schemas.py`：去重接入、`/ai-coverage` 路由与 `CaseCoverageIn`/`CoverageCaseIn`。
- `backend/worker/app/testcase.py`：去重与合并后的整理事件。
- `frontend/src/api/{http.ts,types.ts}`、`frontend/src/views/Cases.vue`：`checkCoverage` 封装、候选步骤的覆盖检查按钮与结果展示、去重条数提示。
- `frontend/nginx.conf`：`/api/` 读超时 130s → 320s。
- `backend/api/tests/{test_casegen,test_cases_audit}.py`：去重、覆盖提示词/解析、`/ai-coverage` 成功与失败分支。

## V2.42 账号活动统计与技能目录接线（2026-11-02）

- `GET /api/users/activity-summary` 的 `kpis` 增加 `login_failed`（区间内登录失败次数）。`login_buckets` 项字段为契约中的 `ts`（整点 UTC），不再使用未写入契约的 `h`。
- 账号页右栏改为读取该接口与 `GET /api/admin/audit-logs`。协议档技能卡片改为读取 `GET /api/admin/skills`。两条路径都不新增浏览器写接口。

### 修改代码文件与作用清单

- `backend/api/app/routers/users.py`：登录失败计数，登录桶改为 `ts`。
- `frontend/src/api/{http.ts,types.ts}`、`frontend/src/views/AdminUsers.vue`：活动摘要与审计时间线。
- `frontend/src/views/AdminProfiles.vue`、`frontend/src/components/modals/SkillDetailModal.vue`、`frontend/src/agent/skillLabels.ts`：技能目录卡片与详情只展示目录字段。

## V2.43 Worker 心跳登记调度节点（2026-11-02）

- 不新增 REST 路径。Worker 进程把自身写入已有 `dispatch_workers`，并在长任务执行期间继续刷新心跳。
- `draining` / `offline` 保持管理员设置，且该进程不再领取新任务。节点权重和分发策略仍不决定领取顺序。
- 启动播种不再创建 `worker-01` 至 `worker-06` 演示节点；仍保持原名的历史演示行会被移除，改过名字的同 ID 保留。

### 修改代码文件与作用清单

- `backend/worker/app/dispatch_presence.py`、`main.py`、`models.py`：心跳线程、执行态刷新、排空时停止领取。
- `backend/api/app/seed.py`：停止播种并清理原名演示节点。
- `docker-compose.yml`：默认 `WORKER_NODE_ID=worker-1`。
- `backend/worker/tests/test_dispatch_presence.py`、`backend/api/tests/test_preview_seed_retirement.py`：心跳保留治理状态，播种不再留下演示节点。

## V2.44 用例生成可执行性与覆盖（2026-11-02）

- 不新增 REST 字段。生成提示要求步骤编号、可观察预期，并把需求里的编号规则和硬约束逐条列入用户提示，`feature_point` 保留原词。
- 服务端把分号拼在一行的多个操作整理成「1. / 2.」编号。名称与功能点高度重合的改写计入既有 `dropped.dropped_duplicate`，仍在配额裁剪之前去掉。
- `pending_complete` 仍由服务端标记缺 `expected` 或 `steps` 的候选，不把它当成模型输出的身份字段。

### 修改代码文件与作用清单

- `backend/shared/casegen.py`：规则摘录、步骤编号、近似功能点去重，提示词补可观察预期与原词覆盖。
- `backend/worker/app/testcase.py`：整理事件写明近似功能点去重。
- `backend/api/tests/test_casegen.py`：规则列入提示、分号步骤编号、近似去重。
- `tools/agent-eval/agent_eval/quality.py`：评分前去掉服务端 `pending_complete`，避免把待补全标记算成模型保留字段。

## V2.45 双模型用例对比（2026-11-02）

- 新增 `POST /api/case-sets/ai-compare`。请求在 `ai-generate` 上增加恰好两个不同的 `profile_ids`。同一提示并行调用，不新增任务类型，候选不落库。
- 一侧失败仍返回 200 和另一侧结果。`comparison` 只描述本轮完整度、可执行性、策略贴合和自检，以及共有 / 独有功能点。
- 用例抽屉第一步可选两个 agent 协议档对比，并采用其中一侧候选进入原有审核保存。

### 修改代码文件与作用清单

- `backend/shared/case_compare.py`：本轮结构分、功能点拆分和结论文案。
- `backend/api/app/llm_client.py`：抽出按指定协议档调用，当前 Agent 档仍走原入口。
- `backend/api/app/schemas.py`、`routers/cases.py`：对比请求与并行生成。
- `backend/api/tests/test_case_compare.py`、`test_cases_audit.py`：分数口径，以及单侧失败仍返回另一侧。
- `frontend/src/api/types.ts`、`http.ts`、`views/Cases.vue`：对比入口、结果和采用某一侧候选。
- `docs/AI测试与评估平台-API.md`：登记 `ai-compare`。

## V2.52 需求基线、用例覆盖与全局搜索（2026-11-09）

新增需求域与搜索域接口。所有接口需登录 Cookie；沿用十类统一错误码。

### V2.52.1 需求基线

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/requirement-baselines` | 从原文解析 FR-/NFR-/BR-/SR- 条目并保存草稿 |
| GET | `/api/requirement-baselines` | 最近 100 份基线（创建时间倒序） |
| GET | `/api/requirement-baselines/{baseline_id}` | 基线详情与全部条目 |
| PUT | `/api/requirement-baselines/{baseline_id}/requirements/{requirement_id}` | 草稿基线人工校对单条需求 |
| POST | `/api/requirement-baselines/{baseline_id}/confirm` | 确认基线；确认后只读，重复确认幂等 |

请求：

```json
{
  "name": "支付模块 PRD V2",
  "source_text": "| FR-101 | 支持手机号登录 | P0 | 登录 |",
  "source_kind": "text",
  "source_name": "payment-prd.md"
}
```

响应 `RequirementBaselineDetail` 含 `id/name/status/revision/requirement_count/requirements[]`；条目字段为 `req_no/title/description/priority/module/source_ref/sort_order`。

边界：

- 未识别到编号条目返回 `VALIDATION`，不创建空基线；
- 同一基线内 `req_no` 唯一，重复编号只保留首次出现；
- `status` 仅 `draft` / `confirmed`；确认后条目不可修改；
- 单次最多解析 300 条；标题截断 160 字。

### V2.52.2 用例集绑定与覆盖率

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/case-sets/{set_id}/requirement-baseline` | 绑定已确认基线，并返回覆盖率快照 |
| GET | `/api/case-sets/{set_id}/coverage` | 读取当前绑定基线的覆盖率 |

`CaseCoverage` 返回：

```json
{
  "baseline_id": "baseline-uuid",
  "baseline_name": "支付模块 PRD V2",
  "baseline_version": 2,
  "total": 10,
  "covered": 8,
  "coverage_percent": 80.0,
  "p0_total": 3,
  "p0_covered": 3,
  "p0_percent": 100.0,
  "requirements": [],
  "uncovered": [],
  "modules": [],
  "linked_case_count": 8,
  "unlinked_case_count": 2
}
```

边界：

- 未绑定基线读取覆盖率返回 `VALIDATION`，不用 0% 冒充“无缺口”；
- 只有 `confirmed` 基线可绑定；`cancelled` 用例集不可绑定；
- 换绑基线会清理该用例集旧关联，避免换回时旧链接复活；
- 覆盖率只代表“有用例关联”，不代表功能已验证；
- 分母只含基线内需求条目；未关联用例计入 `unlinked_case_count`。

### V2.52.3 自动关联候选与人工确认

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/case-sets/{set_id}/requirements/auto-link` | 生成候选，不落库 |
| POST | `/api/case-sets/{set_id}/requirements/link` | 人工确认关联；按用例替换 |

自动关联请求 `{ "baseline_id": "...", "threshold": 0.34 }`，返回 `{ links: [{case_item_id, requirement_id, confidence, reason, req_no, req_title, case_name}], matched_case_count }`。

人工确认请求：

```json
{
  "baseline_id": "baseline-uuid",
  "links": [
    { "case_item_id": "case-1", "requirement_ids": ["req-uuid"] }
  ]
}
```

边界：

- 自动关联只返回候选，绝不直接写库；
- 匹配优先“用例文本出现需求编号”（1.0），其次标题完整命中（0.8），最后文本相似度 + 模块加成；
- 单次最多返回 500 条候选；单次人工关联最多 5000 条用例，每条用例最多 20 条需求；
- 人工确认按用例替换关联；空数组表示解除；必须带覆盖快照返回的当前用例修订 `expected_revision`；
- 关联元数据不修改用例内容，也不推进 `case_sets.revision`。

### V2.52.4 全局搜索

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/search?q=&limit=5&types=case,task,...` | 跨实体只读搜索 |

支持类型：`case`（用例集，含用例正文命中）、`task`、`session`、`report`、`kb`、`dataset`、`workspace`、`memory`。响应：

```json
{
  "query": "支付",
  "groups": [
    {
      "type": "case",
      "label": "用例集",
      "items": [
        {
          "id": "set-id",
          "type": "case",
          "title": "支付回归",
          "subtitle": "用例集 · 12 条用例",
          "status": "待确认",
          "url": "/cases?set_id=set-id",
          "updated_at": "2026-11-09T08:00:00Z"
        }
      ]
    }
  ]
}
```

边界：

- 每类最多 `limit` 条（默认 5、上限 10），不返回全量计数；
- 会话只搜标题与 ID；私有会话仅属主可见，团队会话全员可见；
- 工作区与个人记忆只搜当前成员自己的数据；
- 任务不扫描 `config/result` 大 JSON；报告不返回 metrics/raw；
- 空搜索词返回空分组，不返回 422；
- 只读接口，不写审计、不改任何实体状态。

### V2.52.5 数据与审计

新增表：`requirement_baselines`、`requirement_items`、`case_requirement_links`；`case_sets` 增量 `requirement_baseline_id`（`ON DELETE SET NULL`）。

审计动作：`requirement_baseline_create`、`requirement_item_update`、`requirement_baseline_confirm`、`case_set_requirement_bind`、`case_requirement_link`。审计详情只记录 ID、数量、字段名与版本，不记录需求正文。

### V2.52.6 修改代码文件与作用清单

- `backend/shared/requirements.py`：需求抽取、相似度、自动关联与覆盖率纯函数。
- `backend/shared/models.py`、`backend/api/app/models.py`：基线/条目/关联模型与用例集绑定列。
- `backend/api/app/schemas.py`：需求、覆盖率、自动关联与搜索契约。
- `backend/api/app/routers/requirements.py`、`routers/search.py`、`app/main.py`：需求域/搜索域路由注册。
- `backend/api/migrations/versions/a9d4e6f2b8c1_需求基线与用例覆盖.py`：三张新表与绑定列。
- `backend/api/tests/test_requirements.py`、`test_requirements_route.py`、`test_search.py`：纯函数、路由、权限与空查询回归。
- `frontend/src/api/types.ts`、`http.ts`：需求、覆盖率、自动关联与搜索结果类型/客户端。
- `frontend/src/components/drawers/RequirementCoverageDrawer.vue`、`views/Cases.vue`：需求覆盖抽屉与入口。
- `frontend/src/layouts/MainLayout.vue`：四组导航与历史页面入口（同批 P0 治理）。

## V2.53 用例评审工作流与版本历史（N-02 MVP，2026-11-09）

所有接口需登录 Cookie；沿用十类统一错误码。

### V2.53.1 评审工作台

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/case-sets/{set_id}/review` | 聚合返回评审状态、当前请求、评论、AI 历史与版本列表 |
| POST | `/api/case-sets/{set_id}/review-requests` | 发起评审；同一集合只允许一个 pending |
| POST | `/api/case-sets/{set_id}/review-requests/{request_id}/decision` | 通过或要求修改 |
| GET | `/api/case-sets/{set_id}/review-requests/{request_id}/diff` | 查看请求快照与当前正文差异；旧快照缺失时返回未知 |
| POST | `/api/case-sets/{set_id}/review-requests/{request_id}/withdraw` | 留理由关闭待审请求或撤回未解决的修改意见 |
| POST | `/api/case-sets/{set_id}/comments` | 新增整体或行级评论 |
| GET | `/api/case-sets/{set_id}/ai-reviews` | AI 评审历史（最新在前，默认 20 条） |

`CaseReviewWorkspace`：

```json
{
  "case_set_id": "set-1",
  "review_state": "reviewing",
  "review_assignee_id": "member",
  "review_assignee_name": "member",
  "active_request": {
    "id": "req-1",
    "status": "pending",
    "note": "请检查边界",
    "decision_note": "",
    "assignee_id": "member",
    "assignee_name": "member",
    "due_at": "2026-11-12T10:00:00Z",
    "created_by": "member",
    "created_by_name": "member",
    "created_at": "2026-11-09T06:00:00Z",
    "decided_at": null
  },
  "latest_request": {
    "id": "req-0",
    "status": "changes_requested",
    "note": "第一轮",
    "decision_note": "补充异常路径",
    "assignee_id": "member",
    "assignee_name": "member",
    "due_at": null,
    "created_by": "member",
    "created_by_name": "member",
    "created_at": "2026-11-08T06:00:00Z",
    "decided_at": "2026-11-08T08:00:00Z"
  },
  "comments": [],
  "ai_runs": [],
  "versions": []
}
```

发起请求：

```json
{ "assignee_id": "member", "due_at": "2026-11-12T10:00:00Z", "note": "请检查边界" }
```

决策请求：

```json
{ "decision": "approved", "note": "可以入库" }
```

评论请求：

```json
{ "body": "第二条用例预期不明确", "case_item_id": "case-2" }
```

边界：

- `active_request` 只含 pending；`latest_request` 含最近一次任意状态的请求，供页面展示上次结论；
- 只有 `status=generated` 的草稿可发起评审；已确认/已废弃返回 `VALIDATION`；
- 已确认用例集仍可追加评论作为审计备注，但不能发起评审或手动存版；
- 同一集合已有 pending 时返回 `CONCURRENCY`；
- `changes_requested` 必须填写 `note`，否则 `VALIDATION`；
- 决策通过且集合仍是草稿时，自动生成 `reason=review_approved` 的版本；
- 评论关联的 `case_item_id` 必须属于当前集合；已废弃集合不能新增评论；
- 评论与决策都不修改用例正文，也不推进 `case_sets.revision`。

### V2.53.2 版本历史

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/case-sets/{set_id}/versions` | 手动创建版本快照 |
| GET | `/api/case-sets/{set_id}/versions` | 版本列表（最多 100 条，只含元信息） |
| GET | `/api/case-sets/{set_id}/versions/{version}` | 版本详情与完整快照 |
| GET | `/api/case-sets/{set_id}/versions/{version}/diff?base_version=` | 字段级 diff；默认对比上一版 |
| POST | `/api/case-sets/{set_id}/versions/{version}/restore` | 以历史版本创建新草稿 |

版本快照结构：

```json
{
  "cases": [
    {
      "id": "case-1",
      "strategy": "正向",
      "priority": "HX",
      "module": "登录",
      "name": "手机号登录成功",
      "steps": "1. 打开页面",
      "expected": "进入首页",
      "extras": {},
      "sort_order": 0
    }
  ],
  "checks": [],
  "column_schema": []
}
```

diff 响应：

```json
{
  "base_version": 1,
  "target_version": 2,
  "base_count": 2,
  "target_count": 2,
  "added_count": 0,
  "removed_count": 0,
  "changed_count": 1,
  "added": [],
  "removed": [],
  "changed": [
    {
      "id": "case-1",
      "name": "手机号登录成功",
      "fields": [
        { "field": "priority", "label": "优先级", "before": "HX", "after": "FHX" }
      ]
    }
  ],
  "truncated": false
}
```

回滚响应：

```json
{ "case_set_id": "new-set-id", "name": "登录用例集（回滚 v1）", "source_version": 1 }
```

边界：

- 只有草稿用例集可以手动创建版本；空用例集与已确认/已废弃集合均返回 `VALIDATION`；
- 版本号在用例集内递增；`(case_set_id, version)` 唯一；
- diff 以用例 ID 匹配，排序变化不算修改；空值视为等价；单类明细最多 500 条并置 `truncated`；
- 回滚创建新草稿，不修改当前集合或历史快照；新草稿保留扩展列、自检结果与需求基线绑定；
- 确认入库时自动生成 `reason=confirm` 的版本；`/ai-review` 每次追加 `case_review_runs`，`checks` 保留最新一份兼容旧页面。

### V2.53.3 数据与审计

新增表：`case_review_requests`、`case_review_comments`、`case_review_runs`、`case_set_versions`；`case_sets` 增量 `review_state`（默认 `draft`）与 `review_assignee_id`。

审计动作：`case_review_request`、`case_review_decision`、`case_review_comment`、`case_set_version_create`、`case_set_version_restore`。审计只记录 ID、数量、原因与结论，不记录评论正文。

### V2.53.4 修改代码文件与作用清单

- `backend/shared/models.py`、`backend/api/app/models.py`：四张新表与用例集评审字段。
- `backend/api/migrations/versions/c1e7f3a9d2b4_用例评审与版本历史.py`：迁移。
- `backend/shared/case_review.py`：快照归一与 diff 纯函数。
- `backend/api/app/case_review_service.py`：版本号、快照与用户名投影。
- `backend/api/app/routers/case_reviews.py`：评审工作台、评论、版本、diff、回滚。
- `backend/api/app/routers/cases.py`：AI 评审追加历史；确认前生成版本。
- `backend/api/tests/test_case_review.py`、`test_case_review_route.py`：纯函数与路由回归。
- `frontend/src/api/types.ts`、`http.ts`：评审与版本类型/客户端。
- `frontend/src/components/drawers/CaseReviewFlowDrawer.vue`、`views/Cases.vue`：评审工作台入口与交互。

## V2.54 用例质量看板（N-03 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/metrics/casegen?days=30` | 按时间窗聚合用例生成运行与质量 |

`days` 取值 1–365，默认 30；越界按统一 `VALIDATION` 返回 400。

响应：

```json
{
  "days": 30,
  "generated_at": "2026-11-09T07:00:00Z",
  "truncated": false,
  "matched_runs": 12,
  "sample_limit": 1000,
  "total_runs": 12,
  "succeeded_runs": 10,
  "failed_runs": 1,
  "cancelled_runs": 1,
  "awaiting_runs": 0,
  "success_rate": 0.8333,
  "total_generated": 320,
  "total_confirmed": 240,
  "adoption_rate": 0.75,
  "ai_scored_runs": 8,
  "avg_ai_score": 86.5,
  "review_approved": 6,
  "series": [
    { "day": "2026-11-09", "runs": 2, "generated": 45, "confirmed": 30, "adoption_rate": 0.6667 }
  ],
  "by_model": [
    {
      "profile_id": "profile-a",
      "model_name": "model-a",
      "runs": 6,
      "generated": 180,
      "confirmed": 140,
      "adoption_rate": 0.7778,
      "avg_ai_score": 88.0
    }
  ],
  "by_status": [{ "status": "succeeded", "count": 10 }],
  "modules": [{ "module": "支付", "case_count": 42 }],
  "recent": [
    {
      "task_id": "task-1",
      "case_set_id": "set-1",
      "name": "支付用例集",
      "status": "succeeded",
      "model_name": "model-a",
      "profile_id": "profile-a",
      "profile_name": "主力模型",
      "target_count": 45,
      "generated_count": 42,
      "confirmed_count": 36,
      "adoption_rate": 0.8571,
      "ai_score": 90,
      "ai_verdict": "pass",
      "review_state": "approved",
      "error_code": "",
      "created_at": "2026-11-09T06:00:00Z",
      "started_at": "2026-11-09T06:00:05Z",
      "finished_at": "2026-11-09T06:04:10Z",
      "duration_ms": 245000
    }
  ]
}
```

边界：

- 只读聚合，不写审计、不修改任务/用例集/评审状态；
- 运行数按 `tasks.kind=testcase` 且 `created_at` 在时间窗内统计，最多扫描最近 1000 条；`matched_runs` 为时间窗内匹配总数，超过 `sample_limit` 时 `truncated=true`，此时成功率/采纳率的分母只是样本，页面必须提示；
- 成功率 = `succeeded_runs / total_runs`；`awaiting_case_confirm` 不计入成功或失败；
- 采纳率 = `confirmed_count / generated_count`，分母为 0 返回 0；
- AI 均分只取每个用例集最新一次 `case_review_runs`；没有评分返回 null；
- `review_approved` 统计样本关联集合当前 `review_state=approved`，包含直接确认入库；不能推断人工评审通过数或独立复核率。历史缺少评审与修订关联时，正式人工评审事实未知；
- 模型归因取任务结果中的 `profile_id/profile_name/model_name`，缺失显示“未记录”，不猜模型；
- `series` 每个自然日一行（含零值），长度与 `days` 一致；
- `modules` 按当前时间窗内用例集的 `case_items.module` 聚合，最多 20 个。

### 修改代码文件与作用清单

- `backend/api/app/routers/metrics.py`、`app/main.py`、`app/schemas.py`：聚合接口与契约。
- `backend/worker/app/testcase.py`：任务结果补充模型归因字段。
- `backend/api/tests/test_casegen_metrics.py`：聚合、单日窗口与参数边界回归。
- `frontend/src/views/CasegenQuality.vue`：质量看板页面。
- `frontend/src/router/index.ts`、`layouts/MainLayout.vue`：`/case-quality` 路由与入口。
- `frontend/src/api/types.ts`、`http.ts`：指标类型与客户端。

## V2.55 需求变更分析（N-04 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/requirement-baselines/{base_id}/versions` | 从已确认基线派生新版本草稿 |
| GET | `/api/requirement-baselines/{target_id}/diff?base_id=` | 版本差异；默认对比 parent |
| GET | `/api/requirement-baselines/{target_id}/impact?base_id=` | 受变更影响的用例集与用例 |

派生请求沿用创建基线字段：

```json
{
  "name": "支付模块 PRD V3",
  "source_text": "| FR-101 | 支持手机号或验证码登录 | P0 | 登录 |",
  "source_kind": "text",
  "source_name": "payment-prd-v3.md"
}
```

响应为 `RequirementBaselineDetail`，新增 `parent_id` 指回被修订版本。

差异响应：

```json
{
  "base_id": "base-id",
  "target_id": "target-id",
  "base_name": "支付模块 PRD V2",
  "target_name": "支付模块 PRD V3",
  "added_count": 1,
  "removed_count": 1,
  "changed_count": 1,
  "added": [
    { "id": "r3", "req_no": "FR-103", "title": "验证码", "priority": "P1", "module": "登录", "fields": [] }
  ],
  "removed": [
    { "id": "r2", "req_no": "FR-102", "title": "锁定", "priority": "P1", "module": "登录", "fields": [] }
  ],
  "changed": [
    {
      "id": "r1b",
      "req_no": "FR-101",
      "title": "手机号或验证码登录",
      "priority": "P0",
      "module": "登录",
      "fields": [
        { "field": "title", "label": "标题", "before": "手机号登录", "after": "手机号或验证码登录" }
      ]
    }
  ],
  "truncated": false
}
```

影响响应：

```json
{
  "base_id": "base-id",
  "target_id": "target-id",
  "diff": { "added_count": 1, "removed_count": 1, "changed_count": 1 },
  "affected_set_count": 1,
  "affected_case_count": 1,
  "sets": [
    { "case_set_id": "set-1", "name": "登录用例集", "status": "generated", "affected_cases": 1 }
  ],
  "cases": [
    {
      "case_set_id": "set-1",
      "set_name": "登录用例集",
      "set_status": "generated",
      "case_item_id": "case-1",
      "case_name": "手机号登录成功",
      "req_no": "FR-101",
      "req_title": "手机号登录",
      "change_type": "changed"
    }
  ],
  "truncated": false
}
```

边界：

- 只有 `confirmed` 基线可派生新版本；草稿/已废弃返回 `VALIDATION`；
- 新版本 `status=draft`，确认前可查看 diff/impact，但不能被用例集绑定；
- 匹配以需求编号为准；编号改名视为删除+新增，不做模糊匹配；
- 空值与缺失等价；排序变化不算修改；
- 影响分析只查旧基线绑定、未软删除的用例集与已有关联，不修改任何用例；集合和用例计数去重并覆盖全部有效关联，未关联不代表没有风险；
- 单次 diff 每类明细最多 500 条；影响分析返回最多 100 个集合及 1000 条关联原因明细，任一明细超出上限时置 `truncated`，恰好达到上限不截断；同一用例可对应多条原因，计数仍为一条；
- 本期不提供“自动创建变更草稿”接口，避免分析即改库。

### 修改代码文件与作用清单

- `backend/shared/models.py`、`backend/api/app/models.py`：`requirement_baselines.parent_id`。
- `backend/api/migrations/versions/e2a6b9c4d7f1_需求基线版本链.py`：版本链迁移。
- `backend/shared/requirements.py`：`diff_requirements`。
- `backend/api/app/requirement_change_service.py`：派生、diff、impact。
- `backend/api/app/routers/requirements.py`、`app/schemas.py`：接口与契约。
- `backend/api/tests/test_requirements.py`、`test_requirements_route.py`：差异与改版链路回归。
- `frontend/src/components/drawers/RequirementCoverageDrawer.vue`、`api/types.ts`、`http.ts`：改版分析交互与客户端。

## V2.56 用例资产库（N-05 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/case-assets?q=&module=&strategy=&priority=&tag=&offset=&limit=` | 检索未撤回资产 |
| GET | `/api/case-assets/stats` | 总数、来源集合、模块/标签分布 |
| GET | `/api/case-assets/{asset_id}` | 资产详情 |
| PUT | `/api/case-assets/{asset_id}/tags` | 覆盖式更新标签 |
| POST | `/api/case-assets/similar` | 文本查重候选，不落库 |
| POST | `/api/case-assets/backfill` | 回填最近 100 个已确认用例集 |

检索响应：

```json
{
  "items": [
    {
      "id": "asset-1",
      "source_case_set_id": "set-1",
      "source_set_name": "登录用例集",
      "source_case_item_id": "case-1",
      "name": "手机号登录成功",
      "module": "登录",
      "submodule": "",
      "feature_point": "FR-101",
      "strategy": "正向",
      "priority": "P0",
      "precondition": "已注册用户",
      "steps": "1. 输入手机号\n2. 输入密码\n3. 点击登录",
      "expected": "进入首页",
      "tags": ["冒烟"],
      "source_version": 2,
      "created_at": "2026-11-09T06:00:00Z",
      "updated_at": "2026-11-09T06:00:00Z"
    }
  ],
  "total": 1,
  "offset": 0,
  "limit": 20
}
```

标签请求：

```json
{ "tags": ["冒烟", "登录"] }
```

查重请求：

```json
{ "name": "手机号登录成功", "expected": "进入首页", "steps": "输入手机号和密码后登录", "limit": 5 }
```

查重响应 `{ "items": [{ "id": "...", "name": "...", "score": 0.93, "module": "登录", "priority": "P0", "source_case_set_id": "...", "source_set_name": "登录用例集" }] }`。

回填响应 `{ "scanned_sets": 12, "created_assets": 86 }`。

边界：

- 资产在用例集确认入库时物化；同一 `source_case_item_id` 唯一，重复物化幂等且不覆盖标签；
- 来源用例集删除后 `source_case_set_id` 置空，资产仍可读；
- 关键词命中名称/功能点/预期/前置/步骤；标签为精确匹配；
- 标签最多 10 个、单标签 20 字；去重、去空白；空数组表示清空；
- 查重只返回候选，最低分 0.2，不自动合并/删除；
- 回填只处理 `status=confirmed` 的最近 100 个用例集；
- 资产是确认时点快照，资产修改不反向影响用例集。

### 修改代码文件与作用清单

- `backend/shared/models.py`、`backend/api/app/models.py`：`case_assets`。
- `backend/api/migrations/versions/f5c1d8a3b6e2_用例资产库.py`：迁移。
- `backend/api/app/case_asset_service.py`：物化/回填/检索/标签/统计/查重。
- `backend/api/app/routers/case_assets.py`、`routers/cases.py`、`app/schemas.py`：接口与确认物化。
- `backend/api/tests/test_case_assets.py`：服务与路由回归。
- `frontend/src/views/CaseAssets.vue`、`router/index.ts`、`layouts/MainLayout.vue`：资产库页面、路由与导航。
- `frontend/src/api/types.ts`、`http.ts`：资产类型与客户端。

## V2.57 站内通知中心（N-08 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/notifications?unread=&offset=&limit=` | 当前成员通知列表 |
| GET | `/api/notifications/unread-count` | 未读计数 |
| POST | `/api/notifications/{notification_id}/read` | 标记单条已读 |
| POST | `/api/notifications/read-all` | 全部标为已读 |

列表响应：

```json
{
  "items": [
    {
      "id": "notif-1",
      "type": "task_ready",
      "title": "用例已生成，等待确认",
      "body": "已生成 42 条用例，请在 72 小时内审核确认。",
      "link": "/cases?set_id=set-1",
      "read_at": null,
      "created_at": "2026-11-09T07:00:00Z"
    }
  ],
  "total": 1,
  "unread": 1,
  "offset": 0,
  "limit": 20
}
```

未读/已读响应：`{ "unread": 0 }`。

边界：

- 只能读取和标记自己的通知；他人通知返回 `NOT_FOUND`；
- `unread=true` 只返回未读；默认按创建时间倒序；
- 同一用户同一 `dedupe_key` 只保留一条，重复写入跳过；
- 通知类型当前为 `task_ready` / `task_failed` / `review_requested` / `review_closed` / `review_approved` / `review_changes`；
- 待评审通知 `review_requested` 在评审请求因用例正文/列定义变更而失效、被撤回，或集合进入废弃/否决/软删/任务取消等终态时改为 `review_closed`（标题「评审请求已关闭」、`link` 清空，保留原 `read_at`）；重复处理不新增通知；
- 通知正文不包含密钥、上游原文或完整提示词；通知不代表任务最终状态；
- 当前无外发渠道（邮件/Webhook/企业微信），后续批次再开放。

### 修改代码文件与作用清单

- `backend/shared/models.py`、`backend/api/app/models.py`：`notifications`。
- `backend/api/migrations/versions/b8e4d2f7c1a3_通知中心.py`：迁移。
- `backend/api/app/notification_service.py`：追加/去重/列表/未读/已读。
- `backend/api/app/routers/notifications.py`、`routers/case_reviews.py`、`app/main.py`：接口与评审接线。
- `backend/worker/app/testcase.py`、`models.py`：任务完成/失败通知。
- `backend/api/tests/test_notifications.py`、`worker/tests/conftest.py`：通知回归与测试表。
- `frontend/src/components/notifications/NotificationBell.vue`、`views/NotificationCenter.vue`、`layouts/MainLayout.vue`、`router/index.ts`：铃铛、通知页与路由。
- `frontend/src/api/types.ts`、`http.ts`：通知类型与客户端。

## V2.58 Agent 历史轨迹查询（N-09 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/sessions/{session_id}/trace/turns?limit=20` | 最近回合摘要，按回合号倒序 |
| GET | `/api/sessions/{session_id}/trace/turns/{turn}?limit=500` | 单回合脱敏事件时间线 |

回合摘要：

```json
{
  "turn": 3,
  "started_at": 1762671600.0,
  "finished_at": 1762671612.4,
  "status": "completed",
  "event_count": 18,
  "tool_calls": 4,
  "model_attempts": 5,
  "prompt_tokens": 12000,
  "completion_tokens": 1800,
  "total_tokens": 13800
}
```

单回合详情：

```json
{
  "turn": 3,
  "summary": { "turn": 3, "status": "completed", "event_count": 18 },
  "events": [
    {
      "seq": 41,
      "type": "turn/start",
      "ts": 1762671600.0,
      "turn": 3,
      "name": "turn",
      "status": "running",
      "duration_ms": null,
      "error_code": "",
      "prompt_tokens": 0,
      "completion_tokens": 0
    }
  ]
}
```

边界：

- 只读 `agent_events`；不新增轨迹表、不写库；
- 只返回元数据：不返回消息正文、工具参数/结果、提示词、上游原文或凭据；
- 无 `turn` 号的事件不进入回合聚合；工具失败只给状态/错误码；
- 单次最多读取最近 5000 条事件；详情最多 500 条；
- 私有会话仅属主/管理员可见，不可见统一 `NOT_FOUND`；
- `limit` 越界按统一 `VALIDATION` 返回 400。

### 修改代码文件与作用清单

- `backend/api/app/routers/traces.py`、`app/schemas.py`、`app/main.py`：轨迹接口与路由。
- `backend/api/tests/test_traces.py`：回合聚合、脱敏与权限回归。
- `frontend/src/components/drawers/TraceHistoryDrawer.vue`、`views/Agent.vue`：历史轨迹抽屉与入口。
- `frontend/src/api/types.ts`、`http.ts`：轨迹类型与客户端。

## V2.59 Token 用量中心（N-10 MVP，2026-11-09）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/usage/summary?days=30` | 聚合 assistant 消息的 token 用量 |

响应：

```json
{
  "days": 30,
  "generated_at": "2026-11-09T08:00:00Z",
  "calls": 120,
  "sessions": 18,
  "users": 4,
  "prompt_tokens": 1200000,
  "completion_tokens": 180000,
  "total_tokens": 1380000,
  "truncated": false,
  "scanned_messages": 120,
  "sample_limit": 5000,
  "series": [
    { "day": "2026-11-09", "calls": 8, "prompt_tokens": 12000, "completion_tokens": 1800, "total_tokens": 13800 }
  ],
  "by_model": [
    {
      "profile_id": "profile-a",
      "model_name": "model-a",
      "calls": 60,
      "sessions": 10,
      "prompt_tokens": 600000,
      "completion_tokens": 90000,
      "total_tokens": 690000
    }
  ],
  "by_user": [
    { "user_id": "user-1", "username": "member", "calls": 60, "total_tokens": 690000 }
  ],
  "recent": [
    {
      "created_at": "2026-11-09T07:00:00Z",
      "session_id": "session-1",
      "session_title": "登录会话",
      "model_name": "model-a",
      "prompt_tokens": 1000,
      "completion_tokens": 120,
      "total_tokens": 1120
    }
  ]
}
```

边界：

- 只统计模型回复的 token：优先取 `role=assistant` 且 `turn_stats` 非空的消息；当前 Agent 回合若尚未把用量写入该字段，则回读 `assistant/message` 事实里的 `data.usage`。同一条事实已投影进消息时只计一次。用户消息不计；
- `usage` 缺失时用 prompt+completion 兜底；全缺失不计入 calls；
- 时间窗按消息 `created_at`；最多扫描 5000 条，超出时 `truncated=true`，`scanned_messages` 为实际扫描条数、`sample_limit` 为上限，页面必须提示“非全量”；
- 共享会话归会话创建者；成员名缺失显示“未记录”；
- 只读聚合，不返回正文/提示词/工具结果/凭据；
- 当前不返回费用字段；单价与预算告警后续登记。

### 修改代码文件与作用清单

- `backend/api/app/routers/usage.py`、`app/schemas.py`、`app/main.py`：用量接口与路由。
- `backend/api/tests/test_usage.py`：聚合、兜底与参数边界。
- `frontend/src/views/UsageCenter.vue`、`router/index.ts`、`layouts/MainLayout.vue`：用量页、路由与导航。
- `frontend/src/api/types.ts`、`http.ts`：用量类型与客户端。

## V2.60 聚合截断显式化与只读列表投影（2026-11-10）

本轮不新增路由、不改变既有字段语义，只补齐“样本 vs 全量”的可判别字段，并修正两个只读列表的内存放大问题。

### V2.60.1 `GET /api/metrics/casegen` 新增字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `truncated` | bool | 时间窗内运行数超过 `sample_limit` 时为 true，指标只覆盖最近样本 |
| `matched_runs` | int | 时间窗内匹配的运行总数（不受扫描上限影响） |
| `sample_limit` | int | 本次聚合的扫描上限，当前为 1000 |

旧客户端忽略未知字段即可；`total_runs` 仍表示本次实际参与聚合的运行数。

### V2.60.2 `GET /api/usage/summary` 新增字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `truncated` | bool | 匹配消息超过 `sample_limit` 时为 true |
| `scanned_messages` | int | 实际扫描的 assistant 消息条数 |
| `sample_limit` | int | 本次聚合的扫描上限，当前为 5000 |

`truncated=true` 时，`total_tokens` / `by_model` / `by_user` 只代表扫描窗口内的用量，前端必须显式提示，不得当作全量。

### V2.60.3 无契约变化的只读优化

- `GET /api/reports`：任务、数据集与派生压测报告改为批量投影，单页 SQL 数量由 O(4N) 降为常数级；响应字段不变。
- `GET /api/kb/{id}/documents`：只查询文档元信息列，不再把 `text` 正文（单篇上限 20MB）载入列表响应；响应字段不变。
- `GET /api/sessions` 等既有接口未改动。

### V2.60.4 修改代码文件与作用清单

- `backend/api/app/routers/usage.py`、`app/routers/metrics.py`、`app/schemas.py`：截断标记与扫描上限常量。
- `backend/api/app/routers/reports.py`：报告列表批量投影（任务/数据集/派生压测报告）。
- `backend/api/app/routers/kb.py`：文档列表列裁剪。
- `backend/api/tests/test_usage.py`、`test_casegen_metrics.py`：截断字段与标记回归。
- `backend/api/tests/test_reports_list.py`、`test_kb_doc_list.py`：批量投影与列裁剪回归（含查询次数/实际 SQL 断言）。
- `frontend/src/api/types.ts`：`UsageSummary` / `CasegenMetrics` 同步可选字段。
- `frontend/src/views/UsageCenter.vue`、`views/CasegenQuality.vue`：截断提示条。
- `frontend/src/views/Dispatch.vue`、`views/AdminStress.vue`、`views/Login.vue`：移除 live 模式演示数据与伪连接状态；补齐定时器/RAF 清理。
- `frontend/src/views/Kb.vue`、`views/ModelCompare.vue`、`components/drawers/KbGraphDrawer.vue`、`components/workspace/WorkspaceVideoViewer.vue`：请求竞态、指针捕获与 window 监听清理。

## V2.61 只读查询列裁剪（2026-11-10）

本轮不新增路由、不新增字段、不改变既有字段语义。只减少列表和聚合把用不到的大列读进内存。

- `GET /api/usage/summary`：计数与扫描都不读取 `messages.content` / `attachments`。`truncated` 等 V2.60 字段语义不变。
- `GET /api/reports`：列表不读取 `metrics` 与 `share_token`；计数只数主键。详情与免登分享仍按原路径读取令牌。
- `GET /api/metrics/casegen`：不读取任务 `progress`、用例集 `checks`/`column_schema`、评审 `summary`/`dimensions`/`issues`。分数与结论仍参与聚合。
- `GET /api/search`：任务不读 `config`/`result`/`progress`，报告不读 `metrics`/`share_token`，会话不读确认卡与压缩摘要。
- `GET /api/sessions`：列表不读 `pending_confirm` 与 `compact_summary`；活动任务只取 id/类型/状态。
- `GET /api/tasks`：分页结果仍含 config/progress/result；计数改为只数主键。
- `GET /api/kb`：文档数与创建人各查一次。删除知识库或文档时不读取文档正文。

### 修改代码文件与作用清单

- `backend/api/app/routers/usage.py`、`reports.py`、`metrics.py`、`search.py`、`sessions.py`、`tasks.py`、`kb.py`：列投影与批量计数。
- `backend/api/tests/test_usage.py`、`test_reports_list.py`、`test_casegen_metrics.py`、`test_search.py`、`test_kb_doc_list.py`、`test_agent_performance.py`：用实际 SQL 断言大列不进入 SELECT。

#### `GET /api/admin/overview`

后台首屏聚合：一次返回成员 / 会话 / 任务 / 存储 / 审计五组计数，前端不再二次聚合。

```json
{
  "users":     {"total": 12, "new_7d": 2, "active_7d": 7, "disabled": 1},
  "sessions":  {"total": 48, "new_7d": 9, "shared": 5},
  "tasks":     {"total_7d": 21, "by_status": {"succeeded": 15, "running": 2, "failed": 3}},
  "storage":   {"files": 25, "bytes": 5242880, "kb_count": 2, "kb_docs": 13},
  "audit_24h": 18,
  "top_actions": {"profile_create": 6, "profile_update": 5},
  "recent_audit": [{"id": 3, "action": "profile_create", "target_type": "profile",
                    "target_id": "p-abc12345", "user_name": "Alice", "ip": "10.0.0.1",
                    "ts": "2026-11-19T02:00:00+00:00"}],
  "generated_at": "2026-11-19T02:10:00+00:00"
}
```

口径：会话不计软删除（`deleted_at IS NULL`），团队共享单列；任务只统计近 7 天；
审计取近 24 小时计数与 Top5 动作，明细仍走 `GET /api/admin/audit-logs`。

## V2.71 已发布数据集版本对比（2026-11-29）

新增只读 `GET /api/datasets/{id}/versions` 与 `GET /api/datasets/{id}/versions/diff`。契约见 §3.7。不切换当前版本，不提供回滚，不改导入发布流程。

### 修改代码文件与作用清单

- `backend/api/app/dataset_version_diff.py`：按内容指纹和问句对比两版正式行。
- `backend/api/app/routers/datasets.py`：版本列表与对比端点。
- `backend/api/tests/test_dataset_version_diff.py`：新增、删除、修改、空指纹与截断。
- `frontend/src/api/http.ts`、`frontend/src/api/types.ts`、`frontend/src/views/Datasets.vue`：数据集工具栏「版本对比」。

## V2.72 外部 Chat 知识库试问（2026-11-29）

`POST /api/kb/{id}/query` 对外部 Chat 库改为调用绑定协议档。契约见 §3.9。不新增路径，不恢复 RAG 评测任务。

### 修改代码文件与作用清单

- `backend/api/app/external_chat.py`：发送 Chat Completions 并解析答案与上下文。
- `backend/api/app/routers/kb.py`、`backend/api/app/schemas/kb.py`：按知识库类型分派，响应增加 `answer`。
- `backend/api/tests/test_external_chat.py`：上下文解析、非法地址、上游正文不回显、超时。
- `frontend/src/views/Kb.vue`：外部库页面增加试问。

## V2.77 服务器内置模型与三字段个人模型（2026-12-02）

当前契约见 §3.6：`platform-builtin` 从服务器的 `PLATFORM_MODEL_BASE_URL`、
`PLATFORM_MODEL_API_KEY`、`PLATFORM_MODEL_ID` 读取配置，三项完整且 URL 合法时由 API 启动
幂等登记为默认平台模型。列表与详情增量 `is_builtin`，其 `can_manage=false`，管理员也不能
通过模型写接口或默认模型设置覆盖服务器配置。Key 不存数据库、不回显、不复制到兼容别名。
缺配置时不创建新内置记录，也不删除旧模型；已登记内置模型缺配置后不可借用旧凭据继续调用。

`POST /api/profiles` 可只提交 `base_url`、`api_key`、`model`，省略名称时使用 Model ID，
默认 `protocol=openai_chat`、`usages=["agent"]`、`visibility=personal`。高级协议与思考模板
保持兼容；只有显式选择思考模板才要求探测。目录读取仅使用请求提供的 Key 或可见协议档
自身的凭据，不再按相同网关 URL 查找其他模型的 Key。此次不新增 REST/WS 路径与数据库列。

### 修改代码文件与作用清单

- `backend/shared/profile_env.py`、`backend/api/app/profile_env.py`、`backend/worker/app/profile_env.py`：统一解析内置三变量、配置完整性校验与 API/Worker 凭据隔离。
- `backend/api/app/platform_model.py`、`backend/api/app/main.py`：启动时幂等登记内置元数据与默认模型，不持久化 Key。
- `backend/api/app/profile_access.py`、`backend/api/app/routers/profiles.py`、`backend/api/app/routers/admin.py`：内置只读、默认锁定、三字段创建与目录凭据归属。
- `backend/api/app/schemas/accounts.py`、`frontend/src/api/types.ts`、`frontend/src/api/http.ts`：可选名称/协议、`is_builtin` 与 Mock 默认值对齐。
- `frontend/src/components/modals/ProfileModal.vue`：移除供应商选择，三字段默认表单与可选高级设置，保留旧模板编辑兼容。
- `frontend/src/views/MyModels.vue`、`frontend/src/components/admin/AgentProfilesPanel.vue`：内置只读提示与个人模型添加入口。
- `docker-compose.yml`、`.env.example`、`README.md`：API/Worker 同配置注入、服务器填写说明与 OpenAI 兼容协议边界。
- `backend/api/tests/test_platform_model.py`、`test_profile_schemas.py`、`test_profile_access.py`、`test_profile_credential_scope.py`：启动、最小请求、只读、默认锁定及跨账号凭据隔离回归。
- `backend/worker/tests/test_platform_model.py`、`frontend/tests/e2e/modelManagement.spec.ts`：Worker 配置读取与管理员/成员三字段流程、旧模板及列表回归。

本地隔离测试通过不等于真实供应商连通验收；本次未修改真实服务器 `.env`，也未部署。

## V2.78 用例链路与入库质量修复（2026-12-02）

后台生成、对比、评审及同步补全共用 Agent 的官方模板目录和参数映射。已配置模板时严格核对探测状态、模板 ID/版本及支持档位，优先选已验证 `off`；不能关闭时选已验证的最低档位并保留输出预算。未配置模板的三字段模型保留原协议行为，不新增供应商方言猜测。Chat 的 `reasoning_effort` 与 Responses 的 `reasoning.effort` 按协议转换，移除不兼容的 temperature，并尊重模板输出预算字段；配置过期/未验证返回 `VALIDATION`。

Agent 附件和后台需求读取共用安全文档解析。会话工作区中的 DOCX/PDF/XLSX 正文发布为独立 `.txt` 派生文件，供 `read` 分段读取；不修改上传原件，不覆盖已有沙箱文件。无工作区时沿用有限内联且明确提示截断。后台需求正文仍保留 20000 字符上限与 `source_truncated`，不宣称截断后的内容是全文覆盖。

结果仅删除全部业务字段完全相同的用例，包括名称与业务扩展列；不归一大小写或内部空白，不按名称或 FR 相似度删除分支。低于总数上限时不因单策略超过软配额删除有效用例。

评审输入包含功能点、前置条件、步骤和预期，字段分别最多保留 1000/2000/4000/4000 字符，超限显式标注；默认来源复用任务 `case_source.text/file_id`，不访问不存在的 `Task.file_id`。只有评审覆盖当前全部实际用例且当前修订通过才可作为入库依据。评审及确认修订规则见 §3.8；不增加数据库列、迁移或新 REST/WS 路径。

### 修改代码文件与作用清单

- `backend/shared/reasoning_templates.py`、`model_provider.py`、`backend/api/app/llm/providers/reasoning_templates.py`、`catalog.py`、`profile_reasoning.py`：共享模板/端点识别、探测修订校验与 API 兼容桥接。
- `backend/worker/app/protocol.py`、`testcase.py`、`case_ai.py`、`backend/api/app/adapters.py`、`adapters_clients.py`、`responses_adapter.py`、`llm_client.py`：后台思考档位、最终 JSON 方言和正文预算接线，不自动换模型或借用个人模型外的凭据。
- `backend/shared/document_text.py`、`backend/api/app/agent/attachments.py`、API/Worker `requirements.txt`：安全文本/Office/PDF 解析、`pypdf==7.2.0`、UUID 流读取、派生正文原子发布和长文分段访问。
- `backend/shared/casegen.py`、`case_preview.py`、`backend/api/app/routers/cases.py`、`backend/worker/app/case_ai.py`：完全相同业务字段去重、总数软配额、实际配比自检、正文/修订/评审条数门禁及评审并发复核。
- `frontend/src/views/Cases.vue`、`api/types.ts`、`api/http.ts`：DOCX/PDF 上传校验与 OCR 提示、独立结构/评审提示及 Mock 修订契约。
- `backend/api/tests/test_background_reasoning.py`、`test_document_text.py`、`test_casegen.py`、`test_cases_audit.py`、`backend/worker/tests/test_background_reasoning.py`、`test_case_ai_quality.py`、`test_testcase.py`、`conftest.py`、`frontend/tests/e2e/casesAudit.spec.ts`：最终 HTTP JSON、解析安全/沙箱读取、分支保留及完整/失败/过期/部分评审回归。
- `backend/api/tests/fixtures/casegen_branch_golden.json`、`casegen_repaired_golden.json`、`docs/AI测试与评估平台-用例生成质量修复验证报告.md`：脱敏真实样本、78 分拒绝入库证据及分层验证边界。

## V2.79 唯一用例生成 Skill（2026-12-02）

当前技能与管理接口契约见 §3.6.2。只登记 `skill-testcase`；旧 ID 不再读写或运行，遗留持久卷文件不枚举/加载。具备 `task.create` 的主 AgentLoop 每回合加载一次安全校验后的正文与 revision，管理员编辑下回合生效，默认升级只精确匹配未修改旧模板。实际注入的技能段计入既有上下文仪表，核心权限、确认入队、后台生成和人工入库流程不变。不新增 REST/WS 路径、字段、数据库列或迁移。

### 修改代码文件与作用清单

- `backend/api/app/harness/skills/`：删除三个停用模板与注册项，优化 `skill-testcase` 2.0、按完整内容安全升级及读取/编辑校验。
- `backend/api/app/agent/loop_wiring.py`、`experts.py`、`expert_prompts/testcase_agent.md`：能力门控、不可变回合正文/修订注入、真实技能用量及唯一工作流来源。
- `backend/api/app/agent/workflow_nodes.py`、`harness/orchestration/{plan,confirm_spec}.py`、`harness/contracts/artifacts.py`：清理旧技能选择引用，保留停用业务拒绝。
- `frontend/src/agent/skillLabels.ts`、`api/http.ts`、`components/admin/AgentSkillsPanel.vue`、`components/modals/AgentSkillFileModal.vue`、`views/Dispatch.vue`：唯一目录/星图与编辑生效提示，保留历史任务标识色。
- 技能、管理接口、Loop 装配、legacy 规划与前端目录/编辑测试：唯一目录、旧 ID 拒绝、安全读取、回合刷新、定制保留及三协议用量归因回归。
- `frontend/tests/skillLabels.test.mjs`、`agent-skills-fixture.html`、`e2e/agentSkills.spec.ts`、`e2e/dispatchIntegration.spec.ts`：纯内存管理页夹具、目录与修订编辑/冲突回归。

## V2.80 用例八字段布局与五分类（2026-12-03）

当前字段映射、模板/旧表头兼容见 §3.8。只调整展示、编辑链路和生成字段说明，不增加 REST/WS 路径或 JSON 字段，不改数据库与迁移。五分类与六策略独立，既有精确去重、修订控制、来源解析和入库质量门禁保持不变。页面长文本预览只影响显示，详情与导出保留全文。

### 修改代码文件与作用清单

- `frontend/src/views/Cases.vue`、`styles/views/cases.css`：八业务列、子模块编辑/保存/候选改存、固定编号、内部滚动、长正文展开、只读全文与键盘导航。
- `frontend/src/utils/caseClassification.ts`、`api/types.ts`：五分类选项/标签及已有历史分类原值保留。
- `frontend/src/components/modals/ImportCasesExcelModal.vue`：八字段导入说明与旧模板兼容提示。
- `backend/api/app/case_excel.py`、`app/services/case_io.py`：新表头别名与顺序、示例按字段投影、换行/冻结表头及完整元信息导出。
- `backend/shared/casegen.py`：共享生成提示明确八字段语义与五分类；不改变六策略和历史解析。
- `backend/api/tests/test_case_excel.py`、`test_casegen.py`：八字段/五分类、模板与旧表头、导出往返和历史 ZD 回归。
- `frontend/tests/caseClassification.test.mjs`、`tests/e2e/casesAudit.spec.ts`、`casesFieldsLayout.spec.ts`、`typography.spec.ts`、`tests/typography-fixture.html`：分类、字段保存/重载、候选与只读、键盘流及明暗/桌面/手机隔离布局回归。

本轮不改生产配置与业务数据；本地隔离测试与布局截图不代表生产页面已更新或真实模型质量通过。发布状态以远端提交、流水线与线上版本核验为准。

## V2.81 用例页生成记录与作业恢复（2026-12-03）

增量契约见 §3.8：只读统一记录查询、属主作业安全需求快照、已结束作业重试和可选 `source_job_id` 采纳关联。执行仍分属 `tasks` / `case_ai_jobs` 两条现有队列；列表不读取或回传候选/来源正文，详情才按需加载。重试不复活旧行，采纳关联只作最后一次保存入口，不构成来源真实性、质量通过或入库证据。`/api/tasks` 与历史报告接口不删除，无 WS 事件或数据库增量/迁移。

### 修改代码文件与作用清单

- `backend/api/app/services/generation_records.py`：统一 SQL 分页和安全投影，个人 AI 作业属主过滤、任务集合去重关联、软删集合排除及同事务采纳行锁。
- `backend/api/app/routers/cases.py`、`schemas/cases.py`：固定记录路由、作业快照/重试、评审当前 revision 复核与候选保存关联；不在 API 请求中等待模型。
- `backend/api/tests/test_generation_records.py`：34 项服务/真实 ORM/HTTP 回归，包含越权、缺失快照、重试参数/权限、历史评审并发和采纳失败回滚。
- `frontend/src/api/http.ts`、`api/types.ts`、`views/Cases.vue`、`components/drawers/GenerationRecordsDrawer.vue`：统一查询与按需详情、job_id 保留和候选人工采纳关联，关闭后不继续请求，旧响应不覆盖当前状态。
- 路由、导航、任务/模型对比/调度/搜索入口及 `TaskDetailDrawer.vue`：旧链接兼容、停用历史只读、真实进度和错误；删除独立 `Tasks.vue`，不删除历史表或业务数据。
- 前端生成记录单测、`generationRecords.spec.ts`、`tasksIntegration.spec.ts` 和纯内存夹具：分页/筛选、候选恢复与保存失败、二次确认重试、历史报告、轮询/乱序和明暗响应式回归。

实际隔离门禁：API 2838 passed/92 skipped（新增专项 34/34），Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build、195 项单测、238 项 E2E 通过，lint 0 error / 65 条存量 warning。迁移链唯一 head 不变。发布状态以远端提交、流水线与线上版本核验为准，未调用真实模型；本地验收不作为生产或模型质量证据。

## V2.82 用例安全与评审证据优化（2026-12-04）

本轮只加强 §3.8 的格式安全、评审输入与页面版本保护，不新增 REST/WS 字段、路径或数据库迁移。`checks` 中结构自检与 `kind=ai_review` 本来就是不同事实，前端类型以联合表达，不能为评审伪造 `level/code/message`。模型/凭据、解析分数规则、历史分类/策略兼容及确认入库门槛不变。

### 修改代码文件与作用清单

- `backend/shared/document_text.py`、`backend/api/app/case_excel.py`：共享 Office ZIP 预检、只读单遍扫描、实际行列预算和安全错误。
- `backend/api/app/services/case_io.py`：所有导出字符串明确为文字，原值和数值/布尔类型保持。
- `backend/shared/casegen.py`、`backend/worker/app/case_ai.py`：完整业务投影、受限扩展字段与来源证据约束，不改变输出分数规则。
- `frontend/src/api/types.ts`、`components/drawers/CaseReviewDrawer.vue`、`views/Cases.vue`：两类检查事实分离、目标/代数保护、草稿阻塞、修订/条数与历史结论、真实响应同步。
- API 的 `test_case_excel.py`、`test_casegen.py`，Worker 的 `test_case_ai_quality.py`，前端 `case-review-fixture.html`、`e2e/caseReview.spec.ts`、`e2e/casesAudit.spec.ts`：实际 XLSX 类型/往返、Office 安全/预算、提示投影、ORM 并发及隔离 UI/HTTP 回归。
- 产品、设计、Agent 文档、`AGENTS.md` 与项目优化验证报告：同步边界和实际验证，不把本地结果当成上线或真实模型质量证据。

## V2.83 同需求双模型用例对比（2026-12-04）

增量契约见 §3.8 的 `compare-source`、`ai-compare`。只读准备复用本人文件授权和安全解析，实际生成沿用 `case_ai_jobs` 与 Worker。Worker 消费时再次复查真实作业属主、账号可用性、两模型用途与个人模型归属；当前连接配置仅用于内存调用，不将地址或 Key 写回作业快照。双模型结果和人工采纳不创建新的评审事实；旧结构评分/摘要/胜者字段仅保留接口兼容，新工作台不展示自动胜者。

### 修改代码文件与作用清单

- `backend/shared/case_compare_workbench.py`：原文候选、码点证据校验、共享规则索引、稳定保守对齐、原文关联线索及逐条结构提示。
- `backend/shared/case_preview.py`：确认规则按实际批次注入、来源与参数快照、供应商完整用量标志及截断重试统计；旧结构对比兼容。
- `backend/api/app/routers/cases.py`、`schemas/cases.py`、`schemas/__init__.py`：只读准备、来源指纹/原文确认入队校验与类型导出；不在请求中等待模型。
- `backend/api/app/services/generation_records.py`、`backend/worker/app/case_ai.py`：安全历史请求投影、重试原条件及消费时账号/模型授权复查；当前凭据不持久化。
- `frontend/src/api/http.ts`、`api/types.ts`：来源准备、结果/规则/参数类型、可停止页面等待的作业链路，保留既有客户端兼容。
- `frontend/src/components/compare/`、`utils/modelCaseCompare.ts`、`styles/views/model-case-compare.css`：八字段对照、原文依据、显式人工判断、完整分支选择及新草稿保存保护。
- `frontend/src/views/ModelCompare.vue`、`HistoricalModelCompare.vue`、`views/Cases.vue`、`layouts/MainLayout.vue`、`components/search/GlobalSearch.vue`、`components/drawers/GenerationRecordsDrawer.vue`：默认新工作台、旧 benchmark 只读深链与本人作业恢复；用例页新页打开，保护已有草稿。
- API/Worker 的 `test_model_case_compare_workbench.py`、前端 `modelCaseCompare.test.mjs`、`model-case-compare-fixture.html`、`e2e/modelCaseCompare.spec.ts`：原文/模型权限/完整分支/用量/入库边界、真实组件与纯内存 HTTP 回归；不调用生产或真实模型。

本轮无 WS/数据库增量或迁移，不修改 AgentLoop、运行时 Skill/MCP、原有 AI 评审与确认入库门禁。真实隔离门禁另见双模型对比验证报告；代码完成和测试通过均不等于生产部署或真实模型质量通过。

## V2.84 MCP 只读观察说明（2026-12-04）

补齐 §3.6.1 的既有全量登记/检查接口与进程内指标边界，JSON 字段、底层鉴权和执行行为未变。`GET /api/mcp/*` 的登录可读契约与 `/mcp` 的管理员页面边界分开描述，不借整改改变 API 权限。

### 修改代码文件与作用清单

- `frontend/src/api/http.ts`、`api/types.ts`：既有 metrics 的只读封装/类型；全量目录 strict 与受限 404/405 兼容，不新增服务端接口。
- `frontend/src/views/McpCenter.vue`、`utils/mcpCenter.ts`、`components/drawers/McpToolDetailsDrawer.vue`、`styles/views/mcp-center.css`：目录/检查/观察独立快照和错误、真实字段/JSON、精确 ID、未知/零值、日期/身份/卸载保护与可读布局。
- `frontend/src/views/AdminProfiles.vue`：原媒体配置 Tab 白名单深链，不另建配置表单。
- `frontend/tests/mcpCenter.test.mjs`、`mcp-center-fixture.html`、`e2e/mcpCenter.spec.ts`：真实客户端与组件的纯内存回归；既有后端 MCP 专项只作兼容验证，后端源码未修改。
- PRD V1.80、设计 V1.22、`AGENTS.md`、MCP 中心整改验证报告：展示边界、实际代码清单与验证。不改变 Agent V1.7.22、Skill/MCP 接线、模型调用、数据库或入库质量门禁；不据本地回归声称生产连接或上线通过。

## V2.85 知识库安全解析与查询依据（2026-12-04）

增量字段见 §3.9：文档上传响应的安全 `failure_reason`、召回项的实际 `doc_id`、查询的 `engine/degraded/evaluation` 及可空指标。只修改已有 REST 响应，不新增 REST/WS 路径或数据库迁移；全员知识库权限、个人模型凭据隔离、AI 候选人工保存与用例入库门禁不变。`reranked_ids` 保留接口兼容且仍为当前排序，不构成发生过重排的证据。

### 修改代码文件与作用清单

- `backend/api/app/routers/kb.py`：安全格式提取、失败状态/本次原因、真实查询来源/参考集版本、歧义拒评、参考上传预算与线程解析；CSV 严格语法拒绝损坏文件，不影响合法引号内逗号/换行；外部无来源上下文可正常返回。
- `backend/shared/kb.py`、`backend/api/app/external_chat.py`：4xx/坏响应明确失败、只在原允许场景兜底、有限相似度/Top-K 与保守文档来源，外部绑定档调用不变。
- `backend/api/app/schemas/kb.py`、`schemas/__init__.py`：可空来源/指标、参考依据与上传原因、非空问题校验。
- `frontend/src/api/{http,types}.ts`、`utils/kbWorkbench.ts`、`composables/useKbResource.ts`：准确响应类型、GET 取消与结构校验、独立读资源和请求代数；不以异常响应补造空数据。
- `frontend/src/views/Kb.vue`、`styles/views/kb-workbench.css`、`components/modals/{UploadKbDocModal,UploadGoldQaModal}.vue`、`components/drawers/KbGraphDrawer.vue`：文档/预览/检索/参考工作台，显式写操作与目标/身份保护、16px 明暗/手机布局和图谱实际字号。
- `backend/api/tests/test_kb_workbench.py`、`test_external_chat.py`，`frontend/tests/kbWorkbench.test.mjs`、`kb-workbench-fixture.html`、`e2e/{kbWorkbench,networkResilience,datasetsAudit,validationMessage}.spec.ts`：真实格式/HTTP/ORM、未知来源/分母/歧义、时序/身份/写入保护和只用内存的界面回归；两份旧知识库目录夹具补齐实际字段，保留黄金 QA 选择及字段错误翻译断言。
- PRD V1.82、设计 V1.24、LightRAG 方案 V1.2、`AGENTS.md` 与知识库优化验证报告：当前产品/展示/客户端契约、既有图谱上限更正和实际验证；Agent 文档及运行时 Skill/MCP 登记不变。

实际门禁与限制见 [知识库优化验证报告](AI测试与评估平台-知识库优化验证报告.md)。本轮未提交、推送或部署，不访问生产或真实模型，不把隔离回归当成真实检索/模型质量或上线证据。

## V2.86 用例生成范围与定向补生成（2026-12-06）

在 §3.8 既有异步生成成功结果与对比成功侧附加可选的 `generation_scope`。历史结果兼容，不新增请求字段、REST/WS 路径、入库动作或数据库迁移；仍用现有作业 ID 查询和人工采纳。旧的 `checks`、裁剪标记、模型权限与入库门禁不变。

### 修改代码文件与作用清单

- `backend/shared/case_preview.py`、`casegen.py`、`case_compare_workbench.py`：按计划记录批次状态与实际候选数，返回可选原文和已读来源的候选关联线索；不以编号推断业务覆盖。
- `frontend/src/api/{http,types}.ts`、`views/Cases.vue`、`components/{cases/CaseGenerationGaps,drawers/RequirementCoverageDrawer}.vue`：沿用生成队列与轮询，锁定选中原文和草稿目标，候选可人工追加。
- `tools/agent-eval/agent_eval/{jobs,quality}.py`、`run.py`：对 202 回执轮询终态后再评分，双模型复用已存在的对比作业；测试在隔离环境执行，实际模型评测与发布状态不从测试推断。
- `backend/api/tests/test_case_generation_scope.py`、前端 `e2e/casesAudit.spec.ts` 与 `tools/agent-eval/tests/test_quality.py`：原文证据、批次状态、候选采纳/迟到保护及异步执行和评分分离。


## V2.89 调度中心作业统计与心跳（2026-12-07）

| 修改文件 | 作用 |
| --- | --- |
| `backend/api/app/routers/dispatch.py`、`schemas/datasets.py` | 既有总览追加三队列计数；节点响应区分心跳与治理状态、提供精确活动用例 ID；登记等待首次心跳，不预置维护。 |
| `backend/shared/{dispatch_config,dataset_import}.py`、`backend/worker/app/{main,dispatch_presence,dataset_import}.py` | 统一有效并发配置与导入状态口径，复用实际心跳周期；保留任务领取路径与权限。 |
| `frontend/src/api/{http,types}.ts` | 接入新增只读字段、增量游标及可中止读取。 |
| `backend/api/tests/test_dispatch.py` | 隔离 ORM/HTTP 验证计数、首次登记与心跳投影。 |

## V2.90 智能体任务范围摘要（2026-12-08）

### 修改代码文件与作用清单

- `backend/shared/case_preview.py`、`backend/worker/app/testcase.py`：复用批次状态口径，结果仅存来源裁剪标志、批次状态和整理前候选数；取消或租约失效仍不写结果。
- `backend/api/app/routers/cases.py`、`schemas/cases.py`：集合详情校验任务类型、双向关联和结构后投影白名单；旧记录及异常返回 `null`。
- `frontend/src/api/types.ts`、`views/Cases.vue`、`components/cases/AgentGenerationScopePanel.vue`：显示真实批次和来源裁剪，人工提供原文后复用已有补生成作业与人工采纳。
- `backend/api/tests/test_case_set_delete.py`、`backend/worker/tests/test_testcase.py`、`frontend/tests/e2e/casesAudit.spec.ts`：覆盖白名单、旧记录、部分批次与跨草稿迟到响应。

既有权限、确认、个人模型隔离和入库门禁不变；不新增 REST/WS 路径、迁移或运行时 Skill/MCP。未调用真实模型或访问生产。

## V2.92 管理设置在执行时生效（2026-12-13）

### 修改代码文件与作用清单

- `backend/worker/app/main.py`：PostgreSQL 事务锁内计数并领取，满员不再领 testcase 或页面 AI。
- `backend/worker/app/task_budget.py`、`testcase.py`：`usage_ledger` 写入实测 token；超过 `default_max_usd` 时 `error_code=BUDGET_EXCEEDED`。
- `backend/api/app/llm_client.py`、`backend/shared/dispatch_config.py`：四个同步模型接口执行时读取 `max_inflight_model_calls`。
- `backend/shared/models.py`：台账说明改为执行器写入、用量中心不读。
- 无新 REST/WS 路径、响应字段或迁移。用量中心契约不变。

## V2.96 AI 评审结果原子提交（2026-12-14）

### 修改代码文件与作用清单

- `backend/api/app/routers/cases.py`：同修订在途评审去重、确认门禁、终态拒绝和失败诊断白名单。
- `backend/worker/app/case_ai.py`：集合与作业锁内复验，同事务提交评分、历史和作业终态；记录实测耗时及用量。
- `frontend/src/api/http.ts`：其他成员在途时显示状态，不轮询其个人作业。
- API、Worker 和浏览器测试：验证并发入队、租约回收、终态、修订变化、重复消费、提交回滚及跨成员显示。
- 不新增 REST/WS 路径或数据库迁移；不访问生产或调用真实模型。

## V2.97 评审终态一致性（2026-12-14）

### 修改代码文件与作用清单

- `backend/shared/case_review_terminal.py`：持集合锁后关闭待审请求，保留历史结论并更新原通知。
- `backend/api/app/routers/cases.py`、`task_policy.py`：废弃、否决、软删除和任务取消复用终态处理。
- `backend/worker/app/main.py`：确认到期扫描在 CaseSet→Task 锁序下复用处理。
- `frontend/src/views/NotificationCenter.vue`：显示关闭后的提醒类型。
- `tools/review_orphan_inventory.py`：显式连接、只读事务和 JSON Lines 盘点；不修改历史记录。
- API、Worker 测试覆盖重复处理、旧意见保留、双连接竞争和独立 Worker 扫描。无新增 REST/WS 路径或迁移。

## V2.99 成员目录稳定分页（2026-12-14）

### 修改代码文件与作用清单

- `backend/api/app/routers/users.py`：相同创建时间时按 ID 倒序，避免同快照内分页顺序不确定。
- `backend/api/tests/test_users_validation.py`：覆盖同时间成员跨页读取；不改变权限或响应字段。


## V2.100 导入作业幂等口径、reused 字段说明与 release metadata 类型口径（2026-12-14）

### 修改代码文件与作用清单

- `backend/api/app/routers/dataset_catalog.py`：`POST /api/dataset-imports` 先按幂等指纹带回原作业，再对条件不同的新请求检查未完成导入；只按名称导入时先按名称匹配已有数据集。release 的 `metadata.scenarios` 与 `language` 提供时必须是字符串列表，读取端对历史数据容错；请求体含 NaN 或 Infinity 时在任何写入之前返回 400 `VALIDATION`。指纹算法与响应字段不变。
- `backend/api/tests/test_dataset_catalog.py`：重发带回原作业、按名称复用（不限提报成员、`folder_id` 不参与匹配、原作业结束后仍复用）、不新建同名数据集，以及 `scenarios`/`language` 非列表、NaN/Infinity 入参的回归。

## V2.101 生产审查整改（2026-12-15）

### 修改代码文件与作用清单

- `backend/api/app/{case_review_service.py,routers/case_reviews.py,routers/cases.py}`：解析恢复回执、保护来源门禁并区分确认方式；AI 评审可显式选择基线。
- `backend/api/app/routers/requirements.py`、`requirement_change_service.py`、`backend/shared/models.py` 与迁移 `e596cd73d8ce`：覆盖证据标记、修订校验、只复核指定关系和影响分析过滤。
- `backend/worker/app/case_ai.py`：新评分带集合身份和实际来源类型。状态、评分及评审记录仍原子提交。

## V2.102 全项目深度审查修复（2026-12-15）

### 修改代码文件与作用清单

- `backend/api/app/harness/execution/loop_bridge.py`、`harness/memory/agent_events.py`：交互工具不再叠加短超时；工具超时落合法 `failed`；接受带原请求指纹的未启动 Runner 收据。
- `backend/api/app/{adapters_models,external_chat}.py`、`backend/worker/app/protocol.py`、`backend/shared/safe_http.py`：模型目录/外部问答/Worker 协议不跟随重定向，重定向目标重新校验，限制响应大小与总时限。
- `backend/api/app/routers/{auth,sessions,usage,requirements,dataset_catalog,kb,case_reviews}.py`：登录限流缓存防诱饵占满；交互卡仅作者可见；用量 recent 按会话可见性过滤；需求关联拒绝重复用例；目录 release/导入/QA 行锁与 advisory lock；评审重排不解除修改意见。
- `backend/worker/app/{task_budget,case_ai,dataset_import,dispatch_presence}.py`：预算回读最新设置；页面 AI 租约过期拒绝成功并兼容 SQLite naive 时间；导入逐制品续租、写入前复核租约与制品上限；心跳与治理行锁串行。
- `frontend/src/{api/http.ts,utils/storage.ts,utils/caseModel.ts,router/index.ts,views/Login.vue,views/Dispatch.vue,views/UserWorkspaces.vue,views/Datasets.vue,components/...}`：统一安全存储；登出不受存储异常阻断、mock 模式阻断未实现接口；覆盖检查严格解析；报告 ID 编码；工作区/数据集未保存离开确认；合成抽屉代数保护；权限档位跨会话保护；上传重试复用与清理；生产产物剔除演示凭据与 mock 标识。
- `backend/media_mcp/app/{server,upstream}.py`：视频任务标识校验与路径编码。
- `deploy/{deploy.sh,drain-agents.sh,auto-deploy-watch.sh,classify_changes.py}`、预览/部署测试：回滚兼容旧提交的 `DEPLOY_COMMIT` + `DEPLOY_SCRIPT_RELOADED` 与 `DEPLOY_CURRENT_HEAD` 重载保护；compose 查询失败 fail-closed、暂停服务保留不误判；nginx 绑定配置变更重建；GHCR 清理带 tag 前缀；真实 Dockerfile 触发部署门禁。
- `frontend/package.json`、`package-lock.json`、`eslint.config.js`、`scripts/check-bundle.mjs`、`.github/workflows/ci.yml`：Vue/DOMPurify 安全补丁；生产产物泄露检查。
- API、Worker、LightRAG、media MCP、Deploy 与前端单测/浏览器回归覆盖上述分支；无新增 REST/WS 路径、字段或数据库迁移。

## V2.103 创始人审计修复批次（2026-12-16）

### 修改代码文件与作用清单

- `backend/api/app/upload_guard.py`、`backend/api/app/routers/{datasets,cases,kb}.py`：进程内上传并发闸门（容量 1，满额 429 `RATE_LIMITED`）、读取上限 + 1 字节的有界读取；数据集 CSV 严格语法、行数超限提前拒绝、JSONL 通用换行；必填字段显式 `null` 返回 400；KB 外部试问接入同步模型名额；黄金 QA AI 候选对非数组 `expected_doc_ids` 容错。
- `backend/api/app/{profile_access.py,llm_client.py}`、`backend/api/app/routers/{profiles,users,auth}.py`、`backend/api/app/session_connections.py`：协议档探活/模型目录权限收紧与同步名额共享；协议档必填字段 `null` 校验；成员目录对非管理员裁剪邮箱与最近登录字段；停用、重置密码、改密递增 `auth_version` 并关闭当前进程内旧协议长连接。
- `backend/api/app/{workspace_service.py,routers/user_workspaces.py}`：工作区文本写入与新建在 workspace 行锁内按 UTF-8 字节核验配额，覆盖写入扣除旧大小，配额文案改为可读单位并同步上传接口；加锁复读刷新 `deleted_at`。
- `backend/api/app/{seed.py,main.py,errors.py}`：预览种子仅开发/测试环境播种、任意环境清理原名演示 Worker 节点；数据库异常日志脱敏与安全中间件（供审核日志与 500 响应不再外泄 SQL 参数）。
- `backend/shared/case_review_terminal.py`、`backend/api/app/{case_review_service.py,routers/case_reviews.py}`：正文/列定义编辑失效待审与撤回待审时同步把原待评审通知改为 `review_closed`、清空 `link`、保留 `read_at`。
- `backend/api/app/agent/{events.py,loop_service.py,ws_connection.py}`、`backend/api/app/routers/ws_v2.py`、`frontend/src/components/agent/loop/InteractionDrawer.vue`：`approval.requested` 增 `permission_tier`/`risk_level`/安全 `display`；受限交互帧与 `resync.required` 发送前实时授权；WS v2 握手 `auth_version` 存续期比较；旧 `/ws/agent` 每条消息复核成员状态与认证版本；审批抽屉消费结构化展示投影并兼容旧形状。
- `backend/shared/casegen.py`、`backend/worker/app/{case_ai.py,testcase.py}`：分批计划目标严格等于 `max_count`、小节多于条数时按序合并为恰好 `max_count` 组且不约束 `module`；Worker 消费页面 AI `generate`/`review` 与 `testcase` 任务前复查发起账号，缺失或停用返回 `NOT_FOUND` 且不调用模型；`testcase` 生成期间固化协议档快照并避免缺失用户时写通知导致终态回滚。
- `backend/shared/safe_http.py`、`backend/api/app/external_chat.py`、`backend/api/app/harness/execution/{dispatch.py,dispatch_web.py,grep_worker.py}`、`backend/api/app/harness/execution/tool_groups/file_tools.py`：外部 Chat 与 `web_fetch`/Firecrawl 响应体读取增加墙钟总时限；`grep` 独立只读子进程、15 秒总时限、10MB 文件上限与 65536 字符行前缀，并同步工具描述。
- `frontend/src/api/http.ts`（非 API 契约）：同步模型调用等待 260 秒、协议档探活与模型目录 45 秒；无响应超时转为中文 `TIMEOUT` 提示。
- 本批无新增 REST/WS 路径、事件 kind、关闭码或数据库迁移；stream schema 保持 `agent-loop-stream.v2.3`。

## V2.104 用例任务预算、评审截止与历史查询（2026-12-17）

- `kind=testcase` 按每次实际响应写入已知用量。截断后只在已有估算未超限、任务仍有效时重试。首轮有用量而重试缺失或失败时保留首轮数据。累计大于 `default_max_usd` 返回既有 `BUDGET_EXCEEDED`，不产生待确认草稿。恰好等于限额仍可继续。并发在途响应可晚于任务终态计入台账，不能覆盖终态。用量缺失不记作实测零，整批完整性与单次入账分开。
- `generated` 草稿的 `expires_at` 非空且已到截止时刻，人工发起、提交结论、撤回、评论、手动存版均以 `VALIDATION` 拒绝。任务清理前后均不可继续评审。已在队列的 AI 评审遇到草稿期限失效时以 `TIMEOUT` 结束，保留已产生的调用诊断，不写回检查项或评分历史。已被关闭的集合仍沿用原终态及并发错误规则。
- 版本目录保留最近 100 份，工作台保留最近 50 份，两处仅取元数据。版本详情、差异、恢复新草稿和历史可见性不变。
- `GET /api/sessions/{session_id}/trace/turns` 与单回合详情保留最近 5,000 条窗口和原有可见性，详情最多返回 500 条。模型尝试按回合内 `attempt_id` 去重，同次失败记录和开始记录合计一次，旧记录无 ID 时按已观察到的开始数、结束数与唯一 ID 数的最大值计数。只在成功消息上累计 token，优先采用有效正合计，缺失时沿用用量中心的非负输入与输出分项求和。

## V2.105 智能体用例生成的模型与批次（2026-12-17）

- AgentLoop v2 的 `task_confirmation.requested` 沿用现有事件。服务端用发起回合已授权的协议档填充 `display.spec.profile_ids`，可选 `display.generation_model` 只展示模型名称。客户端不得据此指定执行配置。旧卡片没有该字段时保持兼容。确认只授权当前冻结请求，拒绝或模型不再可用时不创建任务。 文本来源的 `display.spec.case_source` 只提供去除首尾空白后的 `text_chars`（Unicode 码点数），不复制正文。服务端仍按含完整原文的规格计算 `spec_hash`。
- 新建智能体用例任务在后台复核同一档的可用性、归属和模型路由。未通过时以现有错误返回，不能改用其他默认模型。路由指纹仅供内部检查，不包含访问密钥，也不随任务详情、列表或确认事件下发。旧任务未指定模型时保留原默认规则。
- 并发进度按真实完成顺序发送，整理、去重和草稿候选按原计划顺序处理。单批至多重试一次截断，保留一次响应的可用结果。未启动、失败、部分返回及完整返回沿用 `not_run`、`failed`、`partial`、`completed`。部分结果提示使用批序号、平台错误码及丢弃数量，不能以条数推断覆盖。仍须人工审核和确认入库。无新增路径、事件类型或数据库迁移。

候选列表和双模型结果的 `dropped` 可增量返回 `dropped_invalid_fields`（正整数）。结构字段类型错误、无法安全写入的扩展值和超限枚举只丢弃该行。未启用策略沿用 `dropped_unknown_strategy`。批次候选数为本轮过滤后、跨批整理前的真实可用条数，不能据此认定覆盖或自动入库。

`checks` 沿用现有结构。新增 `strategy_mismatch` 与 `incomplete_candidates` 提示策略和待补全项，`requirement_branch_gap` 提示具体分支，`partial_generation` 在 Worker 草稿与页面候选上展示部分结果。上述提示均为 warning。已有实际正文复核、P0 未覆盖豁免和评审门禁继续执行。

### 修改代码文件与作用清单

- `backend/api/app/agent/loop_wiring.py` 与 `backend/api/app/harness/execution/worker_bridge.py` 绑定回合模型，核对确认前后的任务规格及执行资格。
- `backend/shared/case_model_binding.py` 计算不含密钥的路由指纹。`backend/api/app/routers/tasks.py` 与 `backend/api/app/routers/reports.py` 过滤内部快照字段。
- `backend/shared/casegen.py` 规划条数与策略，检查实际需求的 P0、闭区间、并列状态与免填例外，保留不同业务分支。
- `backend/shared/case_preview.py` 和 `backend/worker/app/testcase.py` 处理并发顺序、截断、候选过滤、执行校验和部分草稿提示。
- `backend/shared/case_compare_workbench.py` 将共用提示版本标记为 `case-compare-evidence-v2`，保留历史版本。 `frontend/src/api/types.ts` 补充候选丢弃原因类型。
- `frontend/src/agent/loop/taskPresentation.ts` 与 `frontend/src/components/agent/loop/ToolInteraction.vue` 展示模型、条数上限、文本长度、裁剪及确认结果。
- `backend/api/tests/test_{loop_wiring,task_schema,case_batch_reliability}.py`、`backend/worker/tests/test_testcase.py`、`frontend/tests/agentLoop.test.mjs` 和 `frontend/tests/e2e/agentLoop.spec.ts` 覆盖授权、确认、批次、质量和回读。

## V2.106 三端角色完整契约（2026-12-17）

### 角色与权限

- `role` 输入只接受 `member` / `owner` / `admin`；响应遇到历史/未知值安全归一为 `unknown`，授权 fail-closed。
- 角色层级与资源判定统一由 `backend/shared/authz.py`（API/Worker 共用）和 `backend/api/app/permissions.py` 提供；路由、Agent 工具、Worker 不得自行复制角色字面量。
- 角色拒绝统一为 403 `DENIED`，可选 `details: {scope:"role", required_role:"admin|owner|member"}`；前端只对 `scope=role` 的拒绝刷新 `/api/auth/me`。
- 私有会话、工作区、记忆、附件仅属主可见，Admin 不获得例外；私有会话轨迹同样不可由 Admin 读取，team 会话按成员可见性读取。
- 个人模型（Q-T）：Admin 可读他人个人模型元数据（名称/模型/归属/状态），但不可读取 Key、使用、探活、编辑或删除；平台模型可由所有已知角色使用，仅 Admin 可维护（内置档不可在页面改删）。

### 账号与角色管理

- `POST /api/users` 可选 `role`；Admin 可创建任意角色，Owner 仅可创建 `member`。
- `PUT /api/users/{id}/role` 仅 Admin；不可改自己，不可降级最后一名活跃 Admin；同角色幂等；变更递增 `auth_version`、撤销在线连接、写 `role_change` 审计并发送 `role_changed` 通知。
- Owner 可对 `member` 改资料、启停、重置密码；对 `owner`/`admin` 返回 403 `DENIED`。重置他人密码始终要求请求者本人 `current_password`。
- 目录与创建、更新资料、启停的 `UserOut` 回执按同一规则裁剪。Admin 和本人可见实际值，Owner 查看他人时保留 `email`、`last_login_at`，`last_login_ip` 为 null。普通成员查看他人时三项均为 null，保留键名。
- 更新资料、启停、重置密码及调整角色按 ID 顺序锁定操作者和目标，锁内重读账号。旧会话失效时返回 401 `UNAUTHORIZED`，目标已不在管理范围时返回 403 `DENIED`。
- 引导账号仅在系统无活跃 Admin 时恢复为 Admin，写 `bootstrap_admin_restore` 审计、递增 `auth_version` 并撤销旧连接。

### 用例、评审与版本

- `CaseSetOut`/`CaseSetDetailOut` 返回 `created_by`、`created_by_name`、`access{can_edit,can_confirm,can_cancel,can_delete}`；`GET /api/case-sets` 支持 `status`、`created_by`、`review_state`、`q`。
- User 只可编辑/废弃/软删本人未入库未过期草稿并对其发起评审；Owner/Admin 可编辑任意可编辑草稿。确认入库仅 Owner/Admin；已入库集合仅 Owner/Admin 可软删，无“废弃已入库”状态迁移。
- 集合的创建、更新、确认及废弃回执按提交后的实际状态返回 `created_by_name` 和 `access`，计算规则与列表、详情相同。
- 人工评审的 `assignee_id` 可空。`off`、`audit` 省略或传 null 时沿用指派给发起人的旧行为。`enforce` 下留空进入未指派队列，不得自指派或自审，决策者须为被指派成员或 Owner/Admin。未解决 `changes_requested` 仅原评审人或 Owner/Admin 可撤回。
- 新增 `POST /api/case-sets/{set_id}/review-requests/{request_id}/reassign`（body `{assignee_id, expected_revision}`）：发起人可改派本人 pending，Owner/Admin 可改派任意 pending；新负责人须为活跃成员且不得是请求发起人；已结束/正文变更返回 409，写 `case_review_reassign` 审计，关闭旧提醒并通知新负责人。
- `CaseReviewRequestOut` 含 `decided_by`。评审结束时将原 `review_requested` 或全部对应的 `review_unassigned` 通知更新为 `review_decided`。撤回、编辑失效、废弃、删除、到期或改派时改为 `review_closed`，保留各自已读时间。改派以审计事件 ID 去重，相同指派重复提交不产生新事件，来回改派的每次实际变更均通知当前负责人。

### 业务资产与治理

- 需求基线：User 可创建本人草稿并校对本人条目的 draft 基线；Owner/Admin 可校对任意草稿；确认与派生版本仅 Owner/Admin；用例集绑定/人工关联按草稿编辑权（仅 `generated`、未过期、本人或 Owner/Admin）。
- 知识库：全员读；库/文档/金标 QA/外部上下文写入仅 Owner/Admin。
- 数据集：全员读；CRUD、上传、行编辑、AI 补全、目录树、未审核 staging 读取与导入创建/重试仅 Owner/Admin；拒绝/发布导入须非导入发起人的 Owner/Admin。
- 数据集目录：`GET /api/dataset-catalog?view=manage` 返回治理工作台数据（User 仅本人提报来源，Owner/Admin 全部；含 release manifest 与 `created_at`，不返回凭据）；默认 `view=public` 契约不变。User 可登记本人来源、维护本人草稿 release 并提交复核；Owner/Admin 可维护任意草稿；批准/解除封禁须非提报人（解除还需非封禁人），紧急封禁任一活跃成员可用。
- 用例资产：全员读；标签保存与历史回填仅 Owner/Admin。
- 任务取消限创建者或 Owner/Admin，重跑仍仅创建者。详情、首次取消与终态重复取消仅向创建者或可见来源会话者返回 `case_source.text`，其他成员仅见 `text_chars` 及原有元数据。生成期间账号停用或缺失时 Worker 最终持锁复核，任务以 `NOT_FOUND` 失败，不写草稿，用户行缺失时不写通知。
- 用量：`GET /api/usage/summary` 返回 `scope`（`self/team/all/none`）并按角色裁剪 `recent` 等；Admin 亦不获得他人私有会话标题；`recent` 每个会话只保留最新一次调用。
- 调度：读 Owner/Admin、写 Admin；MCP 四个只读接口 Admin；均受灰度开关控制（始终强制的账号/角色/个人域/审计规则除外）。
- MCP `GET /api/mcp/health-check`：每用户 60 秒内最多 5 次、进程内单飞；超限 429 `RATE_LIMITED`；实际执行写 `mcp_health_check` 安全审计（不含工具参数/上游正文），审计失败不阻断响应。

### 审计、通知与灰度

- `actor_role` 写入角色变更、账号写、确认/废弃/软删、评审决策/撤回/改派、需求基线写/确认/派生/绑定/关联、知识库/数据集/目录/导入写、调度写、MCP 配置/健康检查、资产标签/回填等敏感审计；旧记录缺失按 `unknown` 展示，不修改原始事实。
- Owner 审计独立端点：`GET /api/owner/audit-logs`、`GET /api/owner/audit-actions`（仅 Owner/Admin）。动作白名单覆盖 `case_set_*`、`case_review_*`、`case_asset_*`、`requirement_*`、`kb_*`、`gold_qa_*`、`dataset_*`、`user_*`、`role_change`、`login/login_failed`；排除平台配置、Skill/提示词、RAG、MCP、工作区守卫、引导账号恢复与 `role_guard_would_deny`。响应不含 IP，`detail` 仅投影白名单结构化字段，不返回原因正文/提示词/凭据。
- 站内通知新增：`role_changed`、`pending_case_confirm`（优先活跃 Owner，无 Owner 回退 Admin）、`review_unassigned`（同上）、`case_set_confirmed`、`case_set_cancelled`、`case_set_deleted`（通知创建人，本人操作不重复）。去重键固定，通知不含正文/提示词/凭据；写入失败不阻断主流程。
- `ROLE_ENFORCEMENT_MODE`：`off` 不拦截不记录；`audit` 放行并写 `role_guard_would_deny`；`enforce` 拒绝并聚合计数；未知值按 `enforce`。`/api/auth/me` 与登录响应返回归一后的 `role_enforcement_mode`。
- `role_guard_would_deny`：`target_type=route`、`target_id=route_template`，detail 固定为 `actor_id`、`actor_role`、`method`、`route_template`、`resource_type`、可选 `resource_id`、`required_role`、`mode="audit"`、`ts`；不记录 IP、查询串、请求体、正文或凭据。`/api/admin/audit-actions` 默认不列出该隐藏动作（`include_hidden=true` 可查）。
- 新增 `GET /api/admin/role-enforcement`（Admin）：返回当前模式、audit would-deny 汇总（最多扫描 10,000 条并标 `truncated`）与 enforce 聚合计数（最近 2,000 组）。`role_denial_counters` 按 UTC 日、实际角色、方法、路由模板、所需角色聚合，拒绝写入失败不影响 403。
- 迁移 `7f3c4d9e2a11`（接 `e596cd73d8ce`）：新增 `role_denial_counters`；为 `case_sets(created_by,status)`、`case_sets(status,updated_at)`、`case_review_requests(assignee_id,status)`、`case_review_requests(created_by,status)` 加索引；为 `tasks`、`case_ai_jobs`、`dataset_imports` 增加非空 `required_capability` 快照（旧数据回填为 `account:active`，`case_ai_jobs.kind=review` 回填为 `case_set:review`，导入为 `dataset:import`）。
- Worker 消费前及最终写前复查：停用/删除账号为 `NOT_FOUND`；能力码快照不符或权限不足为 `DENIED`（评审任务写前仍校验当前可编辑草稿与期限，到期为 `TIMEOUT`）；未知能力码拒绝执行。

### 前端路由与灰度行为

- 登录落地：Admin → `/admin`，Owner → `/owner`，User → `/agent`，未知 → `/forbidden`；`returnTo` 仅允许白名单且当前角色可达的站内路径。
- 新增 `/owner/audit`（Owner/Admin 只读审计子集）与 `/datasets/catalog`（三端目录治理工作台，按服务端角色与归属门控）；导航与路由权限同源。
- `off`/`audit` 保持旧业务交互便于采集影响面；`enforce` 按服务端 `access`/角色隐藏或禁用写入入口。收到 `details.scope=role` 的 403 时单飞刷新 `/api/auth/me`，角色或模式变化才清数据并按新角色首页跳转。
- 测试与验证：新增/更新 API `test_role_governance.py`、`test_case_review_authorization.py`、`test_dataset_catalog.py`、`test_mcp_router.py`、`test_profile_access.py`；Worker `test_disabled_account_jobs.py`、`test_dataset_import.py`、`test_case_ai_quality.py`；前端 `DatasetCatalog.vue`、`AdminAudit.vue`、`OwnerOverview.vue` 与导航契约测试。

## V2.107 三端角色评审修订（2026-12-17）

- **管理概览**：`GET /api/admin/overview` 的 `users` 新增 `by_role`，固定包含 `admin/owner/member/unknown` 四个桶，每桶 `{enabled, disabled}`；`enabled` 表示未停用账号，不表示近 7 天活跃。历史/未知角色归入 `unknown`，四桶之和等于 `users.total`。
- **个人模型元数据**：`ProfileOut` 增加 `can_use` 与 `can_check`。Admin 查看他人个人模型时 `can_use=false`、`can_check=false`、`can_manage=false`，`base_url` 为空串、`has_api_key=false`，不回传连接配置、嵌入选型配置或凭据状态；属主仍可正常使用/探活/改删。Agent 回合解析在读取模型环境配置前先按 `actor_id` 复核归属，Admin 不能通过选择他人个人模型触发凭据读取。
- **Owner 成员审计隔离**：`GET /api/users/{user_id}/audit-logs` 对 Owner 与 `/api/owner/audit-logs` 共用动作白名单；Owner 仍仅可读取 `member` 目标，目标 `owner/admin` 返回 403 `DENIED`，Admin 仍可查看全部。两入口都不返回 IP 或敏感 detail。
- **待确认任务取消联动**：创建者或 Owner/Admin 取消 `awaiting_case_confirm` 任务时，在同一事务内关闭待审评审、将关联草稿置 `cancelled`、写 `case_set_cancel`（detail 含 `source=task_cancel`、`actor_role`）与 `task_cancel` 审计，并向草稿创建人发送 `case_set_cancelled` 通知（创建人本人操作不重复通知）。`GET /api/case-sets/generation-records` 的 `can_cancel` 对 Owner/Admin 放开，`can_retry` 仍只对创建者本人。
- **Worker 最终复查**：页面 AI `generate/compare` 在最终成功事务持作业锁并复查账号/角色；`dataset_import` 在最终写 staging 前持作业锁并复查账号、`dataset:import` 能力码及 Owner/Admin 角色，停用/删除为 `NOT_FOUND`，降级/权限不足为 `DENIED`，不写入 staging。
- **目录工作台**：`/datasets/catalog` 使用受控解析器 ID `jsonl-qa-v1` / `csv-qa-v1`；Owner/Admin 可从已批准 release 通过既有 `POST /api/dataset-imports` 创建导入、查询详情、重试、拒绝及加载 staging 行后调用 `POST /api/datasets/{dataset_id}/publish-import`。拒绝/发布仍由服务端校验非导入发起人。
- **验证补充**：新增/更新 API `test_admin_overview.py`、`test_users_validation.py`、`test_generation_records.py`、`test_role_governance.py`、`test_bootstrap_admin.py`、`test_platform_model.py`、`test_profile_access.py`；Worker `test_disabled_account_jobs.py`、`test_dataset_import.py`；前端 `rolePortal.spec.ts`、`adminConsole.spec.ts`。

## V2.108 修改代码文件与作用清单（2026-12-18）

- `backend/api/app/routers/tasks.py`、`users.py`、`cases.py` 统一任务、用户和集合回执，账号写入前持锁复核权限。
- `backend/api/app/routers/requirements.py` 在锁内检查草稿状态和期限，先于权限灰度与关联变更。
- `backend/api/app/routers/case_reviews.py`、`backend/shared/case_review_terminal.py` 统一个人与队列提醒的关闭操作，按审计事件区分重复改派。
- `backend/api/app/routers/dataset_catalog.py` 检查导入执行资格、串行化恢复和重试、保留旧作业历史。`routers/_common.py` 将旧作业 ID 纳入负责人审计白名单。
- `backend/worker/app/testcase.py` 在最终提交前重新读取并锁定账号，使用任务 ID 和 Worker ID 写失败终态。

## V2.109 试点服务端反馈与运行版本（2026-12-19）

### 试点反馈

- `GET /api/pilot/feedback/mine`：所有已登录角色读取本人唯一一份反馈；未提交返回 `null`。同一成员重复 `POST /api/pilot/feedback` 原子更新原行，不产生多行。
- `POST /api/pilot/feedback`：`overall_rating` 为 1–5 整数，`completed_without_help`、`would_recommend`、`allow_follow_up` 为布尔值，`minutes_spent` 为 1–480 整数，`most_valuable` 仅接受 `generation/review/traceability/export/setup/other`，`pain_point` 去首尾空白后最多 2000 字符，`case_set_id` 可空但必须是未删除的现存集合。审计 `pilot_feedback_submit` 只记录结构化字段，不复制痛点正文。
- `GET /api/pilot/feedback/summary`：仅 Admin 可读；返回总份数、平均评分、独立完成率、推荐率、平均耗时、六桶价值分布和最近 20 条反馈。无有效分母时比率返回 `null`。
- 迁移 `c8f4a7e2b901` 接 `7f3c4d9e2a11`：仅新增 `pilot_feedback` 单表与成员唯一索引，不改既有业务表。

### 健康版本与旧 WS 关闭码

- `GET /api/health`：`commit` 表示当前部署目标提交，`image_commit` 表示实际容器镜像构建提交，`build_time` 仍属于镜像构建时间。服务未变化而复用镜像时，`commit` 随部署目标更新，`image_commit` 保留原构建提交。
- 旧 `/ws/agent`：短票和成员校验通过后，如果缺少历史 `session_id`，或指定会话已经是 `agent_loop_v2`，服务端先完成握手再以 4400 关闭，使浏览器能读取文档约定的业务关闭码；不创建会话、不回放事件、不启动模型。

### V2.113 模型接入增强

#### 自定义请求头

- `ProfileCreate` / `ProfileUpdate` 新增可选 `custom_headers: {name: value}`；最多 32 项、名称最长 128、值最长 4096，拒绝 `Host`、`Content-Length`、`Transfer-Encoding`、`Connection`、`Upgrade`、`Proxy-Authorization` 等跳转/框架头及控制字符。非法输入返回 400 `VALIDATION`。
- 值只写不回显；`ProfileOut` 仅含 `custom_header_names`（排序后的名称）。无权限查看他人个人模型时返回空数组且不读取环境文件。
- `POST /api/profiles/fetch-models` / `/models` 新增可选 `custom_headers`；省略且同源复用 `profile_id` 时使用已保存头，跨源覆盖 `base_url` 不复用已保存头。`GET /api/profiles/{id}/models` 使用该协议档已保存头。
- 值写入受控环境文件的 `AI_PROFILE_<id>_CUSTOM_HEADERS_JSON`，与 API Key 同级权限；更新时 `custom_headers` 省略保留、显式 `{}` 或 `null` 清除，并失效思考探测结果。API 与 Worker 的 Chat/Responses/Messages 调用、目录探测、探活与思考/工具探测统一携带；检查点只通过运行时 `credentials` 注入，不落 State。

#### 模型能力与公共目录

- `backend/shared/model_capabilities.py`：精确型号的上下文、输出上限、思考档位、模态与用途登记表；未知型号不按前缀猜测，仍是 `None` 或交给真实探测。
- `POST /api/profiles/model-metadata`（登录可读）：请求 `{protocol, base_url, models}`，`models` 最多 200 个；响应 `{items: {模型ID: 元数据}, pricing_available, synced_at}`。元数据含已知的 `display_name/kind/context_window/max_output_tokens/reasoning/reasoning_levels/default_reasoning_level/input_modalities/output_modalities/supports_tool_call/supports_parallel_tool_calls` 与 `source: capability_registry|models.dev`；同端点命中 models.dev 时额外含 `cost{input,output,cache_read?,cache_write?}`（USD/百万 token）。
- models.dev 由服务端从固定地址 `https://models.dev/api.json` 拉取并进程内缓存 6 小时，失败 5 分钟内不重试且保留旧快照；不接收用户 URL、不携带用户凭据。目录不可用时接口仍返回登记表条目并 `pricing_available=false`。

#### 费用与额度

- `POST /api/usage/pricing/sync`（登录可用）：强制刷新 models.dev 公共目录，响应 `{ok, provider_count, model_count, synced_at}`；失败返回 `UPSTREAM`，不返回上游正文。
- `GET /api/usage/summary` 新增 `estimated_cost_usd`（无任何已定价 token 时为 `null`）、`priced_tokens`、`unpriced_tokens`、`pricing_source`、`pricing_synced_at`；`by_model[]` 新增 `estimated_cost_usd`。仅当该用量行的 `profile_id` 对应协议档端点与 models.dev 条目匹配且有公开单价时计算，`summary` 只读取已缓存目录，不因查询触发外网；不回落到原厂或其它网关价格，不冒充实际账单。
- `POST /api/profiles/{id}/quota`：权限同探活。仅对已核对第一方地址发起固定只读 GET：`api.deepseek.com` 返回 `{kind:"balance", balances:[{currency,total,granted?,topped_up?}], is_available}`；`api.kimi.com` / `api.kimi.ai` 且路径含 `coding` 返回 `{kind:"coding_plan", tiers:[{name,utilization_percent,resets_at}]}`。其它供应商返回 `{supported:false, ok:false, message, console_url?}` 且不发起网络。上游错误仅返回安全分类/状态码，不返回上游原文或凭据。

#### 前端供应商预设目录

- `frontend/src/utils/ccProviderPresets.ts` 由 cc-switch（MIT）顶层供应商预设归一化生成 176 个唯一预设；160 个具备可用协议入口，其余 OAuth/原生协议/自定义网关模板标记 `unsupported_reason` 并禁用选择。推广查询参数不导入。

### 修改代码文件与作用清单

- `backend/shared/models.py`、`backend/api/app/models.py`、新增迁移：`PilotFeedback` 单一模型与 `pilot_feedback` 表。
- `backend/api/app/routers/pilot.py`、`schemas/pilot.py`、`main.py`：反馈读写、管理员聚合、路由注册与健康版本字段。
- `backend/api/app/agent/ws_connection.py`：旧 WS 在安全校验通过后先握手再返回 4400。
- `docker-compose.yml`、`deploy/tests/test_compose_consistency.py`：API 运行环境注入 `DEPLOY_COMMIT`。
- `frontend/src/components/pilot/PilotFeedback.vue`、`api/{http,types}.ts`、`utils/pilot.ts`：账号反馈保存、回填、管理员聚合和本地报告兼容。
- `backend/api/tests/test_pilot_feedback.py`、`test_health.py`、`test_loop_rollout.py`、`frontend/tests/pilot.test.mjs`、`frontend/tests/e2e/pilot.spec.ts`、`pilotResilience.spec.ts`：覆盖上述回归。
