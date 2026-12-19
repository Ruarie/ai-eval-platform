# AI 测试与评估平台 — 设计规范

> ⚠️ **视觉基线提示（2026-12-19）**：V1.42 起根目录 `DESIGN.md` 与 `frontend/src/styles/tokens.css` 升级为“光学测试台”：浅色采用冷银底板、四色光学弥散与液态玻璃，深色采用深钛黑与香槟钛金；登录、智能体空态、概览 Bento 与工作台目录树已按该体系落地。16px 正文、17px 对话、AA 对比度、键盘焦点、手机零溢出和减少动态效果等既有门禁不变。

| 项目 | 内容 |
| --- | --- |
| 文档版本 | V1.43 |
| 对应 PRD | V1.113（唯一产品权威） |
| 对应开发计划 | V1.5 |
| 撰写日期 | 2026-08-17 |
| 审查日期 | 2026-12-19 |
| 本轮修订 | 在 V1.42 光学测试台上补充普通对话草稿保护、首发归属、超限校验和回执恢复。详见文末 V1.43。 |

## V1.40 三端角色页面与门控（2026-12-17）

- 角色落地：Admin `/admin`、Owner `/owner`、User `/agent`、未知 `/forbidden`；团队管理导航含 `/owner`、`/owner/members`、`/owner/audit`、`/dispatch`，仅 Owner/Admin 可见；Admin 另见平台管理。
- `/owner` 展示团队概览、待决策评审和待确认入库队列；`/owner/members` 仅对 `member` 展示写入口；`/owner/audit` 参数化复用审计视图，隐藏来源 IP 列，不调用 `/api/admin/*`。
- `/datasets/catalog` 为三端目录治理页：User 可登记来源、创建/编辑本人草稿 release 并提交复核；Owner/Admin 可批准或解除封禁；紧急封禁入口对活跃成员开放。
- 评审工作台新增“改派负责人”；`off/audit` 保持旧业务按钮可用，`enforce` 以来服务端 `access`/角色能力位为准；角色类 403 仅触发一次身份刷新。
| 既往修订 | 2026-12-19 光学测试台与 V3.3 液态玻璃材质落地，详见 V1.42 和 [前端设计](../DESIGN.md)。2026-12-18：评审负责人留空提示与导入失败恢复说明，见 V1.41。2026-12-17：分档导航、登录和智能体、用例与数据集共用操作区，见 V1.38。 |
| 图片预览修订 | 2026-09-14：生成图片与图片附件复用工作区图片查看器；支持 1%–500% 缩放、滚轮、拖动、原始像素 1:1、按容器适配及旋转，关闭后重开自动适配。 |
| 最近修订 | 2026-08-30：协议档新增 xAI Grok 快捷配置、供应商自动归类与本地内联图标；2026-08-26：ToolCard 在 ToolCall 后立即显示执行加载态，ToolResult 的安全投影按帧渐显，并加入卡片弹出与展开动画；动效遵从系统减少动态效果设置。2026-08-26：ToolCard 原生工具收起态统一显示 ToolCall，不回显文件路径、命令和写入内容；展开区继续展示详细参数与行号内容；2026-08-26：ToolCard 原生工具改用英文工具名，展开区统一使用 ToolCall/输出分区，文件、命令和代码/文档结果使用行号展示；2026-08-23：Agent 对话助手消息增加供应商 Logo、模型名、协议档名和时间；2026-08-23：Agent 输入框模型选择器增加供应商 Logo；2026-08-23：协议档供应商卡片改用本地品牌标识并补充 Gemini 归类；2026-08-23：对齐 LangGraph 单轮 Agent、WS 基础事件和 Harness 冻结边界；2026-08-21：协议档增加 Embedding / Reranker 独立 URL、模型 ID、Key 配置，仍按 profile 环境文件隔离持久化 |
| 技术栈（PRD） | Vue3 + Naive UI、Python FastAPI、PostgreSQL、WebSocket、Docker Compose、go-stress-testing |
| 适用范围 | V1.0 前端 `frontend/` |

---

## 0. 文档地位（先读）

| 层级 | 文档 | 管什么 | 不管什么 |
| --- | --- | --- | --- |
| **L0 产品** | `AI测试与评估平台-PRD.md` V1.8 | 范围、模块、角色、状态机、确认卡字段、WS 事件、MCP 工具、REST、路由表、验收 | 像素、配色、动画曲线 |
| **L1 视觉参考** | `VUE-PROTOTYPE-DESIGN.md`、`DESIGN-SPEC.md`、`AGENT-TOOL-DESIGN.md` | 薄荷绿毛玻璃、深空蓝暗色、对话气泡/思考卡/工具卡形态、侧栏骨架、令牌与动画节奏 | 不得引入其产品能力 |
| **L2 本文** | 本设计规范 | 把 L0 的页面画成 L1 的样子；Naive 主题；确认卡与表单同一套字段 | 不得扩范围、不得改字段名 |

**冲突裁决**

1. 和 PRD 不一致 → **改本文，不改 PRD**。要改范围先改 PRD。  
2. 视觉参考与 PRD 功能冲突 → **丢掉参考文档里的功能，只留观感**。  
3. Naive UI 默认皮肤与令牌冲突 → **覆盖 Naive 主题，令牌优先**。

### 0.1 视觉参考允许带走的

- 明暗 `data-theme`、薄荷绿与深空蓝，浅色和深色分别配对背景与文字。
- 桌面导航 224px，折叠为 72px。主区 18px 圆角，窄屏去外边距。
- `/agent` 对话与输入区域默认最大 900px，支持手动调宽并适配容器。
- 使用系统字阶、等宽数字、焦点环和有明暗配对的主按钮。
- 工具卡「输入 / 输出 / 结果」折叠形态（用来展示本产品的 `tool_call` / `tool_result`）

### 0.2 视觉参考禁止带进本项目的（PRD 4.2 / 非本产品）

| 参考文档里的东西 | 原因 |
| --- | --- |
| Ask / Plan / Bypass、改系统提示词、记忆面板 | PRD：固定人设；无改系统提示词页 |
| 外部 MCP、read/write/bash/web_search 工具集、SSE、socket.io 事件名 | PRD：仅内部 MCP；WS + `ws_ticket` |
| 冒烟 / 接口 / UI / 移动 / 兼容等胶囊与模块色 | 本产品模块是 Agent / Benchmark / RAG + 共享压测 |
| 多项目选择器、ForgeModal 五面板当产品功能 | V1 单团队；协议档在 `/admin/profiles` |
| 旧仓路由 `/targets` `/recordings` `/execute` 等 | 不是 PRD 5.8 |

---

## 1. 产品结构（摘自 PRD，UI 必须长这样）

当前以 PRD V1.76 为准：用例生成与人工草稿审核为主线，生成记录嵌入 `/cases`，`/tasks` 仅兼容旧链接。下述评测模块与全员同权壳层为历史设计；停用任务只读保留，不恢复其新建入口，当前管理端与个人 AI 作业权限不能据历史描述扩大。

面向单一团队。主入口 **WebSocket Agent**，表单为辅。三个模块 + 共享压测：

| 模块 | 职责 | 对应页面 |
| --- | --- | --- |
| A. Agent | 会话、拆解、确认卡、进度；**不执行长任务** | `/agent` |
| B. Benchmark | 自定义文本集、三协议、规则分 / Judge、对比与基线 | `/datasets` + 确认卡/`POST /api/tasks` + `/reports/:id` |
| C. RAG | 内置 LightRAG 或外部 OpenAI Chat RAG | `/kb` + 同上 |
| 共享压测 | 质量 `succeeded` 后压同一推理 / query | 任务页 + Agent 进度区；配置在 `/admin/stress` |

Compose：`web` `api` `worker` `postgres` `lightrag` `stress`。

V1 **不允许**一个任务同时跑 Benchmark 和 RAG。要两份报告就下两单。

---

## 2. 角色与壳层权限（对齐 PRD 2.1 单一角色「成员」· 全员同权）

平台采用**单一角色「成员」（全员同权）**架构：

| 壳层能力 | 权限规范与交互反馈 |
| --- | --- |
| 登录、查看各类型评测报告、访问 7 天免登录分享链接 | 允许 |
| Agent 对话、创建/执行评测任务、取消与重新发起任务 | 允许；创建与取消均写操作审计 |
| 数据集/用例/知识库管理（文件树组织、自定义列、单元格即点即改、AI 合成与补全） | 允许；重要变更记录版本快照 |
| 协议档维护、连通性检查、压测治理白名单与预算配置 | 允许；敏感参数变更写审计 |
| 成员开户、停用账号、重置密码 | 允许；强制系统级保护：不可停用系统中最后一名正常账号 |

侧栏全量渲染所有工作台与治理入口。登录：HttpOnly Cookie 12h 可续；密码 ≥8 位含字母和数字；首次登录必须改密。WebSocket 只用 5 分钟短票，见 §6。

---

## 3. 信息架构（PRD 5.8，路由不得增减）

技术栈：**Vue3 + Naive UI**。全站在 `n-config-provider` 下；对话流没有 Naive 控件的部分用自定义组件，**确认卡字段必须用 Naive 表单控件**，以便和 `POST /api/tasks` 双入口同一套（F-AGT-07）。

| 路由 | 页（PRD 原文） | 角色 | 侧栏是否出现 |
| --- | --- | --- | --- |
| `/login` | 登录 | 全员 | 否 |
| `/agent` | 会话列表 + 对话 + 确认卡 + 进度 | 管理 / 工程师 | 是，名「智能体」 |
| `/tasks` | 兼容旧链接，跳转 `/cases?view=records`；任务 ID 映射为 `record_task_id` | 成员 | 否，不保留独立页 |
| `/reports/:id` | 历史报告与对比 | 全员 | 否（从生成记录的只读历史、报告列表或 `report` 事件进入） |
| `/datasets` | 集 | 管理 / 工程师 | 是 |
| `/cases` | 用例工作台与内嵌生成记录 | 成员 | 是，名「用例」；记录不是第二个导航入口 |
| `/kb` | 知识库与黄金 QA | 管理 / 工程师 | 是 |
| `/admin/profiles` | 协议档 / Key / Agent / 裁判 | 管理员 | 是 |
| `/admin/stress` | 白名单、单价、并发、预算默认 | 管理员 | 是 |
| `/admin/users` | 开户 | 管理员 | 是 |

无独立「改系统提示词」页。  
历史报告继续从已有报告入口、生成记录的「历史任务（只读）」和 Agent 的 `report` 事件打开，不因任务页收敛而删除报告或新建评测。分享 7 天链接可未登录只读打开 `/reports/:id?share=`。

登录后落地仍为 `/agent`；旧 `/tasks` 落地链接通过兼容路由进入用例页生成记录。

侧栏分组建议（仅导航分组，不是产品模块）：

```
工作台
  智能体      /agent
  用例        /cases
    生成记录（用例页内侧面板）
资产与历史
  历史数据集  /datasets
  知识库      /kb
管理
  协议档      /admin/profiles
  账号        /admin/users
```

---

## 4. 任务状态机（PRD 3.3，全站同一套徽章）

```
queued → running → succeeded
                 → failed
                 → cancelled
                 → awaiting_case_confirm → succeeded（确认入库）
                                         → cancelled（拒绝或 72h）
```

| 状态 | 含义 | 谁能改 | 徽章 |
| --- | --- | --- | --- |
| `queued` | 等待 worker | 创建者/管理员可取消 | 灰 |
| `running` | worker 或 stress 占用 | 同上。评测：当前样本结束后停。压测：**立即停** | 靛蓝 + 转圈 |
| `awaiting_case_confirm` | 用例已生成未确认 | 创建者确认 → succeeded；取消或 72h → cancelled | 琥珀 |
| `succeeded` / `failed` / `cancelled` | 终态 | 可「复制为新任务」（重跑=新任务拷配置） | 绿 / 红 / 灰 |

压测子任务 `parent_task_id` 指向质量任务。质量成功且 `with_stress=true` 时 **自动入队**，不弹第二张确认卡。`prod` 除外：未会签则质量报告保留、压测保持 `queued` 并通知（M4）。

会话内同时最多 1 个 `queued` / `running` / `awaiting_case_confirm`（**含压测子任务**）。父任务 succeeded 后子任务占槽。平台 `max_running_tasks` 默认 3，超限新任务保持 queued。

`kind` 仅四选一：`benchmark` / `rag` / `testcase` / `stress`。

---

## 5. 页面设计（按 PRD 功能编号）

视觉：工作台用 Naive 表格/表单/卡片，外层 AppShell 用参考文档的侧栏+悬浮主区。页内不要第二套 H1（标题在顶栏）。

### 5.1 `/login`（F-CM-03）

居中登录卡。产品全称「AI 测试与评估平台」。用户名 + 密码。失败不区分「用户不存在 / 密码错误」。引导管理员强制改密。Cookie 会话，前端不把长期 token 写入 `localStorage`。

### 5.2 `/agent`（F-AGT-01～06、09）

