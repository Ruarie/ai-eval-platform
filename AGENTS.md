# AI 测试与评估平台 — AI Agent 行为规范与工程指南 (AGENTS.md)

> 版本：V3.10 ｜ 审查日期：2026-12-19（部署修复：`docker-compose.yml` 的 `api` 环境重复注入 `MODEL_BLOCK_PRIVATE_ENDPOINTS` / `MODEL_ALLOWED_PRIVATE_HOSTS`，`docker compose config` 拒绝重复键，`deploy.sh` 在「校验 H5 生产检查点与沙箱网络配置」退出，b180569a 的 Deploy 因此失败。删除重复项并新增重复键契约测试；无接口、权限或迁移变化。）

> 版本：V3.09 ｜ 审查日期：2026-12-19（前端光学测试台收口：界面图标统一为线性 SVG（新增 `GlyphIcon`），MCP 契约弹窗与工具清单的 Emoji 图标和硬编码彩虹色改为语义令牌，雷达图系列色与等宽字体改读令牌，生成图片预览锁宽高比并柔焦合焦，`ThinkingOrb` 粒子按画布缩放，报告页评分维度不再锁死等宽三列；窄屏批量操作条不再悬浮，避免遮住最后一行。含上一轮未提交的双液态玻璃壳层、132° 镜面薄膜与柔焦页签转场。契约见 DESIGN.md V1.49；无后端、数据库、REST/WS、权限或迁移变化。）

> 版本：V3.08 ｜ 审查日期：2026-12-19（用例首轮后有界自动补漏：`/cases` 推导向导新增默认关闭的显式选项，开启后按首轮已选候选的确定性证据缺口自动调用一次既有补生成队列，最多追加 12 条候选；不递归补第二轮、不覆盖人工编辑、不自动保存或入库。复用现有接口与权限，无 REST/WS、权限或迁移变化；契约见 PRD V1.112、API V2.109 不变。）

> 版本：V3.07 ｜ 审查日期：2026-12-19（用例工作台候选证据与定向补漏：`/cases` 推导向导按当前已选候选实时显示真实规则编号/词面线索、结构/来源/重复提示和反向/边界/状态分支缺口，并复用既有补生成队列逐缺口补漏；规则编号兼容 `FR-01`/`FR 01`/`FR01`，普通量词不再冒充边界证据，带状态码或明确界面信号的短预期不再误报笼统。保留 `/pilot` 与 V3.06 反馈持久化，无 REST/WS、权限或迁移变化；契约见 PRD V1.111、API V2.109 不变。）

> 版本：V3.06 ｜ 审查日期：2026-12-19（线上 QA 修复：受控试点反馈改为服务端单成员幂等存储并补管理员聚合；`/api/health` 区分部署目标与复用镜像提交；旧 `/ws/agent` 校验后先握手再返回 4400。新增迁移 `c8f4a7e2b901`，契约见 API V2.109、PRD V1.110。）

> 版本：V3.05 ｜ 审查日期：2026-12-18（受控试点异步恢复修复：解析请求局部控制器与上传令牌、超时查询后恢复轮询、保存/回执/监测运行代数隔离、基线半成功后复用已确认版本。职责：前端 `/pilot` 并发状态与恢复；无接口、权限或迁移变化；契约见 PRD V1.109、API V2.108 不变；验证见文末。）

> 版本：V3.04 ｜ 审查日期：2026-12-18（受控试点命名补强：粘贴/上传来源增加可编辑需求名称，缺省从正文一级标题或文件名推导，并贯穿草稿、基线、Excel 与本地记录；目标条数明确为生成上限。契约见 PRD V1.108、API V2.108 不变；无后端接口或迁移改动；验证见文末。）

> 版本：V3.03 ｜ 审查日期：2026-12-18（受控试点工作台：新增前端 `/pilot` 单场景路径，内置脱敏样例、粘贴/文件与公开 GitHub Issue 只读来源；确定性证据/分支线索、核心字段编辑、人工选择保存、Excel 导出、本地脱敏反馈与报告；失败/超时诊断及保存回执恢复。Owner/Admin 可启用需求版本监测与改版影响，成员仅保存本人草稿并导出；复用现有接口，不新增 REST/WS 路径、字段或迁移。契约见 PRD V1.107、API V2.108 不变；验证见 `docs/AI测试与评估平台-受控试点工作台.md` 与文末。）

> 版本：V3.02 ｜ 审查日期：2026-12-18（三端角色回归修复。任务取消和账号回执统一裁剪，账号写入持锁复核，需求关联仅允许未到期草稿。评审队列提醒随请求关闭，重复改派按事件通知，集合写回执计算实际能力。导入执行资格在入队前检查，账号失效的作业可按原条件重新创建并追溯原作业 ID。契约见 API V2.108、PRD V1.106、设计 V1.41。无新增路径、顶层字段或迁移。）

> 版本：V3.01 ｜ 审查日期：2026-12-17（三端角色开发评审修订：补齐 Owner/Admin 任务取消列表与待确认草稿联动通知/审计、Owner 成员审计白名单、管理概览角色分布、个人模型元数据裁剪与凭据读取前置归属校验、Worker 最终持锁复查、目录工作台导入/发布入口及解析器 ID；无新迁移。契约见 API V2.107、PRD V1.105。）

> 版本：V3.00 ｜ 审查日期：2026-12-17（三端角色完整落地：Admin/Owner/User 权限矩阵、Owner 概览/成员/审计、评审改派与通知、角色灰度计数与 `/api/admin/role-enforcement`、MCP 健康检查限流审计、数据集目录治理工作台、Worker 能力码快照、Admin 个人模型仅元数据；迁移 `7f3c4d9e2a11` 接 `e596cd73d8ce`。契约见 API V2.106、PRD V1.104、设计 V1.40。验证结果见文末。）

> 版本：V2.99 ｜ 审查日期：2026-12-17（重构现行 PRD 与历史归档，抽离用例工作台纯数据规则并补充单测。契约版本仍为 API V2.105、PRD V1.103 编排修订 r1、设计 V1.39、Agent V1.7.27；无后端、数据库、运行时 Skill/MCP、REST/WS 或入库门禁变化。隔离验证见文末。）

> 版本：V2.98 ｜ 审查日期：2026-12-17（智能体用例生成绑定回合模型，确认卡展示生成范围，分批执行保护截断结果并检查实际业务分支。契约见 API V2.105、PRD V1.103、设计 V1.39、Agent V1.7.27。）

> 版本：V2.97 ｜ 审查日期：2026-12-17（历史轨迹优化。PostgreSQL 在最近 5,000 个事件内提取元数据，列表只聚合本页回合，详情保留目标回合的完整汇总。API V2.104、PRD V1.102、Agent V1.7.26 不变，无数据库迁移。）

> 版本：V2.96 ｜ 审查日期：2026-12-17（用例任务按次核算已知用量，超限阻止重试，迟到回执只计用量。草稿评审与手动存版在截止时刻失效。版本列表和轨迹按需读取，历史尝试次数与 token 汇总修正。API V2.104、PRD V1.102、Agent V1.7.26。无新增 REST/WS 字段或迁移。）

> 版本：V2.95 ｜ 审查日期：2026-12-17（前端工作台整理，恢复薄荷绿与深空蓝语义色，统一品牌、分档导航、登录、会话、用例与数据集操作区、生成抽屉及触屏入口。滚动效果改用原生浏览器能力。设计 V1.38，PRD V1.100、API V2.102 和 Agent 文档 V1.7.25 不变。无后端、数据库、运行时 Skill/MCP、REST 或 WS 增量。隔离验证见文末。）

> 版本：V2.94 ｜ 审查日期：2026-12-16（创始人审计修复：沙箱子 userns、WS 会话失效与旧 WS 即时关闭、模型探活权限/并发闸门、上传闸门与严格 CSV、SQL 日志脱敏、生产不播种演示、Worker 停用账号复查、评审通知关闭、用例生成批次不超 max_count、grep/外部响应时限、容器日志轮转与 CI 契约。无新 REST/WS 路径、字段或数据库迁移；仅本地 Windows 验证，Linux 沙箱真测待 CI。）

> 版本：V2.93 ｜ 审查日期：2026-12-16（确认入库或废弃后，智能体任务卡仍打开对应用例集；确认期限已过的草稿与接口一致，不再允许编辑、确认或废弃；已废弃集合的只读说明不再写成已入库。质量 warning 仍不阻断入库；AI 评审是否过期按当前修订、显式整数 `case_count` 与在途评审门禁判定。契约见 API V2.102、PRD V1.100、设计 V1.37、Agent 文档 V1.7.25。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。）

> 版本：V2.92 ｜ 审查日期：2026-12-16（线上版本测试与修复：通过只读 HTTP/静态产物/全量审计确认生产运行旧提交 ed0f4bd5；修复模型 SDK 重定向、数据集导入 DNS 固定、Nginx 50MB 上传/静态回退限制、登录深链白名单、上传超时、构建产物门禁、生产 API 文档关闭、CORS/初始化默认值与部署密钥文档；无新增 REST/WS 路径、字段或迁移，仍唯一 head `e596cd73d8ce`。线上浏览器直连被环境限制，登录后流程未执行；生产仍未部署，Deploy 因缺 `SSH_KNOWN_HOSTS` 失败。详见文末 V2.92。）

> 版本：V2.91 ｜ 审查日期：2026-12-15（全项目深度审查修复：模型端点/外部请求 SSRF 与重定向 hardening、登录限流、交互卡可见性与用量隐私、评审重排与目录并发一致性、Worker 租约/预算/心跳、子 Agent 工作区 guard、数据集导入限时解析与后台续租、前端未保存与跨目标保护、生产产物去演示数据及部署安全回归；契约见 API V2.102、PRD V1.99。无新增 REST/WS 路径、字段或迁移，仍唯一 head `e596cd73d8ce`。残留：Dispatch 旧 mock 交互逻辑保留但演示数据已从生产产物剔除；数据集导入连接阶段仍依赖系统二次域名解析；Mermaid 传递的 KaTeX 低危告警待升级；详见文末 V2.91。）

> 版本：V2.90 ｜ 审查日期：2026-12-15（生产审查修复：恢复稿重新核验来源且不继承评分，覆盖关联核对绑定正文，区分入库方式，手选已确认需求基线。部署增加就绪、Worker 心跳和迁移备份检查；若 PostgreSQL 未运行但仍有容器或 `pgdata` 持久卷则停止迁移部署。SSH 启用固定主机公钥，队列轮转。契约见 API V2.101、PRD V1.98、设计 V1.36；新增迁移 `e596cd73d8ce`，不回填历史证据。HTTPS 未切换，见安全部署方案。）

> 版本：V2.89 ｜ 审查日期：2026-12-14（入口说明与成员选择：完成 B07，部分完成 B06，并防止追加采纳回执覆盖更新后的草稿；契约见 API V2.99、PRD V1.97、设计 V1.35。通知直达具体评审请求仍待实现。）
>
> 版本：V2.88 ｜ 审查日期：2026-12-14（集成 A01–A06 与 B03：目录分页及深链、看板口径、采纳意图回执和未知结果恢复；契约见 API V2.98、PRD V1.95、设计 V1.33。迁移先升级至 65ece8a9b8d3 再至 8b70d6c1a9f2；旧客户端不传意图仍沿用旧行为。）

> **最高指示**：本文件是面向所有参与本项目的 **AI Agent 与开发者** 的最高行动指南。在编写或修改代码前，**必须严格遵守本文档所规定的架构边界、开发契约与行为红线**。
> 版本：V2.87 ｜ 审查日期：2026-12-14（废弃、删除、任务取消与到期统一关闭待审评审并更新原提醒，保留历史结论；提供显式只读历史盘点。契约见 API V2.97、PRD V1.94。）
>
> 版本：V2.86 ｜ 审查日期：2026-12-14（AI 评审对同修订在途去重，结果、历史和作业终态原子提交，租约或集合失效时丢弃迟到评分；本人可查安全耗时及实际用量。契约见 API V2.96、PRD V1.93。）
>
> 版本：V2.85 ｜ 审查日期：2026-12-14（人工评审绑定正文修订和请求快照，保留未解决修改意见，支持差异与留理由撤回；确认不能跳过待审请求。契约见 API V2.95、PRD V1.92、设计 V1.32。）
>
> 版本：V2.84 ｜ 审查日期：2026-12-14（修复需求变更影响统计：全量有效关联去重计数，保留多条变更原因，准确标记集合和明细截断；页面提示未关联风险。契约见 API V2.94、PRD V1.91、设计 V1.31。无新 REST/WS 路径、字段或迁移。隔离验证见文末。）
>
> 版本：V2.83 ｜ 审查日期：2026-12-13（全模块代码审查修复批次：`/api/admin/workspace-guards` 与媒体 MCP 配置收口管理员；评审要求修改阻断确认并关闭未完成评审请求；>80 条用例拒绝 AI 评审；协议档拒绝链路本地/元数据地址；bash 私有挂载树只暴露当前 scope；模型调用/远程执行/数据集下载增加总时限与响应上限；失败日志脱敏命令与正文；数据集来源字段不再覆盖稳定行 ID；补确认/停用/评审/沙箱/解析回归测试。契约见 API V2.93。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。本机无 Python/Docker，后端测试未运行，详见 V2.83 节。）
>
> 版本：V2.82 ｜ 审查日期：2026-12-13（管理设置在执行时生效：多个 Worker 在同一把事务锁里计数并领取，运行中的用例任务与页面 AI 不超过 `max_running_tasks`；用例任务按实测 token 和已有单价记账，超过 `default_max_usd` 停成 `BUDGET_EXCEEDED`；同步模型调用读取 `max_inflight_model_calls`，缺省仍是 8。用量中心仍只展示 token。契约见 API V2.92、PRD V1.90。设计 V1.30、Agent 文档 V1.7.24 不变。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。多副本内存检查点未改。）
>
> 版本：V2.81 ｜ 审查日期：2026-12-12（用例集确认入库或废弃后，智能体任务卡和任务详情不再继续显示生成当时的「等待确认入库」。草稿保持等待确认，超时取消等其它进度句不改写。历史行只在读取时投影，不回写生产数据。契约见 API V2.91、PRD V1.89、设计 V1.30、Agent 文档 V1.7.24。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。）
>
> 版本：V2.80 ｜ 审查日期：2026-12-08（智能体任务到用例草稿的基础闭环：确认卡展示冻结来源类别、数量和策略，任务卡依据可信回执及关联 Worker 状态打开集合或生成记录；Worker 保存不含原文的裁剪及批次摘要，集合详情按双向关联和白名单投影，草稿支持人工提供原文补生成并保护迟到响应。契约见 API V2.90、PRD V1.88、设计 V1.29、Agent 文档 V1.7.23；无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。真实脱敏试点及 I2/I3 未执行。）
>
> 版本：V2.79 ｜ 审查日期：2026-12-07（调度中心首屏队列与领取设置卡片桌面等宽等高、队列更新时间贴底；修正全局相邻面板上边距造成的错位，窄屏仍上下堆叠。仅前端布局和回归测试，无接口或业务逻辑变化，设计见 V1.28。）
>
> 版本：V2.78 ｜ 审查日期：2026-12-07（调度中心工作台：区分 Agent 用例、页面 AI、导入三类真实队列；节点心跳与治理状态分开、首次登记可接管、完整活动用例 ID 才连线。保留暂停/恢复、并发阈值与节点操作；去掉未接线策略按钮和无数据来源的指标、AI 建议。独立快照、写入确认和权限清理；契约见 API V2.89、PRD V1.87、设计 V1.27。无新 REST/WS 路径、迁移或 Skill/MCP 改动。）
>
> 版本：V2.77 ｜ 审查日期：2026-12-07（用例生成质量：提示词要求同一分支不换措辞重复，标题、步骤与预期的数字和成败一致，不发明原文没有的节点，并覆盖必填缺项和「只约束某一类」的例外。生成后精确去重之外，仅标题指纹相同且输入边界相同的近似重复会被整理掉；比较关系、关键数字、互斥动作、英文大小写和内部空格仍保留。自检新增 warning：前后矛盾、仍在的近似重复、臆造前提、分支缺口。warning 显示在原确认页自检条，不单独阻断入库。契约见 API V2.88、PRD V1.86。无新路径、数据库迁移或运行时 MCP 改动。未运行真实模型。）
>
> 版本：V2.76 ｜ 审查日期：2026-12-07（精确部署保护：目标部署在非 main 开发分支、已跟踪文件未提交或目标新增路径会覆盖未跟踪/忽略文件时停止；同步后核对 HEAD，工作流核对成功标记并要求兼容安全契约。无法证明的旧部署记录或较新的失败/取消部署不作增量基准，显式空基准在服务器保留为空以触发全量构建；修复用例表格滚动回归在数据未加载时过早检查的测试竞态。部署前验证见文末；实际发布以主干 CI、Deploy 与线上镜像核验为准。）
>
> 版本：V2.75 ｜ 审查日期：2026-12-07（补齐已有入口：智能体草稿里新建工作区与工作区页共用 60 字上限，列表失败不再显示成空目录；登录按钮只等待真实登录请求。API V2.87、PRD V1.85 不变，无新路径、数据库迁移或运行时 Skill/MCP 改动。）
>
> 版本：V2.74 ｜ 审查日期：2026-12-07（I0 用例质量试点：提供合成复核演练与脱敏试点模板；双侧完整、同条件且对应指标均经人工复核才输出配对计数，单侧事实另列。离线评测独立进 CI，工具单改不触发应用发布或备用巡检。手动部署可基于本仓库成功主干 CI 及逐提交安全路径核验，可显式全量恢复；异常业务字段和非契约错误码不作为质量证据。无业务 API、Worker、数据库、运行时 Skill/MCP 改动，未运行真实模型。）
>
> 版本：V2.73 ｜ 审查日期：2026-12-07（登录入口可靠性：`remember` 决定持久或会话 Cookie，省略时保持旧客户端的持久登录；只在本机记住用户名，不保存密码。回车与重复点击只提交一次，避免失败计数被双倍消耗。入口页去掉未使用的 Google Fonts 阻塞样式。契约见 API V2.87、PRD V1.85；无新路径、数据库迁移或运行时 Skill/MCP 改动。未改生产配置、凭据或业务数据。）
>
> 版本：V2.72 ｜ 审查日期：2026-12-06（异步质量评测与定向补生成：`agent-eval quality` 复用 Worker 作业，区分入队、执行、超时、部分结果和规则分，同源同策略双模型可选，人工核对前不统计漏测或返工。用例候选展示生成范围、未读来源和关联线索，可从显式选中片段或草稿绑定的已确认基线补生成；保留旧候选和草稿，防止同基线跨草稿及往返时的迟到响应，不自动关联或入库。契约见 API V2.86、PRD V1.84、设计 V1.26；无新增 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。隔离验证见文末；未提交、推送、部署或运行真实模型评测。）
>
> 版本：V2.71 ｜ 审查日期：2026-12-05（用例资产与历史报告整理：资产概览/筛选/详情分层，分类和测试策略分开、历史原值保留，标签整体覆盖及多人并发风险明确，查重只提示候选，回填须确认。报告类型/任务 ID 复用服务端筛选，旧评测只读和免登录分享/导出保留；缺失维度不绘制伪零雷达，RAG 未知 K/模式和退化幅度不补造，压测错误率不补零或固定轴截断。列表读取/详情请求代数、资产 401/403 清理，手机内滚及固定详情入口、正文和图表 16px，图表随主题和容器尺寸更新。契约见 PRD V1.83、设计 V1.25，API V2.85 不变；无后端/数据库/迁移/REST/WS 或运行时 Skill/MCP 增量，不改入库门禁。隔离验证见文末；未提交、推送或部署，不访问生产或真实模型，不改生产配置/凭据/业务数据。）
>
> 版本：V2.70 ｜ 审查日期：2026-12-04（知识库工作台优化：文档目录与正文/检索/参考问答分层，20 条明确本地分页，正文/控件 16px、明暗成对语义色、手机内部滚动及图谱实际字号补偿。文档复用受限安全解析并保留原件/真实失败状态；参考上传 20MiB/10000 有效行、语法/超限整体拒绝。查询标明真实引擎/降级/文档和参考集版本，精确优先/歧义拒评、缺分母为未知、真零保留，不从 hash 或合成编号猜来源；4xx/坏响应不冒充本地成功。独立读取/旧快照/单飞/取消/请求代数与身份 A→B→A 防护，写入目标固定、未知结果不自动重试、候选保存及放弃须确认。契约见 API V2.85、PRD V1.82、设计 V1.24、LightRAG 方案 V1.2；Agent V1.7.22、全员知识库权限、个人模型隔离、运行时 Skill/MCP、模型接线与入库门禁不变，无新 REST/WS 路径、数据库或迁移。最终隔离验证见文末与知识库优化验证报告；未提交、推送或部署，不访问生产或真实模型，不改生产配置/凭据/业务数据。）
>
> 版本：V2.69 ｜ 审查日期：2026-12-04（审计日志只读工作台整理：筛选统一显式查询、日历半开日期、50 条真实服务端分页/总数；主列表精简，完整 ID/原始时间/明细/JSON 移入独立快照抽屉。未知动作/类型原样，零/false/null/空文本/空对象与缺失分别保留，明确凭据仅展示副本递归脱敏。草稿/提交/成功快照分离、同条件单飞、取消/代数/身份保护，401/403 清空旧记录并撤销另一读取；换页/新筛选复位，同页刷新保留位置。正文/控件/JSON 16px、明暗成对语义色、固定表头/手机卡片与内部滚动。契约见 PRD V1.81、设计 V1.23；API V2.84、Agent V1.7.22 不变，不改后端鉴权/审计、运行时 Skill/MCP、数据库和入库门禁，无 REST/WS 增量或迁移。最终隔离验证见文末与审计日志整理验证报告；未提交、推送或部署，不访问生产或调用真实模型，不改生产配置/凭据/业务数据。）
>
> 版本：V2.68 ｜ 审查日期：2026-12-04（MCP 中心只读整改：登记目录、注册/媒体目录检查、进程内调用观察分层，各自时间/数量/错误/单飞；默认不发起健康检查，媒体发现不执行计费工具。搜索/通道/权限/登记筛选，完整输入输出/权限/恢复 JSON 契约，缺 Schema 不补造无参或源码；准确 tool_id 归因，原生不冒充 MCP 用量。身份/角色/停用变化及卸载使旧请求失效，畸形条目不当正常空，详情深复制并用独立代数识别旧快照。媒体配置复用 `/admin/profiles?tab=mcp` 原表单，不另建接入入口。正文 16px、明暗语义色和手机内部滚动。契约见 API V2.84、PRD V1.80、设计 V1.22；不改后端鉴权、AgentLoop、运行时 Skill/MCP、数据库或入库门禁，无 REST/WS 增量或迁移。实际验证见文末与 MCP 中心整改验证报告；未提交、推送或部署，不调用真实模型或改生产配置/凭据/业务数据。）
>
> 版本：V2.67 ｜ 审查日期：2026-12-04（同需求双模型用例工作台：只读准备本人原文与码点证据，确认规则后复用 Worker 对比队列；两侧统一来源/策略/条数/提示，消费时复查真实账号和当前个人模型授权，当前连接不持久化。完整八字段/真实扩展与保守一对一对照，编号/词面只作线索、预期文字不同不自动判冲突；人工覆盖须关联具体用例，失败侧保持未知。逐条选取最多 80 条保存新草稿，不继承结构分/人工判断、不绕过入库门禁；来源/乱序/单飞/不确定保存/历史裁剪/已有采纳保护，修复第 81 条被拒绝后原生复选框仍假勾选。正文 16px、明暗/手机与对比度门禁。旧 benchmark 只读深链保留，默认新工作台，用例页新页打开保护原草稿。契约见 API V2.83、PRD V1.79、设计 V1.21；Agent V1.7.22、运行时 Skill/MCP 不变，无 WS/数据库增量或迁移。最终隔离验证见文末与双模型对比验证报告；未提交、推送或部署，未调用真实模型或改生产配置/凭据/业务数据。）
>
> 版本：V2.66 ｜ 审查日期：2026-12-04（用例质量看板优化：四项生成/入库概览与历史评审分层，成功占比不作模型评级、AI 分不冒充当前版本门禁；明确全员 Task 样本、1000 次聚合上限、最近 50 条局部筛选和 UTC 创建日/累计确认口径。生成/确认独立双柱共用尺度，零点不画假活动，确认超过生成不裁剪，完整 7/30/90 天可滚动及键盘选日；失败运行也可下钻记录，集合深链独立编码。旧快照、请求乱序、同区间刷新单飞及卸载保护，正文/表格/输入 16px 与明暗语义色。契约见 PRD V1.78、设计 V1.20；API V2.82、Agent V1.7.22 不变，无 REST/WS/数据库增量或迁移，不改后端统计、模型、Skill/MCP 或入库门禁。最终前端 typecheck/build、203/203 单测、lint 0 error/65 条存量 warning、CI=1 E2E 279/279 与既有指标 API 专项 5/5 通过；隔离样例不访问生产或真实模型，未提交、推送或部署。）
>
> 版本：V2.65 ｜ 审查日期：2026-12-04（发布回归稳定性：PR #397 首轮前端浏览器门禁 255/256，追加保存重试场景在真实保存请求尚未到达时读取请求体失败。夹具注入 250ms 延迟先复现，再改为等待真实 `source_job_id` 请求、最近采纳关联和候选关闭，保留恰好两次保存及两条用例、不重复追加断言；延迟场景连续 3 次通过、生成记录专项 20/20，typecheck/build、195/195 单测与 lint 0 error/65 条存量 warning 通过。仅修改测试和验证文档，不改业务、接口、模型、迁移或质量门禁。当前实际工作流按路径运行 PR CI；发布须核对当前头提交的 PR 门禁、主干 CI、Deploy 与线上实际版本，不将测试通过或已推送当作已上线。未改生产配置、凭据或业务数据。）
>
> 版本：V2.64 ｜ 审查日期：2026-12-04（用例安全与评审可靠性优化：Excel 全部导出字符串显式存文字，避免公式/错误值与往返丢失；导入复用 Office ZIP 安全预检，只读单遍实际行扫描，保持 10MiB/2000 有效用例与首张匹配工作表规则。Worker 评审补子模块、分类、测试类型及真实扩展字段，来源缺口须原文证据，未定义规则不作为硬缺陷；模型/思考参数、分数解析、80 条上限和入库门禁不变。评审抽屉按目标/请求代数防乱序与连点，未保存/在途操作不调用模型，显示版本/全部条数与历史结论，成功同步用例页提示；检查类型分离，不伪造结构字段。正文 16px，语义颜色跟随明暗主题，对建议文字补 4.5:1 对比度门禁。契约见 API V2.82、PRD V1.77、设计 V1.19、Agent V1.7.22；无 REST/WS/数据库增量或迁移，未改运行时 Skill/MCP。最终验证见文末与优化报告；未提交、推送、部署，不改生产配置、凭据或业务数据。）
>
> 版本：V2.63 ｜ 审查日期：2026-12-03（生成记录采纳回归稳定性：首次主干 CI 的 238 项浏览器回归中，237 项通过，1 项在点击保存后立即读取尚未记录的请求体而失败。生成与历史对比两处采纳测试改为等待真实 `source_job_id` 请求及新草稿展示，并断言最近采纳关联；夹具注入 250ms 保存请求延迟，两个场景各连续 3 次通过，专项 20/20。发布前重新验证 API 2838 passed/92 skipped、Worker 89 passed/1 skipped、API/shared ruff、前端 typecheck/build、195 项单测与 lint 0 error（65 条存量 warning）。仅修改测试与本指南，不修改业务保存逻辑、接口、模型、迁移或质量门禁；发布状态以主干 CI、Deploy 和线上版本核验为准。）
>
> 版本：V2.62 ｜ 审查日期：2026-12-03（任务中心收敛为用例页生成记录：移除独立页面与导航，旧 `/tasks` 及任务 ID 深链映射至 `/cases?view=records&record_task_id=`，不误触发集合定位。服务端统一分页查询全员 testcase 任务与本人页面生成/对比/评审作业，未知进度不估算、错误安全投影；停用任务与报告只读保留。候选恢复复用原需求/策略快照与审核向导，保护未保存草稿和候选；重试二次确认、新建作业并复查当前权限/评审修订。人工采纳同事务以可选 `source_job_id` 关联最后一次保存的集合，仅作导航，不作来源或质量证据。契约见 API V2.81、PRD V1.76、设计规范 V1.18、Agent 文档 V1.7.21；无 WS/数据库增量或迁移，不改 Agent 工具、Skill 正文、Worker 模型接线和入库门禁。隔离门禁：API 2838 passed/92 skipped，Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条存量 warning）、单测 195/195、CI=1 E2E 238/238；生成记录后端专项 34/34、分页等待专项连续 3 次通过，迁移链唯一 head `f1a2b3c4d5e6`。本地真实组件明暗与手机预览不访问生产或真实模型；发布状态以远端提交、流水线与线上版本核验为准，不改生产配置/业务数据。）
>
> 版本：V2.61 ｜ 审查日期：2026-12-03（用例页八字段与五分类：主表、详情、AI 候选和 Excel 前八业务列统一为模块、子模块、测试点描述、用例描述、前提条件、操作步骤、预期结果、用例分类，复用既有 module/submodule/feature_point/name/precondition/steps/expected/priority。新建选项与新生成提示只列 HX/FHX/BJ/BL/YC，旧 ZD 及早期分类原值保留，不自动重分类；六策略独立用于生成、自检与去重。子模块贯通行内/详情编辑、保存、候选追加与改存草稿；编号固定、内部横向滚动、资源树可收起，长正文四行预览/全文展开及只读详情，不缩小正文字阶。Excel 新表头同序且兼容旧别名，编号/策略/测试类型/运行态与扩展数据保留，示例按字段投影。修复键盘 Enter 开始编辑后被 keyup 立即结束的问题，网格按键不接管搜索/按钮。契约见 API V2.80、PRD V1.75、设计规范 V1.17、Agent 文档 V1.7.20；无 REST/WS/数据库增量或迁移，不改运行时 Skill 正文、模型接线、精确去重及入库质量门禁。发布前验证结果见文末，发布状态以流水线与线上版本核验为准；不改生产配置/业务数据。）
>
> 版本：V2.60 ｜ 审查日期：2026-12-02（停用 Skill 清理与用例生成技能优化：删除基准评测、知识库评测、压测三个模板及注册/选择/前端引用，知识库检索与历史任务/报告保留。唯一 `skill-testcase` 升级 2.0，强化真实来源、分段阅读、需求/测试分支、可执行步骤/可判定预期、确认入队与审核证据边界；具备 `task.create` 的主 AgentLoop 每回合实际注入一次不可变正文/修订快照，只读专家/子专家不加载，管理员编辑下回合生效，真实 Skill 用量与记忆分开归因。仅完整匹配首次发布或上一版的旧默认模板才升级，定制副本保留；升级/编辑/审计恢复共用线程与 Linux 旁路文件写锁，锁内复查指纹，禁止并发覆盖。契约见 API V2.79、PRD V1.74、Agent 文档 V1.7.19，无 REST/WS/数据库增量或迁移。门禁：API 2788 passed/99 skipped，Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条存量 warning）、单测 189/189、CI=1 e2e 188/188；技能相关回归 90/90 含跨进程互斥和两个历史默认版本，git diff --check 通过。上述为发布前隔离回归，尚未据此声明真实模型质量通过或生产部署成功；未改生产配置/业务数据。）
>
> 版本：V2.59 ｜ 审查日期：2026-12-02（用例生成质量修复：① API/Worker 共用思考模板与端点识别，校验已验证档位，后台优先 off，否则最低有效档并给正文预算，真实 JSON 方言接线，不自动换模型或跨个人凭据回退。② 仅删除全部业务字段完全相同的用例，名称、业务扩展列、大小写和内部空白承载的分支均保留；单策略软配额只在总数超限时选择。③ 文本/DOCX/文字层 PDF/XLSX 共用受限安全解析，格式按原名识别，DOCX 保留表格、Excel 读取全表；Agent 发布隔离且不覆盖的 txt 正文供 read 分段访问，无 OCR，后台仍明确裁剪到 20000 字符。④ 入库复查真实正文与实际策略，已有 AI 评审须当前整数 revision、pass、有效 80–100 分且显式整数 case_count 等于实际总条数；编辑使评审过期，清空 checks 或 P0 豁免不可绕过；评审期间编辑以 CONCURRENCY 拒绝旧结果。契约见 API V2.78、PRD V1.73、Agent 文档 V1.7.18，无迁移。门禁：API 2758 passed/99 skipped，Worker 89 passed/1 skipped，API/shared 与 Worker/shared ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条 warning）、单测 187/187、CI=1 e2e 184/184。隔离真实 hy4 复验三批 30/30 保留、无误去重，AI 评审 78 分 needs_fix，ORM 回归确认被门禁拒绝；编号覆盖不等于分支完整。未提交、推送或上线，未改生产配置/业务数据。）
>
> 版本：V2.58 ｜ 审查日期：2026-12-02（模型管理简化：平台内置模型由服务器 `PLATFORM_MODEL_BASE_URL`、`PLATFORM_MODEL_API_KEY`、`PLATFORM_MODEL_ID` 三变量配置并设为默认，页面只读且 Key 不存数据库、不回显；用户新增默认个人模型只需 URL、Key、Model ID，移除供应商选择，思考模板与特殊协议保留为可选高级设置；模型目录不再按相同网关借用其他档凭据，旧记录保留，无数据库迁移。契约见 API V2.77、PRD V1.72、Agent 文档 V1.7.17。门禁：API 2656 passed/92 skipped，Worker 62 passed/1 skipped，API/Worker ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条 warning）、单测 187/187、e2e 176/176；部署单测 39 项及 Compose 配置校验通过。仅本地隔离验证，未进行真实供应商联调或生产部署。）
>
> 版本：V2.57 ｜ 审查日期：2026-12-01（CI 稳定性：AgentLoop 聚焦刷新用例先等待首次 agent-ui 应用再推进假时钟，避免 CI 较慢时首次成功落入 1s 聚焦抑制窗口；数据集覆盖上传用例等确认弹窗真正卸载后再右键，避免 Naive UI 离场过渡遮罩拦截。门禁：`CI=1 npm run test:e2e` 167/167。）
>
> 版本：V2.56 ｜ 审查日期：2026-12-01（新增克制的前端动效层：路由页面淡入、管理概览与 KPI 卡片错峰入场、导航图标/选中指示条/品牌微交互、按钮按压反馈、Agent 消息与回合操作栏入场；全部遵守 `prefers-reduced-motion`。页面动画只用 opacity，避免 transform 创建包含块导致 fixed 弹窗按页面高度定位。门禁：typecheck/build 通过、lint 0 error（66 条存量 warning）、单测 187/187、e2e 167/167。）
>
> 版本：V2.55 ｜ 审查日期：2026-12-01（恢复旧版前端视觉层：回退 7235333 的贴边工作台、无彩色导航与简化登录页，恢复 260px 侧栏、64px 顶栏、薄荷渐变背景、彩色导航和旧登录页；保留能力中心下线、上下文仪表真实用量、MCP 管理端与 `X-Forwarded-Proto` 转发修复。门禁：typecheck/build 通过、lint 0 error（66 条存量 warning）、单测 187/187、e2e 167/167。）
>
> 版本：V2.54 ｜ 审查日期：2026-12-01（修复 HTTPS 反代下浏览器写请求被 Origin 校验误拒：`frontend/nginx.conf` 用 `map $http_x_forwarded_proto` 保留外层 `https`，不再把 `X-Forwarded-Proto` 覆盖成容器间 `http`；API 侧校验逻辑不变。新增 nginx 契约断言防止回退。门禁：`test_h5_deployment_contract` 4 passed。）
>
> 版本：V2.53 ｜ 审查日期：2026-12-01（下线能力中心：删除资源广场与 Agent/Skills/Scripts/Rules/RAG 中心及管理端资源治理。前端移除 `/plaza`、`/agents`、`/skills`、`/scripts`、`/rules`、`/rag`、`/admin/resources` 七条路由与对应页面/客户端，`/mcp` 页面入口保留并收口为管理端（底层 API 鉴权不变）；后端删除 `resources` 路由、`Resource*` Schema 与 ORM 模型，`GET /api/admin/overview` 去掉 `resources` 分组；迁移 `d2e8f4a1c6b9` 删除 `resources` / `resource_usage_events`（删除前两表为空）。依据：资源仅被自身 CRUD 与广场读取，未接入 Agent 运行时；真实能力入口为 Agent 专家、管理端 Agent 技能、`/kb` 与 `/mcp`。契约见 API V2.76、PRD V1.71。门禁：api ruff 通过、pytest 2619 passed/99 skipped；迁移链唯一 head `f1a2b3c4d5e6`，临时库 `upgrade head` 通过；前端 typecheck/build 通过、lint 0 error（66 条存量 warning）、单测 187/187、e2e 171/171。）
>
> 版本：V2.52 ｜ 审查日期：2026-11-27（P1 质量治理，依据《代码质量报告》M5/M7/R1/R3/R5/E1/T3：① **XSS 防线**：新增 `frontend/src/utils/sanitizeHtml.ts`（DOMPurify 3.4.18，最后一道防线），`MarkdownView` 与调度审计日志输出前统一消毒；不自定义 `ALLOWED_URI_REGEXP`（它会作用于所有属性取值，误删 `target`/SVG `width`）；`utils/render.ts` 的 `escapeHtml` 补齐单引号，新增 `highlightText` 在**原文**上切分再逐段转义（原实现先转义再匹配，`amp`/`quot` 等关键词会把标签插进实体中间）；ESLint `vue/no-v-html` 由 off 改 **error**，12 处确需使用者逐行 `eslint-disable-next-line -- 原因`。② **死代码**：删除 `components/workflow/`（约 4.2k 行，仅一处 CSS 注释提及）、`ShareModal.vue`、`ErrorStrip.vue`、`api/types.ts` 的 Workflow* 类型，以及 vite 里永不命中的 katex 分包规则（katex 虽是 mermaid 依赖但不在产物中；删后产物哈希不变）。③ **可靠性与并发**：`ws_tickets` 改共享 Redis 客户端 + 故障冷却 30s（原每次握手新建连接池，故障时每条连接阻塞约 0.8s）；5 处 `except Exception: pass` 补 debug 日志与异常类型名；`delete_session`（含 `SELECT ... FOR UPDATE`）、文件上传落库与 AI 标题行锁改走 `asyncio.to_thread`，`task.cancel()` 仍留事件循环线程。④ **工程化**：worker 镜像 3.13→3.12、lightrag 3.11→3.12（CI 一直用 3.12 测），CI 新增 `lightrag`/`media-mcp` 作业与 worker 的 ruff；`worker`/`lightrag`/`media_mcp` 三个目录此前**没有 ruff 配置**（按内置默认规则跑，等于未 lint），现统一为 `E,F,I,UP`/py312/100，连带修掉 22 处 import 排序；`media_mcp` 补 `pytest.ini asyncio_mode=auto` 与 `requirements-dev.txt`——此前 4 个 async 用例从未真正执行。不新增 REST/WS 路径与字段。门禁：api 2582 passed/89 skipped、worker 98、runner 44、lightrag 46、media_mcp 5、部署单测 39、前端 lint 0 error/build 通过、单测 179/179、e2e 171/171；新增 XSS 消毒与高亮转义用例、Redis 共享/冷却用例、行锁线程归属用例。）
>
> 版本：V2.51 ｜ 审查日期：2026-11-27（安全 P0 加固，依据《代码质量报告》S1/S3/S4/S5/S8 与 D1：① 新增 `backend/api/app/startup_security.py` 启动安全守卫，`APP_ENV=production`（Compose 默认）下默认/短于 32 位的 `SECRET_KEY`、全新部署的弱引导口令直接阻止启动；KEK 为空、`COOKIE_SECURE=false`、存量管理员仍用默认口令只告警（避免破坏存量密文与 HTTP 入口），日志只输出检查项编码不回显密钥；`deploy/server-setup.sh` 改为随机生成引导口令。② Compose 注入 `COOKIE_SECURE`（默认 false）与 `FORWARDED_ALLOW_IPS`（默认本机+私有网段），uvicorn 显式 `--proxy-headers`，登录限流与审计改记真实客户端 IP；`API_BIND_HOST` 真正接入端口映射，默认只绑 127.0.0.1（**行为变化**：需从外部直连 :8000/Swagger 的环境须显式设 `0.0.0.0`）。③ web Nginx 新增 `security-headers.conf`（nosniff、SAMEORIGIN、Referrer-Policy、Permissions-Policy、最小 CSP `frame-ancestors/base-uri`）与 `server_tokens off`；未加 HSTS（生产保留 HTTP 入口且 443 被占用）。④ 远程工作区 SSH 密码改存页面内存（`utils/sshPasswordVault.ts`），不再写 sessionStorage，登出清空，升级时清理旧残留。⑤ README 对齐当前产品边界（用例生成 Agent，评测/压测停用）。不新增 REST/WS 路径与字段。门禁：api ruff 通过、pytest 2592 passed/89 skipped（含新增启动守卫 27 项）、前端 lint 0 error/typecheck/build 通过、单测 173/173、e2e 169/169、部署单测 39 项通过、Nginx `-t` 与安全头实测通过。）
>
> 版本：V2.50 ｜ 审查日期：2026-11-19（迁移链守卫：新增 `tools/check_migration_heads.py`（纯标准库，解析 `revision`/`down_revision`，含 merge 元组），要求恰好一个 head。接入三处：① CI 新增 `migration-heads` 作业，并为此单独开 `pull_request` 触发（按 paths 只筛迁移目录与脚本，约 10 秒，属额度治理的例外）；② `deploy/deploy.sh` 同步代码后、规划镜像前做 preflight，多 head 直接停止部署；③ `deploy/tests` 5 条用例锁判定。起因：#373 与另一条 PR 的迁移接在同一父节点，main 出现三个 head，CI 迁移作业失败、部署连续 skipped。门禁：deploy 测试 32 通过、脚本在真实迁移目录上输出唯一 head。）
>
> 版本：V2.49 ｜ 审查日期：2026-11-19（补 `DELETE /api/case-sets/{id}` 软删除：用例集此前只能建不能删，「废弃」仅改状态、条目仍占列表。实现为 `deleted_at` 标记 + 列表/详情过滤，行数据与版本快照保留供审计；前端右键菜单新增「删除用例集」，草稿与已入库文案区分。门禁：api 2547 passed/97 skipped（+3）、ruff 通过、单测 168/168、e2e 167/167（+2）。）
>
> 版本：V2.49 ｜ 审查日期：2026-11-23（管理端收敛审计与资源治理：`GET /api/admin/audit-logs` 增量 `ip` 与 `action`/`target_id` 服务端过滤，新增 `GET /api/admin/audit-actions` 返回真实动作计数；审计页改为服务端分页与筛选，不再只筛最近 200 条。`GET /api/resources` 增量 `visibility` 过滤；资源治理改为服务端类型/可见性/关键词筛选 + 50 条分页加载，`total` 使用后端计数。审计动作中文映射统一到 `utils/auditActions.ts`。门禁：api 5 项管理端测试、前端 typecheck/build、单测 168/168、e2e 3/3。）
>
> 版本：V2.48 ｜ 审查日期：2026-11-19（协议档归属与账号隔离：`protocol_profiles` 增量 `visibility`/`owner_id`（迁移 `b3d8e1f6a2c4`），存量回填平台模型；平台模型全员可用、仅 admin 可改删，个人模型仅属主与管理端可见可用，个人模型不写全局 LLM 别名、不能借用平台凭据；新增 `GET/POST/PUT/DELETE /api/profiles` 的归属裁剪与 `profile_access.py` 守卫，Agent 回合、任务建单、用例对比均按归属复核；admin 角色落地，`/api/admin/*` 与成员开停/重置/活跃统计收口为 admin，前端新增 `/my-models` 并隐藏成员管理入口。契约见 API V2.68、PRD V1.69。）