PRD 规定本页四块：**会话列表 + 对话 + 确认卡 + 进度**。布局可参考原型「左会话 / 右对话」，不是再造 TestPilot 工坊产品。

```
┌─────────────┬──────────────────────────────────┐
│ 会话列表     │ 对话流（thought / tool_* / 气泡） │
│             │ 确认卡（confirm → confirm_ack）   │
│             │ 进度区（progress；压测为曲线）     │
│             │ 输入：文本 + 附件                  │
└─────────────┴──────────────────────────────────┘
```

**会话列表**：每用户可多开；当前会话若已有非终态长任务，列表项显示状态徽章。点击切换 `session_id`。

**对话**：

- Agent 人设固定为资深评测工程师：先澄清再下单；不绕过白名单与会签；不执行用户要求的任意代码（F-AGT-05）。  
- 管理员指定 **一个** Agent 后端协议档（F-AGT-06）。输入栏只读展示该模型名，**无**用户切模型、无思考强度、无 Ask/Plan/Bypass。  
- 上下文最近 20 条，超出丢最旧；系统提示词始终保留（无 UI 可改）。  
- 短工具同步调用，长任务只通过确认卡 → `task.create`。工具卡标题用中文（见 §6.2），不要把 MCP 函数名直接给用户。

**确认卡**：见 §6，未确认不入队。

**进度**：`progress` 的 `done/total`、`percent?`、`message`。长任务同时在进度区可见。压测（M4）在此展示 QPS/RT/错误率曲线（F-ST-03）。取消按钮文案：评测「当前样本结束后停止」；压测「立即停止发压」。

**附件**（PRD 5.1.3）：先 `POST /api/files` 得 `file_id`，再放进 `user_message.attachments[]`。单文件 ≤20MB；类型仅 PRD/OpenAPI/Excel/JSONL/CSV/PDF/MD/TXT/HTML。

**快捷提示**（可选，非 PRD 功能）：输入区上方最多 4 个芯片，文案只能对应本产品 `kind`——「生成用例」「基准评测」「RAG 评测」「先评后压」。点击只预填一句话，仍须走澄清 + 确认卡。禁止冒烟/接口/UI 等旧胶囊。

**解读**（F-AGT-08，P1/M4）：仅当已有 `report_id`（从报告页「在对话中解读」带来）时，Agent 调评测 Skill，不重跑。

### 5.3 `/tasks`（F-CM-01）

任务表。筛状态、kind。列：id、kind、状态、进度、关联集/KB、创建者、时间。行操作：详情（`task_events` 时间线）、取消（权限按 2.1）、复制为新任务、打开 `/reports/:id`。只读无写操作。压测行显示 `parent_task_id`；running 时可看 QPS（M4）。

### 5.4 `/reports/:id`（F-CM-02，M2 起）

对比：profile + dataset/kb 版本 + 时间。1–5 个协议档并排。导出 Markdown。分享 7 天。KPI 用等宽数字。

- Benchmark：主指标 exact/contain/regex/rouge_l/bleu（每集一种，默认 contain）；失败率；失败样本表。基线：管理员冻结某次 succeeded；同 dataset 版本 + 主指标才能对比（F-BM-07）。  
- RAG：Hit Rate@K / MRR / Recall@K（K 默认 5，可配 1–20）；答案 contain；无 id 样本不进 Hit 分母，页脚必须写明。退化 ≥5pp 报告内标红（F-RAG-06，M3 不发通知）。  
- Judge（F-BM-08，P1/M3）：1–5 分 + 理由；裁判档 = 被测时警告、不拦截。  
- 压测报告（M4）：QPS、RT、错误率、TTFT/TPOT/tokens/s（模型 SSE）；未填 `sla_p99_ms` 不出「是否达标」；填了则拐点=首次 P99>SLA 或错误率≥1%。费用按父任务 usage 单价估算。

### 5.5 `/datasets`（F-BM-03/04/05）

JSONL/CSV UTF-8；列 `question,reference,context?`；覆盖上传版本 +1；≤50MB、≤2 万行。每集一种主指标，默认 contain。表单「发起评测」字段 = 确认卡 `benchmark` 段（F-AGT-07）。待补全行单独可见，**不进评分分母**。

### 5.6 `/cases`（5.4.1 / 5.4.2）

用例生成结果：状态 `generated` → 确认页。自检红字：无核心正向、缺约束反向。规模上限提示拆分，禁止灌水。确认入库 → 任务 `succeeded`；拒绝或 72h → `cancelled`。导出 `xlsx|xmind`。映射缺口进待补全。P1 的 Postman/MD 输入本周期不做。

V1.17 当前主表：模块、子模块、测试点描述、用例描述、前提条件、操作步骤、预期结果、用例分类。选择/编号是辅助固定列，操作与用户扩展列放在业务列之后；分类新选项为 HX/FHX/BJ/BL/YC，历史值保留，策略展示在筛选和详情的高级信息中。正文与输入为 16px，长正文保留换行、默认四行预览，可展开并在完整详情中阅读；横向滚动只发生在表格容器，不撑宽整个页面。资源树可收起，手机不缩小正文。编辑/只读详情按同一八字段排列，步骤每行一步，窗口正文独立纵向滚动；已入库版本无保存入口。具体 JSON 键及门禁以 API V2.80 §3.8 为准。

### 5.7 `/kb`（F-RAG-01～05）

内置 LightRAG：上传建索引，`doc_id`=UUID。查询走原生 `query`，**不伪装成 OpenAI Chat**。模式 naive/local/global/hybrid，任务内 1–4 个，默认 hybrid。外部 RAG：仅 Chat Completions。黄金 QA：`question,reference,expected_doc_ids[]?`，≤1 万条，版本 +1。表单「发起 RAG 评测」= 确认卡 `rag` 段。过程可视化（F-RAG-07）V1 不做。

### 5.8 `/admin/profiles`（F-BM-01，F-AGT-06）

协议档 CRUD：`openai_chat` / `openai_responses` / `anthropic_messages` + 主模型 base_url/模型名/Key，并可选配置 Embedding、Reranker 各自的 base_url/模型名/Key。Key **只写不回显**，三类端点的 URL、模型 ID、Key 按 profile 独立变量写入服务器受控环境文件，变更写审计。指定唯一 Agent 后端。可标裁判档。连通性检查不把 Key 打进前端日志。

### 5.9 `/admin/stress`（F-ST-05、F-CM-06、3.4）

host 白名单；默认 QPS≤500、时长≤30min；单价 /1k tokens；`max_running_tasks`（默认 3）、`max_inflight_model_calls`（默认 8）；任务默认 `max_usd`（默认 5）；`prod` 会签人。无白名单的压测不得进入 running。通知开关（企微/邮件/Webhook）M4 可放本页，默认关（F-CM-05）。

### 5.10 `/admin/users`（F-CM-03）

开户、停用、改角色、重置密码。角色仅管理员 / 工程师 / 只读。

---

## 6. 确认卡（F-AGT-04，字段以 PRD 5.1.2 为准）

未确认不入队。`confirm` 事件 payload 即确认卡 JSON；用户 `confirm_ack { ok, patch? }`。

视觉可参考原型 AskCard（760px、圆角 14px、上滑入场），**控件用 Naive**，与 `/datasets` `/kb` 抽屉同一 field schema。

### 6.1 字段（不得改名、不得增减必填语义）

| 字段 | 必填 | UI |
| --- | --- | --- |
| `kind` | 是 | 只读展示。四选一：`benchmark` / `rag` / `testcase` / `stress`（`stress` 一般不手选） |
| `profile_ids[]` | `benchmark` 必填 | 多选 1–5 个被测协议档（无 Key）。`rag` 打外部 Chat 时 1 个「RAG 服务」档 |
| `dataset_id` | `benchmark` 必填 | 下拉，含版本与行数 |
| `kb_id` + `gold_qa_id` | `rag` 必填 | 双下拉（内置或外挂都要黄金 QA） |
| `rag_mode` | `rag` 且目标为 LightRAG | 多选 1–4，默认 `["hybrid"]` |
| `run` | 评测必填 | 折叠：`sample_size` 默认 min(1000,全集)、`concurrency` 4、`timeout_s` 60、`retry` 1、`temperature` 0、`max_tokens` 1024、`system_prompt` 可选空 |
| `with_stress` | `benchmark`/`rag` 必填 | 开关，默认 false |
| `stress` | `with_stress` 时必填 | `env`, `qps`, `duration_s`, `sla_p99_ms?` |
| `case_source` | `testcase` 必填 | `file_id` 或粘贴文本 |

`prod` + 压测：卡上展示会签人；未会签不得把压测设为 running。  
本会话已有非终态任务（含压测子任务）时，确认按钮禁用并说明占槽。

标题：确认基准评测 / 确认 RAG 评测 / 确认生成用例 / 确认压测。  
主按钮「确认并开始」使用成对的主按钮背景和文字色；次按钮「取消」→ `{ ok: false }`。

校验错误留在卡内：`VALIDATION` `WHITELIST` `NEED_APPROVAL` `CONCURRENCY` `BUDGET_EXCEEDED`。

---

## 7. WebSocket（F-AGT-01/02，事件名以 PRD 5.1.3 为准）

登录后 `POST /api/auth/ws-ticket`（5 分钟）→ `GET /ws/agent?ticket=` 升级。**不用长期 JWT 进 query**。心跳 30s；重连带 `session_id` + `last_event_id` 补发。

公共头：`event`, `session_id`, `task_id?`, `event_id`（单调）, `ts`。

### 7.1 服务 → 前端

| event | payload | 渲染（观感可参考原型，事件名不可改） |
| --- | --- | --- |
| `thought` | 短文本 | 思考卡追加 |
| `tool_call` | `name`, `arguments` | 工具卡 pending |
| `tool_result` | `name`, `ok`, `data` 或 `error` | 工具卡 done |
| `confirm` | 确认卡 JSON | 确认卡，等 `confirm_ack` |
| `progress` | `percent?`, `done`, `total`, `message` | 进度区 |
| `report` | `report_id` | 报告入口 → `/reports/{id}` |
| `error` | `code`, `message`（可给用户看） | 错误条 + Toast |
| `pong` | 心跳 | 不渲染 |

### 7.2 前端 → 服务

| 消息 | 体 |
| --- | --- |
| `user_message` | `{ text, attachments[]? }` |
| `confirm_ack` | `{ ok, patch? }` |
| `cancel_task` | `{ task_id }` |

禁止使用参考文档的 `thinking` / `token` / `chat:send` / `tool_call_start` 等旧事件名。

### 7.3 短工具中文名（内部 MCP 5.5）

| name | 卡片标题 |
| --- | --- |
| `model.list` | 列出协议档 |
| `dataset.list` | 列出数据集 |
| `kb.list` | 列出知识库 |
| `task.get` | 查询任务 |
| `report.get` | 读取报告 |
| `task.create` | 创建任务 |
| `task.cancel` | 取消任务 |
| `testcase.confirm` | 确认用例入库 |

长工具 `testcase.generate` / `benchmark.run` / `rag.evaluate` / `stress.run` 由 worker（压测再下发 stress 容器）执行，前端只收 `progress` / `report` / `error`。

错误码用户文案：

| code | 文案 |
| --- | --- |
| `UNAUTHORIZED` | 没有权限做这件事 |
| `VALIDATION` | 请检查标红字段 |
| `NOT_FOUND` | 资源不存在或已删除 |
| `BUDGET_EXCEEDED` | 已达本任务预算上限 |
| `CONCURRENCY` | 平台并发已满，任务保持排队 |
| `WHITELIST` | 目标不在压测白名单 |
| `NEED_APPROVAL` | 等待会签后才能发压 |
| `UPSTREAM` | 被测接口失败，详见样本错误 |
| `TIMEOUT` | 超时 |
| `INTERNAL` | 内部错误，请重试或联系管理员 |

---

## 8. 视觉令牌（参考三文档，服务于上面的页面）

文件：`frontend/src/styles/tokens.css`。主题：`document.documentElement.setAttribute('data-theme', 'light'|'dark')`，禁止用 Vue 响应式改写 CSS 变量。

### 8.1 工作区明暗配色

| 元素 | 浅色 | 深色 |
| --- | --- | --- |
| 页面与卡片 | `#f4f8fa` / `#ffffff` | `#0c1422` / `#131f31` |
| 正文与说明 | `#152338` / `#42566c` | `#eef5ff` / `#c0cee2` |
| 链接与焦点 | `#086950` | `#62e3bf` |
| 主按钮背景与文字 | `#08755e` / `#ffffff` | `#62e3bf` / `#092d29` |

导航使用主题渐变，正文和表格使用实色底。保留内部滚动条，数字使用 `.mono` 或 `.num`。滚动进度只跟踪主内容区，首屏面板直接可见。启用减少动态效果时关闭装饰性动画。

### 8.2 模块色与状态

模块图标和徽章按用途配对使用 `--t-*` 与 `--c-*`，如 `cases`、`datasets`、`kb`、`reports`。成功、失败、需修改和只读状态均提供可见文字。焦点使用 `--focus-ring`，主操作使用 `--btn-primary-bg` 与 `--btn-primary-fg`。

### 8.3 骨架尺寸

顶栏高 56px，标题默认 20px，导航项高 44px。桌面侧栏展开 224px，折叠 72px。769–1200px 宽度下使用图标栏，临时展开时不压缩工作台。768px 及以下由顶栏按钮打开抽屉。智能体、用例、历史数据集和工作区各自管理内部滚动。

Agent 导航状态点（可选）：任务 `running` 蓝呼吸 / `succeeded` 绿 / `failed` 红 / `cancelled` 或断线 橙。语义对齐本产品任务状态，不要用原型的「生成中」冒充评测 running。

字体使用 `styles/tokens.css` 的系统回退栈：正文优先 Segoe UI / 苹方 / 微软雅黑 / Noto Sans CJK，等宽内容优先 Cascadia Mono / JetBrains Mono / Sarasa Mono SC。无需下载网络字体。文案必须是本产品名，禁止「TestPilot」。

字号唯一来源为 `styles/tokens.css`，组件与页面引用下表令牌；像素值以浏览器默认根字号 16px 为例，使用 rem 保留用户放大字体的能力。

| 令牌 | 默认字号 | 用途 |
| --- | --- | --- |
| `--font-size-xs` | 13px | 时间、版本、记录序号等次要元信息 |
| `--font-size-sm` | 14px | 辅助说明、状态、紧凑操作 |
| `--font-size-md` | 15px | 标签、小号控件、表头 |
| `--font-size-base` | 16px | 正文、导航、表格单元格、输入框 |
| `--font-size-chat` | 17px | 用户消息与智能体 Markdown 正文 |
| `--font-size-lg` | 18px | 分区标题 |
| `--font-size-xl` | 20px | 页面标题 |

移动端通过换行、内层滚动和减少间距适配，不将正文、表格或输入框降为 11–13px。低高度导航保持 44px 行高，超出时滚动，不压扁文字。图标、供应商品牌字形、图表坐标与折叠态的 `font-size: 0` 不受正文下限约束；不使用全局 `zoom`、`transform: scale()` 或强制覆盖所有元素字号。

### 8.4 Naive UI 主题

`NConfigProvider` 包住整站（含 `/agent` 里的表单）。明暗主题覆盖值与 CSS 令牌同步维护。

| Naive 键 | 令牌 |
| --- | --- |
| `primaryColor` | `--accent-ai` |
| `successColor` / `warningColor` / `errorColor` / `infoColor` | `--accent-*` |
| `textColorBase` / `2` / `3` | `--text-primary/secondary/tertiary` |
| `bodyColor` / `cardColor` | `--bg-canvas` / `--bg-card` |
| `borderColor` | `--border-default` |
| `borderRadius` | 8px（卡片 12px 单独覆盖） |
| `fontFamily` / `fontFamilyMono` | 与 `--font-body` / `--font-mono` 相同的系统回退栈 |
| `fontSize` / `fontSizeMedium` | `--font-size-base`（16px） |
| `fontSizeMini` / `fontSizeTiny` | `--font-size-sm`（14px） |
| `fontSizeSmall` | `--font-size-md`（15px） |
| `fontSizeLarge` / `fontSizeHuge` | `--font-size-lg` / `--font-size-xl`（18px / 20px） |

表头 15–16px、正文 16px；`n-data-table` 使用主题字阶，原生工作台表格同步对齐。长表在工作台内部横向滚动，行悬停仍用 `--row-hover`。明暗两套主题共用同一字号配置。不要引入 Tailwind / UnoCSS / Element Plus。

现有历史报告的 ECharts 图表在主题或容器变化时更新，缺失值与真实零值分开展示。

---

## 9. 品牌文案

| 用途 | 文案 |
| --- | --- |
| 产品全称 | AI 测试与评估平台 |
| 短名（侧栏） | AI Eval |
| 副标 | TEST & EVAL |
| Logo | 字母 **A**（不要 T） |
| 登录副文案 | 对话完成：用例（可选）→ Benchmark 和 / 或 RAG →（可选）压测 → 报告 |
| 人设 | 资深评测工程师（固定，无设置项） |

浏览器标题：`{页名} · AI 测试与评估平台`。

---

## 10. Vue 落地（目录对齐开发计划）

```
frontend/src/
├── styles/     tokens.css  base.css  animations.css  layout.css  agent.css  platform.css
├── naive-theme.ts
├── stores/     theme  auth  agent  nav
├── api/        http.ts  ws.ts          # REST 仅 PRD 5.9；WS 仅 5.1.3
├── components/layout/  agent/          # agent: SessionList ChatStream ConfirmCard ProgressDock
└── views/      Login Agent Tasks Report Datasets Cases Kb AdminProfiles AdminStress AdminUsers
```

Store：`theme`（data-theme、侧栏折叠）、`auth`（角色，无 JWT 明文）、`agent`（session_id、last_event_id、确认卡、进度）。无多项目 store，无用户可选模型 store。

REST 只实现 PRD 5.9 列出的路径，不发明 `/api/chat/completions` 等旧接口。

---

## 11. 按里程碑的 UI（开发计划，范围仍是 PRD 第 7 节）

| 阶段 | 可演示（PRD 门禁） |
| --- | --- |
| M0 | Compose 起 web+api+postgres；登录页能开 |
| M1 | 登录后对话下单空跑（kind 可 mock succeeded）；断线按 event_id 续；管理员加协议档；确认卡未确认不入队 |
| M2 | 两协议档 + ≥20 条 JSONL，对话出 contain 对比报告；待补全不进分母；表单双入口；预算超限停 |
| M3 | LightRAG hybrid Hit Rate@5；外部 Chat RAG 出 contain |
| M4 | test 白名单压 2 分钟；平台曲线与 Grafana 同 task_id；解读；通知 |
| H | 不加功能 |

门禁未过禁止做下一阶段页面。

---

## 12. 验收清单

### 产品（相对 PRD）

- [ ] 路由表与 5.8 一致，无多余业务页，无改系统提示词  
- [ ] 确认卡字段与 5.1.2 一致，并与 `POST /api/tasks` 同 schema  
- [ ] WS 事件名与 5.1.3 一致；短票；重连补发  
- [ ] 一任务一种 kind；会话槽位含子任务  
- [ ] 先评后压；质量失败/取消无压测 running  
- [ ] Key 只写不回显；只读看不到 Agent 与写入口  
- [ ] LightRAG 走 query，UI 不展示成 Chat Completions  

### 视觉（相对参考文档）

- [ ] 明暗令牌、响应式导航、可调宽对话列和内部滚动
- [ ] 思考卡 / 工具卡 / 确认卡形态可认出参考原型，但无 Ask/Plan/Bypass  
- [ ] 无 TestPilot 字样、无 T logo、无旧模块胶囊  
- [ ] Naive UI 与原生主按钮的明暗色对保持一致
- [ ] `prefers-reduced-motion` 关闭呼吸/glow  

---

## 13. 实现时怎么查文档

1. **这个功能做不做、字段叫什么** → PRD。  
2. **这个按钮多大、什么颜色** → `VUE-PROTOTYPE-DESIGN.md` / `DESIGN-SPEC.md`。  
3. **工具卡怎样展开、失败怎样露出来** → `AGENT-TOOL-DESIGN.md` 的卡片形态；工具清单仍以 PRD 5.5 为准。  
4. **对不上** → 改 UI 去对齐 PRD，不要改 PRD 去迁就参考稿。

---

---

## 14. 浮层体系（对话框 / 弹窗提示 / 抽屉）

PRD 没有单独开「弹窗」章节，但登录改密、删除、取消任务、`prod` 二次确认、分享链接都需要浮层。**下单确认不是弹窗**：确认卡嵌在 Agent 对话流里（F-AGT-04），不要做成 `n-modal`。

禁止 `window.alert` / `window.confirm`。统一用 Naive：`n-message`、`n-dialog`、`n-modal`、`n-drawer`。

### 14.1 用哪种浮层

| 类型 | 组件 | 何时用 | 何时不用 |
| --- | --- | --- | --- |
| **Toast** | `n-message` | 短结果：保存成功、复制链接、权限不足、断线重连 | 要用户做选择；长表单；下单确认 |
| **确认对话框** | `n-dialog` | 破坏性、不可轻易撤销：删除、停用、取消运行中任务、冻结基线、`prod` 二次确认 | 创建/编辑表单；Agent 下单 |
| **表单弹窗** | `n-modal` | 需要打断当前页的短表单：开户、重置密码、首次改密、分享报告、新增协议档 | 字段与确认卡相同的「发起评测」（用抽屉，避免和对话确认卡两套模态） |
| **抽屉** | `n-drawer` 右滑 480–560px | 任务详情/事件时间线；数据集/KB 页「发起评测」（字段 = 确认卡） | Agent 页内下单（必须用对话确认卡） |
| **确认卡** | 自定义，对话流内 | 唯一的 Agent 下单 UI | 不要再套一层 Dialog |

层级（同时只开一层模态；Toast 可叠在上面）：

```
Toast / n-message     z-index 3000
n-dialog / n-modal    2000
n-drawer              1500
Agent 确认卡          在文档流内，不抢 z-index
顶栏 / 侧栏           低于浮层
```

遮罩：`rgba(0,0,0,.45)` + `backdrop-filter: blur(6px)`（参考原型 ForgeModal）。抽屉无全屏遮罩或半透明即可。`Esc` 关闭 Modal/Drawer；确认对话框必须点按钮。`prod` 会签 Dialog 点遮罩不关闭。

### 14.2 Toast（弹窗提示）

位置：视口右上，距顶 16px、距右 16px。单条最多约 3 条堆叠。默认 3s 自动关；`error` 5s 且可手动关。不要带 Key、token、stack。

| 语义 | 色 | 典型文案 |
| --- | --- | --- |
| success | `--accent-success` | 已保存；已复制分享链接；用例已入库 |
| error | `--accent-error` | 用 §7.3 错误码文案 |
| warning | `--accent-warning` | 平台并发已满，任务保持排队；裁判档与被测相同 |
| info | `--accent-info` | 正在重连会话…；压测已提交会签 |

**必须 Toast 的点**：登录失败、保存协议档、Key 变更（只说「已更新」，不回显）、复制分享链、上传成功/超 20MB、预算超限停、WS 断线/已续上、无权限、会签待处理。  
**不要 Toast 的点**：确认卡校验（红字留在卡内）；评测样本级失败（进报告失败表）；`thought` / `progress`（走对话区）。

### 14.3 确认对话框清单（`n-dialog`）

| 场景 | 标题 | 说明文案 | 主按钮 | 次按钮 |
| --- | --- | --- | --- | --- |
| 取消评测/RAG/用例生成 | 取消任务？ | 将在**当前样本结束后**停止，已完成部分保留。 | 取消任务（error） | 返回 |
| 取消压测 | 立即停止发压？ | 与评测不同，确认后**立刻**停发。 | 立即停止（error） | 返回 |
| 删除自己的数据集/文档/用例集 | 删除「{名}」？ | 不可恢复。进行中的任务不受影响，但无法再选此集。 | 删除 | 返回 |
| 管理员删他人资产 / 停用用户 | 同上 + 权限说明 | 写审计。 | 删除/停用 | 返回 |
| 冻结基线 | 冻结为基线？ | 仅同 dataset/kb 版本 + 主指标可对比。 | 冻结 | 返回 |
| 覆盖上传（版本 +1） | 覆盖上传？ | 版本将 +1，旧版本仍可用于已跑任务快照。 | 覆盖上传 | 返回 |
| `prod` 压测二次确认 | 确认对生产发压？ | 展示 env、host、QPS、时长、会签人。工程师需另一人会签。 | 提交会签 / 确认发压 | 取消 |
| 拒绝用例（→ cancelled） | 拒绝这批用例？ | 任务变为 cancelled，不入库。 | 拒绝 | 返回 |
| 退出登录 | 退出登录？ | 进行中的任务**不会**停止。 | 退出 | 返回 |

主按钮破坏性操作用 `--accent-error`；`prod` 用警告色 + 必须勾选「我确认目标在白名单」。无权限时按钮不出现，不要弹窗后再 Toast。

### 14.4 表单弹窗清单（`n-modal`）

宽度 480px（分享/改密）或 640px（协议档）。圆角 16px，标题 16px/600，底栏右对齐。

| 场景 | 字段 | 备注 |
| --- | --- | --- |
| 首次引导改密 | 新密码、确认 | 不可点遮罩关闭，直到成功（PRD 2.1） |
| 开户 | 用户名、初始密码、角色 | 仅管理员 |
| 重置密码 | 新密码 | 仅管理员；不回显旧密 |
| 新增/编辑协议档 | 名称、协议类型、主模型 base_url/模型名/Key、可选 Embedding 与 Reranker base_url/模型名/Key、用途（被测/Agent 后端/裁判） | 三类 Key 空=不修改；只写不回显 |
| 分享报告 | 只读链接 + 复制；有效期 7 天 | 未登录可打开 |
| 连通性检查结果 | 成功/失败摘要 | 失败不展示 Key |