> 版本：V2.47 ｜ 审查日期：2026-11-19（工作区名称上限收紧到 60：`_NameBody.name` 改 `max_length=60`，前端输入框同步 `maxlength` + 字数提示 + 提交前兜底（粘贴可能绕过 maxlength）；工作区内文件/目录名仍为 255。门禁：api 2544 passed/97 skipped、前端 typecheck、单测 168/168、e2e 165/165（新增 3 项：60 字通过、61 字拒绝、文件名字段不受影响；前端新增 2 项：输入框截断与字数提示、绕过 maxlength 时提交被拦）。）
>
> 版本：V2.46 ｜ 审查日期：2026-11-19（修两个 UI 测试暴露的缺陷：① `UserModal.vue` 建成员时多传 `role`，被 `extra="forbid"` 判 422 → 归一为 400 且无字段信息，表现为「开通新成员必失败」；已去掉 `role`、补 `display_name`，并把请求体校验错误按 §1.3 补上 `fields` 映射到表单项。② 远程（`kind=ssh`）工作区的写入口（新建文件/文件夹、快捷脚本、重命名、上传、下载原文件）后端本就 `_require_local` 拒绝，前端改为统一禁用并给出原因，拖拽上传直接提示不发请求。门禁：api 2541 passed/97 skipped、ruff 通过、前端 typecheck/build、单测 162/162、e2e 162/162（新增 4 项：成员开通 2、工作区只读 2）。）
>
> 版本：V2.45 ｜ 审查日期：2026-11-19（新增管理后台三页：`/admin` 平台概览、`/admin/audit` 审计日志、`/admin/resources` 资源治理。后端新增 `GET /api/admin/overview`：一次聚合成员/会话/任务/资源/存储/审计六组计数，口径为「会话不计软删除、任务只看近 7 天、资源按 kind 分组、审计近 24h + Top5 动作」；前端不二次聚合。资源治理复用 `/api/resources` 的 PATCH/DELETE（服务端已允许管理员），切换可见性与下架都会落 AuditLog。门禁：api 2539 passed/97 skipped、ruff 通过、前端 typecheck/build、单测 162/162、e2e 158/158。）
>
> 版本：V2.44 ｜ 审查日期：2026-11-19（下线无调用方的常驻服务：① `stress` 压测引擎从 `docker-compose.yml` 移除——任务中心的压测入口要求父任务为 benchmark/rag，两类新建入口已停用，容器常驻无实际调用；`deploy/plan_services.py` 与 `deploy/deploy.sh` 同步移除该服务，`backend/stress` 代码与 `GET /api/tasks/{id}/stress-series` 历史查询保留。② 清理宿主机上 compose 之外的残留 `api-pytest` 容器（自带 restart 策略反复拉起，常驻约 85MB）。部署计划单测 25 项通过；下线后 `docker ps` 只剩 web/api/worker/runner/lightrag/media-mcp/https + postgres/redis。）
>
> 版本：V2.43 ｜ 审查日期：2026-11-18（能力中心补齐 RAG 与 MCP：① `resources.kind` 增加 `rag`，`content` 必须绑定存在的知识库并固化 `kb_id/kb_name/mode/k`，`mode` ∈ naive/local/global/hybrid、`k` ∈ 1–20，缺失或非法返回 VALIDATION；试检索复用 `POST /api/kb/{id}/query`，不新增检索端点、不复制正文。② 新增 `/mcp` 只读中心，复用 `/api/mcp/all-tools` 与 `/api/mcp/health-check`，按原生/MCP 分组展示权限、风险与超时；仍不接受浏览器指定任意第三方 MCP 地址。前端新增 `/rag`、`/mcp` 两个路由，侧栏「能力」补齐 7 项。门禁：api 2537 passed/97 skipped、ruff 通过、前端 typecheck/build、单测 162/162、e2e 155/155。契约见 API V2.65 修订与 PRD 5.8。）
>
> 版本：V2.42 ｜ 审查日期：2026-11-18（能力中心 MVP：新增资源中心（Agent / Skills / Scripts / Rules）与资源广场。新增 `resources` 与 `resource_usage_events`（迁移 `b9e2f4a7c318`），四类资源 `agent/skill/script/rule` 共用一套实体与 7 个端点（列表 / 详情 / 新建 / 更新 / 删除 / 使用 / 克隆，外加广场三榜）；可见性两档 `team/private`，写操作限属主或管理员，`content` 序列化后上限 100KB；不落任何密钥（Agent 只引用协议档 ID）。前端新增 `/plaza`、`/agents`、`/skills`、`/scripts`、`/rules` 五个路由（共用 `ResourceCenter.vue`，按 `meta.resourceKind` 区分），侧栏新增「能力」分组；广场飙升榜按近 7 日使用事件，不用累计值冒充。门禁：api 2536 passed/97 skipped、ruff 通过、前端 typecheck/build、单测 162/162、e2e 153/153。契约见 API V2.65、PRD 5.8。）
>
> 版本：V2.41 ｜ 审查日期：2026-11-16（收口暴露面并异步化长请求：SSH 白名单文档与「留空不限制、非空收紧」对齐，远程路径拒绝符号链接；LightRAG 9621 与压测 19090 不再映射宿主机，空口令拒绝业务接口；用例生成/对比/评审改由 Worker 领取 `case_ai_jobs`；远程命令确认后后台执行，审批与结果在 Redis 可用时跨副本共享；部署工作流改为 CI 成功后触发。契约见 API V2.62。）
>
> 版本：V2.40 ｜ 审查日期：2026-11-10（只读查询列裁剪：用量聚合不再读取消息正文；报告列表不读 metrics/分享令牌；质量看板不读任务进度与评审正文；搜索与会话列表不读确认卡、压缩摘要和大 JSON；知识库列表改为批量计数，删除文档不读正文。响应字段不变。契约见 API V2.61。门禁：相关 API 回归 41 项与 ruff 通过。）
>
> 版本：V2.39 ｜ 审查日期：2026-11-09（O-03 用例工作台拆分第一步：`Cases.vue` 的 1248 行 scoped 样式迁到 `frontend/src/styles/views/cases.css`，SFC 从 3885 行降到 2636 行；`<style scoped src>` 由 Vite 正常注入 data-v 作用域。仅结构调整，不改模板、交互与接口；组件级拆分（表格/生成向导/评审抽屉）仍待后续。门禁：前端 typecheck/build、单测 123/123 通过。）
>
> 版本：V2.38 ｜ 审查日期：2026-11-09（N-10 Token 用量中心 MVP：新增 `GET /api/usage/summary`，按天/模型/会话属主聚合 assistant 消息 `turn_stats.usage`；只读、不返回正文；未配置逐模型单价，不展示费用；前端新增 `/usage` 与「用量中心」导航。门禁：用量 2 项 + 轨迹/通知/评审/搜索 10 项通过、ruff、前端 typecheck/build、单测 123/123。契约见 API V2.59、PRD V1.68。）
>
> 版本：V2.37 ｜ 审查日期：2026-11-09（N-09 历史轨迹查询 MVP：新增 `/api/sessions/{id}/trace/turns` 与 `.../turns/{turn}`，按回合聚合已持久化 `agent_events`，只返回时间/状态/工具/模型/token 等元数据，不返回正文、工具参数/结果、提示词；私有会话仅属主/管理员可见。前端新增 `TraceHistoryDrawer` 与 Agent 顶栏「历史轨迹」。本期不新增结构化轨迹表，`harness_turns/spans` 仍留后续。门禁：轨迹 3 项 + 通知/评审/搜索 13 项通过、ruff、前端 typecheck/build、单测 123/123。契约见 API V2.58、PRD V1.67。）
>
> 版本：V2.36 ｜ 审查日期：2026-11-09（N-08 站内通知 MVP：新增 `notifications`（迁移 `b8e4d2f7c1a3`），任务生成完成/失败与评审指派/结论写入通知；`dedupe_key` 按用户唯一，重复写入跳过；新增 `/api/notifications` 列表/未读/已读接口与 `NotificationBell`、`/notifications` 页面；通知不含密钥/上游原文，无邮件/Webhook 外发。门禁：通知 2 项 + 评审/资产/用例/需求/质量/搜索 74 项、Worker 13 项通过，ruff、前端 typecheck/build、单测 123/123。契约见 API V2.57、PRD V1.66。）
>
> 版本：V2.35 ｜ 审查日期：2026-11-09（N-05 用例资产库 MVP：新增 `case_assets`（迁移 `f5c1d8a3b6e2`），确认入库时物化、幂等且不覆盖标签；新增 `/api/case-assets` 检索/概览/详情/标签/文本查重/历史回填；来源集合删除后资产保留，标签最多 10 个；前端新增 `/case-assets` 页面与「用例资产」导航。本期不做语义向量、自动合并或跨集合复制。门禁：资产测试 3 项 + 用例/需求/评审/质量/搜索 76 项通过、ruff、前端 typecheck/build、单测 123/123。契约见 API V2.56、PRD V1.65。）
>
> 版本：V2.34 ｜ 审查日期：2026-11-09（N-04 需求变更分析 MVP：`requirement_baselines` 增量 `parent_id`（迁移 `e2a6b9c4d7f1`）；新增 `POST /api/requirement-baselines/{base_id}/versions`、`GET .../diff`、`GET .../impact`；新版本只能从已确认基线派生，保留父版本，草稿可预览差异但不能绑定；影响分析只读旧基线绑定用例集与关联用例，标注 changed/removed，不自动修改用例；前端在需求覆盖抽屉内提供「需求变更分析」。门禁：需求相关 14 项 + 质量/评审/搜索 29 项通过、ruff、前端 typecheck/build。契约见 API V2.55、PRD V1.64。）
>
> 版本：V2.33 ｜ 审查日期：2026-11-09（N-03 用例质量看板 MVP：新增 `GET /api/metrics/casegen`，按 7/30/90 天聚合运行数、生成/确认、采纳率、成功率、最新 AI 评分、按天/模型/状态/模块分布；Worker 成功任务结果补充 `profile_id/profile_name/model_name` 用于归因；前端新增 `/case-quality` 页面与「用例质量」入口。只读现有事实，缺失模型/评分显示占位，不用 0 冒充。门禁：质量看板 3 项 + 评审 8 项 + 需求/搜索 15 项通过、ruff、前端 typecheck/build。契约见 API V2.54、PRD V1.63。）
>
> 版本：V2.32 ｜ 审查日期：2026-11-09（N-02 用例评审工作流与版本历史 MVP：① 新增 `case_review_requests` / `case_review_comments` / `case_review_runs` / `case_set_versions` 四表与 `case_sets.review_state/review_assignee_id`（迁移 `c1e7f3a9d2b4`）；② `/api/case-sets/{id}/review` 聚合工作台、请求/决策/评论、AI 历史、版本列表/diff/回滚；③ `/ai-review` 改为追加历史，`checks` 保留最新一份兼容；确认入库前自动生成 `reason=confirm` 版本；④ 回滚只新建草稿，不修改当前集合或历史；⑤ 前端新增 `CaseReviewFlowDrawer` 与用例页「评审工作台」入口。门禁：评审测试 8 项与需求/搜索 15 项（合计 23 项）通过、ruff 通过、前端 typecheck/build 通过。契约见 API V2.53、PRD V1.62。）
>
> 版本：V2.31 ｜ 审查日期：2026-11-09（Phase 1 治理与 N-01/N-07 MVP：① 登录页移除模拟 SSO/社交登录，只保留本地账号；② 侧栏改为「工作台 / 资产与历史 / 协作 / 管理」四组，补齐 `/datasets`、`/model-compare`、`/admin/stress` 入口，消除孤立路由；③ 新增需求基线与用例覆盖：`requirement_baselines` / `requirement_items` / `case_requirement_links` 三表与 `case_sets.requirement_baseline_id`（迁移 `a9d4e6f2b8c1`），`shared/requirements.py` 负责编号抽取/相似度/覆盖率，新增 `/api/requirement-baselines`、`/api/case-sets/{id}/coverage`、`.../requirements/auto-link`、`.../requirements/link`；④ 新增 `/api/search` 跨实体只读搜索与前端 Cmd/Ctrl+K 命令面板，私有会话/工作区/记忆按属主过滤。自动关联只返回候选，人工确认才落库，关联不推进用例集 revision。门禁：需求与搜索测试 15 项通过、ruff 通过、前端 typecheck/build 通过。契约见 API V2.52、PRD V1.61。）
>
> 版本：V2.30 ｜ 审查日期：2026-11-09（知识图谱视觉重做：原环形布局在 100 节点/280 边时呈「外圈项链 + 中心蜘蛛网 + 四周大片留白」，标签互相压。改为**类型分簇布局**——每个实体类型一个簇，簇心均匀落在椭圆上（`CLUSTER_RX/RY = 0.7/0.74 × 可用半径`），簇内按黄金角螺旋展开（`13 + 9.2√i`），簇心放度数最高的实体；边按两端较弱的度数衰减透明度（0.05–0.29），选中时只亮一跳邻居（0.62）其余降到 0.035；节点加白色描边、选中加外扩细环；标签只标每簇簇心 + 选中及其邻居，并用白色 `paint-order: stroke` 光晕压住连线；画布改径向渐变 + `aspect-ratio: 840/600` 自适应，去掉上下黑边；右侧未选中时展示「关联度最高的实体」Top6 可点；每个节点带原生 `<title>` tooltip。实测同一份 100 实体/280 关系数据：画面铺满、六色成簇、无标签重叠，点击节点右侧显示类型/关联数/描述/来源文档。）

> 版本：V2.29 ｜ 审查日期：2026-11-06（effort 型思考模板默认档位固定为 high：`newapi-chat-effort-v1` 的 `default_effort` 由 medium 改为 high。原因是 effort 型模板的思考量由上游决定，medium 在长上下文下容易把预算花在思考上（hy4 曾出现 reasoning=8192、正文为空）；high 配合 ≥16K 输出上限更稳。实测 hy4 默认档位=高强度、五档全通过（off/low/medium/high/max），真实对话输出 865 token、无输出上限截断。另对全部 3 个协议档做真实思考探测：deepseek-v4.1-flash（off/low/high/max 全通过，2.3s）、qwen3.8-max-0902（五档全通过，6.4s）、hy4（五档全通过，6.6s），UI 三个模型各发一条真实问题均正常返回、无截断。）

> 版本：V2.28 ｜ 审查日期：2026-11-06（用例 AI 评审：新增 `POST /api/case-sets/{set_id}/ai-review`，对已落库用例集按覆盖度/可执行性/去重/策略分布四维打分并给出问题清单（每条含 type/detail/fix），结果写入 `case_sets.checks`（`kind=ai_review`，保留自检红字，不改动用例内容与状态，confirmed 快照也可评审）。`shared/casegen` 新增 `build_review_prompt` / `parse_review`：分数收敛 0–100、问题上限 20 条、verdict 非法时按分数推断、字段长度截断。前端新增 `CaseReviewDrawer`（分数 + 四维进度 + 问题清单 + 重试）与用例页「AI 评审」入口。实测同一份 66 条用例集可返回结构化评审结果。门禁：casegen 39 passed、route 注册校验通过、前端 typecheck/build 通过。）

> 版本：V2.27 ｜ 审查日期：2026-11-06（用例生成改为按需求分节分批：实测 hy4 在「一次产出 45 条 JSON」时把 max_tokens 全花在思考上、正文 0 字符（单模块 16K 预算同样为空），同一 prompt 换 qwen3.8-max 仅 1121 tokens 就出 8 条。① `shared.casegen.split_sections`：优先按「4.x」功能小节切（不拆 4.3.1 子节），无编号标题退化为任意标题、再退化为按长度切块；段数超上限贪心合并（标题保留两段），单段超 4000 字再切；② worker `run_testcase` 逐批生成：每批 6–10 条、独立预算与截断重试，单批失败不整单失败，全部失败才报错（全为截断时给 BUDGET_EXCEEDED）；③ 进度按批次推送。实测同一 PRD 切 9 段（4.1–4.8，4.8 超长拆两段）。门禁：api 2433 passed/89 skipped、worker 87 passed（1 例既有失败与本批无关）。）

> 版本：V2.26 ｜ 审查日期：2026-11-06（用例生成补齐逐条需求覆盖：评审任务 2f7b889d 的 46 条用例漏掉整个功能域（报告 FR-600、运营 FR-800）。根因是 `shared/casegen.requirement_rules` 只认「1. 」「- 」列表符号，PRD 表格里的 `| FR-xxx |` 行完全没进提示词，上限又只有 12 条。修复：① 新增 FR-/NFR-/BR- 编号行识别（表格行压成「编号 描述 优先级」），上限 12→80（该 PRD 有 62 条编号需求，60 会漏尾部模块）；② 提示词明确 P0 一条用例对一条、条数不足先砍 P1/P2，六类策略都要出现且边界+反向合计 ≥40%，expected 必须含可判定信号；③ 要求输出前逐模块自检补齐。实测同一份 PRD 现在抽出 80 条规则（62 条 FR，含此前漏掉的 FR-801/802/803）。门禁：api 2430 passed/89 skipped、worker 87 passed（1 例既有失败与本批无关）。）

> 版本：V2.25 ｜ 审查日期：2026-11-06（修复推理模型把输出预算全用于思考：hy4 档出现「达到输出上限」且正文为空，事件显示 `reasoning_tokens=8192 / completion_tokens=8192 / content=""`。① `ws.py` 新增 `_output_budget`：effort 型思考模板预算 ≤16K 时翻倍、≥16K 保持原值（上限 131072），budget 型模板不变；② 前端 `max_tokens` 文案补「若正文为空多为思考占满预算」；③ 提示词加单轮最多 4 次工具调用、长文档优先定位片段；④ hy4 协议档 `max_output_tokens` 8192→32768、`context_window` 960000。）

> 版本：V2.24 ｜ 审查日期：2026-11-05（远程工作区目录浏览：新增 `POST /api/workspaces/ssh/browse` —— 创建远程工作区前用尚未落库的临时连接参数列出一层子目录（不列文件），返回 `{path, parent, entries}`；浏览阶段以 `/` 为界不限深度，`remote_root` 由用户点选回填；`auth_type=password` 时密码随请求体传入，只在本次请求内使用（不入库、不写审计、不落日志）。前端创建弹窗「远程根目录」旁加「浏览」：目录列表 + 上级导航 + 「选择当前目录」回填；密码认证提供仅用于浏览的密码输入框。实测：browse `/` 返回 /app、/bin、/config…；browse `/config` 返回 path=/config、parent=/、子目录 .ssh/logs/ssh_host_keys/sshd；无密码 400。门禁：api 2428 passed/89 skipped、e2e 130 passed、前端 lint 0 error + build 通过。）