「发起 Benchmark/RAG」**不用 Modal**，用抽屉或跳转 Agent，字段与确认卡一致（F-AGT-07）。

### 14.5 抽屉

从右侧滑入，宽 520px（任务详情）或 560px（发起评测）。

- 任务详情：状态、kind、配置快照、`task_events` 时间线、报告入口、取消/复制  
- 发起评测：确认卡同款 Naive 表单，提交 `POST /api/tasks`

---

## 15. Agent 对话设计（`/agent`）

PRD：会话列表 + 对话 + 确认卡 + 进度。观感参考 `VUE-PROTOTYPE-DESIGN.md` 气泡/思考卡/工具卡，**交互与事件只认 PRD 5.1**。

### 15.1 页面结构

```
AgentView
├── SessionList          左 260px（可折叠到 0）
│     ├── 新建会话
│     └── 会话项（标题、日期、团队与工作区标记）
└── ChatMain
      ├── ChatHead       56px：会话标题 · 只读模型名 · 生成中 pill
      ├── ChatStream     消息列默认最大 900px
      │     ├── UserBubble
      │     ├── AssistantText        最终/中间自然语言
      │     ├── ThoughtCard          event=thought
      │     ├── ToolCard             tool_call → tool_result
      │     ├── ConfirmCard          event=confirm（§6）
      │     ├── ReportCard           event=report
      │     └── ErrorStrip           event=error
      ├── ProgressDock               吸附输入框上方；event=progress；M4 含压测曲线
      └── Composer                   textarea + 附件 + 发送
```

空会话用「从一个目标开始」引导用户描述需求或上传文档。提供生成测试用例、查看工作区、查找资料三个草稿示例。模型、思考和工具选项遵循当前协议档授权。

### 15.2 对话流里有什么、没有什么

| 有 | 没有 |
| --- | --- |
| 用户气泡、Agent 文本、思考卡、工具卡、确认卡、进度坞、报告卡 | Ask/Plan/Bypass、思考强度、改系统提示词、记忆、任意代码执行 |
| 短工具同步结果 | Agent 进程里跑完 Benchmark（长任务在 worker，只推 progress） |
| 断线按 `last_event_id` 补消息 | 长期 JWT 进 WS URL |

### 15.3 消息组件规格

**用户气泡**：右对齐；背景 `--accent-ai`，白字；圆角 20px，右下 6px。字号使用 `--font-size-chat`（17px），字体 `--font-chat`，手机不缩小。附件以文件名芯片挂在气泡下。

**Agent 文本**：左对齐，无大色块也可；正文、段落与列表统一 `--font-size-chat`（17px），行高 1.8–1.9；代码与技术字段可使用 14–16px 等宽字阶。输入框 16px，时间与运行统计至少 13px。Markdown 可用（报告摘要）。

**思考卡**（`thought`）：参考原型 ThinkCard。标题「思考」；流式追加短文本；结束后 800ms 收起 `opacity:.55`。不是系统提示词，用户不能编辑。

**工具卡**（`tool_call` / `tool_progress` / `tool_output_delta` / `tool_result`）：参考原型 ToolCall。`tool_call` 先创建持久卡片；`tool_progress` 在 pending 阶段更新「校验中 / 执行中 / 收尾中」文案；`tool_output_delta` 仅追加服务端受控窗口内的行级预览（上限随部署配置，默认与 read 模型窗口对齐），按 `seq` 去重、按 `start_line` 显示行号；预览被截断时显示「预览截断」徽标与尾部提示。`tool_result` 是唯一持久终态，成功后以其安全投影收敛，失败则保留已收到的流式输出并显示 `recovery.suggested_action`。默认折叠，展开见 ToolCall 参数与输出。原生基础工具标题显示英文 `read` / `write` / `bash` 等；失败不回显堆栈、密钥、绝对路径或完整 Observation。卡片初次出现与展开采用 160–220ms 缓动；`prefers-reduced-motion` 时取消位移、光标闪烁和脉冲。

**确认卡**：对话流内，不是 Dialog。规格 §6。未 `confirm_ack` 前可改 `patch`；确认后变只读灰底。同一时刻每会话最多一张待确认卡。

**报告卡**（`report`）：指标 3～4 个等宽数字 + 按钮「查看报告」→ `/reports/:id`。M4 可加「在对话中解读」（F-AGT-08）。

**错误条**（`error`）：对话内红条（用户可读 `message`）+ Toast。`INTERNAL` 不展示堆栈。

**进度坞**（`progress`）：贴在输入框上方（参考原型 TaskFloat 的位置，不是其「定时任务」产品）。显示 kind 徽章、`done/total` 或 `percent`、`message`。  
- `awaiting_case_confirm`：链到 `/cases`，倒计时 72h  
- 压测 running：迷你 QPS/RT/错误率；按钮「立即停止」→ 先 `n-dialog` 再 `cancel_task`  
- 评测 running：「取消」→ 另一套 Dialog 文案（样本结束后停）

### 15.4 输入区

- 圆角 20px（对话页）/ 28px（空会话居中时可更大）；`focus-within` 用聚焦环  
- textarea 最小 44px，`--font-chat` 15px  
- 左：附件 36×36 圆钮；右：只读「Agent · {模型名}」+ 发送 40×40 圆  
- 发送：无字灰色；有字黑底白字；Agent 正在生成 thought 时可改为暂停**仅停生成**，不取消已入队任务  
- 会话占槽时：仍可聊天澄清；再触发会入队的确认卡则卡上按钮禁用并说明原因  
- 只读角色进不了本页

### 15.5 会话列表

- 新建：空会话，不调 `task.create`  
- 项：自动标题（首句截断）+ 相对时间；非终态 kind 小点  
- 切换会话：带上该会话 `session_id`，WS 不拆连接或按 PRD 重连补事件  
- 删除会话：V1 不做（PRD 未要求）；清空展示用「新建」

### 15.6 时序（实现必须按此画）

```
用户发 user_message
  → thought（思考卡）
  → tool_call / tool_result（可多轮短工具）
  → confirm（确认卡）          ※ 未 ack 不入队
  → 用户 confirm_ack
       ok=false → 卡标已取消，无任务
       ok=true  → queued，ProgressDock 出现
  → progress…（worker）
  → report 或 error
  → 若 with_stress 且质量 succeeded → 自动压测子任务占槽（prod 先会签 Dialog/通知）
```

断线：顶栏或进度坞 info 条「已断线，正在重连」，成功后按 `last_event_id` 补；任务不丢。

### 15.7 Agent 页不用的弹窗

| 不要 | 原因 |
| --- | --- |
| 用 Modal 收集确认卡字段 | PRD 确认卡在对话里 |
| 每条 tool_call 弹「是否允许执行」 | 短工具自动执行；危险下单靠确认卡 + 白名单 + 会签 |
| ForgeModal（模型/记忆/MCP/提示词） | 协议档在 `/admin/profiles` |

Agent 页允许的 Dialog **只有**：取消当前长任务、退出登录。首次改密在登录后全局 Modal，不嵌在对话里。

---

## 16. 组件对照（给前端）

| 产品名 | 实现 | 参考视觉 |
| --- | --- | --- |
| Toast | `n-message` | 右上，勿用原型自定义 toast 另搞一套 |
| 确认对话框 | `n-dialog` | 原型无，按 §14.3 |
| 表单弹窗 | `n-modal` | 尺寸/遮罩可参考 ForgeModal 容器，内容按 PRD 字段 |
| 抽屉 | `n-drawer` | — |
| 用户气泡 | `UserBubble.vue` | 原型 `.msg.user .bubble` |
| 思考卡 | `ThoughtCard.vue` | 原型 ThinkCard |
| 工具卡 | `ToolCard.vue` | 原型 ToolCall |
| 确认卡 | `ConfirmCard.vue` + Naive 表单 | 原型 AskCard 外壳 |
| 进度坞 | `ProgressDock.vue` | 原型 TaskFloat 位置 |
| 报告卡 | `ReportCard.vue` | 工作台 KPI 缩小版 |

---

## 17. 调度中心组件设计规范

| 区域 | 设计 |
| --- | --- |
| 作业与领取 | 先呈现真实排队、运行、待确认值；不可计和缺失显示横线。桌面首屏队列与领取设置卡片等宽等高，队列更新时间贴底；窄屏上下堆叠。并发输入与当前生效值分离，暂停、恢复、重启须确认。 |
| Worker 节点 | 节点卡显示登记身份、活动和心跳；详情用独立字段修改治理状态、权重、能力。状态变化不伪装 CPU 或 RAM。 |
| 用例任务星图 | 保留有限样本和缩放、平移，说明未显示数量。执行线以有效心跳和完整 ID 为依据。未知进度不绘制假零条，减少动态效果时停用流光。 |
| 最近记录 | 时间线与事件列表置于画布外，独立显示错误和空态；事件原文转义并消毒，任务 ID 可跳转生成记录。 |
| 响应式 | 关键操作与正文采用 16px 并匹配主题。窄屏各区块顺序排列，表格与列表在容器内部滚动。 |

## 18. 评测报告中心设计规范（Report Center UI Specifications）

| 报告类型 | 核心模块与视觉类名 | 交互与图表规范 |
| --- | --- | --- |
| **Benchmark 报告** | `.baseline-banner` + `.delta-badge` + `.radar-container` + `.judge-breakdown-grid` + `#sample-table` | 多模型并排对比，雷达图展示 4 维综合能力（contain / 低失败率 / 低延迟 / Judge）；Judge 裁判给出 1~5 分维度拆解与评语；样本表格支持「全部 / 仅分歧 / 仅失败」过滤，支持展开 HTTP Raw 报文与错误码排查 |
| **RAG 评测报告** | `.rc-bars` + `.retrieval-chunk` + `.status-tag-err` | LightRAG 4 种检索模式（naive / local / global / hybrid）在 Hit Rate@K、MRR、Recall@K、答案 contain 上的水平柱状条对比；退化 ≥5pp 标红；Top-K 相似度召回切块高亮命中态 |
| **共享压测报告** | `#stress-chart` + `.kpi-grid` | 多轴折线图呈现 QPS 阶梯加压、P99/P95/P50 延迟响应与错误率波动；自动定位 SLA 拐点（Knee-point），输出 Tokens/s 吞吐与费用估算 |
| **先评后压穿透横幅** | `.cascade-banner` | Benchmark 与对应压测子任务报告之间双向常驻穿透横幅，支持一键无缝跳转互相复核 |

## 本次修订代码文件与作用清单（2026-08-21）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/modals/ProfileModal.vue` | 增加 Embedding / Reranker 独立端点配置表单，三类 Key 均只写不回显 |
| `frontend/src/views/AdminProfiles.vue` | 在协议档卡片和表格中标识已配置的 Embedding / Reranker 模型 |
| `frontend/src/api/types.ts` | 补齐附加模型配置及密钥存在性字段 |

## 本次修订代码文件与作用清单（2026-08-23）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/ProviderLogo.vue` | 使用本地内联品牌图形渲染供应商标识；没有稳定图形的供应商使用文字标记，不依赖运行时外链 |
| `frontend/src/views/AdminProfiles.vue` | `/admin/profiles` 供应商卡片改用品牌标识，并独立识别 Google Gemini |

## 本次修订代码文件与作用清单（2026-08-23 · Agent 模型选择）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/ProviderLogo.vue` | 增加紧凑尺寸，用于输入框和下拉菜单中的供应商 Logo 展示 |
| `frontend/src/utils/providerLogo.ts` | 统一按协议档 URL、名称和模型 ID 识别供应商 Logo 类型 |
| `frontend/src/views/Agent.vue` | 在当前 Agent 模型按钮和模型下拉菜单项中显示对应供应商 Logo |

## 本次修订代码文件与作用清单（2026-08-23 · Agent 助手消息头）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/ProviderLogo.vue` | 使用无边框的本地供应商图形；Gemini 使用 Google 风格多色渐变标识 |
| `frontend/src/views/Agent.vue` | 在助手消息中显示供应商 Logo、模型名称、协议档名称和 `MM/DD HH:mm` 时间，并为历史消息与流式消息补齐元数据 |

## 本次修订代码文件与作用清单（2026-08-26 · ToolCard 展示）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/agent/ToolCard.vue` | 原生 ToolCall 使用英文工具名；展开区统一显示 `ToolCall` 与 `输出`；read/bash/web_fetch 输出、bash/write/edit 代码内容使用行号；read 补充本次读取行数与总行数 |
| `frontend/src/utils/toolCard.ts` | 保持 read/bash 成功后默认展开，便于直接查看带行号的文件或命令输出 |
| `docs/AI测试与评估平台-API.md` | 固化原生基础工具英文标题及 ToolCall/输出展示边界，不改变 WS 事件字段 |

## 本次修订代码文件与作用清单（2026-08-26 · ToolCall 收起态）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/agent/ToolCard.vue` | 原生工具收起态副标题统一显示 `ToolCall`，隐藏文件路径、bash 命令和 write 内容；展开态保留详细参数展示 |
| `docs/AI测试与评估平台-API.md` | 固化 ToolCall 收起态不回显参数内容的展示边界 |

---

## 本次修订代码文件与作用清单（2026-08-26 · ToolCard 流式反馈）

| 文件 | 作用 |
| --- | --- |
| frontend/src/components/agent/ToolCard.vue | ToolCall 到达后展示执行加载态和脉冲状态；ToolResult 的既有脱敏投影按帧渐显，保持 read/bash/web_fetch 的行号；新增卡片弹出、展开/收起、输出光标等动效，并适配 prefers-reduced-motion。不新增 WebSocket 事件或回传完整 Observation。 |
| docs/AI测试与评估平台-设计规范.md | 记录 ToolCard 的加载、渐显和动效边界，明确结果仍受 API 既有安全投影约束。 |

*V1.9：补充 ToolCard 的加载态、受控输出渐显与动效约定。产品以 PRD 为准。*

## 本次修订代码文件与作用清单（2026-08-26 · ToolCall 真实流式）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/views/Agent.vue` | 接收 `tool_progress`、`tool_output_delta`，按 `call_id` / `seq` 更新对应 ToolCard 的瞬态状态。 |
| `frontend/src/components/agent/ToolCard.vue` | 展示阶段加载文案、带行号的流式输出与脱敏恢复建议，并保持既有弹出/展开动效。 |
| `backend/api/app/harness/execution/toolnode.py` | 在工具执行时推送受限进度与输出块，终态仍写入 `tool_result`。 |
| `docs/AI测试与评估平台-API.md` | 冻结瞬态工具流事件、输出范围与恢复字段的接口契约。 |

*V1.10：补充 ToolCall 真实流式输出、加载状态与失败恢复的展示约定。产品以 PRD 为准。*

## 本次修订代码文件与作用清单（2026-08-30 · xAI Grok 供应商）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/modals/ProfileModal.vue` | 增加 xAI Grok 快捷配置，预填官方 API 地址、`grok-4.6` 与 500k 上下文窗口；管理员可按需切换既有协议类型。 |
| `frontend/src/utils/providerLogo.ts` | 按 xAI API 地址、Grok 模型 ID 或供应商名称自动识别 Grok。 |
| `frontend/src/components/ProviderLogo.vue` | 新增不依赖运行时外链的 xAI 单色图形标识，供协议档卡片与 Agent 消息头复用。 |
| `frontend/src/views/AdminProfiles.vue` | 在供应商卡片分组中将 Grok 显示为 xAI Grok。 |

*V1.11：补充 xAI Grok 协议档快捷配置与供应商标识。产品以 PRD 为准。*

## 本次修订代码文件与作用清单（2026-08-30 · Agent 技能与 Prompt）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/components/modals/AgentSkillFileModal.vue` | 预览和编辑真实 `SKILL.md`；明确文件存在校验、统一规格、按需加载与修订冲突提示。 |
| `frontend/src/components/modals/AgentPromptModal.vue` | 预览只读核心系统提示词，并编辑当前 Agent 协议档的补充提示词。 |
| `frontend/src/views/AdminProfiles.vue` | 在 Agent 技能页提供文件预览/编辑入口；在每个 Agent 用途协议档和当前 Agent 配置处提供提示词入口。 |
| `frontend/src/api/http.ts` / `frontend/src/api/types.ts` | 接入 Skill 与协议档 Prompt 的管理端契约类型和读写调用。 |

*V1.12：补充受控 Skill 文件管理与 Agent 专属 Prompt 补充层。产品以 PRD 为准。*

## 本次修订代码文件与作用清单（2026-09-14 · 专家提示词）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/views/AdminProfiles.vue` | 在 Agent 技能卡片列表下增加专家提示词分区，展示角色、覆盖状态、说明和查看/编辑入口。 |
| `frontend/src/components/modals/AgentExpertPromptModal.vue` | 提供有效提示词的预览/编辑、修订提示与恢复内置操作。 |
| `frontend/src/api/http.ts` / `frontend/src/api/types.ts` | 接入专家目录与提示词读写契约；技能页列表不缓存正文。 |
| `backend/api/app/expert_prompt_settings.py` / `routers/admin.py` | 提供按专家隔离的安全持久化、审计和 REST 接口。 |

*V1.13：补充 Agent 技能页的专家提示词配置交互。产品以 PRD 为准。*

## V1.14 修改代码文件与作用清单（2026-09-14）

`frontend/src/components/modals/AgentExpertPromptModal.vue`：恢复内置仅填入草稿；刷新/关闭先确认放弃修改；加载中禁保存、保存中禁编辑与关闭；隐私文案明确仅审计不含正文。`composables/useExpertPromptEditor.ts`：旧请求不回写新专家草稿，失败保留编辑内容。`views/AdminProfiles.vue`：目录失败可重试，保存状态不被迟到目录覆盖；保留技能数组导出格式。`frontend/tests/expertPromptEditor.test.mjs`：验证请求乱序及草稿保护边界。

## V1.15 修改代码文件与作用清单（2026-09-14）

`frontend/src/components/workspace/WorkspaceImageViewer.vue`：真实像素比例、容器适配、旋转适配、指针拖动及边界校正、键盘缩放、加载失败提示和响应式工具栏。`components/agent/ImagePreviewModal.vue`：共用图片弹窗，保留焦点管理与 Esc 关闭；`MediaPreview.vue` / `AttachmentPreview.vue`：图片入口接入共用弹窗，PDF/文本预览保持不变。`utils/imageViewport.ts` / `tests/imageViewport.test.mjs`：缩放和拖动几何边界回归；`tests/image-preview-fixture.html` / `tests/e2e/imagePreview.spec.ts`：无外部依赖的真实组件浏览器测试。未改变 REST/WS 契约。

## V1.16 修改代码文件与作用清单（2026-12-03）

| 文件 | 作用 |
| --- | --- |
| `frontend/src/styles/tokens.css`、`styles/base.css`、`naive-theme.ts` | 新增 13/14/15/16/17/18/20px 对应的 rem 字阶，原生表单/表格/按钮与 Naive UI 明暗主题统一引用；移除移动端正文降字号。 |
| `frontend/src/layouts/MainLayout.vue` | 导航、分组、账号与顶栏辅助文字放大；导航项和固定区不参与压缩，低高度窗口通过导航内部滚动保持文字完整。 |
| `frontend/src/styles/views/cases.css`、`views/Cases.vue`、`views/Datasets.vue`、`components/datasets/*.vue` | 工作台表头、正文、搜索框与单元格编辑字号对齐；编辑选择框增加最小高度，保留长表内部滚动。 |
| `frontend/src/components/agent/MarkdownView.vue`、`components/agent/loop/*.vue`、`AttachmentPreview.vue`、`MediaPreview.vue`、`StructuredDataView.vue` | 对话段落/列表与用户正文 17px、输入 16px；工具、思考、任务、交互、运行统计和轨迹辅助字阶放大，调整思考控件高度与轨迹泳道间距；保留图标及业务行为。 |
| `frontend/src/views/MyModels.vue` | 模型管理文字放大；标题和按钮可换行，模型长表只在面板内部滚动。 |
| `frontend/src/views/{Login,Agent,AdminAudit,AdminOverview,AdminProfiles,AdminUsers,CaseAssets,CasegenQuality,Dispatch,Kb,McpCenter,ModelCompare,NotFound,NotificationCenter,Report,Tasks,UsageCenter,UserMemories,UserWorkspaces}.vue` | 将页面内硬编码小字号局部迁至共享字阶，不修改数据、事件、路由或业务逻辑。 |
| `frontend/src/components/{admin,common,dispatch,drawers,modals,notifications,search,workspace}/`、`styles/components/skeleton.css` | 对齐管理面板、提示、弹窗、历史报告、工作区和加载态的可见文字，保留品牌标识与图形尺寸。 |
| `frontend/tests/typography-fixture.html`、`tests/e2e/typography.spec.ts` | 真实组件 + 纯内存 HTTP/回放夹具，验证主题、桌面/手机、表格、弹窗、短窗口导航及浏览器字体放大；不连接生产 API、WebSocket 或供应商。 |

本地门禁：`npm run typecheck`、`npm run build` 通过；`npm run lint` 为 0 error / 65 条存量 warning；单测 189/189、`CI=1 npm run test:e2e` 199/199（含新增字号回归 11 项），强化真实主题与输入元素断言后单独复跑字号回归 11/11；`git diff --check` 通过。浏览器实测桌面与手机、明暗主题，确认低高度导航内部滚动、手机模型弹窗和对话文字无裁切；使用隔离内存夹具，未访问生产 API 或调用真实模型。

本轮仅调整前端文字与必要的排布，无 REST/WS/数据库增量，未改生产配置与业务数据。本地验收通过不等同于推送或生产部署成功；发布状态以远端提交、流水线和线上版本核验为准。

## V1.17 修改代码文件与作用清单（2026-12-03）

- `frontend/src/views/Cases.vue`、`styles/views/cases.css`：八业务字段与子模块链路、长文本/固定列/内部滚动、资源树收起、只读全文、键盘流及响应式编辑窗口。
- `frontend/src/utils/caseClassification.ts`、`api/types.ts`：五分类标签与原行历史分类保留。
- `frontend/src/components/modals/ImportCasesExcelModal.vue`：同序八字段与兼容元信息说明。
- `frontend/tests/caseClassification.test.mjs`、`tests/e2e/casesAudit.spec.ts`、`casesFieldsLayout.spec.ts`、`typography.spec.ts`、`tests/typography-fixture.html`：字段保存/重载、候选/只读、分类/键盘与 1440/1280/390px 明暗主题验证；夹具只存内存，不写生产 API。
- `backend/api/app/case_excel.py`、`app/services/case_io.py`：模板/导出的八字段表头、长正文换行与冻结表头。

保持 V1.16 共享字阶及减少动态效果约定。本轮无新路由或数据库字段；开发验收时生产浏览器直访被环境拦截，视觉验收使用本地隔离样例。发布状态以远端提交、流水线与线上版本核验为准，不据隔离样例宣称线上已修改。

## V1.18 用例页生成记录侧面板（2026-12-03）

用例工作台增加轻量页头与“生成记录”按钮，空库、待生成、草稿和已入库只读均可使用；不新增独立导航。右侧抽屉宽度 `min(1000px, 100vw)`，窄屏按视口显示并在抽屉内滚动。记录卡片正文为共享 16px 字阶，辅助信息使用共享小字阶；移动端只调整间距/换行，不降字号。保持明暗主题令牌与减少动态效果约定。

“用例与 AI 作业”展示全员 testcase 任务及本人页面作业；“历史任务（只读）”展示停用类型与报告，不出现新建/取消/重跑按钮。搜索、操作、状态和 50 条分页由服务端执行，关闭或切后台停止 5 秒刷新；乱序响应不得覆盖当前页，错误明确提示而非伪装空态。未知进度显示文字，不估算 0% 或制造时间线事件。

记录处理状态与集合入库状态分开展示。成功候选可“继续审核”，恢复需求/策略和候选后回到原向导，默认新草稿，不自动保存、评审或入库；已有编辑、未保存批次与在途操作保持保护。历史 AI 评审展示当次修订，不能借旧通过结论改变当前状态。重试与任务取消都有二次确认，失败不显示成功或复活旧行。

### 修改代码文件与作用清单

- `frontend/src/views/Cases.vue`、`styles/views/cases.css`：全状态轻量入口与查询深链、候选恢复/采纳保护、工作台弹性高度和内部滚动。
- `frontend/src/components/drawers/GenerationRecordsDrawer.vue`、`TaskDetailDrawer.vue`：主题一致的记录卡、筛选/分页/详情、真实状态与安全错误、未知进度和只读历史。
- `frontend/src/layouts/MainLayout.vue`、`router/index.ts`、`utils/generationRecords.ts`：移除独立任务导航，旧地址/ID兼容进入记录面板；删除 `views/Tasks.vue`。
- 搜索、调度、模型对比及 Agent 任务入口：直接打开记录或真实结果集合，保留已有页面权限。
- `frontend/tests/generationRecords.test.mjs`、`e2e/{generationRecords,tasksIntegration}.spec.ts`、`cases-audit-fixture.html`、`typography-fixture.html`、`ui-full/run.mjs`：真实组件的纯内存交互与布局验收，不向生产或供应商发请求。

前端最终 typecheck/build、单测 195/195、E2E 238/238 通过，lint 0 error / 65 条存量 warning；包括 1440/1280/390px 明暗布局与候选/草稿保护。浏览器本地核对桌面浅色、手机深色与恢复后的原审核向导，16px 正文、页面无横向溢出，无浏览器错误，结束时关闭会话。没有删除业务历史或改生产配置；发布状态以远端提交、流水线与线上版本核验为准，本地截图不是生产页面或真实模型质量证据。

## V1.19 AI 评审版本与可读性（2026-12-04）

评审抽屉保持宽度 `min(760px, 94vw)`，内容与按钮在窄屏换行，长摘要/修订提示在容器内折行，无页面横向溢出。摘要、问题、建议、阻塞和加载正文用共享 16px 字阶，时间和修订元信息用共享辅助字阶。明暗主题沿用既有令牌，不重做导航或页面布局。