> 版本：V2.23 ｜ 审查日期：2026-11-05（HTTPS 入口：新增 `https` 服务（公共镜像 `nginx:1.27-alpine` + 宿主 `deploy/gen-selfsigned.sh` 生成自签证书、容器只读挂载；不为几行配置单独发镜像，避免部署机 `--no-build` 时缺镜像），映射 `8443:443` 反代 `web:80`，透传 `Upgrade`/`Connection` 支持 `/ws/agent/v2`，长请求 600s、上传上限 200MB；证书落 `./data/https` 重建不换；`deploy/plan_services.py` 纳入服务列表；`HTTPS_HOST` 写进证书 CN/SAN。生产是内网 IP + 443 被占用，故用自签 + 8443；浏览器首次访问需手动信任，导入 `data/https/server.crt` 可消除告警。曾试 Caddy 内置 CA：容器内绑定宿主 IP 导致监听失败，改 `bind 0.0.0.0` 后 curl/Chrome 仍 TLS `internal error`（仅 openssl 可通），改用 nginx。实测：8443 下 `/api/health` 200、`/login` 200、`/api/kb` 401、浏览器登录跳 `/agent`、发消息建立 `wss://…/ws/agent/v2` 且无报错。）

> 版本：V2.22 ｜ 审查日期：2026-11-05（远程工作区密码认证，密码不落库：`workspaces` 增量 `auth_type`（`key_file` 默认 / `password`，迁移 `b7c3e4f5a6d7`）；password 模式不要求 `ssh_key_name`、创建时跳过连通性探测（尚无密码）；密码经请求头 `X-Workspace-SSH-Password: base64(pwd)` 随请求临时传入，服务端不落库/不写日志/不缓存，缺失 → 400、认证失败 → 502；`remote_workspace` 全部文件操作与 `exec` 透传密码，`_connect` 支持 password；前端创建弹窗加认证方式、工作区页 password 模式显示 🔑/🔓 入口，密码存 `sessionStorage`、axios 拦截器按工作区 ID 附加 header、保存后立即拉目录树。实测：create 201 → 无密码 400 → 错密码 502 → 正确密码 200 列目录 → exec 两阶段 exit=0。门禁：api 2428 passed/89 skipped、e2e 128 passed、前端 lint 0 error + build 通过。）

> 版本：V2.21 ｜ 审查日期：2026-11-05（远程命令两阶段审批：`POST /api/workspaces/{id}/exec` 改为只登记待确认请求（202 + `approval_id` + 预览 host/root/命令/有效期），新增 `confirm`/`reject` 端点；审批单在 `app/workspace_exec_approval.py` 内存保存 300s、容量 200、按 `workspace_id`+`user_id` 双匹配，`pop` 保证一次性消费，重启即全部失效（等价拒绝）；前端工作区页新增「⌘ 远程命令」入口，输入 → 请求执行 → 展示目标与完整命令 → 确认/取消 → 输出回显。实测：request 202 pending → confirm 200 exit=0 `approved-run`；重复 confirm 400；reject 200 后 confirm 400。门禁：api 2424 passed/89 skipped、e2e 126 passed、前端 lint 0 error。另：`WORKSPACE_SSH_ALLOWED_HOSTS` 语义上一版已改为「留空不限制、填写即收紧」。）

> 版本：V2.20 ｜ 审查日期：2026-11-05（工作区支持远程 SSH：工作区表增量 `kind/ssh_host/ssh_port/ssh_user/ssh_key_name/remote_root`（迁移 `9c1f4b7d2e30`，接在 `b5e2d7c94a10` 后）；新增 `backend/api/app/remote_workspace.py`（paramiko）——私钥**只按文件名**引用（`WORKSPACE_SSH_KEY_DIR` 只读挂载、不入库不回显）、主机默认不限制（凭据即边界：能否连上由目标机 authorized_keys 是否接受私钥决定），`WORKSPACE_SSH_ALLOWED_HOSTS` 非空时作为可选收紧、路径以 `remote_root` 为边界拒绝 `..`/越界、命令执行只跑非交互单条并带超时与 20000 字符输出上限。端点：`POST /api/workspaces` 支持 `kind=ssh`（创建即做连通性探测），`GET /files`、`/files/tree`、`/files/content`、`PUT /files/content`、`DELETE /files` 按类型分派 SFTP，新增 `POST /{id}/exec`（审计 `workspace_remote_exec`）；`upload`、建目录/文件、`rename`、`files/raw` 对远程返回 `VALIDATION`。前端新建弹窗支持类型与 SSH 字段、远程显示连接目标并隐藏上传入口。实测：容器内 sshd + 私钥联调通过（create 201 → list/write/read/exec 全成功，exec `pwd`=/config、`cat hello.txt` 回显正确）；工作区与远程契约测试 24 项通过；前端 eslint 0 error + build 通过。生产 `WORKSPACE_SSH_ALLOWED_HOSTS` 默认空 = 功能关闭，需显式配置后启用。评审整改：`tree` 改单连接递归（原先每层重连）、`exec` 给 channel 设读超时（命令挂住会占满线程，超时返回 `exit_code=-1`/`timeout=true`）、`cd` 改 `shlex.quote`、新增 `WORKSPACE_SSH_KNOWN_HOSTS` 严格校验主机指纹（缺失时 AutoAdd 并告警）。）

> 版本：V2.19 ｜ 审查日期：2026-11-05（用例页滚动修复：`.cases-workbench` 原先写死 `height: calc(100vh - var(--topbar-h) - 20px)`，而外层 `.content` 有 24px padding，工作台比可用高度多出约 28px；同时 `.nordic-layout` 未约束 grid 行高，行被内容撑开导致 `.table-container` 的 `height:100%` 失效、`overflow:auto` 不生效——表格溢出到工作台外被 `overflow:hidden` 裁掉，长列表既看不到底部也无法滚动（用户反馈 `/cases?task_id=…` 无法下拉）。改为 `height:100%` + `grid-template-rows: minmax(0,1fr)`，实测表格 scrollHeight 1696 / clientHeight 439，可滚到 1257 见分页条；新增 e2e 回归（40 条用例断言容器可滚且能滚到底）。）

> 版本：V2.18 ｜ 审查日期：2026-11-04（只读工具与巡检收尾Ⅱ：① `task.list` 复用 `task.status` 的口径返回 `case_set_id` 与 `report_id`，模型可直接给 `/cases?set_id=...`，少一轮工具调用；实测 10 条任务里 testcase 成功项的用例集 ID 正确（`b78a6f40` 等）；② `agent-quality-check.sh` 对比 `history.tsv` 末两行，通过率下降 >10pp 时写 `alerts.log`；题库复跑 10/10。）

> 版本：V2.17 ｜ 审查日期：2026-11-04（只读工具与质量巡检收尾：① `kb.list` / `task.list` 加入 `permission_tier._ALWAYS_AUTO`——纯 SELECT 查询不再逐次弹确认卡（此前模型调用后卡在「等待交互参数」，题目全部超时）；② 工具名由 `platform.kb.list` 收敛为 `kb.list`/`task.list`（wire 名 `platform_kb_list`），避免双前缀；③ 质量题库完成判定改为「消息区出现本轮问题后连续 4s 文本不变，且不在生成/等待确认状态」，修复多步工具调用间隙被误判结束、抓到空回答；④ 断言随能力更新：知识库文档数不再要求「不编造数字」（有工具后应给真实值），任务 ID 题改为必须体现「去查」。实测题库 10/10（阈值 80%），巡检脚本 exit=0 并写入 `data/agent-quality/history.tsv`，已安装 crontab（每天 09:00）。）

> 版本：V2.16 ｜ 审查日期：2026-11-04（Agent 可查性与可审性：① 新增 `platform.kb.list` / `platform.task.list` 两个只读工具（仅 SELECT、脱敏摘要：名称/类型/文档数/任务状态），通用助手回答「几个知识库」「有哪些任务」不再退化成 `bash`+`glob` 探索并卡在确认卡；注册表集合断言与工具总数同步更新（18→20）；② 工具确认卡新增「意图」行：优先展示模型给的工具 `description`，其次命令摘要，最后参数名列表，避免只展示原始 JSON；③ 新增 `deploy/agent-quality-check.sh`，每天跑题库并把 `SUMMARY` 追加到 `data/agent-quality/history.tsv`，低于阈值以非 0 退出；④ 提示词改为优先用只读工具查平台数据。实测三条「查数据」题目从超时/阻塞变为 3/3 通过（13.7s、4.7s、22.9s）。）

> 版本：V2.15 ｜ 审查日期：2026-11-04（UI 自动化深化与 Agent 质量题库：① e2e 新增 `networkResilience` 2 条——慢响应下检索按钮进入「检索中…」且连点只发一次请求、图谱抽屉先显示加载态再渲染，全量 e2e 123 passed；② 新增 Agent 质量题库 10 条（`npm run test:agent-quality`，真实登录 + 真实模型），断言能力边界、流程完整性、不编造 UUID/密钥、不承诺已完成任务、评测停用口径，阈值 80% 判定；③ 提示词加硬约束：禁止用 `bash`/`glob`/`grep` 探索工作区，平台数据没有对应工具时直接说明并给页面入口；`bash` 工具描述同步该约束。当前基线 8–9/10，失败集中在「需要查平台数据」的题目——模型会发起工具调用并等待确认卡，属交互待优化项。）

> 版本：V2.14 ｜ 审查日期：2026-11-04（UI 自动化与 Agent 质量：① 新增 8 条 e2e——登录流程 4 条（未登录跳转、空表单字段校验、凭证错误横幅、登录成功跳转）与知识图谱抽屉 4 条（实体/边渲染、中文类型详情、空态、引擎失败重试、截断提示），全量 e2e 121 passed；② 修复图谱交互缺陷：`pointerdown` 即 `setPointerCapture` 会把后续事件重定向到 svg，节点 click 收不到（表现为「点节点没反应」），改为拖动超过阈值才 capture，并给节点加透明热区；③ 通用助手 `SYSTEM_PROMPT` 从一句话扩为结构化提示（能力边界、中文与结构、`queued`≠完成、不编造任务/用例集 ID、澄清优先、不泄露内部信息）；④ 修复 Agent 全部请求 `UPSTREAM 认证失败`：协议档的 `AI_PROFILE_*` 端点/密钥从未写入 `PROFILE_ENV_FILE`，Agent 读环境文件拿到空 key；已用 `write_profile_env` 补齐两个协议档并切到新网关（`qwen3.8-max-0902` / `deepseek-v4.1-flash-1017`），实测真实对话恢复且回答结构化。门禁：e2e 121 passed、api 2409 passed/89 skipped、前端 eslint 0 error + typecheck/build 通过。）

> 版本：V2.13 ｜ 审查日期：2026-11-04（代码审查与全量测试整改：① 检索扩窗条件从「不足 K 条」改为「不足一半」，避免少 1 条也触发整轮重查（关键词抽取 + 向量检索）导致成本翻倍；② 同一 `doc_id` 重复受理直接返回 `indexing`，不再排第二个 `ainsert`（两次串行写同一文档会被内容哈希判重而报错）；③ `_stale_since` 在引擎无记录时清理，避免长期残留；④ `/query` 纯空白检索词返回 422（原会白跑一次关键词抽取）；⑤ 前端图谱加载加 `kbId` 竞态保护（切库丢弃旧响应）、缩放/平移加边界 clamp。门禁：api 2409 passed/89 skipped、适配层 38 passed、worker 87 passed（1 例既有失败与本批无关）、部署 25 passed、前端 eslint 0 error + typecheck/build 通过。已知未修：worker 既有失败、文档链接 41 处历史失效引用（工具已标历史文档）、ruff 存量 I001。）

> 版本：V2.12 ｜ 审查日期：2026-11-03（知识图谱可读性：① 抽取 prompt 追加语言约束，中文语料不再被翻译成英文实体（`Room`/`房间` 并存的碎片化），只对新索引生效，存量需重建；② 前端图谱布局由力导向改为分层环形（按度数三层同心椭圆），修复 150 节点时斥力把节点压到画布边界形成「边框一圈球」的问题；③ 实体类型中文化、标签上限 14 个且长名截断、新增滚轮缩放与拖拽平移、重置视图。实测新索引一篇退款说明抽出 9 个中文实体（退款申请/退款进度/客服/用户…）。）

> 版本：V2.11 ｜ 审查日期：2026-11-03（RAG 检索优化，不新增平台路径与字段：① 同一文档在 Top-K 中默认最多占 3 席（`LIGHTRAG_MAX_CHUNKS_PER_DOC`），先配额再补齐——平台指标是文档级的，长文档的相邻切块会挤满结果让其它文档永远进不了 Top-K；② 按库过滤后不足 K 条时把 `chunk_top_k` 扩大 3 倍（上限 200）重取一次，且只在结果更多时替换，避免重取让召回倒退；③ 文本前缀相同的重叠切块按重复内容去重；④ 返回前用与索引一致的 embedding 模型补算 query↔chunk 余弦填入 `similarity`（0–1，补算失败为 null），分数只展示不重排，避免破坏图检索排序语义；`shared.kb` 透传分数并拒绝非数值/布尔脏数据。实测 3 篇用例库：naive/hybrid 三个问题均 rank=1，最高分 0.54–0.67，单次检索 0–3s。门禁：适配层 35 passed、api kb 相关 38 passed、Ruff 通过。）

> 版本：V2.10 ｜ 审查日期：2026-11-03（知识库只读知识图谱视图（PRD V1.56 F-RAG-07 / API V2.47）：新增 `GET /api/kb/{id}/graph`，适配层新增 `POST /graph`，从 LightRAG 图存储读取 `get_knowledge_graph("*")` 的最高度数子图，按实体/关系属性里 `file_path` 的前缀 `{kb_id}__` 过滤（单实例多库共享同一图谱，过滤只能发生在召回之后，候选窗口取 `min(max(limit*5,200),1000)`），节点按库内度数降序截断到 `limit`（≤500）并丢弃两端不全的悬空边；`doc_ids` 由 `<SEP>` 拼接的多来源字段解析回填。只读，不提供实体合并或关系编辑；`external_chat` 库返回 `VALIDATION`；引擎不可用返回 `UPSTREAM`，**不得**用空图掩盖引擎故障。前端新增 `KbGraphDrawer`（自实现力导向布局，不引入图表库）与 Kb 页「知识图谱」入口，并在侧边栏恢复 PRD 5.8 的 `/kb` 菜单项（此前页面只能手输地址进入）。门禁：api 2408 passed/89 skipped、适配层 29 passed、部署 25 passed、worker 87 passed（1 例既有失败与本批无关）、Ruff 未新增问题、前端 eslint 0 error + typecheck/build 通过；容器内以假 LLM 实测 `/graph` 返回 2 节点 1 边且 `doc_ids` 正确，跨库 `kb-2` 返回空图。）

> 版本：V2.9 ｜ 审查日期：2026-11-02（知识库接入真实 LightRAG（HKUDS/LightRAG，`lightrag-hku==1.5.7` 锁 tag）：`backend/lightrag` 由「空返回 stub」升级为平台内部适配层，内部契约 `GET /health`、`POST /documents/index`、`GET /documents/status`、`POST /documents/delete`、`POST /query`，并支持 `LIGHTRAG_API_KEY` 内网鉴权。要点：① 文档来源标识改为 `{kb_id}__{doc_id}__{filename}`（LightRAG 的 `file_path` 只保留 basename，不能把 ID 放目录），检索按 `{kb_id}__` 前缀过滤并按库放大 `chunk_top_k`（4 倍、上限 60）；② 建索引异步受理 + 单锁串行（LightRAG 写入/删除共用管线），进度由 `doc_status` 回读映射 `pending/processing→indexing`、`processed→indexed`、`failed→failed`，上传响应不再乐观返回 `indexed`；③ 删除改为「先删引擎再删库」，引擎已配置但删除失败返回 `UPSTREAM`(502)；④ 降级口径收紧：只有未配置/不可达/5xx 才回退本地关键词检索，引擎可用但召回为空仍记 `lightrag`（旧口径把空召回也算降级）；⑤ 检索使用 `only_need_context=True` 只召回不生成答案，`similarity` 允许为 `null`（前端显示占位符，不用 0 冒充）；⑥ 评审整改：检索/受理/状态/删除四类超时改为独立变量（旧 `LIGHTRAG_TIMEOUT_SECONDS` 只作检索回退，避免把删除窗口从 120s 缩短到 60s）、删除按 50 篇/批与状态回读按 200 篇/批提交、`indexing`/`failed` 文档删除不强制引擎成功（否则引擎不可用时用户无法清理）、状态回读加 3 秒进程内缓存、`list_docs` 与上传响应用局部变量+`UPDATE` 避免 commit 后逐行回表拉 20MB 正文、待索引队列上限 64（超限 429 落 `failed`）、停机 30 秒宽限后取消、引擎残留 `processing` 且本进程无任务时判 `failed`（中断自愈）、删除前按 `file_path` 校验知识库归属、失败表限 1000 条。不新增平台 REST/WS 路径与字段；API.md V2.46、方案《AI测试与评估平台-LightRAG接入技术方案》V1.0 登记。适配服务必须单容器单 uvicorn worker、单写入者持有 `./data/lightrag`；传递依赖由 `backend/lightrag/constraints.txt` 锁定。门禁：api 2405 passed/89 skipped（`tests/test_loop_ws_handler.py` 在本机环境挂起，为本机既有现象，已单独排除）、适配层契约与引擎行为 22 passed、部署单测 25 passed、worker 87 passed（`test_worker_only_claims_testcase_even_before_legacy_cleanup` 为既有失败，与未改动版本一致）、Ruff 未新增问题（存量 I001 不在本批范围）、前端 typecheck/build 通过；容器内以假 LLM/Embedding 跑通 `ainsert→indexed→检索→跨库删除拦截→删除` 全链路，队列上限实测返回 429。）
> 版本：V2.8 ｜ 审查日期：2026-09-28（产品定位改为测试用例生成 Agent；新增任务仅限 testcase，候选用例先存草稿再审核确认；benchmark、RAG 评测和压测停止新建、领取及派生，历史任务与报告只读。下文旧评测实现描述仅供历史维护，当前范围以 PRD V1.51 / API V2.34 为准。）
> 版本：V2.7 ｜ 审查日期：2026-09-16（专家协作 P1 审查修复：关闭开关同步过滤工具白名单；整组取消与 spawn 共用协作行锁且保留旧请求回执；分批调度原子恢复 running；主回合资源收尾持久化最终调用预算。API V2.7、PRD V1.29、专家协作方案 V0.7；API 1607 passed/78 skipped、Worker 50 passed，Ruff 与前端 typecheck/build 通过。未新增后台恢复能力。）
> 版本：V2.6 ｜ 审查日期：2026-09-16（专家协作 P1 前台闭环：主 `general` Agent 接入 `agent.list/spawn/status/wait/result/cancel`；新增协作/实例/运行/独立事件/命令回执五类持久表与迁移 `f70e5a53bd54`；子运行复用原生 AgentLoop，独立 `.subagents/<run_id>` 工作目录，共享 80 次调用/3 并发/单运行 20 次硬调用次数账本；Agent 页新增持久协作、成果和单个/整组停止面板。P1 仍为同进程前台执行；主流 outbox、信箱/工作项/续跑及跨进程租约恢复未交付，不得宣称后台协作。）
> 版本：V2.5 ｜ 审查日期：2026-09-14（纯说明文档提交不构建、不触发 CI/CD；部署计划统一由 `deploy/plan_services.py` 按 Dockerfile 输入计算，MCP 工具自动发现，取消 runner 常驻构建；部署脚本变更复用已有镜像，Compose 构建参数变更保守全量处理）。
> 版本：V2.4 ｜ 审查日期：2026-09-14（V2.4 GitHub Actions 额度治理：取消 `pull_request` 触发，功能分支与 PR 不运行 GitHub Actions；仅 `push main` 运行 CI/CD。PR 仍可用于人工审查，但合入前的构建、自检和测试须在本地完成）。
> 版本：V2.3 ｜ 审查日期：2026-09-12（V2.3 部署文档校正（按生产实测同步）：§4 链路更正为 GitHub Runner 构建并推送 GHCR、生产机受限并发拉取（`DEPLOY_PULL_PARALLEL` 默认 2）后滚动替换，服务器本地逐服务串行构建仅作回退路径（web `NODE_BUILD_MEMORY` 默认 1536）；`SSH_USER`/`SSH_PRIVATE_KEY` 与 §4.2 SOP 命令由 `deploy` 改为 `root`（服务器无 `deploy` 用户，仓库/密钥/部署均以 root 运行；Actions 部署入口从目标提交提取 `deploy/deploy.sh` 执行）；新增 §4.3 服务器侧备用巡检（root crontab 每 5 分钟 `auto-deploy-watch.sh`，`.deploy-mode` 切换 actions/local，与 Actions 共用 `.deploy.lock`））。版本：V2.2 ｜ 审查日期：2026-09-09（V2.2 废除「首次登录强制改密」（产品决策）：后端开户/重置密码/引导成员一律不再置 `must_change_password=true`（`shared/models.py` 列默认改 False、`schemas.UserCreate` 默认 False 且开户忽略请求字段、`users.reset_password` 与 `auth.change_password` 不再维护标记、bootstrap 恒 False，列/响应字段保留兼容）；前端删除 Login.vue 强制改密弹窗与登录拦截、MainLayout 改密弹窗收敛普通形态（可关闭、恒显示原密码与取消）、auth store 移除 mustChangePassword getter；API.md V1.84、PRD V1.19 登记；qa-test 等测试账号登录不再弹改密提示）。版本：V2.1 ｜ 审查日期：2026-09-09（V2.1 管理端工作区下线 + 智能体新建工作区：**产品决策**移除管理端「工作区管理」——`/api/admin/workspaces` 五个接口（列表/磁盘统计/文件展开/沙箱清理/孤儿清理）整文件删除（`backend/api/app/routers/workspaces.py` 下线、`main.py` 注册移除、`workspace_service.orphan_direct_children` 删除、`test_admin_workspaces.py` 删除，孤儿/管理端定位相关测试同步裁剪）；前端 `AdminWorkspaces.vue`/路由/侧边栏「工作区」菜单/`api.admin.*` 封装与专属类型全删，用户域「我的工作区」不受影响（API.md V1.82：§3.12.2 整节移除、原 §3.12.3 重编号为 §3.12.2）；**智能体页草稿会话绑定面板新增「新建工作区」即建即绑**（`Agent.vue createDraftWorkspace`，创建后自动选中绑定，无需跳「我的工作区」）；新增跑测账号 `qa-test`（生产，`must_change_password=false`，凭据仅线下交付，跑测数据一律落该账号，harness-ws-probe 跑测传 `--user qa-test`，禁止用 admin 跑测污染业务数据）。版本：V2.0 ｜ 审查日期：2026-09-07（V2.0 沙箱档位化与会话绑定（主稿 A《工作区与沙箱设计方案》V0.5 / 关联稿 B V0.6.1；分支 `feat/sandbox-g4-policy`→G4、`feat/sandbox-g5-binding`→G5）：**G4 = F2** 删除四处 bash 命令词表与静态裁决（`feedback/rules.py` gate 分支、`sandbox_kernel` 词表、`dispatch` `bash_approval_reason`/`bash_block_reason`、runner 黑名单，含 sudo 残余项——S3/G2 部署后按 PoC 定稿形态删除，理由见 B 稿 D1 勘误），bash 直通受控沙箱；runner 契约改 `policy{mode, workspace_root}`（mode ∈ workspace-write/read-only，缺省/非法 VALIDATION 双向 fail-closed），kernel bind 按 mode 化，`config.sandbox_bash_default_mode`（默认 workspace-write=行为不变）；runner 校验 `is_valid_session_workspace` → `resolve_workspace_path`（前缀+realpath 逐段、接受嵌套 scope、拒符号链接、bind canonical）；API.md V1.75 相关工具描述同步。**G5 = F3** 会话-工作区绑定接线：`POST /api/sessions` 增量 `workspace_id/scope_path`（创建固化、仅 private、属主校验+目录就绪、AuditLog `session_workspace_bind`）；`resolve_session_sandbox` 唯一沙箱解析入口（ws 注入替换，绑定失效 fail-closed 不回落 legacy）；已绑定会话转 team 拒绝（BLK-4）；`SessionOut` 增绑定字段与 `workspace_name`；前端草稿会话「绑定工作区」预选 + 会话列表/顶栏绑定展示；API.md V1.76（§3.4/§3.12.3）。全量门禁：api 894 passed/20 skipped、runner 17、worker 50、前端 typecheck/build 通过。F4（read-only 档灰度）与 G6/F5（workspace-write 档+升档审批+契约组）未交付：放行依赖 S3 空转观察（≥7 天至 ~2026-09-14）与部署决策；图级 tool_approval 端到端用例随 F5 升档卡接入恢复；附件 staging 仍 legacy（归属迁移留评审）。V1.9 用户工作区实体 F1/G1（《工作区与沙箱设计方案》V0.4.1；历史）：新增 `workspaces` 表（软删 `deleted_at`、每属主活跃唯一）与 `sessions.workspace_id(FK ON DELETE RESTRICT)/scope_path` 列（迁移 `e8f1a2b3c4d5`）；用户域 `GET/POST/PUT/DELETE /api/workspaces`——注销=软删，purge=行锁内显式解绑 + FK RESTRICT 兜底（禁 SET NULL），写 AuditLog；`GET/POST /api/workspaces/{id}/files` 一层浏览/建夹（`app/workspace_service.py` 段级 + realpath 防穿越单一实现）；孤儿判定与 `delete_orphan` 排除活跃 `workspaces.id`（B2 行态守卫）；前端「我的工作区」页 + 导航 + PRD 5.8 增补登记；API.md V1.75（§3.12.3）。全量门禁：api 880 passed/20 skipped、worker 50 passed、前端 typecheck/build 通过。会话绑定接线（F3）与 legacy 复活（F3）未交付，本期会话不产生绑定。V1.8 dsh 借鉴五项改进交付：护栏 #4 事件词汇表版本化（`backend/shared/event_vocab.py` 单一事实源，当前 `event.v4`；api/worker 落库带 `event_version` 保留字段、`_forward_loop` 按 `event_vocab_strict` 默认告警跳过/fail-closed 拒收）→ #1 clarify 问答恢复（API.md V1.72 转正：`ask_user_question` 中断落澄清卡，三类卡共用 `pending_confirm` 单行互斥、meta `schema_version=2`、回执 `clarify_ack`；`worker.general` 视野含 `ask_user_question`；前端 ClarifyCard）→ #3 审批终态（API.md V1.73：`approval_terminal` expired/cancelled、TTL `agent_approval_ttl_seconds` 幂等判龄、api 后台扫描、`/stop` 清悬挂审批卡；ApprovalCard 失效态）→ #2 上下文压缩事件化首期（API.md V1.74：`NativeToolResultStore` 超长结果先裁剪带标注、窗口裁剪留痕 `context_trim` 仅元信息）→ #5 执行选择显式化（`harness/security/exec_policy.py` 收敛沙箱/演练决策，默认行为不变）；全量门禁：api 854 passed / 20 skipped / 0 failed、worker 50 passed、前端 typecheck/build 通过；H5 批次 2 未完成项延续：`AGENT_CHECKPOINTER=postgres` 生产切换、网关粘性路由落地、重启恢复演练、`worker.sandbox` 安全评审（#1/#3 跨重启寻址价值仍依赖此前置，本批按单副本/memory 语义交付））

---

## 1. 项目简介与架构 (Overview & Architecture)

- **定位**：面向单一研发团队的测试用例生成平台，利用 AI Agent 将需求转为可审核的功能测试用例。
- **核心逻辑**：Agent 或 `/cases` AI 对话框生成用例候选 → 保存为草稿 → 人工审核确认入库。旧评测与压测只保留历史查询。

### 1.1 服务拓扑与网络端点
| 服务名称 | 容器标识 | 端口 | 访问方式 / 说明 |
| :--- | :--- | :--- | :--- |
| **Web 前端** | `web` | `80` | `http://47.119.132.83/`（Nginx 反代 `/api` 与 `/ws`） |
| **API 服务** | `api` | `8000` | 默认仅绑定回环 `127.0.0.1:8000`（FastAPI + Swagger + 短 MCP）；生产默认关闭 `/docs`、`/redoc`、`/openapi.json`，仅经 SSH 隧道按需设置 `API_DOCS_ENABLED=true` 查看；生产公网不应暴露 `:8000`，确需直连必须显式设置 `API_BIND_HOST=0.0.0.0` 并配合防火墙或访问控制 |
| **Worker 引擎** | `worker` | - | 容器内部网络通信，只领取测试用例生成任务 |
| **数据库** | `postgres` | `5432` | PostgreSQL 16 关系数据库（pgvector 镜像，含向量扩展；持久卷 `pgdata`） |
| **缓存/记忆** | `redis` | - | 容器内部网络通信；Harness 记忆层短期回合状态与幂等键（持久卷 `redisdata`） |
| **RAG 引擎** | `lightrag` | 容器内 `9621` | LightRAG 混合检索；不映射宿主机，业务接口要求内部口令 |
| ~~**压测引擎**~~ | ~~`stress`~~ | — | **已下线（2026-11-19）**：创建压测任务要求父任务为 benchmark/rag，而这两类新建入口早已停用；容器常驻只白占内存。`backend/stress` 代码与 `GET /api/tasks/{id}/stress-series` 历史查询仍保留。 |

> 初始管理员：用户名由 `.env` 的 `BOOTSTRAP_ADMIN_USERNAME` 注入（默认 `admin`），口令由 `BOOTSTRAP_ADMIN_PASSWORD` 注入；`server-setup.sh` 随机生成，生产环境下弱口令（如 `admin123`）会被启动安全守卫拒绝创建（V2.51）。

### 1.2 核心架构流
```text
浏览器 Vue 3 (Naive UI)
  │── WS: /ws/agent?ticket= ──► FastAPI Agent Host (纯对话流式生成 + 任务事件桥接)
  │── REST: /api/* ───────────► FastAPI REST API (认证 / 协议档 / 数据集 / 报告)
                                        │
                                        ▼
                                  PostgreSQL 16 (tasks 状态机 / task_events / 数据集)
                                        │
                                        ▼
                                  Python Worker (异步执行：三协议评测 / LightRAG / 派生压测)
```

> 骨架化说明（V1.6.0）：Agent 图已收敛为单节点纯对话
> `START → chat_stream → END`；多范式路由（direct/chat/react/plan_solve）、
> ReAct 思考链、reflect 反思、思考流、澄清卡、确认卡、短工具调用与斜杠命令
> 已全部移除，仅保留消息 → LLM 直接生成回复 → `assistant_message` +
> `response.completed` 的最小链路。
>
> 混合引擎增量（V1.5 实施状态地图）：`hybrid_engine_enabled=true` 时图为
> `START → router → direct | chat | workflow(八节点 DAG) | agent(TAOR 子图)`；
> Workflow 链为 W0 select_skill → W1 prepare_slots → W2 load_skill → W3 validate_gates
> → W4 build_task_spec → W5 await_confirm → W6 enqueue → W7 summarize。W5 首次到达
> 时发确认卡并收尾本轮，用户确认后经 `pending_confirm` 行锁事务清卡，再以
> `workflow_confirm` 注入重放回合——**入队唯一经 W6**；W0/W2/W3/W6 失败统一补
> `response.completed(error)`，确保每轮恰有一个终态事件。
> Agent 链为 plan → discover → orchestrator ⇄ tools，orchestrator 停止或守卫截断后
> **一律进 reflect 判决**：pass/clarify/reject 收尾（reject 的
> `finish_reason="error"`），repair 回 orchestrator、retry 回 plan——两档均为**回合级**
> 硬上限（`MAX_REPAIRS=1` / `MAX_REPLANS=2`，常量唯一来源 `feedback/review.py`）。
> 默认关闭时行为不变。