未保存、加载/保存/确认中和缺有效修订时显示明确原因，开始/重试按钮禁用；解除阻塞后等待用户手动开始。加载期间只有一条在途请求，快速连点不重复建单。关闭或切换目标后旧成功、错误及收尾不能改写新抽屉；不伪装取消已入队后台作业。

结果展示评审条数、评审修订和当前修订；过期/缺失修订、条数不匹配或本地未保存时以次要色显示历史分数和「历史结论」，不能继续高亮当前通过。缺维度用「—」且不绘制虚构零分条。评审完成同步用例页质量提示，再次编辑则提示当前修改尚未评审。始终说明 AI 分数不代表已执行或业务正确。

分数、错误、警告、进度及建议文字复用 `--accent-success/warning/error` 语义令牌，不能固定用浅色主题深绿文字。建议正文在实际明暗背景下按 WCAG 至少 4.5:1 对比度回归，避免字号达到 16px 后仍因深色低对比而难读。

### 修改代码文件与作用清单

- `frontend/src/components/drawers/CaseReviewDrawer.vue`：目标/代数保护、单飞、草稿阻塞、修订/条数与历史结果、16px 正文和折行。
- `frontend/src/views/Cases.vue`、`api/types.ts`：实际已加载修订/操作状态接线、真实结果同步及结构/评审联合类型。
- `frontend/tests/case-review-fixture.html`、`e2e/caseReview.spec.ts`、`e2e/casesAudit.spec.ts`：可控乱序承诺与真实 HTTP 入队链路，桌面/手机和明暗主题隔离验证。
- 产品/API/Agent 文档与项目优化报告：当前边界与实际验证。不访问生产或真实模型，不把截图当成线上已更新。

## V1.20 用例质量看板（2026-12-04）

首屏以四张生成/入库卡作为主信息，历史 AI 均分与人工通过放入独立参考区，不以任务成功占比给模型质量评级。标题 24px，分区 18px，正文/模型名/运行名/单元格/输入与选择控件 16px，辅助说明和时间沿用共享字阶；窄屏只调整布局与间距。明暗主题复用 `--c-*` / `--t-*` 成对语义令牌，链接用 `--primary`，不硬编码浅色状态文字。

趋势为生成/确认双柱，共用真实数量尺度；零点不画最小活动柱，不将确认堆叠或裁到生成量。完整 7/30/90 天在容器内滚动，日期不倾斜、手机不全部隐藏；单个 Tab 入口配合方向键、Home/End 选择日期，完整日期、运行数、生成和确认值同时有文本与无障碍名称。明确 UTC 创建日及累计确认语义，不能表现成实际每日入库活动。

模型和运行表在各自容器内横向滚动，模块最多 20 行内部纵向滚动，长名称折行，不撑宽页面。状态同时有文字和语义色，未知记录保留原值。最近运行的搜索/筛选注明局部最多 50 条，完整记录和集合有独立链接；未关联集合也能查看运行，不显示虚构结果。

口径帮助可展开，关键统计范围、截断样本、旧快照和历史评分边界不依赖悬浮提示。首次失败与空态分离，有数据时刷新/失败保留带区间与更新时间的旧快照；迟到响应不覆盖新范围，快速连点不重复请求，卸载后收尾失效。主要说明、链接、各状态徽标实际明暗背景对比度至少 4.5:1。

### 修改代码文件与作用清单

- `frontend/src/views/CasegenQuality.vue`、`styles/views/casegen-quality.css`：页面信息层级、双柱/键盘日期、快照与范围、明暗/手机和局部筛选导航。
- `frontend/src/utils/casegenMetrics.ts`：显示与筛选纯函数，沿用生成记录状态，不新增数据来源或评分规则。
- `frontend/tests/casegenMetrics.test.mjs`、`case-quality-fixture.html`、`e2e/casegenQuality.spec.ts`：真实页面和壳层的只读内存样例、异步时序、比例/导航与布局/对比度回归。
- PRD V1.78、`AGENTS.md`：同步产品展示边界及实际验证。本轮没有 REST/WS 或数据库增量，不改模型、运行时 Skill/MCP 或质量入库门禁，不把本地截图当成生产页面。

## V1.21 双模型用例内容对照（2026-12-04）

工作台分为统一条件与原文确认、用例内容对照、逐条合并三个区块。结果出现后条件区可收起，但原文、来源指纹和统一条件快照仍可展开查看。模型目录不预选，缺少两个可用模型时给出真实添加入口；条数/六策略与分类独立，解析来源不调用模型。规则保留原文引用，摘要可改，原文证据不可改写；未识别规则时提供人工原文摘录，不以空候选伪装完整需求。

左右模型结果独立展示状态、数量、墙钟耗时、完整 Token 与实际参数；缺失参数/用量显示未知，失败不用零分。旧结构分放在辅助信息中并解释局限，不显示自动胜者。对照组以相同内容、可能对应、未对齐和预期文字差异组织，标签包含文字说明；筛选/搜索不会丢失选择。完整八字段同序，长正文四行预览可展开全文，扩展内容与结构提示可折叠但不裁剪原值；数值 0、布尔 false 和嵌套扩展可读。

原文规则区展示逐条证据、两侧候选检索线索和人工判断。选择“覆盖”后必须再选择具体依据用例才计数，失败侧禁用判断；未判断显示未知，没匹配线索不能等价于漏测。所有比率明确是本轮确认范围的人工口径，页面判断不保存、不作入库证据。跳转候选会清空展示筛选，以便看到真实完整用例。

采纳区始终显示总选择数，最多 80 条；全选超限保持原选择并解释原因，不静默截断。内容人工核对后创建新草稿，选项变化使核对确认失效。保存中单飞并阻止离开，确定拒绝保留选项，网络/5xx 不确定结果禁止盲重试；真实成功和已有采纳记录锁定重复创建。恢复/生成/上传请求有代数与卸载保护，旧结果明确带旧条件提示，不被迟到响应改写；新轮失败不抹掉原候选。

桌面两侧并排，窄屏同组 A/B 纵向排列，原文、参数、表格在各自容器内滚动，不撑宽页面。标题 24px、分区 18px、正文/八字段/控件 16px，辅助说明使用共享字阶；沿用明暗主题成对令牌与 `prefers-reduced-motion`，语义文字在实际背景上至少 4.5:1。历史 benchmark 只读查询作为次要入口，本人作业恢复链接不隐式生成；用例页新页打开以保护当前草稿。

### 修改代码文件与作用清单

- `frontend/src/components/compare/ModelCaseCompareWorkbench.vue`、`CompareCaseCard.vue`、`styles/views/model-case-compare.css`：三分区、八字段/全文/扩展、人工依据、采纳保护与明暗/窄屏布局。
- `frontend/src/utils/modelCaseCompare.ts`：码点证据、保守完整对照、类型保留与人工统计，不增加业务裁判或自动合并。
- `frontend/src/views/{ModelCompare,HistoricalModelCompare,Cases}.vue`、导航/搜索/生成记录组件：默认工作台、只读旧历史、本人恢复和新页入口。
- `frontend/src/api/{types,http}.ts`：只读准备、实际参数/结果类型及可停止页面等待的异步链路。
- `frontend/tests/modelCaseCompare.test.mjs`、`model-case-compare-fixture.html`、`e2e/modelCaseCompare.spec.ts`：真实组件的纯内存交互、乱序/单飞/保存边界和 1440/1280/390px 明暗主题、16px 与对比度门禁。

PRD V1.79、API V2.83；实际隔离验证见双模型对比验证报告。未访问生产或真实模型，不把截图与本地回归当成生产部署或模型质量结论。

## V1.22 MCP 中心信息分层（2026-12-04）

顶部为标题、刷新目录/显式健康检查、只读边界和四项目录概览。主体分别为通道状态、可搜索筛选的工具清单、当前 API 进程 MCP 调用观察；三个区域的时间/错误/旧快照独立，不以绿点或不同快照总数制造执行成功证据。

原生/内部显示“注册检查通过”，媒体显示“目录发现通过/未启用/目录发现失败”；未启用中性，缺结果未知，不展示静态沙箱/数据库文案为真实探测。权限、风险、确认和登记标签不能推断当前会话已授权；未知字段不默认只读或已启用。

搜索与通道/权限/登记筛选只作用于已读目录，不改上方检查与统计。工具说明保留多行预览，抽屉提供完整说明、顶层参数/输出摘要和原始 JSON，不补造源码、样例或执行入口。打开时深复制契约，独立目录代数标识刷新后的旧内容；即使同一毫秒读两次仍可区分。关闭恢复键盘焦点，通道筛选入口移交焦点至工具标题。

调用区明确当前进程、无原生工具、重启清空与多副本不合并；精确 ID 关联，真实零值与未读取/缺失分别显示。熔断只显示快照，不用前端倒计时冒充恢复；实际回合给出智能体历史轨迹入口。媒体配置只链接原管理 Tab，保留单一表单和密钥只写不回显边界。

标题 24px、分区 18px、正文/说明/徽标/控件/JSON 16px，复用主题语义色并核对实际 alpha 合成后的文字对比度至少 4.5:1。桌面为信息行，窄屏转换信息块/单列，不隐藏说明、超时、权限或调用口径。调用表和原始 JSON 独立滚动，不撑宽页面；键盘可见焦点与 Drawer 限宽保留。

### 修改代码文件与作用清单

- `frontend/src/views/McpCenter.vue`、`styles/views/mcp-center.css`：观察分层、清单筛选、字段/状态标签、独立加载/错误与响应式布局。
- `frontend/src/components/drawers/McpToolDetailsDrawer.vue`、`utils/mcpCenter.ts`：完整字段/Schema/权限/恢复 JSON、缺值/日期/精确指标和契约旧快照。
- `frontend/src/views/AdminProfiles.vue`、`api/{http,types}.ts`：既有设置深链、strict 全量目录和既有进程内指标，不改运行时接线。
- `frontend/tests/mcpCenter.test.mjs`、`mcp-center-fixture.html`、`e2e/mcpCenter.spec.ts`：只读内存样例、真实壳层/组件、时序/身份/HTTP 及 1440/1280/390px 明暗布局与对比度。
- PRD V1.80、API V2.84、`AGENTS.md` 与 MCP 中心整改验证报告：展示契约和实际门禁；不改生产配置/数据、不执行真实 MCP 或模型，不把截图当成上线证据。

## V1.23 审计日志信息分层（2026-12-04）

页头保留管理后台标识、26px 标题、简短用途说明与只读标签。筛选和操作记录分别放入主题卡片，区块标题使用共享字阶，正文、操作摘要、表格、按钮、日期/选择/文本输入、明细与 JSON 均不低于 16px。沿用既有壳层、间距、圆角及明暗语义令牌，不重做导航或增加统计图表。

筛选桌面三列排列发生日期、操作类型、对象 ID，底部左侧放快捷日期，右侧重置/查询；中屏日期占整行，手机单列。筛选变更只标明待查询，不在选择动作时自动提交；点击重置会发起默认查询。目录失败在筛选区独立提示和重试，也允许输入真实动作标识。主色按钮背景/文字使用成对令牌，辅助、错误、警告、链接及详情文字在真实明暗背景上至少 4.5:1 对比度。

结果区显示总数、已成功条件、浏览器时区和真实读取时间，刷新只针对当前成功页。表格按发生时间、操作人、操作、操作对象、来源 IP、详情排列；长名称折行，中文动作和原标识分层，完整操作人 ID 不占主表，完整对象 ID 在详情中保留。表格限高内部纵/横向滚动，表头固定且滚动容器有可见键盘焦点；手机改为限高卡片区，保留时间/人/对象/IP 和独立详情按钮，不把全页拉成 50 条长卡片。

分页位于记录区外，显示当前范围、每页 50 条及真实页码，不累积追加历史页。成功换页/新筛选将纵向位置复位到首条，同页刷新保留阅读位置；请求失败不移动旧页。首次读取、真正空结果、空页超出总数与读取失败分别展示，有数据时加载/失败明确保留旧成功条件与页码，未知总数不显示为零。

详情抽屉宽度 `min(720px, 100vw)`，元信息桌面两列、手机单列。完整 ID 和多行明细可折行，JSON 保留原格式并在抽屉内部限高/横向滚动，不撑宽页面；`0`、`false`、`null`、空字符串与未知嵌套字段可见，空对象和缺失明细不能混称。纯文本显示并对明确凭据字段展示脱敏，不补造业务结果；刷新时标明打开快照已过期，关闭恢复原触发按钮焦点。

正在读取的同条件按钮显式禁用，handler 同时单飞，新条件仍可接替旧请求。身份/角色/停用变化、服务端 401/403 和卸载清除旧日志与详情，旧响应不能回写；同身份资料刷新不丢草稿。尊重 `prefers-reduced-motion`，不增加伪倒计时或执行反馈。

### 修改代码文件与作用清单