### 1.3 权威文档与冲突裁决
1. **L0 产品权威**：[`docs/AI测试与评估平台-PRD.md`](docs/AI测试与评估平台-PRD.md)（功能范围、状态机、确认卡字段唯一真理）；
2. **L1 接口契约**：[`docs/AI测试与评估平台-API.md`](docs/AI测试与评估平台-API.md) **V1.4+**（REST/WS 路径、JSON 契约唯一真理）；
3. **Agent 子系统**：[`docs/AI测试与评估平台-Agent开发文档.md`](docs/AI测试与评估平台-Agent开发文档.md)（骨架化纯对话、上下文算法、长任务门禁）；**JSON 字段名与路径仍以 API.md 为准**；
4. **裁决铁律**：代码/计划与 PRD 冲突以 PRD 为准；接口与 API.md 冲突以 API.md 为准。禁止私自扩充产品范围（Agent 说明书新增路径必须先回写 API.md）。

### 1.4 文档命名与更新规范 (Documentation Conventions)
1. **统一文件命名**：所有设计、契约与技术方案文档统一归档于 `docs/` 目录，格式严格遵循 `docs/AI测试与评估平台-<模块或主题>.md`（如 `docs/AI测试与评估平台-Agent大模型接入与耗时技术方案.md`），严禁无前缀或随意自创命名；
2. **文档闭环更新**：功能迭代或契约演进后，必须在对应技术文档末尾同步追加「修改代码文件与作用清单」，并在文档头部更新版本号（如 `V1.1`、`V1.2`）与审查日期；
3. **提交与分支规范**：纯文档变更使用 `docs(<scope>): <中文描述>` 格式提交，重要文档改造建议拉出 `docs/<scope>-简述` 分支。

### 1.5 运行时数据流与实现状态地图

**任务状态机与 Worker 领取**（`tasks` 表 `queued→running→succeeded/failed/cancelled`）：
- Worker 主循环（`backend/worker/app/main.py`）在同一把 PostgreSQL 事务锁里数运行中的用例任务和页面 AI 作业，再 `SELECT ... FOR UPDATE SKIP LOCKED` 领取下一条；达到 `settings.max_running_tasks`（默认 3）就不再领。数据集导入不占这个名额。SQLite 单进程仍按先计数再领取执行；
- `uq_tasks_active_session` 部分唯一索引在创建侧保证**同一会话内任务串行**（防止确认卡重复提交）；
- 执行器（benchmark / testcase）自管数据库 Session，主循环只负责领取与终态兜底；**禁止跨 Session 传 ORM 对象**（会触发 `InvalidRequestError`，导致任务永久卡 `running`）。

**WS 事件机制**（`backend/api/app/routers/ws.py` + `session_connections.py`）：
- 持久事件统一写入 `ws_events` 表并带公共头 `{event, session_id, task_id, event_id, ts, payload}`；
- `_emit` 在连接锁内完成「取号 → 落库 → 发送 → 推进游标」；`_forward_loop` 后台循环按游标增量把 **Worker 进程外**写入的事件推送到当前连接；
- 断线重连按 `last_event_id` 补发；流式帧（`assistant_delta`）与心跳 `pong` 为瞬态帧，**不落库、不占事件号**（骨架化后无 `stream=think`）；
- 关闭码 `4401`=重新领票，`4404`=会话不存在/共享被收回。

**Agent Harness 并发模型**（`routers/ws.py` + `agent/graph.py`）：
- 收包循环**不得 await 整轮 Harness**，`_handle_user_message` 必须丢 `asyncio.Task` 执行；
- 会话级 abort 是进程内 dict（单副本或网关按 `session_id` 粘性路由的前提）；
- 默认关闭时 Agent 为单节点纯对话图（`graph.py` + `routing.py` 的
  `chat_stream_node`）；开启时 Router 分流至 Workflow DAG 或 Agent TAOR。`/stop`
  即时中断与 `cancel_task` 保留在收包循环。

**模型单一事实源**：`backend/shared/models.py` 由 api 与 worker 共用（`api/app/models.py` 仅为 re-export）；改表必须 `alembic revision --autogenerate`，禁止双副本漂移。

**实现状态地图（真实现 vs Mock）**：

| 模块 | 状态 | 位置 |
| :--- | :--- | :--- |
| benchmark 基准评测 | 已停用；执行器已从 Worker 移除（2026-12），遗留未结束任务由退役扫描取消，报告只读 | API 只读路由 `backend/api/app/routers/reports.py` |
| testcase 用例生成 | 真实执行器（六策略 LLM 生成、72h 确认超时扫描） | `backend/worker/app/testcase.py` |
| Agent 运行时 Skill | 仅保留 `skill-testcase` 默认模板 2.0；具备 `task.create` 的主 AgentLoop 每回合实际加载一次安全校验后的正文/修订快照，管理员编辑下回合生效，子专家/只读专家不加载。仅完整匹配旧默认内容才升级持久化副本，定制内容保留；停用 Skill 不再发布、枚举或加载 | `backend/api/app/harness/skills/`、`backend/api/app/agent/loop_wiring.py` |
| 需求基线与覆盖 | MVP 已交付：编号抽取、基线确认、用例绑定、覆盖率与自动关联候选；不改用例正文与 revision | `backend/shared/requirements.py`、`backend/api/app/routers/requirements.py` |
| 用例评审与版本 | MVP 已交付：人工评审请求/结论/评论、AI 历史、版本快照/diff/回滚新草稿；评审状态独立于 status | `backend/api/app/routers/case_reviews.py`、`backend/shared/case_review.py` |
| 用例质量看板 | MVP 已交付：运行/生成/确认/采纳率/成功率/AI 均分与按天/模型/状态/模块分布；只读聚合 | `backend/api/app/routers/metrics.py`、`frontend/src/views/CasegenQuality.vue` |
| 开发用例质量评测 | `quality` 使用既有异步生成/对比作业；规则分与执行、人工复核分离，不创建评测任务入口或质量门禁 | `tools/agent-eval/agent_eval/{quality,jobs,branch_gold,review}.py` |
| 用例定向补生成 | 候选范围、智能体草稿中人工提供的原文或已确认绑定基线选取片段；候选审核实时展示真实编号/词面线索、结构提示与反向/边界/状态词面缺口，可逐缺口复用既有补生成队列；结果仅返回候选，保留选择和人工修改，编号/词面不是覆盖事实 | `backend/shared/case_preview.py`、`frontend/src/utils/caseEvidence.ts`、`components/cases/{CaseEvidenceReview,CaseGenerationGaps}.vue`、`views/Cases.vue` |
| 用例生成记录 | 用例页侧面板统一查询全员 testcase 任务和本人的页面生成/对比/评审，服务端筛选分页；真实结果恢复、二次确认重试、停用历史只读与旧链接兼容；不合并执行队列、不自动采纳或入库 | `backend/api/app/services/generation_records.py`、`frontend/src/components/drawers/GenerationRecordsDrawer.vue` |
| 双模型用例对比 | 同需求/确认规则/策略/上限/提示下双侧生成，完整八字段与真实扩展对照、原文关联线索、页面人工覆盖及逐条合并新草稿；不自动判胜、合并分支或入库，旧 benchmark 只读保留 | `backend/shared/case_compare_workbench.py`、`case_preview.py`、`backend/worker/app/case_ai.py`、`frontend/src/components/compare/` |
| 需求变更分析 | MVP 已交付：基线版本链、版本 diff、受影响用例集/用例；只读分析，不自动改用例 | `backend/api/app/requirement_change_service.py`、`frontend/src/components/drawers/RequirementCoverageDrawer.vue` |
| 用例资产库 | MVP 已交付：确认物化、跨集合检索、标签、文本查重、历史回填；不做自动合并/复制 | `backend/api/app/case_asset_service.py`、`frontend/src/views/CaseAssets.vue` |
| 站内通知 | MVP 已交付：任务生成/失败、评审指派/结论通知；顶栏未读与通知页；无外发渠道 | `backend/api/app/notification_service.py`、`frontend/src/components/notifications/NotificationBell.vue` |
| 历史轨迹 | MVP 已交付：按回合聚合 AgentEvent，展示计时/工具/模型/token 与脱敏事件；无正文与工具结果 | `backend/api/app/routers/traces.py`、`frontend/src/components/drawers/TraceHistoryDrawer.vue` |
| 用量中心 | MVP 已交付：按天/模型/成员聚合 token 与调用；只读、无费用估算 | `backend/api/app/routers/usage.py`、`frontend/src/views/UsageCenter.vue` |
| MCP 中心 | 管理端只读默认注册目录、显式注册/目录检查与当前 API 进程调用观察，完整 JSON 契约和本地筛选；不执行工具、不提供任意第三方接入、不改运行时权限，媒体配置沿用既有表单 | `frontend/src/views/McpCenter.vue`、`utils/mcpCenter.ts`、`components/drawers/McpToolDetailsDrawer.vue` |
| 知识库工作台 | 全员只读目录、受限安全解析/真实索引状态、字符正文预览、显式检索/参考依据和候选确认保存；Owner/Admin 写入与维护；真实引擎/文档来源、未知指标与只读图谱，不恢复 RAG 评测任务、不自动认定金标或用例质量 | `backend/api/app/routers/kb.py`、`backend/shared/kb.py`、`frontend/src/views/Kb.vue`、`composables/useKbResource.ts` |
| 全局搜索 | MVP 已交付：八类实体只读检索，私有会话/工作区/记忆按属主过滤 | `backend/api/app/routers/search.py`、`frontend/src/components/search/GlobalSearch.vue` |
| rag 知识库评测 | 已停用；执行器已从 Worker 移除，保留历史报告只读 | `backend/shared/kb.py` |
| stress 压测 | 已停用；执行器与停止重试已从 Worker 移除，遗留任务直接取消（引擎容器已下线，不再发停止请求） | — |
| Agent 图 | **混合引擎灰度中**：默认关闭时为骨架化纯对话（`START → chat_stream → END`）；开启后 `START → router → direct/chat/workflow/agent`。H0–H5 批次 1（见版本行）均已交付；V1.8（dsh 借鉴五项）追加：#4 事件词汇表版本化（`shared/event_vocab.py` 单一事实源、`vocab_version` 公共头、落库 `event_version` 保留字段、`event_vocab_strict` 转发护栏，当前 `event.v4`）；#1 clarify 恢复（API.md V1.72：`ask_user_question` 澄清卡 B 路线——三类卡共用 `pending_confirm` 单行互斥、`meta.schema_version=2` 且对旧卡零影响、回执 `clarify_ack`；前端 ClarifyCard 与 Confirm/Approval 同构）；#3 审批终态（API.md V1.73：`approval_terminal` expired/cancelled、TTL 幂等判龄 + api 后台扫描、`/stop` 清悬挂审批卡，ApprovalCard 失效态）；#2 压缩事件化首期（API.md V1.74：超长工具结果 store 先裁剪带标注、窗口裁剪留痕 `context_trim` 仅元信息）；#5 执行选择显式化（`harness/security/exec_policy.py` 决策收敛，默认行为不变）。H5 批次 2 **未完成**：`AGENT_CHECKPOINTER=postgres` 生产切换、网关粘性路由落地、重启恢复演练、`worker.sandbox` 安全评审（#1/#3 跨重启寻址依赖此前置，未切换前按单副本语义交付）；`thought`/`tool_progress`/`tool_output_delta`/`plan` 无生产者，主开关默认关闭 | `backend/shared/event_vocab.py`（新）、`backend/api/app/agent/{graph,routing,router_node,workflow_nodes,taor_nodes}.py`、`backend/api/app/routers/{ws.py,main.py}`、`backend/api/app/harness/{security/exec_policy.py(新),execution/{toolnode,ask_user,native_results}.py,orchestration/agents.py,context/window.py,contracts/events.py}`、`backend/worker/app/events.py` |

---

## 2. 项目结构 (Project Structure)

```
ai-eval-platform/
├── backend/
│   ├── api/                     # FastAPI 主服务（路由、认证、数据模型、短 MCP）
│   │   ├── app/                 # 核心代码（routers/, models.py, schemas.py, errors.py, security.py, agent/）
│   │   ├── migrations/          # Alembic 数据库迁移版本脚本
│   │   └── tests/               # Pytest 自动化测试
│   ├── worker/                  # 异步任务 Worker（用例生成任务、页面用例 AI 任务、数据集导入）
│   ├── lightrag/                # LightRAG 服务组件
│   └── stress/                  # go-stress-testing 压测组件
├── frontend/                    # Vue 3 前端工程（Naive UI, Pinia, Vue Router, Vite）
│   └── src/                     # 源码（api/, layouts/, router/, stores/, views/, naive-theme.ts）
├── deploy/                      # 部署脚本（server-setup.sh 服务器初始化, deploy.sh 同步部署）
├── docs/                        # PRD、API 契约、原型设计与开发计划
├── Web-Prototype/               # 静态 HTML 原型（视觉与交互参考）
└── docker-compose.yml           # 全栈六件套容器编排文件
```

### 2.1 常用开发命令（工作目录 = 命令所在目录）

后端 API（`backend/api/`）：
- 安装依赖：`pip install -r requirements.txt -r requirements-dev.txt`
- Lint：`ruff check . ../shared`（CI 会连同 `backend/shared` 一起检查）
- 全部测试：`pytest`
- 单个文件：`pytest tests/test_ws_agent.py`
- 单个用例：`pytest tests/test_ws_agent.py -k "confirm_ack"`
- 生成迁移：`alembic revision --autogenerate -m "中文描述"`
- 应用迁移：`alembic upgrade head`（api 容器启动时自动执行）

后端 Worker（`backend/worker/`）：
- 测试：`PYTHONPATH=.:.. pytest`（依赖共享包 `backend/shared`；Windows 用 `set PYTHONPATH=.;..`）

前端（`frontend/`）：
- 开发热更：`npm run dev`（http://localhost:5173，`/api` 与 `/ws` 代理到 :8000）
- 类型检查：`npm run typecheck`（`vue-tsc --noEmit`；注意 `npm run build` **不包含**类型检查）
- 构建：`npm run build`

全栈一键启动：`docker compose up -d --build`（前端 http://localhost，API http://localhost:8000/api/health，Swagger http://localhost:8000/docs）

---

## 3. Git 提交与分支规范 (Git Conventions)