- `frontend/src/views/AdminAudit.vue`、`styles/views/admin-audit.css`：筛选/列表分区、固定表头与手机卡片、真实分页和 16px 主题布局、快照与请求保护。
- `frontend/src/components/drawers/AuditLogDetailsDrawer.vue`：完整只读信息、原始时间、真实空值与 JSON，抽屉限宽及内部滚动。
- `frontend/src/utils/adminAudit.ts`、`utils/auditActions.ts`、`api/adminConsole.ts`：既有接口参数、日历日期、真实/未知数据投影、取消信号、完整深复制展示与凭据脱敏。
- `frontend/tests/adminAudit.test.mjs`、`admin-audit-fixture.html`、`e2e/adminAudit.spec.ts`、`e2e/adminConsole.spec.ts`、`ui-full/run.mjs`：真实 App/MainLayout/页面的纯内存筛选/分页/详情、错误/身份/时序，以及 1440/1280/390px 明暗布局、16px 和对比度门禁。
- PRD V1.81、`AGENTS.md` 与审计日志整理验证报告：展示边界和真实验证。API V2.84、Agent V1.7.22 不变；不改后端鉴权、运行时 Skill/MCP、数据库、质量门禁或生产配置/业务数据，不把本地截图当成线上页面。

## V1.24 知识库工作台分层（2026-12-04）

沿用现有壳层，页头为 26px 标题、简短用途说明和刷新/新建入口；当前库卡片放可搜索选择器、类型、核心标记、按需图谱和上传。完整 ID/创建人/时间在展开信息中展示。LightRAG 库采用 280–310px 文档目录与弹性工作区两列，1100px 以下堆叠，外部 Chat 库只显示试问与参考问答，避免展示无效本地文档/图谱控件。

文档区将状态统计、局部筛选、可滚动列表和分页分离。目录最多每页 20 篇，明确“已读取/本地筛选”的范围及读取时间；状态用主题成对语义色，未知状态保留。选中文档的状态底色先与实色卡片合成，避免透明叠色使对比度下降。文档正文、元信息、按钮、徽标、选择器、输入和 ID 均为 16px；长文件名折行，正文完整预览，不继承旧两行摘要截断。

正文预览、检索验证、参考问答三个页签各有自己的加载/错误/旧快照。正文片段内部限高滚动，字符数与片段 ID 明确是预览估算，不画伪向量投影。检索表单明示模式、Top-K、手动提交及调用成本边界；结果显示成功请求快照、实际来源、完整正文/真实来源 ID、按服务端顺序的召回，不绘制假重排。单次参考核对展示依据与版本，缺失指标用“—”，真实零为“0.00”，含混匹配不标绿成功。

参考集卡片提供名称、版本、条数与 ID，候选弹窗保留完整问题/答案/来源，生成与保存独立。上传失败留文件，候选失败留旧批次，写入未确认明确提示先核对目录再重试。确认框固定实际知识库/文档/集合，进行中不假装可取消已发送写请求，也不能切库/离页；放弃未保存候选须明确确认。

图谱不改类型分簇布局和既有数量上限，只加强独立读取/旧快照与主题、窄屏布局。SVG 根据 ResizeObserver 测得的实际画布适配比例反向补偿字号，重置视图标签的实际屏幕尺寸至少 16px；卸载释放观察器。所有页面、弹窗和图谱保持内部滚动、可见键盘焦点与视口限宽，不牺牲手机正文可读性。

明暗背景上的正文、辅助、错误、警告、状态和主色控件文字实际合成对比度至少 4.5:1。测试需正确解析 rgb/rgba 和 `color(srgb …)`，不能把归一化色值误当 0–255 或忽略透明背景。尊重既有减少动态效果设置，不增加进度估算、假刷新反馈或新的全局主题规则。

### 修改代码文件与作用清单

- `frontend/src/views/Kb.vue`、`styles/views/kb-workbench.css`：信息层级、两列/堆叠、16px 完整正文、真值/未知值、显式查询与独立状态。
- `frontend/src/components/modals/{UploadKbDocModal,UploadGoldQaModal}.vue`、`components/drawers/KbGraphDrawer.vue`：上传/确认边界、图谱实际字号和窄屏布局。
- `frontend/src/utils/kbWorkbench.ts`、`composables/useKbResource.ts`、`api/{http,types}.ts`：真实响应投影、旧快照、单飞与代数保护，不补造展示数据。
- `frontend/tests/kbWorkbench.test.mjs`、`kb-workbench-fixture.html`、`e2e/{kbWorkbench,networkResilience,datasetsAudit,validationMessage}.spec.ts`：真实壳层组件、身份/时序/错误、1440/1280/390px 明暗布局、全文、SVG 实际字号与对比度回归；旧目录夹具与实际字段对齐，黄金 QA 选择和错误翻译断言不变。
- PRD V1.82、API V2.85、LightRAG 方案 V1.2、`AGENTS.md` 和知识库优化验证报告：产品/字段/展示边界与真实验收；不以本地截图证明生产部署或真实模型质量。

## V1.25 用例资产与历史报告（2026-12-05）

资产页沿用主界面壳层和主题令牌，页头说明资产快照，概览标明服务端统计范围；检索与结果分卡，分类、测试策略和来源分别列出。详情以完整多行文本呈现业务字段，标签编辑具有具名添加按钮、未保存提示和覆盖提醒；查重明确仅为候选。筛选输入、正文和表格为 16px，窄屏单列，宽表在内部横向滚动并固定详情操作列。

历史报告页突出停用评测的只读边界，类型与完整任务 ID 通过表单显式查询；列表卡片展示类型、时间和任务 ID，进入详情后返回列表保留已提交筛选与页码，失效页码按真实总数回退。分享链接不显示需登录的返回列表入口，详情与 Markdown 沿用已有令牌，列表上下文不传播分享令牌。运行参数以可展开的格式化文本呈现。未知数值用“—”或“未知”，不绘制缺失维度的雷达图，不虚构默认 K 或截断压测错误率。

报告正文与控件使用 16px，手机下图表、筛选和样本分组适应实际宽度；雷达和时序图的文字为 16px，随明暗主题更新并监听容器尺寸。手机雷达缩放并使用简短标签，避免文字裁切；表格只在面板内部横向滚动。详情与列表的加载/错误状态区别显示，不把本地验证等同线上验收。

### 修改代码文件与作用清单

- `frontend/src/views/{CaseAssets,Report}.vue`：分区、信息层级、交互状态、移动端滚动与主题字阶。
- `frontend/src/components/charts/{RadarMetricsChart,StressSeriesChart}.vue`：图表标签/网格随主题和容器变化，缺失错误率保留为空。
- `frontend/src/api/{http,types}.ts`：已有报告筛选参数与退化字段类型。
- `frontend/tests/{case-assets-fixture,report-integration-fixture}.html`、`tests/e2e/{caseAssetsWorkbench,reportIntegration,assetsReportsShell}.spec.ts`：隔离交互与真实主布局、分享、图表和明暗/手机回归。
- PRD V1.83、API V2.85 和 `AGENTS.md`：产品边界与实际验证；不修改生产数据或将隔离截图作为上线证据。

## V1.26 用例候选生成范围与补漏（2026-12-06）

在候选表前单独展示本轮范围：批次状态、未读取来源、候选关联线索分别说明，不以单一百分比或颜色暗示真实覆盖。缺口可折叠分组，勾选或粘贴后按同一内容预览和提交；长原文折行并在片段内滚动，超限拒绝提交并解释拆分方式。已确认基线的无关联条目在覆盖抽屉勾选，和“自动关联候选”保持独立。补生成按钮明确等待状态和追加数量；完成提示仍未入库，原候选/选择不变，离开原草稿时仅保留后台作业记录。

### 修改代码文件与作用清单

- `frontend/src/components/cases/CaseGenerationGaps.vue`、`components/drawers/RequirementCoverageDrawer.vue`：16px 正文、具名复选框、可核对原文、折叠与窄屏内部滚动，区分状态与关联线索。
- `frontend/src/views/Cases.vue`、`utils/caseSupplement.ts`：快照、单飞、异步目标保护以及补生成与采纳分离。
- `frontend/tests/{case-generation-gaps-fixture.html,caseSupplement.test.mjs}`、`e2e/casesAudit.spec.ts`：片段拼接边界、真实组件和隔离 HTTP 时序回归。产品与接口见 PRD V1.84、API V2.86。

## 本次修订代码文件与作用清单（2026-12-07 · 调度中心）

| 修改文件 | 作用 |
| --- | --- |
| `frontend/src/views/Dispatch.vue` | 工作台布局、独立读取、设置草稿和写入状态提示；拆除星图上的旧控制坞。 |
| `frontend/src/components/dispatch/{DispatchStarMap,DispatchAuditDock,DispatchGanttDrawer}.vue` | 真实拓扑与进度、顺序事件列表、日期时间及近期任务区间。 |

## 本次修订代码文件与作用清单（2026-12-07 · 调度中心卡片对齐）

| 修改文件 | 作用 |
| --- | --- |
| `frontend/src/views/Dispatch.vue` | 顶部作业队列与领取设置卡片桌面等宽等高、更新时间贴底；清除网格相邻面板的多余上边距，保留窄屏单列。 |
| `frontend/tests/e2e/dispatchIntegration.spec.ts` | 回归桌面卡片尺寸与更新时间位置、390px 窄屏堆叠。 |

## V1.29 智能体任务与生成范围（2026-12-08）

任务卡用新标签打开可信任务对应的用例集或生成记录；确认卡优先呈现来源类型、数量和策略，未知处理范围明确提示，原文不放入展开的规格详情。用例草稿独立展示批次完整性及来源裁剪，明确批次不是分支覆盖；没有可用摘要时显示未知。用户输入原文后仍需等待候选并逐条人工采纳。

补充输入区使用明暗主题表面、正文和边框令牌，正文 16px；窄屏允许控件换行，长输入在控件内部处理。

### 修改代码文件与作用清单

- `frontend/src/components/agent/loop/{TaskRunCard,ToolInteraction}.vue`、`agent/loop/taskPresentation.ts`：任务卡链接与确认摘要。
- `frontend/src/components/cases/AgentGenerationScopePanel.vue`、`views/Cases.vue`：范围、补充输入及人工采纳入口。
- `frontend/tests/e2e/{agentLoop,casesAudit}.spec.ts`：链接、来源裁剪、迟到结果与明暗窄屏的隔离浏览器回归。

## V1.30 任务进度跟随入库状态（2026-12-12）

智能体任务卡在用例仍待审核时显示「用例已生成，等待确认入库」。用例集确认入库后，同一张卡显示「已完成」和「用例已确认入库」。任务详情的当前进度和时间线使用同一口径。草稿、超时取消和与入库无关的进度句保持原样。

确认卡在任务仍在排队或执行时写「实际处理范围待生成后确认」。生成结束后改为已保存的批次和来源裁剪；历史任务没有这些明细时写「没有生成范围明细」，不编造未处理段落。

## V1.31 需求变更影响说明（2026-12-14）

需求变更分析分别显示受影响集合数、去重后的用例数和关联原因。同一用例可对应多个修改或删除原因。返回明细截断时提示继续核对，页面每类差异最多展示 20 条需求，并最多展示前 50 条关联原因；没有命中不代表未关联或新增需求没有风险。

## V1.34 登录与导航说明（2026-12-14）

登录页的「如何申请账号」打开申请说明，忘记密码说明联系管理员或通过团队流程重置。知识库侧栏与顶部标题使用同一名称。

### 修改代码文件与作用清单

- `frontend/src/views/Login.vue`、`frontend/src/router/index.ts`：调整文案与标题；不改变登录或路由权限。
- `frontend/tests/e2e/loginFlow.spec.ts`：检查申请、重置指引与知识库标题。

## V1.35 评审负责人选择（2026-12-14）

负责人下拉支持搜索；成员读取失败时在原位置显示原因与重试入口。评论、AI 评审和版本摘要明确是最近返回的记录数。

### 修改代码文件与作用清单

- `frontend/src/components/drawers/CaseReviewFlowDrawer.vue`：成员搜索、错误恢复与最近记录范围提示。
- `frontend/tests/e2e/casesAudit.spec.ts`：验证跨页选择和失败重试。

## V1.36 评审来源、入库状态与覆盖证据（2026-12-15）

评审来源选择在开始评审之前展示；结果按后台实际范围标记。历史确认方式未知时明示未知。覆盖面板独立提示待复核旧关联，不把它们计入覆盖数字；人工核对面板不预选，不把历史关系呈现为自动匹配的百分比。

### 修改代码文件与作用清单

- `CaseReviewDrawer.vue`：显示来源、截断和手动开始入口。
- `CaseReviewFlowDrawer.vue`：分别展示人工评审通过、直接入库及历史未知。
- `RequirementCoverageDrawer.vue`：显示待复核关系与当前用例名称，支持逐项人工确认。

## V1.37 用例入口与确认期限（2026-12-16）

智能体任务卡在用例待确认、已确认入库或已废弃时，链接文案为「查看用例集」。有集合 ID 时打开该集合，否则按任务 ID 由用例页定位。执行失败仍写「查看生成记录」。

用例页顶栏：仍在确认期内的草稿显示「草稿待审」和剩余小时。`expires_at` 已过但状态尚未被扫描改为取消时，显示「确认已超时」，确认、废弃和编辑入口关闭。已确认显示「已入库只读」。已废弃显示「已废弃只读」，不使用已入库文案。加载中的草稿不提前显示只读结论。

### 修改代码文件与作用清单

- `frontend/src/agent/loop/taskPresentation.ts`：终态用例任务继续打开用例页。
- `frontend/src/views/Cases.vue`：确认期限和只读说明。
- `frontend/tests/agentLoop.test.mjs`、`frontend/tests/e2e/agentLoop.spec.ts`、`frontend/tests/e2e/casesAudit.spec.ts`：链接、超时和废弃文案回归。

## V1.38 工作台层次与窄屏操作（2026-12-17）

**全局**　登录与工作台共用薄荷绿色的勾选标记。深色使用深蓝底、浅色正文和薄荷绿主操作。表格、会话与输入框保持清晰底色，浮层保留阴影。折叠导航后仍能退出。中屏展开覆盖在内容上，收起后不改变桌面设置。手机导航与会话菜单可用 Esc 关闭，并将焦点交还原按钮。

**智能体**　会话标题、时间与工作区信息分层。空会话优先展示输入框，三个示例供用户填入草稿。已有非空纯文字按原样保留，示例另起一行，同一句不重复追加。仅有空白或已有附件时提示并将焦点还给输入框，不改写原稿。提交中和结果待核对时停用示例。用户自行发送消息。会话勾选与打开会话的键盘操作互相独立。

**用例与历史数据集**　集合状态、保存和确认操作相邻。新增、评审和筛选随容器宽度排列。搜索框聚焦保持宽度。用例集目录只有一页时隐藏翻页控件，多页筛选继续走服务端。输入关键词后立即翻页时，使用当前关键词和目标页发起一次查询，取消仍在等待的延迟搜索。窄屏仅限制目录列表高度，工作台可滚动至分页和批量操作。勾选框区分未选、部分选中与全选，行选择和 Shift 连选仍交给原表格。编辑、审核与入库条件沿用 V1.37。

**向导与搜索**　用例推导和数据合成抽屉在窗口变窄时同步缩至屏宽，最大宽度 640px。步骤条标出当前步骤，合成模式可见选中状态。手机上测试策略分两列，正文在抽屉内滚动。深色下的输入框和选择框以更深底色和可见边框区分可编辑范围。全局搜索支持触屏关闭。点击打开后将焦点归还按钮，快捷键打开后将焦点归还原控件。

**登录、工作区与管理**　健康探测的文字与状态色一致，短窗口能滚到提交按钮。工作区文件标题和操作分开排布。概览的任务条按数量比例绘制，零值不着色。最近操作只在表格内横滚。

### 修改代码文件与作用清单

以下路径相对 `frontend/`。

- `src/styles/{tokens,base,liquid-glass}.css`、`src/naive-theme.ts`、`src/{App.vue,main.ts}` 统一主题、组件与中文界面。
- `src/layouts/MainLayout.vue`、`src/components/common/BrandMark.vue`、`src/utils/keyboard.ts` 和 `src/components/search/GlobalSearch.vue` 提供响应式导航、品牌标记、平台快捷键提示和搜索关闭操作。
- `src/composables/useScrollTimeline.ts`、`package.json`、`package-lock.json` 改用浏览器原生滚动和可见性观察，移除 GSAP 依赖。
- `src/views/{Login,Agent,UserWorkspaces,AdminOverview}.vue` 调整登录、会话、工作区文件选择和管理概览。
- `src/components/agent/MarkdownView.vue`、`src/components/agent/loop/{AgentWorkspace,AgentComposer,TraceWorkspace}.vue`、`src/styles/components/agent-loop.css` 对齐智能体界面、图示主题与示例交互。
- `src/views/{Cases,Datasets}.vue`、`src/components/common/GridCheckbox.vue`、`src/styles/components/{grid-directory,grid-toolbar,grid-footer}.css` 共用目录、工具栏、勾选与页脚样式。用例目录翻页取消未触发的延迟查询。
- `src/components/cases/{CaseFolderTree,CaseGenerationWizard,CaseTableFooter}.vue`、`src/styles/views/{cases,case-folder-tree,case-generation-wizard}.css` 调整目录分页、自检信息、表格及向导对比度。原 `src/styles/views/case-table-footer.css` 并入共用页脚。
- `src/components/datasets/{DatasetAiGenDrawer,DatasetListFooter,DatasetMetricsStrip,DatasetRow,DatasetTreeSidebar}.vue` 统一数据集勾选、目录、合成模式、筛选与分页布局。
- `src/styles/components/generation-drawer.css` 为两种生成抽屉提供步骤条、选项、窄屏布局和底部操作样式。
- `tests/e2e/{adminConsole,casesAudit,casesToolbarLayout,layoutResponsiveFixes,loginFlow,reportIntegration}.spec.ts` 验证界面尺寸、颜色、滚动、输入保护与键盘操作。

## V1.39 用例生成确认卡（2026-12-17）

确认卡在现有交互区展示条数上限、策略、模型、来源类型和文本字符数。超过 20,000 字符的文本在确认前就提示拆分。长模型名允许换行，参数详情省略原文。来源文件在解析完成前不估计长度，生成后展示 Worker 的实际裁剪和批次结果。旧卡片没有模型时不补造默认名称。拒绝、过期、取消、失败和已确认分别展示，任务状态由实际回执决定。

### 修改代码文件与作用清单

- `frontend/src/agent/loop/taskPresentation.ts` 兼容新旧来源字段，按码点核对长度和实际范围。
- `frontend/src/components/agent/loop/ToolInteraction.vue` 展示模型、超长提醒与确认结果。
- `frontend/tests/agentLoop.test.mjs` 和 `frontend/tests/e2e/agentLoop.spec.ts` 验证资料省略、拒绝单次提交和完成后的范围切换。

## V1.41 评审指派与导入恢复提示（2026-12-18）

### 修改代码文件与作用清单

- `frontend/src/components/drawers/CaseReviewFlowDrawer.vue` 根据当前登录账号的灰度模式提示负责人留空时的去向。`off` 和 `audit` 显示“留空默认指派给自己”，`enforce` 显示“留空进入负责人待处理队列”。选择框留空时仍省略指派字段。
- `frontend/src/views/DatasetCatalog.vue` 在账号或权限失效的失败作业旁说明重新提交路径和独立复核要求，不显示“重试导入”按钮。
- `frontend/tests/e2e/casesAudit.spec.ts`、`frontend/tests/e2e/rolePortal.spec.ts` 通过真实路由与隔离接口校验上述提示、按钮和提交内容。

## V1.42 光学测试台视觉体系（2026-12-19）

本轮在不改变产品范围、权限、路由、数据口径与入库门禁的前提下，把前端统一到“反泛白液态玻璃 80/20 × Apple Pro 深钛黑”视觉语言。密集工作台仍以扫描和编辑效率优先，强材质集中在登录、智能体空态和两个概览入口。

**全局与主题**　浅色使用 `#DCE3EC` 冷银底板、暖琥珀/翡翠薄荷/柔瑰粉/晴空蓝四色弥散和半透明玻璃表面；深色切换为 `#050608` 深钛黑、低透明光学层和 `#E2D4B7` 香槟钛金。`html` 持有底色，`body` 透明，`App.vue` 挂载唯一的固定 `.ambient-mesh`；全局使用 `overflow-x: clip`，不再用 `hidden` 杀死 sticky。正文、输入框、表格维持 16px，对话 17px；明暗文字与主按钮按实际合成背景维持 WCAG AA。

**壳层与工作台**　侧栏、主工作区和顶栏使用成对边缘光、背景模糊和外阴影，导航选中态使用半透明强调底与三色光束。用例集和数据集目录树改用半透明玻璃，右侧表格仍保持稳定高对比。弹窗、抽屉和菜单统一使用语义表面，不在暗色下硬编码白底。

**入口页面**　登录页桌面采用 42/58 双栏，左侧加入四色光学舞台、流程胶囊、克制的镜头合焦插图和真实流程图示；右侧维持原生表单、键盘操作和短窗口滚动。平台概览桌面按 12 列排成 `5/4/3 + 5/7`，团队概览排成 `5/4/3 + 12`；每页首张指标卡使用唯一翡翠宝石色场，其余保持液态玻璃。窄屏依次回退为 6 列、2 列和单列，不允许整页横向溢出。

**智能体空态**　仅在无消息时展示一个 `ThinkingOrb`：纯 Canvas 2D 粒子球、零 WebGL、零新依赖，中心保留品牌标记。组件随主题令牌取色，离屏与页面隐藏时停帧，系统启用减少动态效果时只绘制静态帧，卸载时释放观察器、帧和媒体查询监听。输入框与快捷任务卡统一为玻璃表面，运行中保留三色边框光束。

**动效与降级**　遵循“一屏一主角”，登录、智能体和概览不再各自叠加多个强动效。指针镜面光斑只更新局部 `--gx/--gy` 并在动画帧内合并；触摸、减少动态效果和离开玻璃表面时不运行。所有新增动效都不得改变弹窗定位或阻塞键盘操作。

**本地隔离验证**　`npm run typecheck`、`npm run build` 与生产产物扫描通过；单测 458/458；ESLint 0 error；Chromium E2E 582/582，覆盖明暗主题、1440/390px、AA 对比度、旧浏览器夹具滚动与新增设计契约。视觉截图导出到 `frontend/test-results/visual/`，仅使用内存夹具和本地开发服务，不连接生产 API、真实模型或业务数据。

### 修改代码文件与作用清单

- `frontend/src/styles/{tokens,liquid-glass,base}.css`：更新明暗令牌、四色环境层、开源思源字体优先栈、玻璃面板、指针光斑与宝石色场，并保留旧语义变量兼容。
- `frontend/src/naive-theme.ts`、`frontend/src/App.vue`、`frontend/src/composables/useGlassSpecular.ts`：同步 Naive UI 明暗主题、挂载环境层与全局指针光斑委托。
- `frontend/src/layouts/MainLayout.vue`：液态玻璃侧栏与主工作区、三色光束导航和滚动进度。
- `frontend/src/views/Login.vue`：42/58 光学舞台、流程胶囊、镜头合焦插图与墨色/香槟主按钮。
- `frontend/src/components/common/ThinkingOrb.vue`、`frontend/src/components/agent/loop/{AgentWorkspace,AgentComposer}.vue`：空态活体、玻璃输入框与三色运行边框。
- `frontend/src/views/{AdminOverview,OwnerOverview}.vue`：非对称指标 Bento、唯一宝石色场与玻璃面板。
- `frontend/src/views/Datasets.vue`、`frontend/src/components/datasets/DatasetTreeSidebar.vue`、`frontend/src/styles/views/{cases,case-folder-tree}.css`：目录树与数据工作台材质统一。
- `frontend/src/components/modals/AgentPromptModal.vue`：附带将打开读取监听改为同步触发，保证协议档弹窗首帧前发出对应档提示词请求。
- `frontend/tests/e2e/{adminProfilesSkills,casesAudit,designSystem,reportIntegration}.spec.ts`：新增光学层、42/58 比例、深钛黑令牌、Bento 比例、手机零溢出与 `ThinkingOrb` 实际绘制像素断言；同步旧色值期望并等待真实加载完成。
- `DESIGN.md` 与本规范：同步 V1.42 令牌、布局、降级和修改清单。

本轮仅改前端视觉、样式、客户端动效与设计测试；无后端、数据库、迁移、REST/WS、模型、Skill/MCP、权限或入库门禁变化。视觉证据由本地隔离夹具与内存接口生成，不代表生产部署或真实模型验收。

## V1.43 普通对话草稿与恢复（2026-12-19）

1. 新建空稿直接聚焦。存在未发文字或附件时显示「新建将清空未发送的文字和附件」，默认聚焦「保留原稿」。按 Esc 关闭且不清空。只有「清空并新建」放弃原稿。已建会话各自保留输入。建会中再次新建说明等待原因。
2. 用户已动过原稿时，迟到的报告、搜索与工作区偏好不得替用户改写或跳转。建会时允许查看其他已有会话，原会话的结果不得抢走当前输入焦点。
3. 已知专家失效时提示重新选择。正文或整帧过长提示拆分，附件超量提示移除多余附件。错误保留在原会话。修改后由用户主动发送。
4. 等待首次订阅、等待回执和结果待核对分别提示。等待中禁用重试。待核对时保留编辑能力，禁用普通发送，说明重试沿用原内容与原选择。原命令结算后恢复普通发送。

### 修改代码文件与作用清单

- `frontend/src/views/Agent.vue` 复用确认对话框。`frontend/src/components/agent/loop/AgentWorkspace.vue` 和 `AgentComposer.vue` 沿用现有提示、快捷卡与输入控件。
- `frontend/tests/e2e/agentDraftRecovery.spec.ts` 验证默认焦点、取消、快捷卡、跨会话输入和状态恢复。原有布局与手机抽屉测试继续执行。