采用 **[Conventional Commits](https://www.conventionalcommits.org/)** 规范。**提交描述（Subject 与 Body）必须使用中文**。  
提交作者身份由宿主机当前的 Git 配置（`git config`）或 GitHub CLI 自动决定。

### 3.1 模块开发必须开分支（强制）

`main` 只接受已审查的合并，**禁止**在 `main` 上直接开发模块功能、修缺陷或改契约。AI Agent 写代码前必须确认当前分支**不是** `main` / `master`；若在主干上，先开分支再改。

```text
main（保护，仅 PR 合入）
  └── feat/agent-harness
  └── feat/web-confirm-card
  └── fix/worker-progress
  └── docs/api-v1.4
         │
         ▼
      Pull Request → 人工审查与本地门禁 → 合并 main → 按变更触发 CI/CD（纯文档跳过）
```

**分支命名**：`<type>/<scope>-<短横线英文或拼音简述>`，type/scope 与提交规范同一套。

| 场景 | 分支示例 | 说明 |
| :--- | :--- | :--- |
| Agent 子系统 | `feat/agent-harness` | 对话、Harness、斜杠、WS |
| API / 短 MCP | `feat/api-slash-commands` | FastAPI 路由、契约落地 |
| 前端工作台 | `feat/web-context-meter` | Vue 页面与组件 |
| Worker / 压测 | `fix/worker-rag-stub` | 长任务、进度、LightRAG 占位 |
| 数据集 / 用例 | `feat/dataset-ai-generate` | 页面 AI 候选 |
| 文档 / 契约 | `docs/api-agent-prefs` | 仅文档也可开分支，避免和功能混在 main |

规则：

1. **一模块一分支**（或一 Task 一分支）。Agent、前端、Worker 不要堆在同一条长期分支上。  
2. 从最新 `origin/main` 拉出：`git fetch origin && git checkout -b feat/agent-xxx origin/main`。  
3. 推送功能分支：`git push -u origin HEAD`。合入用 **Pull Request**，禁止把功能分支 `push --force` 到 `main`。  
4. **功能分支直接推送不跑 Actions；PR 按路径运行适用检查，生产只跟 `main`**。应用 CI 与评测工具离线检查独立；提交、开 PR、合入前按 §2.1 及 §3.2 完成本地门禁。
5. 允许直接在 `main` 的例外：**无代码、无迁移**的错别字级文档（仍建议开 `docs/` 分支）。契约变更（API.md / PRD / Agent 说明书）按模块开 `docs/` 分支。  
6. 合并后删除远程功能分支，不在本地长期占用 `main` 做开发。

### 3.2 提交信息

- **提交格式**：`<type>(<scope>): <中文简述>`
- **常见 Type**：`feat`（新功能）、`fix`（修缺陷）、`docs`（文档）、`style`（格式）、`refactor`（重构）、`test`（测试）、`ci`（CI/CD）、`chore`（杂项）。
- **常用 Scope**：`api`、`worker`、`web`、`mcp`、`rag`、`stress`、`auth`、`dataset`、`profile`、`task`、`report`、`agent`、`deploy`。
- **提交前强制门禁**：提交代码前**必须在本地先完成构建与自检**，确保 0 错误后方可执行 `git commit`：后端 `cd backend/api && ruff check . ../shared && pytest`、`cd backend/worker && PYTHONPATH=.:.. pytest`；前端 `cd frontend && npm run typecheck && npm run build`。
- **纯文档例外**：仅修改 `docs/**`、根目录 `*.md`、各级 `README.md` 时，无需应用构建与测试，只校验文档内容、链接与 `git diff --check`。运行时提示词（例如工具目录中的 `SKILL.md`）不属于说明文档例外。仅修改部署脚本/工作流时，运行部署单元测试、Shell 语法、工作流 YAML 和 Python 静态检查，无需构建未修改的业务应用。
- **提交标题编码检查（强制，防乱码）**：提交消息含中文时，**禁止在非 UTF-8 终端（如 Windows PowerShell）直接内联中文参数**执行 `git commit -m "中文标题"` / `gh pr create --title "中文"`——终端编码会把中文标题写成乱码并永久进入历史（曾发生：`docs: 娣峰悎寮曟搸…`）。正确做法与提交前检查：
  1. 中文提交消息一律写入临时文件后 `git commit -F <msg_file>`（`gh pr create` 同理用 `--body-file`，标题用 ASCII 或经文件传递）；
  2. 提交后立即检查标题可读：`git log -1 --format=%s` 与 `git show -s --format=%B HEAD` 输出必须为正常中文；
  3. 乱码特征速查：出现 `�`（替换符）、`娣峰悎` 类错位汉字段、`?` 替代中文、或英文与乱码混排即视为失败；
  4. 发现乱码：**未推送** → `git commit --amend` 用文件方式重写；**已推送未合入** → 分支内 amend 后 `push --force-with-lease`；**已合入 main** → 改写历史影响 CD 与协作者，须先评估（除非用户明确授权，禁止 force push main），并优先以修正提交记录说明。
- **中文示例**：
  - `feat(api): 新增 WebSocket 短票鉴权接口`
  - `fix(worker): 修复大模型裁判调用超时重试逻辑`
  - `docs(agent): 更新自动部署排查指南与提交规范`

---

## 4. 自动部署与 CI/CD (CI/CD & DevOps)

```text
功能分支 Push    ──► 不触发 GitHub Actions
Pull Request    ──► 按路径运行应用 CI 和/或 Agent Eval Offline，不发布
push main       ──► 按路径运行应用 CI；成功后才触发 Deploy 规划
                  │ Plan：对比上次成功部署提交，计算需要重建的服务
                  │ Build：GitHub Runner 构建镜像并推送 GHCR（ghcr.io/rue1218/ai-eval-platform-<服务>:<提交>）
                  ▼
             CD（SSH 以 root 登录）──► 服务器 /opt/ai-eval-platform
                  │ 从目标提交提取 deploy/deploy.sh 执行（入口与提交严格同版本）
                  ▼
             deploy.sh：reset 到精确提交 → 仅拉取变化服务镜像（并发上限 DEPLOY_PULL_PARALLEL=2）→ 滚动替换
```

**生产只跟 `main`。** 应用 `CI` 按路径在 PR 和主干运行；`Deploy` 自动入口只接受本仓库主干推送成功的应用 CI。手动入口可使用成功主干 CI 的同一提交或之后逐提交仅改离线工具及说明文档的目标，目标需在该主干历史上；显式 `force_redeploy` 才全量构建并重建运行中的业务服务。`tools/agent-eval/**` 及其独立工作流单改时仅走离线评测，不触发应用 CI 或常规备用发布巡检；混有应用差异时仍走应用门禁。纯说明文档按既有路径规则跳过，运行时提示词不按说明文档处理。

**增量部署单一事实源**：Actions 和服务器统一调用 `deploy/plan_services.py`，对比上次成功部署与目标提交（包含失败轮次的累积改动）。按 Dockerfile 的 COPY/ADD 输入选择服务；`backend/*_mcp/Dockerfile` 自动发现工具。取消 runner 常驻构建、部署脚本改动强制构建全部 MCP。无变化服务复用上次成功镜像；首次部署/基准丢失或 Compose 构建输入变化时保守全量构建。不得把运行时 Markdown 提示词误当纯说明文档过滤。

精确目标部署在非 `main` 的开发分支或已跟踪文件存在未提交修改时停止；重置前检查目标新增路径是否与未跟踪/忽略文件或符号链接冲突，不覆盖这些内容。无目标的手动开发分支部署维持原行为。工作流只接受包含精确部署安全契约的目标脚本，成功后复核目标 HEAD 与标记，并仅采用最近可证明成功的部署作业作为基准；旧记录、无法确认的记录或后续失败/取消的部署触发全量构建。Actions 明确传入空基准时，服务器不得回退到本机标记。

镜像默认在 GitHub Runner 上构建并推送 GHCR，服务器只拉取；仅回退路径（手动执行 `deploy/deploy.sh` 或备用巡检 `mode=local`）会在服务器本地逐服务串行 `docker compose build`（web 受 `NODE_BUILD_MEMORY` 限制，默认 1536）。纯文档变更（`docs/**`、`*.md` 等）不触发部署。

### 4.1 Secrets 配置清单
- `SSH_HOST`：`47.119.132.83`（纯 IP，严禁带 `http://`）
- `SSH_PORT`：`22`（**必须是 22**，切勿误填 Web 的 80/8000）
- `SSH_USER`：`root`（服务器无 `deploy` 用户，仓库/密钥/部署均以 root 运行）
- `SSH_PRIVATE_KEY`：服务器 root 的完整私钥（`/root/.ssh/id_ed25519`，含首尾标记）
- `SSH_KNOWN_HOSTS`：已在管理通道核验的目标主机 OpenSSH `known_hosts` 行（22 端口主机字段为部署地址；非 22 端口为 `[部署地址]:端口`；获取方式与轮换要求见《生产审查整改与安全部署方案》）；缺少时 Deploy 会在连接服务器前失败，不得用部署时即时扫描结果替代核验

### 4.2 部署与构建失败排查 SOP
1. **CI 失败**：本地进入 `backend/api/` 执行 `ruff check --fix .` 与 `pytest`；进入 `frontend/` 执行 `npm run build`。
2. **CD SSH 握手失败 (`connection reset by peer`)**：检查 `SSH_PORT` 是否误填为 80/8000（必须为 22）；确认云服务器安全组 22 端口对 `0.0.0.0/0` 放行。
3. **Docker 容器残留 (`No such container`)**：`deploy.sh` 会自动调用 `docker rm -f` 强力清理并自愈拉起。手动修复命令：
   ```bash
   docker rm -f $(docker ps -a -q --filter "name=ai-eval-platform") 2>/dev/null || true
   bash /opt/ai-eval-platform/deploy/deploy.sh
   ```
   （手动执行不带 CI 环境变量，走服务器本地构建回退路径，耗时较长。）
4. **容器状态异常 / 端口占用**：在服务器执行 `netstat -tlpn | grep -E '80|8000|5432'` 排查端口占用；执行 `docker compose logs -n 100 api` 查看日志。
5. **git `HEAD.lock` / `update_ref failed`**：被取消的旧 CD 可能留下 `/opt/ai-eval-platform/.git/HEAD.lock`。确认没有正在跑的 `git`/`deploy.sh` 后删除锁文件并重跑 Deploy：
   ```bash
   rm -f /opt/ai-eval-platform/.git/HEAD.lock /opt/ai-eval-platform/.git/index.lock
   bash /opt/ai-eval-platform/deploy/deploy.sh
   ```
   `deploy.sh` 在拿到部署互斥锁后会自动清理过期 `*.lock`。
6. **紧急回滚**：首选 `git revert HEAD && git push origin main`（CI 重建并部署回滚后的镜像，`main` 继续前进，备用巡检不会回退）。仅临时恢复服务器时，在 `/opt/ai-eval-platform` 先将 `.deploy-mode` 设为 `actions` 停止备用巡检，再执行 `git reset --hard <commit_id> && DEPLOY_COMMIT=$(git rev-parse HEAD) DEPLOY_SCRIPT_RELOADED=1 bash deploy/deploy.sh`（`DEPLOY_COMMIT` 精确指向当前 HEAD 且 `DEPLOY_SCRIPT_RELOADED=1` 跳过旧提交脚本的再次同步/重载，兼容不支持 `DEPLOY_CURRENT_HEAD` 的旧提交；`reset --hard` 会丢弃工作区未提交改动，执行前确认无人在改）。

### 4.3 服务器侧备用巡检（GitHub Actions 不可用时的回退链路）

服务器 root crontab 每 5 分钟执行 `deploy/auto-deploy-watch.sh`，巡检 `origin/main` 是否有未部署提交；行为由未跟踪文件 `/opt/ai-eval-platform/.deploy-mode` 控制：

- `actions`（默认）：只记录「待部署」日志，由 GitHub Actions 主链路完成部署，避免双链路重复部署；
- `local`（回退）：发现新提交即在服务器本地构建并部署，不依赖 Actions。切换：`echo local > /opt/ai-eval-platform/.deploy-mode`；恢复主链路：`echo actions > /opt/ai-eval-platform/.deploy-mode`。

巡检/部署日志在 `/opt/ai-eval-platform/logs/auto-deploy.log`（cron 标准输出重定向在 `logs/auto-deploy-cron.log`）。备用巡检与 Actions 共用 `.deploy.lock` 部署互斥锁，不会并发部署；需要手动立即部署一次时执行 `bash /opt/ai-eval-platform/deploy/auto-deploy-watch.sh --force`。

---

## 5. 开发规范 (Development Standards)

### 5.1 全中文注释要求（核心铁律）
所有新增与修改的代码（Python、Vue/TypeScript、Shell），**函数/类 docstring、复杂业务分支、类型定义必须配齐中文注释**。

```python
# Python 注释范例
@router.post("/tasks", response_model=TaskOut, summary="创建评测任务")
async def create_task(payload: TaskCreateIn, db: Session = Depends(get_db)) -> Task:
    """创建评测任务并入队 (queued)。若 payload.with_stress=True，评测成功后由 Worker 派生压测。"""
```

### 5.2 后端规范 (Python 3.12 / FastAPI)
1. **10 大标准错误码**：禁止原生 422/500 直接出给浏览器，必须统一抛出 `AppError(code=ErrorCode.XXX, message="说明")`：
   `UNAUTHORIZED`(401/403), `VALIDATION`(400), `NOT_FOUND`(404), `BUDGET_EXCEEDED`(409), `CONCURRENCY`(409), `WHITELIST`(403), `NEED_APPROVAL`(403), `UPSTREAM`(502), `TIMEOUT`(504), `INTERNAL`(500)。
2. **数据库与迁移**：修改 `models.py` 后必须通过 Alembic 生成迁移脚本：`alembic revision --autogenerate -m "..."`，禁止私自手动改库。
3. **安全与鉴权**：API Key 必须用 Fernet 加密存储且只写不回显；用户鉴权用 `HttpOnly` Cookie；WebSocket 使用 5 分钟有效期的单次短票 `ws-ticket`。
4. **长短任务分离**：`api` 容器仅负责快速交互与任务入队，耗时评测与压测全部由 `worker` 异步消费并下发给 `stress` 容器执行。**禁止**在 `routers/ws.py` / `harness.py` 里 `time.sleep` 评测、同步调用 `benchmark.run` / `rag.evaluate` / `testcase.generate` / `stress.run`、或轮询等到任务终态。
5. **能力未启用**：抛 `AppError(ErrorCode.VALIDATION, ...)`，HTTP **400**。禁止用 409 表示「功能没做」。LightRAG 已接入真实引擎（V2.9，引擎不可用时文档状态记 `failed`）；`kind=rag` **不得** mock `succeeded`，真实本地关键词兜底执行允许，但报告**必须**以 `degraded`/`engine_counts` 标注引擎来源（V1.3），禁止无标注把兜底成绩当作 LightRAG 引擎结果。

### 5.2.1 异常处理与控制台追踪（冻结）

业务失败一律 `raise AppError`。外层只把 `AppError` 转成 REST JSON 或 WS `error` 事件。**禁止** `except Exception` 后把 `str(exc)`、traceback、SQL、上游原文发给浏览器。

API 捕获并记录疑似数据库异常日志时统一用 `app.errors.log_exception_safely`（未捕获 HTTP 异常由 `SafeErrorLogMiddleware` 兜底）：命中 SQLAlchemy 异常链只记异常类型与 SQLSTATE，不输出 SQL、绑定参数、正文或堆栈；非数据库异常保留原堆栈；均不得回显浏览器。

内部函数（短工具、LLM、校验）冻结写法：

```python
from app.errors import AppError, ErrorCode
from app.agent.log import agent_trace

try:
    ...
except AppError:
    raise
except Exception as exc:
    agent_trace(f"内部异常 type={type(exc).__name__}")
    raise AppError(ErrorCode.INTERNAL, "操作失败") from exc
```

WebSocket 分发冻结写法：

```python
try:
    await _handle_user_message(...)
except AppError as exc:
    agent_trace(f"user_message AppError code={exc.code.value}")
    await _emit(
        db, ws, session_id, "error",
        {"code": exc.code.value, "message": exc.message},
        state=state,
    )
```

控制台：`agent_trace("...")` 打到 stderr（`[agent] ...`），Docker logs 可见。只打协议名、模型名、耗时、工具名、错误码，**禁止**打印 API Key、Cookie、密码、完整提示词。Worker 用 `print(..., flush=True)` 的 `[worker] start/succeeded/failed` 同样不得带密钥。

未配置 Agent 协议档、上游 4xx/5xx、超时分别归一为 `VALIDATION` / `UPSTREAM` / `TIMEOUT`，与 `llm.py` 现实现一致。

### 5.3 前端规范 (Vue 3 / TypeScript / Naive UI)
1. **统一架构**：采用 `<script setup lang="ts">` + `naive-ui`，严格遵循薄荷绿/深空蓝设计令牌 (`naive-theme.ts`)。
2. **通信与重连**：API 使用相对路径 `/api/*`；WS 使用相对路径 `/ws/agent?ticket=${ticket}`，支持断线按 `last_event_id` 自动补发事件流。关闭码 `4401` 重新领票，`4404` 视为会话不存在。
3. **确认卡默认值** 与 API.md §5 / PRD 5.2.2 同一份：`backend/api/app/agent/defaults.py` 是唯一默认值来源，前端从服务端下发的确认卡 / TaskSpec 渲染，禁止前端另备 sample_size=20 等第二套默认（H2 批次 2 起混合引擎开启时 Workflow W5 恢复确认卡产出，默认关闭时不产出）。
4. ContextMeter 只读 `GET /api/sessions/{id}/messages` 的 `context_meter`；骨架化后斜杠命令已整体移除，前端不再请求 `/api/slash-commands`。
5. **改页面前先查公共件**：`components/common/` 已有 `StatusBadge`（任务状态徽章）、`EmptyState`（图标+标题+描述+操作槽的空态）、`KindTag`（任务类型标签）、`ProviderLogo`（供应商图标）。需要同类表现时优先复用，不要在页面里另写一套。注意各页面自建的状态徽章语义不同（用例集用 `confirmed/cancelled/generated`，任务用 `queued/running/succeeded`），不属同一套，不得为「统一」而强行合并。
6. **纯数据转换放 `utils/`**：不依赖 Vue 响应式的字段映射、归一化与判定（如 `utils/caseModel.ts`）抽成独立模块并配 `node:test` 单测，页面只保留状态与副作用。跨组件共享的类放 `styles/components/`，不要写在组件文件的非 scoped `<style>` 块里。
7. **被测模块的运行时相对导入带 `.ts` 扩展名**：单测加载器只转译 `.ts`、不解析无扩展名导入，缺扩展名会让该模块无法被单测加载。注意这条沿导入链传递——`api/http.ts` 自身合规后，仍会因 `utils/sshPasswordVault`、`api/mockData` 等下游模块缺扩展名而加载失败；新增运行时导入时（含多行 `import { … } from '…'`）一律带扩展名。

---

## 6. AI Agent 行为准则 (AI Guardrails)

### 🔴 六大核心红线（绝对禁止）
1. **禁止私自扩充产品范围**（如外部 MCP、自定义系统提示词、多租户等）；新 REST/WS 字段必须先改 API.md；
2. **禁止破坏统一错误契约**（必须归一化为 10 大 `ErrorCode`；未启用能力用 `VALIDATION` 400，不用 409）；
3. **禁止明文暴露敏感凭据**（API Key、密码、JWT Secret 严禁打印、回显或写入 `agent_trace`）；
4. **禁止跳过 Alembic 手动改库**（改 Model 必须配 Migration）；
5. **禁止全量无意义重写**（必须局部替换，保留已有注释与架构）。
6. **禁止在 `main` 上开发模块**（必须按 §3.1 开 `feat/` `fix/` `docs/` 分支，经 PR 合入）。

额外（Agent / Worker）：
- 禁止在 WS 收包循环里 `await` 整轮 Harness；禁止在 api 进程跑完长 MCP；
- 禁止 LightRAG 未接入时把 RAG 任务 mock 成成功；真实本地关键词兜底必须经报告 `degraded`/`engine_counts` 标注后方可出报告；
- 禁止 `except Exception` 后把异常原文或堆栈发给浏览器。
- **bash 必须走 bwrap 沙箱**（`sandbox.py`），禁止降级为裸 subprocess 或绕过沙箱执行命令（V1.2 红线）。

### 🟢 推荐操作五步法
1. **先查后改、先开分支**：查阅 PRD、API.md、Agent 开发文档；从 `origin/main` 拉出 `<type>/<scope>-简述` 再写代码；
2. **中文注释**：编写规范的中文 docstring 与代码注释；
3. **本地先构建与自检**：代码提交前执行 §2.1 的门禁命令；纯说明文档与部署配置按 §3.2 的例外验证，禁止为纯说明文档运行应用构建；
4. **规范中文提交**：严格采用 `<type>(<scope>): <中文描述>` 格式在**功能分支**上原子化提交；开 PR 后核对当前头提交适用的路径检查；
5. **监控部署**：`push main` 后关注 GitHub Actions CI/CD 流水线，异常时按 SOP 处置。

## V2.58 修改代码文件与作用清单（2026-12-02）

- `backend/shared/profile_env.py`、`backend/api/app/profile_env.py`、`backend/worker/app/profile_env.py`：内置三变量共享解析、配置校验与凭据隔离。
- `backend/api/app/platform_model.py`、`main.py`、`profile_access.py`、`routers/profiles.py`、`routers/admin.py`、`schemas/accounts.py`：启动登记、内置只读、默认锁定与三字段个人模型契约。
- `frontend/src/components/modals/ProfileModal.vue`、`components/admin/AgentProfilesPanel.vue`、`views/MyModels.vue`、`api/types.ts`、`api/http.ts`：移除新增供应商选择、可选高级设置及内置只读展示。
- `docker-compose.yml`、`.env.example`、`README.md`：API/Worker 同步注入服务器模型配置与启用说明。
- `backend/api/tests/test_platform_model.py`、`test_profile_schemas.py`、`test_profile_access.py`、`test_profile_credential_scope.py`、`backend/worker/tests/test_platform_model.py`、`frontend/tests/e2e/modelManagement.spec.ts`：只读、缺配置、最小创建、旧模板编辑与跨账号凭据隔离回归。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-Agent开发文档.md`：同步产品边界、接口契约与运行接线说明。

## V2.59 修改代码文件与作用清单（2026-12-02）

- `backend/shared/reasoning_templates.py`、`model_provider.py`、`backend/api/app/llm/providers/reasoning_templates.py`、`catalog.py`、`profile_reasoning.py`：共享模板/端点判断、探测版本与有效档位校验，保持 API 错误兼容。
- `backend/api/app/adapters.py`、`adapters_clients.py`、`responses_adapter.py`、`llm_client.py`、`backend/worker/app/protocol.py`：后台思考参数投影为 Chat/Responses/Messages/Google 的真实 JSON，移除不兼容参数、保留正文预算。
- `backend/worker/app/testcase.py`、`case_ai.py`：固化模板探测快照与本档凭据，分批生成、评审字段和修订并发复核。
- `backend/shared/document_text.py`、`backend/api/app/agent/attachments.py`、API/Worker `requirements.txt`：受限文本/Office/PDF 解析、`pypdf==7.2.0`、原始格式识别、派生正文原子发布和原件隔离。
- `backend/shared/casegen.py`、`case_preview.py`、`backend/api/app/routers/cases.py`：业务字段精确去重、软配额与真实策略自检、来源修复、待澄清/正文/评审修订/评审条数入库检查。
- `frontend/src/views/Cases.vue`、`api/types.ts`、`api/http.ts`：DOCX/PDF 来源校验、OCR 边界、结构/AI 评审独立提示与修订 Mock。
- `backend/api/tests/test_background_reasoning.py`、`test_document_text.py`、`test_casegen.py`、`test_cases_audit.py`，`backend/worker/tests/test_background_reasoning.py`、`test_case_ai_quality.py`、`test_testcase.py`、`conftest.py`，`frontend/tests/e2e/casesAudit.spec.ts`：最终 HTTP JSON、文档安全/长文读取、分支保留及入库/并发回归。
- `backend/api/tests/fixtures/casegen_branch_golden.json`、`casegen_repaired_golden.json`：旧真实样本误去重回归与新 30 条/78 分样本拒绝入库回归，无凭据。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-Agent开发文档.md`、`AI测试与评估平台-用例生成质量修复验证报告.md`：契约、产品/运行边界、实际门禁与未上线说明。

## V2.60 修改代码文件与作用清单（2026-12-02）

- `backend/api/app/harness/skills/{storage,registry,workflows,__init__}.py`、`files/skill-testcase/SKILL.md`：只登记用例生成、模板 2.0、完整旧模板匹配升级、定制保留、升级/编辑/审计恢复共用写锁、不可变正文/修订与接管校验；删除基准评测、知识库评测、压测三个 `SKILL.md`。
- `backend/api/app/agent/loop_wiring.py`、`experts.py`、`expert_prompts/testcase_agent.md`：能力门控真实加载、下回合刷新、三协议 Skill 用量归因及角色/工作流职责分离。
- `backend/api/app/agent/workflow_nodes.py`、`router_node.py`、`harness/orchestration/{plan,confirm_spec}.py`、`harness/contracts/artifacts.py`：移除旧技能选择引用，旧任务拒绝与图内安全收尾。
- `frontend/src/agent/skillLabels.ts`、`api/http.ts`、`components/admin/AgentSkillsPanel.vue`、`components/modals/AgentSkillFileModal.vue`、`views/Dispatch.vue`：唯一目录/Mock/标签/星图节点及编辑下回合生效；保留历史任务与标识色。
- `backend/api/tests/test_harness_skills.py`、`test_agent_skill_admin.py`、`test_agent_experts.py`、`test_loop_wiring.py`、`test_hybrid_h0_foundation.py`、`test_hybrid_h2_workflow.py`、`test_hybrid_h3_taor.py`：安全读写、定制保留、真实请求/回合快照、角色边界、旧 ID 拒绝及三协议用量回归。
- `frontend/tests/skillLabels.test.mjs`、`agent-skills-fixture.html`、`e2e/agentSkills.spec.ts`、`e2e/dispatchIntegration.spec.ts`：唯一目录、按需预览、修订保存/刷新、冲突草稿与星图；纯内存夹具不接触生产 API/配置。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-Agent开发文档.md`：同步唯一技能、能力门控、回合生效、质量边界和当前兼容契约。

## V2.61 修改代码文件与作用清单（2026-12-03）

- `frontend/src/views/Cases.vue`、`styles/views/cases.css`：八业务列与完整编辑/只读详情、候选子模块链路、长正文与固定辅助列/内部滚动、资源树收起和键盘流。
- `frontend/src/utils/caseClassification.ts`、`api/types.ts`、`components/modals/ImportCasesExcelModal.vue`：五分类标签/新建选项、已有分类原值保留、八字段与旧模板导入说明。
- `backend/api/app/case_excel.py`、`app/services/case_io.py`：新表头与旧别名兼容、模板示例按字段投影、前八列同序、正文换行/表头冻结、元信息与扩展列完整导出。
- `backend/shared/casegen.py`：共享生成提示明确八字段语义与五分类，保持六策略、历史解析、质量门禁与精确业务字段去重。
- `backend/api/tests/test_case_excel.py`、`test_casegen.py`：八字段与五分类、新旧表头、模板/导出往返及历史 ZD/六策略回归。
- `frontend/tests/caseClassification.test.mjs`、`tests/e2e/casesAudit.spec.ts`、`casesFieldsLayout.spec.ts`、`typography.spec.ts`、`tests/typography-fixture.html`：字段保存/重载、分类与旧数据、候选追加/重试/改存、只读全文/键盘和明暗主题 1440/1280/390px 布局；夹具仅使用内存，不写生产 API/配置。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-设计规范.md`、`AI测试与评估平台-Agent开发文档.md`：对应字段键、布局、生成与兼容边界。

发布前验证：API 全量 2804 passed/92 skipped，Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build 通过，lint 0 error（65 条存量 warning），单测 193/193、CI=1 E2E 217/217（包含最终多行测试点详情复跑）；部署单测 39/39，迁移链唯一 head `f1a2b3c4d5e6`，`git diff --check` 通过。开发验收时生产地址的浏览器直访被环境拦截，视觉验收使用本地隔离样例；不把本地测试和截图当作真实模型质量或生产部署证据。发布状态以远端提交、流水线与线上版本核验为准，不改生产配置/业务数据。

## V2.62 修改代码文件与作用清单（2026-12-03）

- `backend/api/app/services/generation_records.py`：两类记录 SQL UNION 后统一排序/计数/筛选分页，私有作业隔离、软删集合裁剪、安全进度/错误/需求快照和采纳关联行锁。
- `backend/api/app/routers/cases.py`、`schemas/cases.py`：固定记录查询、作业详情快照、重试入队、评审当前 revision 共用校验与可选 `source_job_id` 同事务采纳关联。
- `frontend/src/components/drawers/GenerationRecordsDrawer.vue`、`utils/generationRecords.ts`、`api/http.ts`、`api/types.ts`：真实状态/进度、按页刷新、乱序保护、按需详情/恢复、二次确认重试/取消及只读历史。
- `frontend/src/views/Cases.vue`、`styles/views/cases.css`：全状态入口、旧深链隔离、候选快照恢复与新草稿默认采纳，保护已有编辑、未保存批次和在途保存；保持表格内部滚动与可读字阶。
- `frontend/src/router/index.ts`、`layouts/MainLayout.vue`、`components/search/GlobalSearch.vue`、`components/agent/loop/AgentWorkspace.vue`、`views/Dispatch.vue`、`views/ModelCompare.vue`、`components/dispatch/{DispatchOverlays,DispatchGanttDrawer}.vue`：移除任务导航、兼容旧路由、更新真实任务/集合链接；删除无调用的 `views/Tasks.vue`，历史数据未删除。
- `frontend/src/components/drawers/TaskDetailDrawer.vue`：历史强制只读、详情乱序/错误提示与未知进度，不制造时间线占位事件。
- `backend/api/tests/test_generation_records.py`：34 项归属、参数、SQL/HTTP、事务失败、修订并发、软删除和重试回归。
- `frontend/tests/generationRecords.test.mjs`、`e2e/{generationRecords,tasksIntegration}.spec.ts`、`cases-audit-fixture.html`、`typography-fixture.html`、`ui-full/run.mjs`：进度/旧链接、记录筛选分页、恢复/采纳/失败保护、重试/历史只读、轮询/乱序与 1440/1280/390px 明暗布局；夹具不调用生产或真实模型。
- 四份产品/API/设计/Agent 文档：同步当前入口、增量契约、权限、实际清单与验收边界。

最终隔离验证：API 全量 2838 passed/92 skipped，Worker 89 passed/1 skipped，API/shared ruff 通过；前端 typecheck/build 通过、lint 0 error（65 条存量 warning）、单测 195/195、`CI=1 npm run test:e2e` 238/238。原分页断言早于请求发出，修正为等待实际请求和第二页条目后连续 3 次通过，并纳入最终全量。迁移链仍唯一 head `f1a2b3c4d5e6`，本轮无新增迁移。浏览器使用真实组件的纯内存样例验收明暗/手机布局与候选恢复，16px 正文、无页面横向溢出，关闭浏览器释放预览会话；不据此宣称真实模型质量或生产部署通过。发布状态以远端提交、流水线与线上版本核验为准；不改生产配置、密钥或业务数据。

## V2.63 修改代码文件与作用清单（2026-12-03）

- `frontend/tests/e2e/generationRecords.spec.ts`：采纳两个场景等待真实保存请求和新草稿展示、断言 `saved_case_set_id`；纯内存夹具注入请求延迟，避免依赖点击返回与网络完成之间的偶然时序。
- `AGENTS.md`：记录首次主干门禁的测试竞态与发布前复验，不将旧门禁通过或测试修正当成生产部署成功。

本地发布前复验：两个延迟保存场景各重复 3 次（6/6）、生成记录专项 20/20；API 2838 passed/92 skipped、Worker 89 passed/1 skipped、API/shared ruff、前端 typecheck/build 与单测 195/195 通过，lint 0 error/65 条存量 warning，`git diff --check` 通过。业务代码与 V2.62 一致，无新增接口或迁移；完整主干门禁与实际部署以流水线和线上版本核验为准。

## V2.64 修改代码文件与作用清单（2026-12-04）

- `backend/shared/document_text.py`：公开共享 Office ZIP 安全预检；保留需求提取全部工作表的范围，不与用例导入规则混淆。
- `backend/api/app/case_excel.py`、`app/services/case_io.py`：只读单遍扫描和实际行列预算、安全错误；所有导出字符串显式为文字，保留原值和数值/布尔类型。
- `backend/shared/casegen.py`、`backend/worker/app/case_ai.py`：完整业务评审输入、受限扩展 JSON 和来源证据约束；保留不同分支、既有分数解析与修订门禁。
- `frontend/src/components/drawers/CaseReviewDrawer.vue`、`views/Cases.vue`、`api/types.ts`：目标/代数/单飞与卸载保护、草稿/操作阻塞、修订/条数/历史事实、真实响应同步、检查类型分离，16px 与主题语义色。
- `backend/api/tests/test_case_excel.py`、`test_casegen.py`，`backend/worker/tests/test_case_ai_quality.py`：实际 XLSX 文字类型/往返、新旧兼容、ZIP/XML/扫描预算、业务投影和真实隔离 ORM 并发。
- `frontend/tests/case-review-fixture.html`、`e2e/caseReview.spec.ts`、`e2e/casesAudit.spec.ts`：乱序/连点/草稿/修订/卸载与 HTTP 202 作业链路，明暗/手机、16px 和实际对比度；只用内存，不调用生产或模型。
- 四份产品/API/设计/Agent 文档与 `docs/AI测试与评估平台-项目优化验证报告.md`：当前契约、边界和真实验证结果。

最终隔离验证：API 全量 2859 passed/92 skipped、Worker 89 passed/1 skipped，API/shared 与 Worker/shared ruff 通过；前端单测 195/195，对比度修正后 typecheck/build、评审专项 16/16 与最终 `CI=1 npm run test:e2e` 256/256（5.6 分钟）通过，最终 lint 0 error/65 条存量 warning。截图发现深色建议文字仅 2.34:1，新增失败门禁后改为共享语义色，最终实际对比度 7.64:1。部署单测 39/39、迁移唯一 head `f1a2b3c4d5e6`，无迁移，`git diff --check` 通过。隔离浏览器核对 1440px 浅色与 390px 深色、16px 正文、无横向溢出/浏览器错误、一次评审调用、未保存无新增调用，无 `/api/` 资源请求；浏览器及本轮临时预览已关闭。未提交、推送或部署，不改生产配置/凭据/业务数据，不据此声明真实模型质量或生产部署通过。

## V2.65 修改代码文件与作用清单（2026-12-04）

- `frontend/tests/e2e/generationRecords.spec.ts`：追加失败/重试夹具加入 250ms 保存延迟，断言等待真实请求、采纳关联与候选关闭；保留不重复追加、原作业关联和保存次数检查，不修改业务实现、超时、重试次数或跳过测试。
- `AGENTS.md`、`docs/AI测试与评估平台-项目优化验证报告.md`：记录 PR 首轮门禁、可复现竞态和实际专项复验，区分开发隔离结果、发布门禁和线上证据。

发布前测试稳定性复验：仅加入延迟时复现 `ctx.saves[1].cases` 尚无请求的失败；修正后延迟场景连续 3 次通过，生成记录专项 20/20。前端 typecheck/build、单测 195/195 与 lint 0 error/65 条存量 warning 通过，`git diff --check` 通过。API/Worker 业务代码与 V2.64 相同，原隔离门禁保留为历史事实；当前头提交的 PR CI、主干 CI、Deploy 和线上版本须在发布时分别核对，不依据旧运行声明上线成功。

## V2.66 修改代码文件与作用清单（2026-12-04）

- `frontend/src/views/CasegenQuality.vue`、`styles/views/casegen-quality.css`：生成/入库与历史评审分层、真实双柱趋势、完整日期/键盘入口、统计范围和快照提示、局部搜索/状态筛选、独立记录/集合深链与明暗/手机布局。
- `frontend/src/utils/casegenMetrics.ts`：沿用生成记录状态词汇，零分母/缺评分/缺耗时占位、共用数量尺度和只筛最近记录的纯函数，不新增质量评级或统计来源。
- `frontend/tests/casegenMetrics.test.mjs`、`case-quality-fixture.html`、`e2e/casegenQuality.spec.ts`：8 项纯函数回归与 23 项真实壳层/组件浏览器回归，覆盖上限/比率/90 天/导航、乱序/单飞/卸载和 1440/1280/390px 明暗主题；夹具仅在内存构造样例，实际 API 请求被拦截，不写生产数据或调用模型。
- `docs/AI测试与评估平台-PRD.md`、`AI测试与评估平台-设计规范.md`、`AGENTS.md`：当前信息架构、统计边界、文件清单与实际验证。API V2.82、Agent V1.7.22 不变，没有 REST/WS/数据库增量或迁移，不改后台聚合、模型、Skill/MCP 和入库门禁。

最终隔离验证：前端 typecheck/build 通过，单测 203/203，lint 0 error/65 条存量 warning；`CI=1 npm run test:e2e` 全量 279/279（5.8 分钟，包含质量页 23 项和既有工作台回归）。专项首轮 24/25 的唯一失败是测试把 `innerText` 排版换行与 `textContent` 比较；改为完整 `textContent` 快照，不弱化汇总不变断言。连点刷新先复现重复请求，再加 handler 单飞保护；搜索、单飞和两种乱序场景各重复 3 次，12/12 通过，最终全量覆盖修正。既有后端指标契约专项 `test_casegen_metrics.py` 5/5 通过，本轮未重跑 API/Worker 全量，不将旧测试数量列作本轮结果。桌面/手机和明暗主题核对 16px 正文、实际 alpha 合成对比度 ≥4.5:1、内部滚动和无页面横向溢出；独立浏览器再次核对浅色运行区及深色手机完整 90 天、Home/End 和真实零点，无 `/api/` 资源请求或浏览器错误。浏览器和本轮临时预览已关闭。未提交、推送或部署，不改生产配置/凭据/业务数据，不把隔离样例当成线上视觉或真实模型质量验收。

发布前补充验证（用户随后授权提交、推送及部署）：API 隔离全量 2859 passed/92 skipped、Worker 89 passed/1 skipped，API/shared 与 Worker/shared ruff 通过；两套测试使用临时数据目录和独立 SQLite、回环 Redis 故障端口，不连接生产数据库或服务。迁移链唯一 head `f1a2b3c4d5e6`。上文未发布与未重跑后端全量为开发验收时的快照，不代表后续发布状态；本次发布须按当前头提交的 PR 门禁、合并提交的主干 CI、Deploy 及线上前端构建版本逐项核对，不绕过门禁或改生产配置/凭据/业务数据。

## V2.67 修改代码文件与作用清单（2026-12-04）

- `backend/shared/case_compare_workbench.py`：原文索引/码点区间、严格证据限额、完整保守对齐、原文检索线索与带原值的结构提示。
- `backend/shared/case_preview.py`：两侧共享确认规则按实际批次注入、来源/统一条件快照、已收束实际参数与完整用量标志，旧结构对比接口兼容。
- `backend/api/app/routers/cases.py`、`schemas/cases.py`、`schemas/__init__.py`、`services/generation_records.py`：只读来源准备、来源指纹/规则入队与重试校验、安全历史投影及坏/重复/超量证据剔除。
- `backend/worker/app/case_ai.py`：真实发起账号和当前两模型授权复查、来源证据复核、实际模型归因；地址/密钥仅内存使用，不写入结果。
- `frontend/src/components/compare/{ModelCaseCompareWorkbench,CompareCaseCard}.vue`、`utils/modelCaseCompare.ts`、`styles/views/model-case-compare.css`：三分区、八字段/扩展/全文、人工覆盖依据、完整分支选择、受控复选框、异步/保存保护与明暗/手机布局。
- `frontend/src/views/{ModelCompare,HistoricalModelCompare,Cases}.vue`、`layouts/MainLayout.vue`、`components/search/GlobalSearch.vue`、`components/drawers/GenerationRecordsDrawer.vue`、`api/{http,types}.ts`：默认工作台、旧只读历史与本人恢复、可停止页面等待、导航和新页打开保护原草稿。
- API/Worker 的 `test_model_case_compare_workbench.py`、前端 `modelCaseCompare.test.mjs`、`model-case-compare-fixture.html`、`e2e/modelCaseCompare.spec.ts`：真实原文/权限/完整分支/用量/入库边界、隔离真实 ORM 和真实壳层纯内存交互/布局。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-设计规范.md`、`AI测试与评估平台-双模型对比验证报告.md` 与本指南：产品/API/展示契约、边界和实际验证；Agent 文档、运行时 Skill/MCP 不变。

最终隔离门禁：API 全量 2903 passed/92 skipped（新增专项 44/44），Worker 全量 100 passed/1 skipped（新增专项 11/11），API/shared 与 Worker/shared ruff 通过；前端 typecheck/build、214/214 单测通过，lint 0 error/65 条存量 warning。对比专项最终 28/28，固定代码后完整 `CI=1 npm run test:e2e` 307/307（6.4 分钟）通过。部署单测 39/39，迁移链仍唯一 head `f1a2b3c4d5e6`，本轮无迁移，`git diff --check` 通过。原 25 项首轮的菜单/标签定位失败修正后 25/25；追加上限回归发现第 81 条假勾选，修正受控输入后 28/28，不延长超时、跳过或弱化业务断言。首次全量 306 passed/1 timeout，公共客户端补注释触发开发页面重载，旧用例弹窗保存测试的调用日志明确记录导航后草稿状态重置；不改业务/旧断言，固定代码后该场景连续 3 次通过，再跑全量 307/307。独立浏览器实际核对新工作台及旧 benchmark 深链/返回，后者没有写请求、模型调用或实际 `/api/` 资源请求；所有本轮浏览器和 5273/5274 预览已结束。不改生产配置/凭据/业务数据，未提交、推送或部署，未调用真实模型；隔离回归不作模型语义质量或上线证据。

发布授权补充：用户在上述开发验收后明确授权提交、推送及部署。未发布说明为开发验收时的快照；发布须经功能分支 PR、当前头提交门禁、合并提交主干 CI、Deploy 与线上实际构建版本逐项核对。仅发布本轮已验证的双模型用例对比改动，不改生产配置、凭据或业务数据，不将隔离回归宣称为真实模型质量评测。

## V2.68 修改代码文件与作用清单（2026-12-04）

- `frontend/src/views/McpCenter.vue`、`styles/views/mcp-center.css`：管理员只读目录、注册/媒体目录检查、进程内调用观察分层；搜索/通道/权限/登记筛选、独立时间/错误/旧快照/单飞与身份/卸载保护、16px 明暗/手机布局。
- `frontend/src/utils/mcpCenter.ts`：元数据通道归属、未知/真实零值、结构状态、准确 `tool_id` 关联、安全日期、畸形/重复响应校验和保留完整 JSON 的 Schema 摘要。
- `frontend/src/components/drawers/McpToolDetailsDrawer.vue`：完整说明、输入/输出/权限/恢复声明、独立代数识别旧目录契约和内部 JSON 滚动；详情深复制，不提供执行或在线试调用。
- `frontend/src/api/http.ts`、`api/types.ts`：既有 `/api/mcp/metrics` 类型/只读封装和既有 `server_id` 投影，中心 strict 全量目录；其它客户端仅 404/405 兼容旧端点，不掩盖鉴权、超时或服务故障。
- `frontend/src/views/AdminProfiles.vue`：已有 Tab 白名单深链和 query 保留，媒体配置沿用原表单；不改原设置面板自身自动检查逻辑，不新增任意第三方接入。
- `frontend/tests/mcpCenter.test.mjs`、`mcp-center-fixture.html`、`e2e/mcpCenter.spec.ts`：13 项纯函数和 35 项真实 App/MainLayout/组件、HTTP/身份/时序/契约/明暗手机与对比度回归；只使用内存样例，不执行真实业务工具或模型。
- `docs/AI测试与评估平台-API.md`、`AI测试与评估平台-PRD.md`、`AI测试与评估平台-设计规范.md`、`AI测试与评估平台-MCP中心整改验证报告.md` 与本指南：补充既有检查/观察实际范围、展示契约、文件清单和本轮验证边界。

最终隔离验证：前端 typecheck/build 通过，227/227 单测，lint 0 error/65 条存量 warning；MCP 浏览器专项 35/35，最终固定代码后全站 `CI=1 npm run test:e2e` 342/342（7.0 分钟），前后本轮源码/测试 SHA-256 一致。专项首轮三项按钮定位失败来自 loading 图标改变可访问名称，改为名称后缀定位，仍断言禁用/单飞/数据保护，不延长超时、增加重试、跳过或弱化业务断言；首次全站期间仅修重复文案，因此固定代码重新全量验证。既有后端 MCP 四文件专项收尾复验 25 passed/1 条依赖弃用 warning，使用临时 SQLite/数据/协议目录、空平台模型配置、媒体关闭及回环 Redis/媒体故障端口；开发验收阶段未重跑 API/Worker 全量，用户授权发布后的实际全量复验见下文。迁移链唯一 head `f1a2b3c4d5e6`（50 个既有迁移），本轮无迁移，`git diff --check` 通过。

独立 agent-browser 核对 1440px 浅色与 390px 深色、未知字段详情、搜索和手动检查；说明/输入/JSON 16px，无页面横向溢出，调用表/长 JSON 内部可实际滚动，深色详情文字最小实际合成对比度 5.78:1，明暗页面错误/状态文案由六组浏览器回归验证 ≥4.5:1。默认仅目录/指标，点击检查才增加健康读取，搜索/详情/展开不执行工具；无浏览器错误或实际 `/api/` 资源请求。所有本轮浏览器与 5273/5274 预览已关闭。后端鉴权、AgentLoop、运行时 Skill/MCP、模型接线、数据库、用例入库门禁和生产配置/凭据/业务数据均未修改；无 REST/WS 增量。本轮未提交、推送或部署，本地回归/截图不当作线上连接、真实模型质量或上线证据。

### V2.68 用户授权发布前复验（2026-12-04）

上述“未提交、推送或部署”为开发验收阶段快照。用户随后明确要求“提交推送并部署上线进行检验”；发布必须经当前分支 PR、精确头提交门禁、合入后主干 CI 和 Deploy，并核对生产部署标记、web 镜像及实际构建版本，不直接推送 main、不绕过门禁。当前实际工作流按路径运行 PR CI，沿用 V2.65 已说明的事实，不以历史章节“PR 不运行”描述跳过当前检查。

本次发布前实际复验：API 2903 passed/92 skipped/46 条既有 warning（54.70 秒），Worker 100 passed/1 skipped（57.97 秒），API/shared 与 Worker/shared ruff 均通过；前端 typecheck/build 通过（构建 19.38 秒），部署单测 39/39、迁移唯一 head `f1a2b3c4d5e6`（50 个）和 `git diff --check` 通过。后端测试使用独立临时 SQLite/数据/协议目录、空平台模型配置、关闭媒体、回环故障端口及空 PostgreSQL 测试连接，不调用生产或真实模型；前端单测/lint/MCP 专项/全站 E2E 沿用上文同一份固定代码的实际结果。仅追加发布授权和复验文档，不修改已验证的业务源码或测试。上线浏览器检验使用 agent-browser，若访问仍被环境限制须明确报告，不以本地夹具替代，也不通过代理、改协议或隧道绕过；不改生产配置/凭据/业务数据，不执行计费工具。

## V2.69 修改代码文件与作用清单（2026-12-04）

- `frontend/src/views/AdminAudit.vue`、`styles/views/admin-audit.css`：筛选/操作记录分区、中文摘要、真实分页/总数/条件、加载/错误与旧快照、取消/单飞/身份/卸载保护、固定表头与手机内部滚动；新页复位、同页刷新保留阅读位置。
- `frontend/src/components/drawers/AuditLogDetailsDrawer.vue`：完整 ID、原始/本地时间、全部明细与 JSON；打开时独立快照、旧列表提示、真实空对象/null/缺失与关闭焦点恢复，纯文本无写入口。
- `frontend/src/utils/adminAudit.ts`、`utils/auditActions.ts`：本地日历/夏令时日期、真实参数投影、分页/目录整体验证、未知/原型标识保留、完整深复制、凭据展示脱敏和零/false/未知字段保留。
- `frontend/src/api/adminConsole.ts`：准确可空类型、既有 GET 客户端取消信号与目录异常不补为空列表，没有 REST 增量。
- `frontend/tests/adminAudit.test.mjs`：14 项纯函数回归，覆盖整日/夏令时、参数、真实与未知值、深复制/脱敏、异常页与目录。
- `frontend/tests/admin-audit-fixture.html`、`e2e/adminAudit.spec.ts`：33 项真实 App/MainLayout/页面的纯内存筛选/分页/详情/HTTP/身份/时序及 1440/1280/390px 明暗布局、16px 与 ≥4.5:1 对比度回归；传输刻意忽略取消以验证页面代数防线。
- `frontend/tests/e2e/adminConsole.spec.ts`、`ui-full/run.mjs`：既有审计用例更新为明确分页/查询，概览回归保留，不弱化真实请求及总数断言。
- PRD V1.81、设计 V1.23、`docs/AI测试与评估平台-审计日志整理验证报告.md` 与本指南：当前产品/展示契约、文件清单和真实验证；API V2.84、Agent V1.7.22 不变。

最终隔离验证：前端 typecheck/build 通过（最终构建 19.45 秒），241/241 单测、lint 0 error/65 条存量 warning；最终审计/管理端专项 35/35（55.6 秒）。冻结前端全部源码/测试后，全站 `CI=1 API_PROXY_TARGET=http://127.0.0.1:18999 npm run test:e2e -- --reporter=line,json` 375/375（472.86 秒，7.9 分钟），原生 JSON 确认 375 次执行、0 skipped/0 unexpected/0 flaky、无全局错误；前后源码/测试 SHA-256 一致。翻页滚动沿用旧位置及空对象误称缺失先由新增断言复现，再修正页面与详情，保留同页刷新位置、手机复位及原值断言。并发 build/lint 曾命中 Vite 临时配置文件删除竞态，构建结束后独立 lint 通过，不修改规则或忽略路径。

独立 agent-browser 实际核对桌面浅色、手机深色、分页复位和完整详情/JSON；16px 正文、页面宽度等于 1440/390px 视口、抽屉宽度不超 390px、明确凭据隐藏且原值/未知字段保留，无浏览器错误或实际 `/api/` 资源请求。CLI 首轮返回页按钮尚在加载时停止，`finally` 关闭后按真实加载完成条件补做详情/JSON，不把未完成脚本作为通过证据。所有本轮浏览器及 5273/5274 临时预览已关闭，隔离代理目标 18999 无监听。`git diff --check` 通过；本轮未重跑 API/Worker/部署全量，未访问生产或真实模型，不改后端、运行时 Skill/MCP、数据库、生产配置/凭据/业务数据，未提交、推送或部署，不把本地截图或回归当成线上验收。

### V2.69 用户授权发布前复验（2026-12-04）

上述“未提交、推送或部署”和“未重跑后端/部署全量”为开发验收阶段快照。用户随后明确要求“提交推送部署并上线”；本次仅发布已验证的审计日志整理 15 个文件，通过功能分支 PR、精确头提交的当前门禁、合并提交主干 CI 和 Deploy，再核对生产成功标记、运行镜像及实际构建版本，不直接推送 main 或绕过检查。远端 main 仍为开发基准 `83fb533f86e5e999a5288c66c74b160e0f4c7e8f`，前端源码/测试指纹仍为 `7b25625b98af48340503b1f0e0ae74b88552aecd7083c9115295e56464ef9041`，原生 JSON 再次确认 375/375、零跳过/意外失败/不稳定项。

本次发布前实际补充门禁：API 2903 passed/92 skipped/46 条既有 warning（46.14 秒），Worker 100 passed/1 skipped（12.87 秒）；按 CI 的各自工作目录执行 API/shared 与 Worker/shared ruff，均通过。部署单测 39/39（2.130 秒）、三份部署脚本 Shell 语法、迁移唯一 head `f1a2b3c4d5e6`（50 个既有迁移）与 `git diff --check` 通过。后端使用临时 SQLite/数据/工作区/协议目录、清空继承环境与平台模型配置、关闭媒体、回环故障端口和空 PostgreSQL 测试连接，不连接生产或真实模型；需要 PostgreSQL、真实服务或特定沙箱的场景按原标记跳过，主干 CI 继续使用独立 PostgreSQL 验证。

门禁准备先发现旧虚拟环境缺少已锁定的 pypdf，随后新建技能目录尚未初始化导致 41 项 NOT_FOUND；切换项目当前依赖环境并调用应用提供的 `ensure_skill_files()` 初始化临时模板后，完整 API 门禁通过。仓库根目录的 ruff 导入分类与真实 CI 工作目录不一致，最终按 CI 标准命令复验通过；没有改源码、依赖、忽略规则、测试断言或跳过失败场景。前端 typecheck/build、241/241 单测、lint 0 error/65 条存量 warning 和 35/35 专项复用同一份固定源码的开发结果，仅追加本次发布授权与真实复验文档。

生产服务器仍有原登录页及设计文档的两处未提交改动，已只读记录保护指纹，正常发布后须确认未被覆盖。上线页面核验使用 agent-browser，若原地址仍被浏览器环境限制则如实说明，不改协议、代理或隧道绕过，也不把本地回归当成线上交互验收；不改生产配置、凭据、模型或业务数据。

## V2.70 知识库工作台修改代码文件与作用清单（2026-12-04）

- `backend/api/app/routers/kb.py`：复用共享安全解析、原件/失败状态和本次原因；真实查询引擎/参考集版本、精确优先/歧义拒评、参考上传预算与线程解析；全员权限不变。
- `backend/shared/kb.py`、`backend/api/app/external_chat.py`、`schemas/{kb,__init__}.py`：4xx/坏响应安全失败、有限相似度/Top-K、保守实际文档来源/可空指标和非空问题，不改个人模型授权或凭据。
- `frontend/src/views/Kb.vue`、`styles/views/kb-workbench.css`、`components/modals/{UploadKbDocModal,UploadGoldQaModal}.vue`、`components/drawers/KbGraphDrawer.vue`：文档/正文/检索/参考分区、显式读写、固定目标/身份与候选保护、16px 明暗/窄屏和图谱实际字号。
- `frontend/src/utils/kbWorkbench.ts`、`composables/useKbResource.ts`、`api/{http,types}.ts`：完整响应校验、真实/未知值、旧快照、取消/单飞/请求代数；不补造成功或自动重复未知写入。
- `backend/api/tests/{test_kb_workbench,test_external_chat}.py`、`frontend/tests/kbWorkbench.test.mjs`、`kb-workbench-fixture.html`、`e2e/{kbWorkbench,networkResilience,datasetsAudit,validationMessage}.spec.ts`：真实格式/HTTP/ORM、来源/依据/错误、异步/身份/写入保护和实际字号/布局；旧目录夹具补齐真实字段，不放宽业务断言。
- API V2.85、PRD V1.82、设计 V1.24、LightRAG 方案 V1.2、本指南与知识库优化验证报告：同步产品/接口/展示/引擎边界、实际文件清单和隔离验收；Agent 文档及运行时 Skill/MCP 不变。

最终隔离门禁：API 知识库/外部上下文六文件专项 125 passed（3.71 秒），API 全量 2974 passed/92 skipped/46 条既有 warning（48.72 秒），Worker 全量 100 passed/1 skipped，LightRAG 适配层 46 passed；API/shared、Worker/shared、LightRAG ruff 通过。前端收尾再次 typecheck/单测/build 通过，253/253 单测、构建 19.65 秒与既有大分包 warning，独立 lint 0 error/64 条存量 warning；知识库/图谱/错误/慢请求专项 54/54，最终固定前端源码/测试后全站 `CI=1 npm run test:e2e` 420/420（8.7 分钟），原生 JSON 为零意外失败/不稳定/跳过/全局错误，前后指纹 `2da1d6d9890691e55ca9af8976ff5baf5f81a2924aa6cc75589f9841754cad26` 一致。部署单测 39/39、迁移链唯一 head `f1a2b3c4d5e6`（50 个既有迁移）、tracked 与新文件 diff 空白检查均通过。

首次全站 419 passed/1 timeout 的唯一失败来自数据集黄金 QA 旧目录夹具缺少实际字段；只补齐夹具，不改生产响应校验、不延长超时或删除/弱化原选择/保存与错误提示断言。失败场景连续 3 次通过、数据集/字段提示专项 17/17 后重新全站。收尾 CSV 损坏引号可被宽松解析接受并覆盖旧集，新增 HTTP 回归先 2 failed/1 passed；启用严格 CSV 后三项全过，旧版本/问答保留，合法逗号/多行字段仍完整保存，再通过 API 专项及全量。两次全站运行期间均没有修改前端源码/测试，未将旧运行数量当作最终门禁。

独立 agent-browser 核对真实 App/MainLayout 的纯内存样例：1440px 浅色、390px 深色均无页面横向溢出，16px 正文、完整片段与内部滚动，手机图谱选中标签实际约 22.4px，明暗文字对比度 ≥4.5:1；首屏不发起模型/检索/图谱/上传，显式检索恰好一次 hybrid/Top-5，并显示真实参考 v3，无浏览器错误或实际 `/api/` 资源请求。浏览器及本轮 5273/5274 临时预览已关闭，隔离回环 18999 无监听。后端使用清空继承环境、独立临时 SQLite/数据/工作区/协议/技能目录、空平台模型配置、关闭媒体和回环故障端口；需要 PostgreSQL/真实服务/特定沙箱的场景保留原标记跳过，不能代替这些环境或真实模型语义质量验收。

完整证据和限制见 `docs/AI测试与评估平台-知识库优化验证报告.md`。没有新增数据库/迁移/WS 或 REST 路径，不修改模型配置、Worker 接线或用例入库门禁，不访问生产或真实模型，不改生产配置/凭据/业务数据，未提交、推送或部署；本地回归和截图不作为线上索引/召回质量或发布证据。

### V2.70 用户授权发布前复验（2026-12-05）

上述“未提交、推送或部署”为开发验收阶段快照。用户随后明确要求“提交推送并部署完毕后进行 UI 全量自动化测试”；本次仅发布知识库优化已核对的 28 个文件，通过功能分支 PR 的当前头门禁、合并提交主干 CI 和 Deploy，再核对生产成功标记、实际运行镜像及对外构建版本，不直接推送 main 或绕过检查。实际远端仓库为 `Ruarie/ai-eval-platform`，远端 main 仍是开发基准 `4ad6226f16cd0d08901c39b69b95fe0ea21db33f`；现有 GitHub 授权有效。

本次发布前实际复验：API 2974 passed/92 skipped/47 条依赖及类型标注 warning（48.48 秒），Worker 100 passed/1 skipped（12.19 秒）；API/shared、Worker/shared、LightRAG ruff 均通过。前端 typecheck/build 通过（构建 19.63 秒）、单测 253/253、独立 lint 0 error/64 条存量 warning；部署单测 39/39（2.371 秒）、三份部署脚本 Shell 语法、迁移唯一 head `f1a2b3c4d5e6`（50 个既有迁移）和 `git diff --check` 通过。后端使用独立临时 SQLite/数据/工作区/协议/技能目录、清空继承环境和平台模型配置、关闭媒体及回环故障端口，不连接生产或真实模型；没有删测试或放宽断言。前端源码/测试指纹与最终 420/420 原生 JSON 仍一致，均为 `2da1d6d9890691e55ca9af8976ff5baf5f81a2924aa6cc75589f9841754cad26`，本地回归不计为发布后的线上 UI 测试。

生产只读预检确认：成功标记与 web 镜像为基准提交，API/Worker/Runner 复用前次成功的未变化镜像；服务器源码工作树仍在 `feat/web-login-visual` 的 `587b2b3515b780ad1e2f1f57e8f557a6a5bba7cb`，登录页与设计文档两处未提交改动保留并已记录指纹。现有部署脚本对非 main 工作树跳过 reset，生产通过 CI 的不可变镜像发布；上线后必须复核两文件指纹，不能把源码工作树 HEAD 冒充运行版本。测试账号 `qa-test` 是正常启用的 member，不提升角色或重置既有账号；线上测试须按实际权限和数据前提统计，通过、失败、未执行分别记录，不把管理端无权访问或空历史数据伪装成业务流程通过。

上线 UI 使用 agent-browser 技能；若原地址被浏览器环境明确限制，停止该浏览器流程并保留证据，不改协议、代理或隧道绕过，不用本地夹具冒充线上通过。本节只记录发布授权和已完成的预检/复验，尚不声明提交、合并、部署或线上测试成功；完成状态以对应实际流水线、运行版本和独立线上测试报告为准。不改生产模型、配置、凭据、运行时 Skill/MCP 或数据库结构，写入测试只允许专用测试资产。

## V2.71 用例资产与历史报告修改代码文件与作用清单（2026-12-05）

- `frontend/src/views/CaseAssets.vue`：概览/服务端筛选/列表、完整资产详情、标签覆盖提示与未保存保护、查重和回填，手机表格内部滚动及固定详情操作。
- `frontend/src/views/Report.vue`：历史类型与任务 ID 查询、列表/详情、返回时恢复已提交筛选和真实页码、分享链接和导出、未知指标/模式及响应时序保护。
- `frontend/src/components/charts/{RadarMetricsChart,StressSeriesChart}.vue`：16px 字号、主题与容器自适应、真实主指标标签；压测缺失错误率保留空值，不以固定 2% 限制坐标轴。
- `frontend/src/api/{http,types}.ts`：既有报告列表筛选参数与退化标记可为布尔值的类型，未改后端契约。
- `frontend/tests/{case-assets-fixture,report-integration-fixture}.html`、`tests/e2e/{caseAssetsWorkbench,reportIntegration,assetsReportsShell}.spec.ts`：隔离数据下的真实组件/主布局、筛选/标签/分享、时序、图表和明暗手机回归。
- PRD V1.83、设计 V1.25 与本指南：产品/展示范围及实际验收；本轮不提交、推送或部署，不访问生产或真实模型，不修改生产配置、凭据或业务数据。

最终隔离验证：前端 typecheck、build（21.03 秒）通过，单测 253/253，lint 0 error、64 条存量 warning；资产/报告专项浏览器测试 23/23，固定源码后全站 `CI=1 API_PROXY_TARGET=http://127.0.0.1:18999 npm run test:e2e -- --reporter=line,json` 440/440（536.73 秒），原生 JSON 确认 0 skipped、0 unexpected、0 flaky、0 全局错误。全站前后前端源码与测试指纹一致，SHA-256 为 `7f4f74dd56d538ab605a95d6da3470aa90d7dc482f2fb2d7bb47ce89dd8cb2b3`；tracked 与新文件空白检查通过。

真实主布局回归先复现返回详情后筛选丢失，现通过浏览器返回和页面返回均恢复已提交筛选/页码，并覆盖失效页码回退；资产详情原生标签先测得 15px，修为 16px 后桌面、手机和明暗主题断言通过。开发期间全站运行因这两项修复主动中断，未将中断结果算作最终通过。独立 agent-browser 查看本地隔离资产详情与报告指标、无页面错误；本轮浏览器已关闭，5273/18999 无监听。本轮未重跑后端/部署全量，未访问生产或真实模型，不改后端、运行时 Skill/MCP、数据库、生产配置/凭据/业务数据，未提交、推送或部署；本地回归不代表线上验收。

### V2.71 用户授权发布前复验（2026-12-05）

上述未提交、推送或部署为开发验收时的快照。用户随后要求提交推送并部署；本次通过功能分支 PR、当前提交门禁、主干 CI 和 Deploy 发布，再核对运行版本及关键页面，不直接推送 main 或绕过检查。远端 main 的预检基准为 `70d53442f678d3ca4f04ffeb4de4a36c707ec688`。

发布前实际复验：API 隔离全量 2974 passed/92 skipped、Worker 100 passed/1 skipped，API/shared 与 Worker/shared ruff 均通过；前端 typecheck/build、253/253 单测通过，lint 0 error/64 条存量 warning；部署单测 39/39、三份部署脚本逐一语法检查与迁移唯一 head `f1a2b3c4d5e6` 通过。API/Worker 使用独立临时目录、SQLite、空平台模型配置及回环故障端口，不连接生产数据库或真实模型；需 PostgreSQL 等环境的测试按原标记跳过，主干 CI 继续使用隔离 PostgreSQL。前端源码和测试指纹与上文 440/440 全站浏览器回归一致，原生报告确认零跳过、意外失败和不稳定项；本地回归不视为线上验收。

生产只读预检确认服务器源码仍在 `feat/web-login-visual`，原登录页与设计文档两处未提交改动保留并已记录指纹；目标部署脚本对非 main 工作树跳过 reset，镜像由 CI 构建。发布后须复核这两处改动和实际运行镜像，不能把该工作树 HEAD 当作线上构建版本。线上使用 agent-browser 检验，若原地址被浏览器环境限制则如实报告，不通过代理、改协议或隧道绕过；不改生产配置、凭据或业务数据。本节只记录授权和预检，不声明部署已经成功。

## V2.72 异步评测与缺口补生成修改代码文件与作用清单（2026-12-06）

- `backend/shared/{case_preview,casegen,case_compare_workbench}.py`：成功作业增加可选真实批次范围、原文片段和整理后候选的关联线索，不变更提示词、权限与评审/入库规则。
- `frontend/src/views/Cases.vue`、`components/{cases/CaseGenerationGaps,drawers/RequirementCoverageDrawer}.vue`、`utils/caseSupplement.ts`、`api/{http,types}.ts`：显式选片与预览、补生成单飞、跨草稿及同草稿往返保护，复用默认模型的生成入口，仍需人工采纳保存草稿。
- `tools/agent-eval/run.py`、`agent_eval/{jobs,quality,grader,branch_gold,report,review}.py`、README：`quality` 兼容 202 与真实终态，允许有权协议档同条件双侧对比，执行失败不记零分，人工计数未知保持空值；未改旧 `gen` stub 套件。
- `backend/api/tests/test_case_generation_scope.py`、`frontend/tests/{caseSupplement.test.mjs,case-generation-gaps-fixture.html,e2e/casesAudit.spec.ts}`、`tools/agent-eval/tests/test_quality.py`：实际范围与裁剪、选片/在途/人工采纳、双侧归因、等待和错误分类回归。
- API V2.86、PRD V1.84、设计 V1.26：契约、补漏边界和使用方式。无新增 REST 路径、WS 或数据库迁移，不改生产配置、凭据和业务数据。

最终隔离验证：API 全量 2977 passed/92 skipped，Worker 100 passed/1 skipped，API/shared、Worker/shared 和评测改动文件 Ruff 通过；评测离线 6/6，前端单测 255/255、typecheck/build 通过、lint 0 error（64 条存量 warning），用例页、生成记录、评审及双模型对比浏览器相关回归 144/144。独立 agent-browser 使用纯本地夹具核对 1440px 浅色与 390px 深色：选中原文、16px 正文、无页面横向溢出，夹具无业务请求。未提交、推送或部署，未访问生产或跑真实模型，尚无可据以比较的真实分数、漏测或返工数据。

## V2.73 登录入口可靠性修改代码文件与作用清单（2026-12-07）

- `backend/api/app/schemas/accounts.py`、`routers/auth.py`：登录增加可选 `remember`。勾选或省略时 Cookie 带 Max-Age；取消时为会话 Cookie。令牌有效期不变，改密仍签发持久 Cookie。
- `frontend/src/views/Login.vue`、`stores/auth.ts`、`api/http.ts`：记住我传给登录接口；成功后只把用户名写入本地存储，失败不改已记住的用户名。回车改由表单提交一次，进行中的重复提交被忽略。
- `frontend/index.html`：移除未进入设计令牌的 Google Fonts 阻塞样式，正文继续使用系统字体栈。
- `backend/api/tests/test_auth.py`、`frontend/tests/entryShell.test.mjs`、`frontend/tests/e2e/loginFlow.spec.ts`：持久/会话 Cookie、单次回车、记住用户名与入口页字体回归。
- API V2.87、PRD V1.85 与本指南：同步登录契约。无新路径、数据库迁移或运行时 Skill/MCP 改动，不改生产配置、凭据或业务数据。

## V2.74 试点手册与离线门禁修改文件与作用清单（2026-12-07）

- `.github/workflows/{agent-eval,ci,deploy}.yml`、`deploy/{manual_ci_gate.py,last_deployment.cjs}` 和部署测试：评测工具 PR 与主干离线检查；自动发布核对同仓库主干推送的成功应用 CI，手动发布逐提交核验可忽略路径；构建基准只采用实际成功部署作业记录的目标，旧记录或结果不明时保守全量构建。
- `deploy/auto-deploy-watch.sh` 与 `deploy/tests/test_plan_services.py`：已有真实成功基准时跳过只改评测工具或说明文档的累计差异；保留强制模式及混有运行时内容的累计处理。以真实临时 Git 仓库验证。
- `deploy/{deploy.sh,plan_services.py,compose-update.sh}`：CI 与服务器共用可选全量恢复计划；重建选定业务容器时不因依赖重建数据库，停止或暂停服务仍保留原状态。
- `tools/agent-eval/{agent_eval/jobs,agent_eval/quality,agent_eval/review,synthetic_pilot}.py` 及测试：仅公开契约错误码，拒绝非文本业务字段，异常模型元数据保留未知；人工汇总区分单侧事实和同作业双侧完整、分项人工核对后的配对计数。
- [用例质量试点手册](docs/AI测试与评估平台-用例质量试点手册.md) 与部署说明：交付运行方法、真实试点前置条件和人工口径。无业务/迁移变更；未执行真实质量基线、远端 CI 或部署。

最终隔离验证：Python 3.12 离线评测 17/17、部署单测 57/57；修改文件 Ruff、部署脚本 Shell 语法、工作流 YAML 与路径分流静态检查、迁移唯一 head 和空白检查通过。合成演练与人工汇总使用内存夹具，手动部署基准与强制重建使用临时 Git 仓库及模拟 Docker，未登录、访问平台或调用真实模型；该记录为提交前的隔离验证；真实样本和模型质量尚未验证。

## V2.75 已有入口补齐修改代码文件与作用清单（2026-12-07）

- `frontend/src/utils/workspaceName.ts`：工作区名称 60 字上限的单一来源，供工作区页和智能体草稿共用。
- `frontend/src/api/http.ts`：工作区列表缺 `items` 时返回可理解的失败，不再把脚本异常原文展示出来。
- `frontend/src/components/agent/loop/AgentWorkspace.vue`：草稿里新建工作区补上字数与粘贴兜底；列表失败保留已有目录并提示重试，不再显示成空目录。
- `frontend/src/views/UserWorkspaces.vue`：改用同一上限常量，原有 60 字校验不变。
- `frontend/src/views/Login.vue`：登录按钮只等待真实登录请求，去掉尚未发生的「连接 Agent / 加载工作空间」步骤。
- `frontend/tests/workspaceName.test.mjs`、`tests/e2e/agentLoop.spec.ts`、`tests/e2e/loginFlow.spec.ts`：上限、失败提示和登录等待文案回归。
- 本指南登记。API V2.87、PRD V1.85 不变，无新路径、数据库迁移或运行时 Skill/MCP 改动。版本号从 V2.74 调整为 V2.75，避免与已合入主干的用例质量试点记录重复。

## V2.76 精确部署保护修改文件与作用清单（2026-12-07）

- `deploy/deploy.sh`：先保护开发分支、已跟踪文件的未提交内容及与新增路径冲突的未跟踪/忽略文件，同步后核对目标提交；显式空基准不回退到服务器标记，无目标手动开发分支部署保持原行为。
- `.github/workflows/deploy.yml`、`deploy/last_deployment.cjs`：部署入口复核工作区，拒绝缺少安全契约的旧目标，完成后核对 HEAD 和成功标记；仅将最近含受保护执行步骤的成功记录作为增量基准，较新的失败或取消部署会使基准失效。
- `deploy/tests/test_deploy_target_guard.py`、`test_deployed_baseline.py`：临时 Git 仓库覆盖非 main、未提交改动、未跟踪与忽略文件冲突、空基准、游离 HEAD 与手动部署；验证旧记录、未验证、失败或取消及乱序记录的基准处理，隔离子进程使用 UTF-8。
- `frontend/tests/e2e/casesAudit.spec.ts`：用例滚动测试等真实 40 条数据与首页 20 行渲染后，再保留原高度与滚动断言；对详情响应注入 250ms 延迟覆盖慢加载。

部署前隔离验证：部署单测 74/74，Shell 与 Node 语法、Python 编译及工作流 YAML 解析通过。前端 typecheck/build、单测与 lint 通过（0 error、64 条存量 warning）；修复分支一次 PR CI 为 450/451，滚动测试因容器出现时数据尚未加载而失败，注入延迟后复现相同高度失败，修正后该场景连续 3 次、用例工作台专项 68/68 通过。此前 Deploy 作业显示成功，但生产实际仍在旧提交，故不能据此认定上线；本次修复合入后的主干 CI、Deploy、各服务镜像及实际在线版本仍须分别核验。无应用接口或数据库迁移改动，未执行真实模型评测。

## V2.77 用例生成质量提示修改代码文件与作用清单（2026-12-07）

- `backend/shared/casegen.py`：生成与评审提示补齐同一分支、数字一致性、不臆造节点和必填/例外分支；新增措辞重复整理与质量 warning。精确去重和策略 error 不变。
- `backend/shared/case_preview.py`、`backend/worker/app/testcase.py`：页面候选与 Worker 共用整理顺序，并把整理条数写入进度或 `dropped`。
- `backend/shared/case_compare.py`：结构分只受 error 级自检影响，质量 warning 不把本轮结构分打成零。
- `backend/api/app/harness/skills/files/skill-testcase/SKILL.md`、`storage.py`：技能正文同步这些边界；未改过的上一版默认模板可以升级，定制副本保留。
- `backend/api/app/routers/cases.py`：保存、导入和确认重算自检时带回任务需求原文，臆造节点和分支缺口在保存后仍保留。必填缺口只认该字段自己被留空且预期为拒绝。
- `backend/api/tests/test_casegen.py`、`test_cases_audit.py`：近似重复、真实分支保留、天数矛盾、税号例外、无关留空不能勾掉必填缺口、保存后警告仍在。
- `frontend/src/views/Cases.vue`、`api/types.ts`：候选整理说明增加近似重复条数。
- API V2.88、PRD V1.86 与本指南：警告不单独阻断入库。无新路径、数据库迁移或运行时 MCP 改动。未运行真实模型。

## V2.78 调度中心优化修改文件与作用清单（2026-12-07）

- `backend/api/app/routers/dispatch.py`、`schemas/datasets.py`：既有总览追加三类队列状态计数；节点区分真实心跳与管理状态，仅公开有效心跳对应的活动用例 ID。新登记节点在首个心跳前显示离线，但不预设离线维护。
- `backend/shared/{dispatch_config,dataset_import}.py`、`backend/worker/app/{main,dispatch_presence,dataset_import}.py`：API 与 Worker 共用并发配置、心跳和导入运行状态口径；不改变队列领取顺序或权限。
- `frontend/src/views/Dispatch.vue`、`components/dispatch/`、`api/{http,types}.ts`：真实队列、领取设置、节点和近期记录分层；独立更新时间、失败旧快照与权限清理，写入单飞和结果不明后的人工核对；不再展示未接线的策略控制和无依据指标。星图不推断未知节点，锁定卡随任务快照更新。
- `backend/api/tests/test_dispatch.py`、`frontend/tests/e2e/dispatchIntegration.spec.ts`：验证聚合与首次登记、失联治理状态、失败保留、写入乱序、403 清理、有界样本、更新时间和星图状态更新。API V2.89、PRD V1.87、设计 V1.27 同步契约。

隔离验证：API 调度专项 16/16；Worker 全量 100 passed/1 skipped；API/shared、Worker/shared Ruff 通过。Windows 本机 API 全量为 2963 passed/101 skipped/17 failed；同环境在未修改的 `b8d05bf` 基线上复跑对应文件同样 17 项失败，其中附件相关用例使用 Windows 缺少的 `os.O_DIRECTORY`，另有两项既有技能模板升级断言失败，未改动不相关模块。前端 typecheck/build、257/257 单测通过，lint 0 error/64 条存量 warning，调度浏览器专项 8/8；固定前端代码后的全站浏览器回归 458/458（7.9 分钟）。实际 App/MainLayout 使用隔离响应检查 1440px 浅色和 390px 深色，无页面横向溢出或浏览器脚本错误。

用例并发阈值仍是领取前的运行数检查，多副本并发领取时不是原子上限；暂停在 Worker 下一次检查后生效，不终止已领取的作业。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动；未访问生产或真实模型，未提交、推送或部署，不改生产配置、凭据或业务数据。

### V2.78 用户授权发布前复验（2026-12-07）

上述未发布说明为开发验收时的快照。用户随后要求提交、推送并部署；发布须经过功能分支 PR、当前提交的检查、主干 CI、Deploy 和线上版本核验。

在独立 Linux 临时容器中重新执行 API 全量测试，2982 passed/99 skipped；Worker 全量 100 passed/1 skipped。容器断网、源码只读，使用临时数据和 SQLite，未连接生产或真实模型；需要 PostgreSQL 等外部环境的测试按原条件跳过，PR 和主干 CI 继续使用隔离 PostgreSQL 验证。修改的后端文件与本地工作树 SHA-256 一致。前端再次通过 typecheck 和 build，迁移链仍为唯一 head `f1a2b3c4d5e6`。

## V2.79 调度中心首屏卡片对齐（2026-12-07）

- `frontend/src/views/Dispatch.vue`：顶部队列与领取设置卡片桌面等宽等高；更新时间靠队列卡底部；消除 `.panel + .panel` 对网格第二张卡额外增加的上边距，不影响历史区网格或窄屏单列。
- `frontend/tests/e2e/dispatchIntegration.spec.ts`：验证桌面卡片尺寸、更新时间不溢出且贴近底部，以及 390px 窄屏仍纵向堆叠。
- `docs/AI测试与评估平台-设计规范.md`：设计规范升至 V1.28，记录双卡布局规则；API V2.89 契约与 PRD V1.87 不变。

隔离验证：调度浏览器专项 9/9，前端单测 257/257，typecheck/build、`Dispatch.vue` ESLint 与 `git diff --check` 通过。未提交、推送或部署，未访问生产或改动配置、凭据及业务数据。

## V2.80 智能体任务基础闭环修改文件与作用清单（2026-12-08）

- `frontend/src/agent/loop/taskPresentation.ts`、`components/agent/loop/{TaskRunCard,ToolInteraction}.vue`：成功回执和关联任务状态驱动新标签导航；确认卡显示来源类别及待核实范围。
- `backend/shared/case_preview.py`、`backend/worker/app/testcase.py`：复用页面生成的批次状态算法，仅在任务原有终态锁和事务内保存来源裁剪、批次状态及整理前候选数。
- `backend/api/app/{routers,schemas}/cases.py`、`frontend/src/api/types.ts`：用例集详情按任务类型、双向关联及结构校验后投影白名单，历史或异常返回未知。
- `frontend/src/views/Cases.vue`、`components/cases/AgentGenerationScopePanel.vue`：显示范围、裁剪和人工核对提示，提供原文补生成，保护已编辑候选、草稿目标和迟到响应；文本输入随明暗主题切换。
- `backend/worker/tests/test_testcase.py`、`backend/api/tests/test_case_set_delete.py`、`frontend/tests/{agentLoop.test.mjs,e2e/agentLoop.spec.ts,e2e/casesAudit.spec.ts}`：部分结果、安全投影、任务深链、人工采纳、长度限制、主题及跨草稿回归。
- PRD V1.88、API V2.90、设计 V1.29、Agent 文档 V1.7.23、智能体优化方案与实施计划：同步现有接口、范围和后续依赖。

隔离验证：Worker 100 passed/1 skipped，API 涉及的集合、生成范围和生成记录专项 44 passed，API/shared 与 Worker/shared Ruff 通过；前端单测 259/259，typecheck/build 通过，lint 0 error、64 条存量 warning；全站浏览器回归 465/465；离线评测工具 17/17 和合成演练通过。Windows Python 3.14 API 全量当前 2916 passed/102 skipped/65 failed，基线同环境 2914 passed/102 skipped/65 failed，按测试名和参数数量对比无新增失败；附件测试已复现 Windows 缺少 `os.O_DIRECTORY`，API 全量未通过，需在项目 CI 的 Linux 环境进一步核验。

未访问生产或真实模型，未提交、推送或部署；真实脱敏试点、质量收益和 I2/I3 仍待后续证据。

### V2.80 用户授权发布前复验（2026-12-08）

上述未发布说明为开发验收时的快照。用户随后要求提交、推送并部署；发布按功能分支 PR、当前提交检查、主干 CI、Deploy 和线上版本核验执行。

Python 3.12 Linux 临时容器 API 全量 2984 passed/99 skipped、Worker 全量 100 passed/1 skipped；API/shared 与 Worker/shared Ruff 通过。容器断网、源码只读，使用临时 SQLite 和数据目录，未连接生产或真实模型；依赖外部环境的测试按原条件跳过。15 个修改的应用和测试文件与隔离测试快照 SHA-256 一致。前端再次通过 typecheck 和 build；已有全站浏览器回归 465/465 和单测 259/259。真实脱敏试点、质量收益及 I2/I3 仍待后续验证。

## V2.81 入库后的任务进度文案（2026-12-12）

- `backend/shared/case_task_progress.py`：只改写生成完成时的等待入库句；草稿保持原句，确认改为已入库，废弃改为已废弃，超时取消等其它句子不动。
- `backend/api/app/case_task_progress.py`、`routers/tasks.py`、`routers/cases.py`、`harness/execution/task_tools.py`：详情和任务状态按当前用例集投影，不回写历史行；新的确认、废弃和删除待确认草稿写入当前进度和一条时间线事件。
- `backend/worker/app/testcase.py`：生成完成的进度句和时间线句子与投影使用同一来源。
- `frontend/src/agent/loop/taskPresentation.ts`：任务卡在任务已完成或已取消时改写这句等待文案。流里没有用例集状态，只认这句固定文案和任务终态。
- 相关 API/前端测试：覆盖未入库、已确认、已废弃、超时取消和非用例任务。
- API V2.91、PRD V1.89、设计 V1.30、Agent 文档 V1.7.24：同步展示口径。无新路径、字段、迁移或运行时 Skill/MCP 改动。
- 确认卡的「实际处理范围待生成后确认」只保留到生成前。完成后展示已保存的裁剪和批次；没有摘要时说明没有明细，不编造段落。快照副本可补已保存范围，不回写事件。用例任务的 succeeded / cancelled 与用例集确认或废弃在同一事务内联动，任务卡继续用终态改写那句等待文案。

## V2.82 管理设置在执行时生效（2026-12-13）

- `backend/worker/app/main.py`：领取前取得 PostgreSQL 事务级咨询锁，锁内重读 `max_running_tasks` 并计数。满员时用例任务和页面 AI 都保持排队。页面 AI 仍优先。单 Worker 一轮仍只领一条。数据集导入不占这个名额。
- `backend/worker/app/task_budget.py`、`testcase.py`：用例任务把实测 token 写入 `usage_ledger`，费用按已有 `stress.price_per_1k_tokens`（默认 0.002）估算。累计费用大于 `default_max_usd`（默认 5）时停止并记 `BUDGET_EXCEEDED`，不落用例草稿。没有实测用量不记 0。页面 AI 没有任务行，不写这张台账。
- `backend/api/app/llm_client.py`、`backend/shared/dispatch_config.py`：覆盖检查、补全、数据合成和黄金问答在调用时读取 `max_inflight_model_calls`。行缺失、非法或读库失败时回退 `sync_model_concurrency`（默认 8）。名额用尽仍是 429 `RATE_LIMITED`。调度页的用例并发阈值仍是 `max_running_tasks`。
- 用量中心继续按 token 聚合，不读台账、不展示费用。不新增 REST 路径、字段或迁移。Agent 文档 V1.7.24 与多副本内存检查点不变。

隔离验证：Worker 108 passed / 2 skipped（未设置 `WORKER_TEST_DATABASE_URL` 时跳过 PostgreSQL 专项）。本机临时 PostgreSQL 16 上该专项 2 passed，其中一条验证两个连接在上限为 1 时只能领走一条 testcase。API/shared 与 Worker ruff 通过。API 同步名额与覆盖/补全相关 10 passed。未跑前端 build，未跑 API/Worker 全量，未访问生产，未调用真实模型。

## V2.83 全模块审查修复批次（2026-12-13）

按全模块代码审查（1 P0 + 31 P1）修复第一批高优先级问题，均保持既有路径与字段：

- 权限收口：`backend/api/app/routers/workspace_guards.py` 路由挂 `require_admin`；`routers/mcp.py` 的媒体 MCP 配置 GET/PUT 改 `require_admin`。普通成员返回 403 `DENIED`。
- 评审门禁：`routers/cases.py` 在 `review_state=changes_requested` 时阻断确认；确认/废弃关闭未完成评审请求；`routers/case_reviews.py` 拒绝已确认/已废弃集合的评审结论。
- AI 评审边界：`routers/cases.py` 与 `worker/app/case_ai.py` 对 >80 条集合返回 `VALIDATION`，避免覆盖条数小于全集导致确认永久失败。
- LLM 端点安全：`routers/profiles.py` 保存/探测/取模/连通检查拒绝链路本地/元数据地址；`config.py` 新增 `MODEL_BLOCK_PRIVATE_ENDPOINTS`（默认 false）可收紧到全部内网/回环。`routers/profiles.py` 仅在密文确实迁移到环境文件后清空历史密文。
- 沙箱边界：`shared/sandbox_kernel.py` 在 `workspace_root` 下建立私有挂载树，用 tmpfs 隐藏兄弟工作区并把当前 scope 绑回原路径；`runner/main.py` 传入根路径。网络档 SIGTERM 触发清理 trap，超时先 TERM 后 KILL。
- 资源与超时：`worker/app/protocol.py` 改用 `read1` 并限制 16MB 响应体；`worker/app/dataset_import.py` 增加 120s 下载总时限、流式解析与平台保留键过滤；`api/app/remote_workspace.py` 并发排空 stdout/stderr、输出 1MB 上限、SFTP 通道超时；`harness/execution/dispatch.py` 工具失败日志只记参数长度/敏感键，`edit` 增加 20MB 前置拒绝；`harness/execution/loop_bridge.py` 为 v2 bash 补配额检查、为原生工具补超时；`routers/users.py` 用行锁串行化停用并保护最后一名 admin；`worker/app/main.py` 页面 AI 作业不再写 `current_task_id` 外键。
- 用例与数据：`shared/casegen.py` 修复批次分组越界、保留标题前需求前言、按 `CaseIn` 上限裁剪长字段；`routers/datasets.py` 与 `worker/app/dataset_import.py` 过滤来源保留键，稳定行 ID 不再被覆盖；`routers/kb.py` 为近期失败文档继续回读引擎终态，`lightrag/adapter/engine.py` 观察窗 180s→900s。
- 部署：`deploy/drain-agents.sh`/`deploy.sh` 在普通滚动更新后轮询 API 容器健康检查，失败不写成功基准。
- 前端：`views/Cases.vue` 增加路由离开/刷新未保存保护并让评审回滚走统一切换入口；`views/Datasets.vue` 用请求代数防止 AI 补全跨数据集迟到写入；`stores/theme.ts` 对 localStorage 禁用环境降级。
- 回归测试：新增 `test_admin_workspace_guards.py` 成员 403、`test_mcp_router.py` 媒体配置 403、`test_users_validation.py` 最后管理员、`test_cases_audit.py` 评审要求修改阻断、`test_casegen.py` 分组/前言/裁剪、`test_harness_secrets.py` 参数日志脱敏、`test_kernel_cancellation.py` scope 挂载参数、`test_dataset_import.py` 保留键、`test_protocol.py` 超大响应拒绝、`test_profile_schemas.py` 链路本地拒绝、`deploy/tests/test_drain_agents.py` 健康门禁顺序。

验证边界：本机无 Python/Docker，后端 pytest/ruff 未运行；已用 pyright 解析全部修改 Python 文件（无语法/未定义错误）、`bash -n` 检查部署脚本、`git diff --check` 通过。前端 `npm run typecheck`、`npm run build`、单测 260/260、lint 0 error/64 条存量 warning 通过。真实 Linux 沙箱挂载、PostgreSQL 并发与部署健康门禁需在 CI/目标环境复验。

第二批（同日，P2 安全/数据/性能）：

- 登录：`routers/auth.py` 字典满额不再淘汰已锁定身份；未知/停用账号执行一次 bcrypt 降低枚举时间差；单 IP 登录失败审计每窗口最多 100 条。
- 会话热路径：`harness/memory/agent_events.py` 新增 `last_turn_number` / `last_event` / `find_user_message` 定向查询；`agent/runtime.py` 的回合号与请求头恢复、`agent/loop_service.py` 的 client_message_id 去重不再全量扫描；`agent/compaction.py` 按日志序号缓存事实快照，避免每个模型 Attempt 重复 read+derive。
- 数据正确性：`routers/search.py`、`routers/case_reviews.py`、`routers/requirements.py`、`requirement_change_service.py` 过滤软删除用例集；`routers/cases.py` 目录删除只统计未删除集合；需求按用例替换加行锁；`routers/case_reviews.py` 回滚按 `incomplete_case_fields` 重算待补全；`routers/usage.py` 成员数改为去重属主；`routers/users.py` 活动区间最多 92 天；`routers/datasets.py` 已发布版本行支持 `pending_complete` 筛选；`routers/dataset_catalog.py` 允许 `INTERNAL` 失败重试；`worker/app/dataset_import.py` 用 PostgreSQL 咨询锁串行化导入领取计数。
- 安全：`harness/execution/mcp/media_archive.py` 归档目录走 `resolve_workspace_path` 拒绝符号链接逃逸；`harness/skills/storage.py` 头部 Hint 也执行接管校验；`harness/execution/approval.py` bash 的 always 授权按权限档隔离；`tools/seed_demo_users.py` 生产默认拒绝并改用随机口令。
- 性能/工具：`harness/execution/dispatch.py` glob 用 `heapq.nsmallest` 只保留前 N+1 条；`tools/check_migration_heads.py` 校验 `down_revision` 父节点存在；`deploy/auto-deploy-watch.sh` 无成功标记时不再拿工作区 HEAD 当基准；`deploy/deploy.sh` GHCR 清理前缀从实际 API 镜像推导；`deploy/classify_changes.py` 修改迁移守卫时跑全量作业。
- 前端：`api/http.ts` 新增 `users.listAll` 拉全成员、`updateSet` 支持 `expected_revision`；`views/UsageCenter.vue`、`components/search/GlobalSearch.vue`、`views/HistoricalModelCompare.vue`、`components/drawers/TraceHistoryDrawer.vue`、`components/admin/AgentProfilesPanel.vue` 增加请求代数/旧响应保护；`AgentWorkspace.vue` 输入变化后不再复用旧冻结命令。
- 新增回归：`test_auth.py` 锁定身份不被洪泛淘汰、`test_migration_heads.py` 悬空父节点、`test_classify_changes.py` 守卫变更全量作业。

第二批验证：前端 typecheck/build、单测 260/260、lint 0 error 通过；Python 经 pyright 解析无语法/未定义错误；部署脚本 `bash -n` 与 `git diff --check` 通过；后端 pytest/ruff 仍因本机无 Python/Docker 未运行。

第三批（同日，P2 前端竞态与展示一致性）：

- `views/Cases.vue`：需求覆盖检查按候选指纹 + 请求序号丢弃旧响应；候选改选后不再显示上一批结果。
- `components/agent/loop/AgentWorkspace.vue`：后台能力刷新失败保留已加载 ui；切换会话清空旧错误；权限档位失败回滚、成功回写父页面；附件元数据任一失败不标记为已加载；`views/Agent.vue` 新增 `session-tier` 回写。
- `views/Datasets.vue`：插入/复制/批量删除后统一 `renumberRows`；`DatasetAiGenDrawer.vue` 取消按钮走 `update:show`；`WorkspaceVideoViewer.vue` 下载只发一次事件。
- `views/UserWorkspaces.vue`：新建弹窗重置远程字段与 SSH 密码；文件树按工作区跟踪，切换加载失败不再沿用上一工作区目录。
- `components/modals/McpToolModal.vue`：把“真实在线自检”改为“工具登记检查/目录条目 JSON”，不再把读取目录宣传成工具执行成功。
- 后端：`routers/tasks.py` 列表投影去掉 `case_source.text`（保留 `text_chars`）；`remote_workspace.py` 单层目录上限 2000；`routers/kb.py` 金标匹配扫描上限 2000 并移除未使用的 `_match_gold_qa`。

第三批验证：前端 typecheck/build、单测 260/260、lint 0 error（64 条存量 warning）通过；Python 经 pyright 解析无语法/未定义错误；`bash -n` 与 `git diff --check` 通过。后端 pytest/ruff 仍未运行。

## V2.84 需求变更影响统计修复（2026-12-14）

- `backend/api/app/requirement_change_service.py`：对旧基线下全部未软删除集合的有效关联去重计数；同一用例的多个需求原因分别返回，集合与原因分别在 100、1000 条之外才标记截断。差异明细超过 500 条时仍计算全部变更，统计与明细在同一 SQL 快照读取。
- `frontend/src/components/drawers/RequirementCoverageDrawer.vue`：提示未关联和新增需求需要人工核对，标明返回明细截断、各类差异只显示 20 条以及页面只显示前 50 条原因。
- `backend/api/tests/test_requirements_route.py`、`test_requirements_impact_pg.py`、`frontend/tests/e2e/casesAudit.spec.ts`：覆盖第 101 个集合、99/100/101 集合、999/1000/1001 条原因、重复关联、删除、新增、软删、异常关联及第 501 条差异。PostgreSQL 专项需显式设置 `REQUIREMENTS_IMPACT_TEST_DATABASE_URL`，只接受库名以 `test_` 开头的已迁移隔离库，测试记录在事务中回滚。
- API V2.94、PRD V1.91、设计 V1.31：同步统计和页面口径。无新路径、字段、数据库迁移或运行时 Skill/MCP 改动。

隔离验证：Python 3.12 SQLite 路由 13/13；已完整迁移的 PostgreSQL 16.16 临时库专项 10/10（含双连接并发软删）；API/shared Ruff 通过。前端 typecheck、build、单测 260/260，lint 0 error/64 条存量 warning；用例工作台浏览器回归 74/74，最后调整差异明细提示后该场景再通过 1/1。未访问生产或真实模型，未提交、推送或部署。

## V2.85 人工评审修订与未解决意见（2026-12-14）

- `backend/shared/models.py`、迁移 `65ece8a9b8d3`：请求记录发起时正文修订与用例/列定义快照，独立保留意见解决时间、人员、关联请求和原因。旧记录缺少修订时不推断为当前版本通过。
- `backend/api/app/routers/case_reviews.py`、`case_review_service.py`：发起和决策均核对客户端已读修订与请求修订；正文更新使旧通过失效并关闭旧请求，要求修改在新内容通过或明确撤回前持续有效；新增请求差异及留理由撤回接口并写审计。
- `backend/api/app/routers/cases.py`：保存、导入和改列定义使旧评审失效；仅改名不失效。直接确认仍允许未发起评审的草稿，已发起请求需先完成或明确关闭，未解决意见持续阻断确认。
- `frontend/src/components/drawers/CaseReviewFlowDrawer.vue`：显示当前/请求修订、未解决意见和差异；未保存正文、版本冲突或操作中禁止对应写入，表单关闭前确认，切集和关闭后的迟到响应丢弃。
- API V2.95、PRD V1.92、设计 V1.32：记录接口与历史未知。

隔离验证：Python 3.12 用例与评审相关测试 163/163（含 PostgreSQL 16 双连接等待改稿锁）；迁移在隔离库升级、回退、再升级成功，唯一 head 检查通过；API 涉及文件 Ruff 通过。前端 typecheck/build、单测 260/260、用例工作台浏览器 77/77；涉及文件 ESLint 0 error、21 条存量代码警告（另有 1 条测试文件忽略提示）。未访问生产或真实模型，未提交、推送或部署。

## V2.86 AI 评审结果一致性（2026-12-14）

- `backend/api/app/routers/cases.py`、`backend/worker/app/case_ai.py`：在途去重、确认门禁、租约复验和原子落库；失败诊断只投影白名单。
- `frontend/src/api/http.ts` 和 API、Worker、浏览器测试：覆盖跨成员状态、并发入队、回收、终态、变更、重复消费和回滚。
- 隔离验证：API 相关 127 通过，PostgreSQL 并发入队 3 通过；Worker 全量 125 通过（含 PostgreSQL 六个评审事务场景）；前端 typecheck/build、单测 260 和用例工作台浏览器 75 通过，lint 0 error/64 条存量 warning。未访问生产或真实模型，未提交、推送或部署。

## V2.87 评审终态一致性（2026-12-14）

- `backend/shared/case_review_terminal.py`、API 与 Worker：按集合→任务→评审锁序关闭待审请求，保留历史决定，清除负责人并更新原通知。
- `tools/review_orphan_inventory.py`：显式 `CASE_REVIEW_INVENTORY_DATABASE_URL`，只读事务逐条输出孤立请求的状态、时间和关联任务；不输出正文或修改数据。历史修复须另行审批、备份、演练及核数。
- API 相关 109 通过、Worker 全量 114 通过（均含 PostgreSQL）；额外复跑只读盘点命令通过。Ruff 与前端 typecheck 通过。覆盖各终态、重复扫描、独立进程以及终态先于评审决策。未访问生产或历史业务数据，未提交、推送或部署。

## V2.88 A01–A06 集成与采纳回执（2026-12-14）

- A01–A06 合并到集成工作树：人工与 AI 评审修订一致性、终态清理、影响统计、旧链接恢复及看板口径。
- `backend/api/app/services/adoption_intents.py`、`case_adoption_receipts` 迁移及采纳路径：成员、操作、目标和内容绑定的保存意图；同一事务完成回执与草稿写入，冲突拒绝。旧客户端省略标识不提供去重保证。
- `frontend/src/utils/adoptionIntent.ts`、`PendingAdoptionRecovery.vue` 与采纳入口：结果未知先核对或重放原意图；浏览器仅在当前标签页保存随机标识，关闭标签页后无法依此恢复。回执含原响应快照，须纳入数据保留策略。
- 隔离验证：API 相关测试 208 通过、Worker 127 通过；前端单测 262、采纳浏览器回归 52、工作台/登录/看板浏览器回归 123 通过，typecheck、build 与相关 Ruff 通过。隔离 PostgreSQL 的迁移回退与再升级通过，唯一 head 为 `8b70d6c1a9f2`。未访问生产或真实模型，未提交、推送或部署。

## V2.89 入口说明与评审成员选择（2026-12-14）

- `frontend/src/views/Login.vue`、`router/index.ts` 与 `README.md`：账号申请及重置说明、知识库标题和入口状态清单；`frontend/tests/navigationContract.test.mjs` 自动核对侧栏、路由标题、权限和清单。
- `backend/api/app/routers/users.py`：成员按创建时间及 ID 稳定分页。`frontend/src/api/http.ts` 和 `CaseReviewFlowDrawer.vue`：读取各页、搜索、停用过滤、失败重试和迟到响应保护；数量标明最近记录。超过 10000 名成员时提示上限，不显示不完整目录。
- `frontend/src/views/Cases.vue`：追加采纳的未知结果重放后读取最新草稿；修订不一致或草稿已结束时保留本地内容、提示冲突，无法读取最新状态时继续等待核对。
- 隔离验证：成员 API 5 通过、相关 Ruff 通过；前端单测 263、登录浏览器 15、用例工作台与生成记录浏览器 113 通过，typecheck、build 和涉及文件 ESLint 通过（0 error、12 条存量 warning）。未访问生产或真实模型，未提交、推送或部署。
- B07 已完成；B06 的通知直达具体请求和已结束请求展示仍待实现。B01、B02、B04、B05 及 C、D 阶段仍待推进。真实脱敏试点与恢复演练须以实际证据验收。

### V2.89 用户授权发布前复验（2026-12-14）

上述未发布说明为开发验收时的快照。用户随后要求提交、推送并部署；发布按功能分支 PR、当前提交检查、主干 CI、Deploy 和线上版本核验执行。集成最新主干拆分出的目录树与生成向导组件，保留目录分页、搜索、滚动恢复及采纳结果未知时的核对行为；同步修正登录返回路径校验的 lint 和旧浏览器测试定位。

隔离 Linux 与 PostgreSQL 环境：API 全量 3156 passed / 16 skipped，Worker 全量 127 passed；迁移从空库升级、回退至 `f1a2b3c4d5e6` 再升级至 `8b70d6c1a9f2` 成功，迁移唯一 head 和 API/shared、Worker Ruff 通过。前端全站浏览器回归 494/494，单测 264/264，typecheck 与 build 通过，lint 0 error / 64 条存量 warning。真实脱敏试点与恢复演练尚未进行。

主干 CI 的 Worker 作业随后暴露测试库名不匹配：并发评审测试要求 `test_` 前缀，而工作流设置为 `worker`。`.github/workflows/ci.yml` 将数据库、健康检查和连接地址统一为 `test_worker`，不放宽测试安全校验。隔离 PostgreSQL 同名库复跑 Worker 127/127；隔离 Linux 部署脚本测试 77 项（2 skipped）、Shell 语法及工作流配置一致性检查通过。修复仍需经过 PR、主干 CI、Deploy 和线上核验。

## V2.91 全项目深度审查修复（2026-12-15）

按全项目深度审查（8 路并行查找 + 逐条对抗复核，共 40 项发现：39 项确认、1 项待定、0 项驳回）完成全部发现的修复与回归补充（待定的预算设置缓存问题已用 `populate_existing()` 修复；后续继续补齐子 Agent guard、数据集导入后台心跳/解析超时；随后对本轮改动做独立对抗复核，修复前端 5 项、部署 4 项、后端 5 项并补充回归）。无新增 REST/WS 路径、字段或数据库迁移，迁移链唯一 head 仍为 `e596cd73d8ce`（53 个迁移）；不改生产配置、凭据或业务数据。

- **身份与权限**：`backend/api/app/routers/auth.py` 登录失败字典满额时不再用新目标淘汰已锁定身份；全部锁定时按最近失败时间与写入顺序淘汰较新的诱饵（LIFO 保护早期锁定目标），避免以诱饵账号重置限流；`backend/api/app/routers/sessions.py` 仅向交互卡属主或管理员展示 `pending_confirm` 及其属主；`backend/api/app/routers/usage.py` 只统计调用者可见的会话记录。
- **模型端点与外部请求安全**：新增 `backend/shared/safe_http.py`（禁止重定向、拒绝链路本地/未指定/组播地址）；`backend/api/app/adapters_models.py` 模型列表请求限制 5MiB 响应、30s 总时限并拒绝跨源重定向，`routers/profiles.py` 在保存与探测时复验目标地址；`backend/api/app/external_chat.py` 与 `backend/worker/app/protocol.py` 拒绝链路本地地址且不跟随重定向。
- **评审、需求与目录一致性**：`backend/api/app/routers/case_reviews.py` 仅用例内容变化才关闭旧意见，调整用例顺序不再绕过未解决意见；`schemas/agent.py` 拒绝重复 `case_item_id`，`routers/requirements.py` 批量关联先删除全部旧关联再写入；`routers/dataset_catalog.py` 目录条目/版本/导入目标在行锁与 PostgreSQL 咨询锁内更新，限制单次导入最多 50 个制品；`routers/kb.py` 金标问答查找与替换加知识库行锁，删除知识库也先取得同一行锁再删子表，避免反向锁序死锁。
- **Worker 租约与预算**：`backend/worker/app/case_ai.py` 统一 SQLite 朴素时间比较，过期租约拒绝成功落库并允许失败收尾；`task_budget.py` 同一会话重新读取管理设置；`dataset_import.py` 多制品逐件续租、后台心跳覆盖单个慢制品下载/解析、域名解析 10s 限时与下载总时限、最终写入前复核租约并拒绝超过 50 个制品；`dispatch_presence.py` 心跳写入加锁，`routers/dispatch.py` 更新/重启节点使用行锁。
- **子 Agent 工作区隔离**：`backend/api/app/agent/subagent_log.py` 复用 `WorkspaceExecutionGuard` 规则，在子运行 `tool/dispatch` 同事务登记 scope/access，与父 Agent 及其他子运行共享 PostgreSQL 咨询锁并检测路径重叠；`tool/result` 同事务释放或按 `outcome_unknown` 隔离；`harness/memory/agent_events.py` 主日志不再结算子 Agent guard；补充子运行 guard 创建/释放、父子互斥与隔离回归。
- **Agent 工具与内容解析**：`backend/api/app/harness/execution/loop_bridge.py` 交互类工具不再被通用超时截断，非法超时状态记为 `failed`；`harness/memory/agent_events.py` 接受带请求指纹的 `not_started` 回执且 `process_exited` 必须匹配原请求指纹；`backend/shared/casegen.py` 分节忽略下级标题并过滤已包含于父节的编号子标题，防止重复批次；`shared/requirements.py` 需求编号/优先级与自动关联使用首尾 ASCII 边界（拒绝 `FR-101A`、`P0A`）；`api/app/case_excel.py` 按 `CaseIn` 上限裁剪导入字段；`lightrag/adapter/contract.py` 按完整文本去重；`media_mcp` 校验任务 ID 并编码路径，禁止目录穿越。
- **前端可靠性、安全与产物**：新增 `frontend/src/utils/storage.ts` 统一安全读写浏览器存储；`api/http.ts` 报告路径 `encodeURIComponent`、严格解析覆盖率响应、保留请求拦截器抛出的 `ApiError` 原始 code/status、Mock 未覆盖接口明确拒绝、Mock 登出状态安全存储；`router/index.ts` 动态分包重试仅在重试标记写入成功时刷新；`caseModel.ts` 增加严格覆盖结果校验；工作区/数据集页增加离开路由与刷新前未保存确认，数据集保存失败后仍可明确放弃草稿离开，快捷键不拦截搜索框；`DatasetAiGenDrawer` 与 `AgentWorkspace` 用请求代数丢弃迟到响应，旧会话档位成功时仍回写父级会话缓存；`UploadDatasetModal` 失败重试复用同一待建数据集，明确 4xx 拒绝取消时清理、网络/5xx 结果未知时保留；`Dispatch.vue` 仅在 Mock 模式提供演示队列；生产产物移除演示账号/密码，新增 `frontend/scripts/check-bundle.mjs` 与 `npm run check:bundle` 并在 CI 检查。
- **部署**：`deploy/classify_changes.py` 修正任意位置 Dockerfile/dockerignore 匹配；`deploy/drain-agents.sh` 查询失败 fail-closed、跳过未部署的停止/暂停服务并快速失败已部署崩溃/暂停容器；`deploy/deploy.sh` 支持 `DEPLOY_CURRENT_HEAD=1` 精确回滚校验（重载前清除标记避免与导出的 `DEPLOY_COMMIT` 冲突）、Nginx 配置变化时重建 https 容器并执行 `nginx -t`、GHCR 镜像前缀解析剥离 tag/digest；备用部署文档与通知改用 `DEPLOY_COMMIT=$(git rev-parse HEAD) DEPLOY_SCRIPT_RELOADED=1` 兼容不支持新标志的旧提交，并转义通知中的命令替换。
- **契约与文档**：更新 `docs/AI测试与评估平台-API.md` V2.102、`PRD.md` V1.99、`代码质量报告.md`、`备用自动部署方案.md`、`README.md` 与本指南；无新增接口字段或迁移。

隔离验证：API 全量 3235 passed / 17 failed / 130 skipped（基线同环境 3211 passed / 17 failed / 130 skipped；17 项均为 Windows 既有环境限制：15 项附件/文档测试缺少 `os.O_DIRECTORY`/符号链接语义，2 项技能模板换行断言，本轮新增回归全部通过）；Worker 全量 130 passed / 8 skipped；Runner 44 passed / 2 skipped；LightRAG 47 passed；media MCP 12 passed；部署单测 96 项 OK；API/shared、Worker/shared、LightRAG、media MCP Ruff 全部通过。前端 typecheck、build 通过，单测 395/395，lint 0 error / 64 条存量 warning，`check:bundle` 通过；复核修复后重新验证 `datasetsAudit` 24/24、`agentLoop` 33/33、`kbLiveErrors` 2/2；此前全站浏览器回归 521/521（13.1 分钟）与 `reportIntegration` 12/12 保持通过。迁移唯一 head 与 `git diff --check` 通过。测试使用临时 SQLite、独立数据目录与回环故障端口，未访问生产或真实模型，未提交、推送或部署。

残留边界：数据集导入已限制前置域名解析、下载总时限并加入后台心跳，但底层 urllib 连接仍会再次解析域名，极端系统解析器阻塞仍可能延迟超时；Dispatch 的 Mock 交互逻辑仍保留但演示数据已从生产产物剔除；`npm audit --omit=dev` 仍有 2 项低危 KaTeX 传递告警（经 Mermaid，修复需 Mermaid 12 / Node ≥22，当前 CI 为 Node 20）；本机 Windows 全量 API 的 17 项既有失败需在 Linux CI/目标环境复验；真实模型质量、PostgreSQL 并发与生产部署未在本轮验证。

## V2.92 线上版本测试与修复（2026-12-16）

对 `http://47.119.132.83/login?returnTo=/agent` 所运行的生产版本做只读测试与源码/产物对照：浏览器直连被本机环境以 `ERR_BLOCKED_BY_CLIENT` 阻止（未绕过协议/代理/隧道），登录后业务流程缺少线下测试账号凭据未执行；通过 HTTP 探测、76 个静态 JS 分包扫描、99 条 GET 接口未认证访问审计、OpenAPI 检查、WebSocket 握手、真实对抗日志及静态源码对比完成测试。线上 `/api/health` 返回提交 `ed0f4bd5`（构建 `2026-12-14T12:50:33Z`），仍运行旧前端与旧安全规则；最新 main `166e9c7e` 因仓库缺少 `SSH_KNOWN_HOSTS` 在 Deploy 前置检查失败，未部署（最近工作流 run `49569334950`，只在建镜像阶段成功，未连接服务器）。

独立审计确认 55 项线上/主分支问题（其中 30+ 项已由 main 166e9c7e 修复但未部署）。本次在 `fix/live-qa-findings` 分支修复仍存在于 main 的可复现缺陷：

- **模型调用 SSRF**：`backend/api/app/adapters_clients.py`、`responses_adapter.py`、`llm/providers/{common,openai,anthropic,responses}.py` 全部 SDK HTTP 客户端显式 `follow_redirects=False`（含 full URL hook 与普通端点），`llm/embeddings.py` 明确关闭重定向；新增同步/异步回归测试。
- **数据集导入 DNS 固定**：`backend/worker/app/dataset_import.py` 新增 `_PinnedHTTPSConnection` / `_SafeHTTPSHandler`，每次载荷/重定向只解析一次并连接已核验 IP，TLS SNI 与证书仍按原主机名校验，禁用环境代理并保持总下载时限；补充重定向固定 IP 与 TLS 主机名回归。
- **上传/静态入口**：`frontend/nginx.conf` 将 `client_max_body_size` 从 20m 提升到 55m 覆盖 50MB 数据集上传 + multipart 开销（更小模块仍由后端上限拒绝）；新增 `frontend/public/robots.txt` 与根级 `/robots.txt`、`/favicon.ico`、`/.well-known/` 缺失返回 404，避免 SPA 回退 200 HTML；`frontend/src/api/http.ts` 为 files/datasets/kb/gold-qa 上传增加 300s 超时；部署契约测试补齐。
- **登录深链**：`frontend/src/utils/loginReturn.ts` 保留 `/reports/:id`（含 share/筛选/页码白名单）、`/reports` 筛选、`/admin/*`、`/admin/profiles?tab=`、`/mcp` 等安全回跳；补单元测试。
- **构建产物门禁**：`frontend/scripts/check-bundle.mjs` 递归扫描 dist 全部文本文件（含懒加载分包、CSS、HTML、JSON、.map），断言扫描到 JS，扩充演示凭据/调度 mock 节点队列标识并禁止源映射；`npm run build` 直接执行该检查（Docker/本地构建无法绕过）；CI 增加 `npm audit --omit=dev --audit-level=high` 防止高危生产依赖回归。
- **生产安全配置**：`backend/api/app/main.py` 通过 `_docs_urls` 在 `APP_ENV=production/prod` 默认关闭 `/docs`、`/redoc`、`/openapi.json`（显式 `API_DOCS_ENABLED=true` 可经 SSH 隧道/本地按需开启），`config.py` 默认 `cors_origins` 为空；`docker-compose.yml` 转发 `CORS_ORIGINS`/`API_DOCS_ENABLED`；`deploy/server-setup.sh` 新环境写入 `API_BIND_HOST=127.0.0.1`/`API_DOCS_ENABLED=false`，存量缺键补写回环绑定并对非回环地址告警，Secrets 清单更新为 5 项含 `SSH_KNOWN_HOSTS`；`AGENTS.md` §4.1 补齐 secret 清单。
- **文档**：`README.md` 更新 API 文档生产默认关闭与 SSH 隧道说明；`AGENTS.md` 同步 API 服务访问说明；部署初始化提示补齐第 5 个 Secret `SSH_KNOWN_HOSTS`。

本轮验证：API 全量 3239 passed / 17 failed / 130 skipped（17 项为此前一致 Windows 既有环境限制）；Worker 全量 132 passed / 8 skipped；部署单测 98 项 OK；API/shared、Worker/shared Ruff 通过；前端 typecheck、build（含新 check-bundle）、单测 396/396、lint 0 error / 64 条存量 warning、登录流程浏览器回归 15/15；`deploy/server-setup.sh` Shell 语法通过。测试使用隔离临时数据/SQLite/回环故障端口，未访问生产写接口，未使用或输出任何凭据。用户随后授权提交、推送并合入 `main`，发布按 PR CI、主干 CI、Deploy 与线上版本核验执行；生产部署仍受缺失 `SSH_KNOWN_HOSTS` 限制。

残留与边界：生产仍运行旧提交 `ed0f4bd5`，最新 main 与本次修复未上线；Deploy 缺 `SSH_KNOWN_HOSTS` Secret，线上 8443 HTTPS 从本机握手被重置，80 为明文 HTTP 且 `COOKIE_SECURE=false`（需可信证书/域名与运维切换）；`http://47.119.132.83:8000` 公网暴露 Swagger/OpenAPI 与健康元数据（需生产 `.env`/防火墙收口）；CSP 仍为最小策略、KaTeX/Mermaid 仍有 2 项 low 依赖告警、受信私网来源的 X-Forwarded-For 伪造面与部分 Dispatch 死 mock 文案保留；线上浏览器 UI 与登录后全流程因本地环境限制/无测试账号凭据未执行，不据此声称线上全流程通过。

## V2.93 入库后的用例入口与确认期限（2026-12-16）

- `frontend/src/agent/loop/taskPresentation.ts`：用例任务在待确认、已确认和已废弃时都打开用例页。有集合 ID 时用集合深链，否则用任务深链。失败仍打开生成记录。
- `frontend/src/views/Cases.vue`：`expires_at` 已过的草稿不再显示可编辑，确认和废弃入口关闭，文案为确认已超时。已废弃只读不再写成已入库。同文件保留 V2.83 的未保存离开保护，以及需求覆盖检查的候选指纹和请求序号。
- 前端单测和浏览器回归覆盖这三条。质量 warning 继续只提示、不阻断入库；AI 评审是否过期按当前修订、显式整数 `case_count` 与在途评审门禁判定。无新 REST/WS 路径、数据库迁移或运行时 Skill/MCP 改动。合并时版本顺延为 V2.93 / PRD V1.100 / 设计 V1.37 / Agent 文档 V1.7.25，避免覆盖主干已占用的 V2.84–V2.92。

## V2.94 创始人审计修复批次（2026-12-16）

- **安全与权限**：`backend/shared/sandbox_kernel.py` 内层命令降权到子 userns 并扩展 probe；`agent/ws_connection.py`、`session_connections.py`、`routers/{users,auth,ws_v2}.py` 复核 WS v2 认证版本，旧 `/ws/agent` 停用/改密即时关闭；`profile_access.py`、`routers/profiles.py` 将探活/模型目录限管理员或本人，并与同步模型接口共用并发闸门。
- **数据与日志**：新增 `upload_guard.py`（上传闸门容量 1，满额 429）；严格 CSV、必填显式 null 400、工作区文本配额；`errors.py` 新增 SQL 异常日志脱敏工具；`seed.py` 仅 development/dev/local/test/testing 播种预览数据；待审评审关闭同步更新原通知；`shared/casegen.py` 计划条数不超 `max_count`；grep 子进程 15s 时限/10MB/64K 截断，`safe_http.py::read_bounded` 提供外部响应墙钟总时限。
- **Worker 与审批**：`backend/worker/app/{testcase,case_ai}.py` 消费前复查发起账号，停用/删除返回 `NOT_FOUND` 且不调用模型；审批帧投影权限档/风险/预览，受限事件发送前授权。
- **前端**：`Cases.vue` 确认期限响应式到期即只读；`utils/logoutState.ts`、`stores/auth.ts` 退出登录放行未保存守卫；同步模型调用 260s、探活/目录 45s；删除无引用 `RagLaunchDrawer`/`BenchmarkLaunchDrawer` 等。
- **部署/CI**：Compose 日志轮转 10m×3、lightrag 停机宽限 45s；工作流增加 `timeout-minutes`、CI 库 `test_agentloop_ci` 与 6 个 PG 测试变量、runner/worker 锁定 pytest/ruff、agent-eval 锁定 `requests==2.34.2`；`classify_changes.py` 补触发路径。

隔离验证：API 3400 passed/17 既有 Windows 失败/131 skipped；Worker 147/8 skipped；Runner 48/4 skipped；LightRAG 47；media 12；部署单测 118 项通过；迁移唯一 head `e596cd73d8ce`；前端 typecheck/build、437 单测通过、lint 0 error/59 warning；全站 E2E 542/542 通过（12.1 分钟）。未在本机验证：Linux userns 真测、Docker、PostgreSQL 并发用例、真实模型与生产。残留：`worker-jobs-budget-4`、`perf-cost-4` 未完成；userns 降权对非 root 属主挂载/低端口/raw socket 的影响、单进程上传闸门多副本计数待 CI 确认。

## V2.95 前端工作台整理与回归（2026-12-17）

### 修改代码文件与作用清单

本次以 12 月 16 日前端修复提交 `cdd545d1` 为基线。逐项文件清单见[设计规范 V1.38 末节](docs/AI测试与评估平台-设计规范.md#v138-工作台层次与窄屏操作2026-12-17)，尺寸和配色速查见 [DESIGN.md](DESIGN.md)。

- `frontend/src/styles/`、`naive-theme.ts`、`App.vue`、`main.ts` 和 `layouts/MainLayout.vue` 统一明暗主题、中文控件、导航与工作台尺寸。公共标记、勾选框、快捷键和搜索组件提供键盘与触屏操作。搜索用按钮打开时归还按钮焦点，快捷键打开时还原原控件焦点。
- `frontend/src/views/{Login,Agent,UserWorkspaces,AdminOverview}.vue` 和智能体子组件整理登录、会话、空态、工作区、管理概览。示例只填充当前草稿，已有输入和用户发送决定均保留。
- `frontend/src/views/{Cases,Datasets}.vue` 及对应子组件共用目录、操作区、生成抽屉和页脚布局。用例目录翻页会带上当前搜索词并取消待触发的延迟搜索，避免回到第一页。保持原有权限、校验、评审和入库规则。
- `frontend/src/composables/useScrollTimeline.ts` 和 `frontend/package{,-lock}.json` 移除 GSAP，改用浏览器原生观察器和动画帧。首屏内容直接展示。
- `frontend/tests/e2e/{adminConsole,casesAudit,casesToolbarLayout,layoutResponsiveFixes,loginFlow,reportIntegration}.spec.ts` 补充窄屏、明暗主题、抽屉、键盘焦点、搜索后立即翻页、示例输入与真实点击回归。

**本地验证**　Windows 隔离环境按锁文件全新安装，类型检查、生产构建及产物检查通过。单测 437/437，Chromium 全站 557/557，ESLint 0 错误、59 条既有警告。额外使用本机 Firefox 和 WebKit 对布局、用例工具栏、登录和管理台各跑 41 项，合计 82/82。临时副本仅适配测试运行器导入和本地拦截端口。构建仍提示 Mermaid 与 ECharts 分包大于 500 kB。仅使用前端测试夹具，未连接真实业务后端、生产或真实模型，未执行后端测试或发布。

## V2.96 用例预算、评审期限及历史查询（2026-12-17）

- `backend/worker/app/{task_budget,testcase}.py` 与 `backend/shared/case_preview.py` 按每次模型返回单独记账。调用前判断已知累计是否超限，线程使用独立短事务，同一任务串行更新台账。整批用量是否完整的原有标记保留。
- `backend/shared/case_review_terminal.py`、`backend/api/app/routers/{cases,case_reviews}.py`、`backend/worker/app/{case_ai,main}.py` 统一确认期限，保留历史查看、原终态和评审诊断。版本列表和工作台跳过快照正文。
- `backend/api/app/routers/{traces,usage}.py`、`backend/api/app/usage_facts.py` 按回合去重模型尝试，轨迹与用量中心共用 token 算法。轨迹查询只取元数据，保留可见性与事件窗口。
- API 测试覆盖截止时刻、版本读取、轨迹和 PostgreSQL JSONB。Worker 测试覆盖截断重试、未知用量、并发回执、取消或接管、记账事务异常和迟到评分。保留现有权限规则与人工确认门禁，未回填历史数据。

## V2.97 长会话轨迹查询（2026-12-17）

- `backend/api/app/routers/traces.py` 在 PostgreSQL 内一次展开顶层字段，减少重复读取大消息。先取最近事件，再按数值回合号选页，交错事件仍按原序汇总。非对象事件和非法回合号保留窗口位置，不参与汇总。
- `backend/api/tests/test_traces.py` 覆盖交错顺序、数字字符串和关联回合号、异常记录、单页与详情一致性，复用 SQLite 和 PostgreSQL 的元数据投影验证。

## V2.98 智能体用例生成与复核（2026-12-17）

用例确认由平台绑定本回合模型。未确认不入队，模型改指、停用或个人归属失效不切到默认模型。不得把密钥或可复用连接配置放进任务、会话卡和报告。Worker 的单批重试与整单预算继续共用准入和实测记账。

进度按实际回收顺序，候选按计划顺序。截断或部分失败要说明保留范围。不能以命中需求编号代替人工检查步骤和预期。质量提示不自动更改分类、编造结果或代替入库确认。无数据库迁移、运行时 Skill 或 MCP 变更。

隔离验收使用合成需求。实际对话确认、默认模型变更、Worker 生成及草稿回读覆盖单批和多批。拒绝时按会话检查任务增量，预置的已确认示例不算新增草稿。编号、策略数量和规则自检都不能代替人工质量结论。

### 修改代码文件与作用清单

- `backend/api/app/agent/loop_wiring.py` 与 `backend/api/app/harness/execution/worker_bridge.py` 绑定回合模型，核对确认前后的任务规格及执行资格。
- `backend/shared/case_model_binding.py` 计算不含密钥的路由指纹。`backend/api/app/routers/tasks.py` 与 `backend/api/app/routers/reports.py` 过滤内部快照字段。
- `backend/shared/casegen.py` 规划条数与策略，检查实际需求的 P0、闭区间、并列状态与免填例外，保留不同业务分支。
- `backend/shared/case_preview.py` 和 `backend/worker/app/testcase.py` 处理并发顺序、截断、候选过滤、执行校验和部分草稿提示。
- `backend/shared/case_compare_workbench.py` 标注新版双模型提示，`frontend/src/api/types.ts` 补全丢弃统计类型。
- `frontend/src/agent/loop/taskPresentation.ts` 与 `frontend/src/components/agent/loop/ToolInteraction.vue` 展示模型、条数上限、文本长度、裁剪及确认结果。
- `backend/api/tests/test_{loop_wiring,task_schema,case_batch_reliability}.py`、`backend/worker/tests/test_testcase.py`、`frontend/tests/agentLoop.test.mjs` 和 `frontend/tests/e2e/agentLoop.spec.ts` 覆盖授权、确认、批次、质量和回读。

## V2.99 PRD 现行归档分层与用例工作台规则抽离（2026-12-17）

- `docs/AI测试与评估平台-PRD.md` 重建为现行产品权威，统一范围、指标、模型、通知、评审、调度与验收口径；未决业务边界进入第 10 节 D-01–D-08，不再伪装为已确认规则。API、Agent、数据库、设计及实现状态不变。
- `docs/archive/AI测试与评估平台-PRD-V1.103-归档原文.md` 保留 V1.103 追加式全文并仅修正迁移后的站内相对链接；`docs/README.md` 与 `docs/AI测试与评估平台-PRD评审与重构建议.md` 登记现行入口、历史归档与待决策项。
- `frontend/src/utils/caseWorkbench.ts` 收口筛选、草稿/候选载荷、候选映射、确认期限与覆盖指纹纯函数，`Cases.vue` 与 `CaseGenerationWizard.vue` 复用同一类型和规则。覆盖指纹改为结构化 JSON，避免字段正文中的分隔符造成不同选择碰撞。
- `frontend/tests/caseWorkbench.test.mjs` 锁定字段保留、临时 ID、旧策略别名、截止时刻与指纹碰撞边界。

隔离验证：`git diff --check`、类型检查、生产构建与产物扫描通过；前端单测 446/446，ESLint 0 error/59 条既有 warning；用例相关 Chromium 回归 147/147。`python tools/check-doc-links.py` 未新增报告项，本轮新增/修改文档的站内 Markdown 相对链接逐项核对可达。未连接真实业务后端、生产或真实模型，不涉及后端、数据库、迁移、运行时 Skill/MCP、REST 或 WS。

## V3.00 三端角色完整落地与治理闭环（2026-12-17）

### 范围与决策

- 按《三端角色需求文档》V0.3 默认方案实现 P0 + P1 默认范围：`admin`/`owner`/`member`，能力逐级包含；未知角色输出 `unknown` 且 fail-closed；Admin 保留业务超集，Owner 不取得平台配置/角色任命权，User 收敛为本人草稿与团队只读。
- 始终强制：角色枚举/输入白名单、Owner 仅管理 `member`、成员目录三档脱敏、角色变更与 `role_change` 审计/通知/会话失效、最后活跃 Admin 保护、引导账号仅无活跃 Admin 时恢复、个人域隔离、Owner 审计白名单、Admin 对他人个人模型只能看元数据。
- 灰度控制：`ROLE_ENFORCEMENT_MODE=off|audit|enforce`（默认 `audit`，非法值按 `enforce`）。`audit` 写 `role_guard_would_deny`（固定字段、无 IP/正文/凭据）；`enforce` 返回 403 `DENIED` + `details.scope=role` 并聚合到 `role_denial_counters`。
- 范围保留：远程 SSH 主机/命令权限（Q-N）、KB 重建索引、预览视角/目录撤销/批量成员导入导出不纳入本轮；不将其描述为已实现。

### 关键实现

- **权限与灰度**：`backend/shared/authz.py`、`backend/api/app/permissions.py`、`role_guard.py`、`_common.py` 统一权限判定、安全审计投影与拒绝计数；新增 `/api/admin/role-enforcement` 与隐藏动作过滤。
- **账号与 Owner**：`routers/users.py` 角色任命/通知；`routers/owner.py` 新增 `audit-logs`/`audit-actions`，补充白名单、脱敏、无 IP；概览把 `confirmed/generated` 改为 `confirmed_ratio`，不再称候选采纳率。
- **评审与通知**：`routers/case_reviews.py` 新增 `reassign`、未指派通知、改派/终态通知；`shared/role_notifications.py` 统一 `role_changed`/`pending_case_confirm`/`review_unassigned`/确认/废弃/删除通知及去重，savepoint 失败不阻断主流程。
- **业务与 Workers**：需求/知识库/数据集/调度审计补 `actor_role`；`shared/models.py` 与迁移 `7f3c4d9e2a11` 增加 `role_denial_counters`、Owner 查询索引和 `required_capability`；Worker 消费/最终写入前按能力码与当前账号复查，到期评审保持 `TIMEOUT`。
- **目录与 MCP**：`routers/dataset_catalog.py` 增加 `view=manage`（User 仅本人来源，Owner/Admin 全部，附 manifest）；`routers/mcp.py` 健康检查 5 次/分钟、进程内单飞与审计；`profile_access.py` 收紧 Admin 对他人个人模型为仅元数据。
- **前端**：新增 `/owner/audit`、`/datasets/catalog`、`DatasetCatalog.vue`；`AdminAudit.vue` 参数化 Owner 模式并展示灰度统计；`OwnerOverview.vue` 修正比值口径；评审抽屉增加改派；通知中心与审计动作映射同步。
- **文档**：PRD V1.104（角色矩阵、Q-T、验收 AC-11/12、D-01/D-02/D-04 关闭）、API V2.106（完整端点/字段/迁移/灰度）、设计 V1.40、数据库历史横幅更新到 54 个迁移/新 head。

### 本地验证

- 前端：`npm run typecheck`、`npm test`（453/453）、`npm run lint`（0 error/59 条既有 warning）、`npm run build` 与产物扫描通过；Chromium 夹具回归 `rolePortal.spec.ts` 6/6、`adminConsole.spec.ts` 3/3、`loginFlow.spec.ts` 16/16 通过。
- 后端：API `ruff`、Worker `ruff`、shared `ruff` 全部通过；Worker 全量 189 passed/9 skipped；API 全量（排除 3 个需外部 PostgreSQL 的专项文件）3586 passed/123 skipped，18 failed 均为 Windows 缺少 `os.O_DIRECTORY` 或文件符号链接/暂存语义限制（`test_agent_attachments`、`test_document_text`、`test_harness_skills`、`test_loop_wiring`、`test_sandbox_review_fixes`、`test_workspace_audit`），与三端角色无关，待 Linux CI 复核。
- 迁移：唯一 head `7f3c4d9e2a11`（54 个迁移）；`alembic upgrade e596cd73d8ce:7f3c4d9e2a11 --sql` 生成 PostgreSQL SQL 成功。
- 未验证项：Linux/PostgreSQL 并发集成、真实浏览器全站环境与生产部署尚未执行；本地无 Docker daemon，不声明上线通过。`tools/check-doc-links.py` 仍报告 56 个既有历史链接问题，本次新增文档链接未进入报告。

## V3.01 三端角色开发评审修订（2026-12-17）

- **任务取消闭环**：`task_policy.lock_owned_task_for_cancel` 统一 REST/Agent 取消副作用；Owner/Admin 取消 `awaiting_case_confirm` 任务时同事务废弃草稿、关闭评审、写 `case_set_cancel` 审计并发送 `case_set_cancelled` 通知。生成记录列表 `can_cancel` 对 Owner/Admin 放开，重跑仍仅创建者。
- **审计隔离**：新增 `backend/api/app/audit_scope.py`，Owner 审计与 `/api/users/{id}/audit-logs` 共用白名单，避免 Owner 经成员审计读到平台配置/灰度/恢复记录。
- **概览与账号**：`/api/admin/overview.users.by_role` 输出 `admin/owner/member/unknown` 的启用/停用计数；`/owner/members` 开户提交邮箱。
- **个人模型边界**：`ProfileOut` 增加 `can_use/can_check`；`_profile_out` 对不可用模型只返回元数据，不读取环境文件；`authorized_profile(actor_id=...)` 在读取连接配置前复核归属。
- **Worker 最终复查**：页面 AI 生成/对比在成功事务持锁复查账号/角色；数据集导入在写 staging 前持锁复查账号、能力码和 Owner/Admin 角色。
- **目录工作台**：解析器选项改为 `jsonl-qa-v1/csv-qa-v1`；Owner/Admin 可创建、查询、重试、拒绝导入并加载 staging 行后发布。
- **验证**：API 全量 `3592 passed / 133 skipped / 18 failed`（18 项均为既有 Windows `O_DIRECTORY`、符号链接/暂存语义限制，无新增失败）；Worker 全量 `191 passed / 9 skipped`；ruff 与 `git diff --check` 通过。前端 typecheck、lint 0 error/59 条既有 warning、单测 453/453、build 与产物扫描通过；Playwright 全量 `564 passed / 1 failed`，唯一失败为 `datasetsAudit` 历史夹具缺少 `/api/auth/me` 身份（已补管理员身份，受影响 spec 重跑 25/25 通过），`rolePortal.spec.ts`、`adminConsole.spec.ts` 9/9 通过。迁移 head `7f3c4d9e2a11`（54 个迁移），PostgreSQL 静态 SQL 生成成功。仍待 Linux/PostgreSQL 并发与线上环境复核。

## V3.02 三端角色回归修复与修改代码文件清单（2026-12-18）

- `backend/api/app/routers/tasks.py`、`users.py` 让写回执沿用详情与目录的可见范围，账号管理在同一事务中复核会话版本和目标角色。
- `backend/api/app/routers/requirements.py`、`cases.py` 在集合锁内阻止修改已关闭或过期的需求证据，按查看者和集合当前状态返回创建人及能力位。
- `backend/api/app/routers/case_reviews.py`、`backend/shared/case_review_terminal.py` 在同一请求结束时关闭全部相关队列提醒，按改派事件区分多次指派。`backend/worker/app/testcase.py` 使用正确的领取身份提交账号失效终态。
- `backend/api/app/routers/dataset_catalog.py`、`_common.py` 校验执行资格，恢复时保留旧作业和发起人。负责人按原条件重提可创建新作业，重复提交带回同一作业，审计记录前一个作业 ID。
- `frontend/src/components/drawers/CaseReviewFlowDrawer.vue`、`frontend/src/views/DatasetCatalog.vue` 分别说明留空指派的实际去向与导入恢复方式。
- API 回归覆盖 `test_role_governance.py`、`test_users_validation.py`、`test_requirements_route.py`、`test_case_set_permissions.py`、`test_case_review_authorization.py`、`test_dataset_catalog.py` 和新建的 `test_role_writes_pg.py`。Worker 回归覆盖 `test_disabled_account_jobs.py`、`test_case_review_terminal.py`。前端回归覆盖 `casesAudit.spec.ts`、`rolePortal.spec.ts`。
- 本地隔离 Linux、Python 3.12、PostgreSQL 16 全链迁移与测试通过。API 3785 通过、16 跳过，Worker 205 通过。Ruff、前端类型检查、构建与产物扫描通过，单测 453/453，浏览器 569/569，lint 0 错误、59 条既有警告。迁移链唯一 head `7f3c4d9e2a11`。未修改生产配置，未调用真实模型。

## V3.03 受控试点工作台（2026-12-18）

- `frontend/src/views/Pilot.vue`、`components/pilot/*`、`utils/pilot.ts` 与 `styles/views/pilot.css`：新增 `/pilot` 单场景路径，完成来源、生成、证据核对、保存/导出、反馈与 Owner/Admin 改版影响；确定性线索明确标注不是质量评分，不自动确认或修改旧用例。
- 三端角色兼容：成员保存本人未到期草稿、导出并记录反馈；成员不显示基线确认、版本监测和改版派生入口。Owner/Admin 才执行需求基线确认、关联与改版分析，服务端角色矩阵保持权威。
- `frontend/src/api/http.ts` 为既有用例 AI 作业增加只读状态回调和显式等待入口；`frontend/src/api/mock/*` 补齐离线演示的样例来源、基线与改版数据，生产构建继续剔除 mock。
- 来源连接器只接受 `https://github.com/<owner>/<repo>/issues/<number>` 并固定访问 `api.github.com`，不读取 GitHub 凭据，不支持私有仓库或任意外部 MCP。
- 失败作业不自动重试；超时先查询原作业，保存结果未知先查 `save_intent_id` 回执。本地试点记录最多 20 条，只保存计数、内部 ID、耗时与反馈，不保存需求原文或用例正文。
- 验证：`npm run typecheck`、`npm run build`（含产物扫描）通过；前端单测 457/457；全站浏览器回归 573/573，其中 `pilot.spec.ts` 4/4；lint 0 error / 60 条存量 warning，本轮试点文件 0 warning。无后端或迁移改动；未访问生产/真实模型/真实 GitHub 网络，未执行真实用户试点；未提交、推送或部署。

## V3.04 受控试点需求名称（2026-12-18）

- `frontend/src/components/pilot/PilotSourcePicker.vue`、`utils/pilot.ts`：粘贴/上传来源增加可编辑需求名称；留空取正文第一个 Markdown 一级标题，没有标题则取上传文件名或安全兜底。名称贯穿草稿、需求基线、Excel 导出和本地报告，解决五个并发试点窗口产生同名草稿的问题。
- `frontend/src/views/Pilot.vue`：目标条数文案改为“目标上限”，明确模型实际返回可少于目标。
- 验证：`npm run typecheck`、`npm run build`（含产物扫描）、前端单测 458/458 通过；`pilot.spec.ts` 5/5 通过，新增名称贯穿草稿与导出场景。全站浏览器回归由 PR CI 复跑；无后端、REST/WS 或迁移改动。

## V3.05 受控试点异步恢复修复（2026-12-18）

- `frontend/src/components/pilot/PilotSourcePicker.vue`：解析请求改用局部 controller 身份核对，旧请求取消后不得污染新请求 loading/error；上传增加令牌，切换模式、输入正文或清空后迟到上传不得回写。
- `frontend/src/views/Pilot.vue`：超时查询到原作业仍为 queued/running 时建立新 controller 恢复轮询；保存、回执恢复与基线监测按 runToken 隔离，切来源后的迟到响应不回写当前运行。
- 基线确认成功后立即记录已确认版本，绑定/关联/覆盖率查询失败时显示错误并允许重试，重试复用原基线，不再重复创建。
- `frontend/tests/e2e/pilotResilience.spec.ts`：4 条回归覆盖来源竞态、保存迟到响应、基线半成功重试与超时后恢复轮询。
- 角色规则澄清：R-BIZ-05 明确 User 可读取团队用例集；此前“跨成员读取”不是代码缺陷，本次不改权限与后端读取范围。真人试点若需个人隔离，须单独修订产品规则。
- 验证：`npm run typecheck`、`npm run build`、前端单测 458/458、试点与恢复 Playwright 9/9 通过；全站浏览器回归由 PR CI 复跑。无接口、权限或迁移改动。

## V3.06 线上 QA 发现修复（2026-12-19）

- **试点反馈服务端化**：`backend/shared/models.py` 与迁移 `c8f4a7e2b901` 新增 `pilot_feedback` 单成员表；`routers/pilot.py` 与 `schemas/pilot.py` 提供本人读取/幂等更新、管理员聚合。审计只记录结构化评分与耗时，不复制自由文本。`frontend/src/components/pilot/PilotFeedback.vue` 改为保存账号反馈并回填，管理员可看聚合；本地只继续保留最近 20 条运行报告。
- **部署版本可观测**：Compose 向 API 注入 `DEPLOY_COMMIT`；`/api/health` 的 `commit` 表示部署目标，`image_commit` 表示复用镜像的构建提交，避免把未变化服务复用旧镜像误判为版本漂移。
- **旧 WS 关闭码**：旧 `/ws/agent` 在短票和成员校验通过后，缺历史会话或误用 v2 会话时先握手再关闭 4400；不创建会话、不回放事件、不调用模型。
- **验证**：前端 typecheck、ESLint、459 项单测、build 与试点 Playwright 回归通过；后端新增 API 测试随 PR CI 运行，仍需在 Linux/PostgreSQL 环境核对迁移链与并发。

## V3.07 用例工作台候选证据与定向补漏（2026-12-19）

- `frontend/src/utils/caseEvidence.ts`：以当前已选候选实时计算真实规则编号（`FR/NFR/BR/SR`，兼容 `FR-01`、`FR 01`、`FR01`，排除 `FR-010` 误命中）与词面线索、结构/来源/重复提示，以及反向/边界/状态三类词面分支缺口；普通量词不再冒充边界证据，带状态码、字段或明确界面信号的短预期不再误报笼统。全部结果仅为确定性线索，不代表语义覆盖或入库门禁。
- `frontend/src/components/cases/CaseEvidenceReview.vue`、`CaseGenerationWizard.vue`、`styles/views/case-generation-wizard.css`：在 `/cases` 候选审核步骤展示证据摘要、逐需求缺口和候选提示；点击“补漏”只把该条需求证据与缺口关注点交给既有补生成队列，结果仅追加候选，不覆盖人工编辑、不自动保存或入库。
- 保留 `/pilot` 与 V3.06 服务端反馈持久化，不采用旧分支的独立试点下线方案；PRD 升 V1.111，API V2.109 不变；README 与 docs/README 同步说明。无后端、REST/WS、权限或迁移改动，未访问生产或真实模型。
- 验证：`npm run typecheck`、`npm run build`（含产物扫描）、前端单测 466/466 通过；ESLint 0 error / 60 条既有 warning；`casesAudit.spec.ts` 96/96 通过（含新增证据与定向补漏用例）；全站浏览器回归由 PR CI 复跑。
