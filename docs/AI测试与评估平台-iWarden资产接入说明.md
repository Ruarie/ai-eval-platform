# AI 测试与评估平台 — iWarden 资产接入说明

> 版本：V1.3 ｜ 日期：2026-12-19
> 数据来源：iWarden 项目 `kubee_web`（project id 30267）的导出与适配产物，位于本地 `data/iwarden-export-20261219/`（`data/` 已被 `.gitignore` 忽略，不随仓库提交内部语料或凭据）。

## 1. 本期结论

第一阶段只接入可自包含、可验证、与当前“需求 → 用例 → 评审”主线一致的能力：

- 新增 4 个可选择的 Agent 专家：`code-impact-analyst`（代码影响面评估）、`prd-gap-reviewer`（PRD 与交互稿差异审查）、`xmind-to-testcase`（XMind 用例转换）、`testcase-compliance-checker`（用例合规检查）。
- 新增并登记 4 个 Skill：`skill-lv7tfcwu`（变更回归测试方案）、`skill-7vb8ftm4`（PRD 与交互稿差异审查，含只读 `references/`）、`skill-6w14lym8`（XMind 转测试用例，含 3 个受控内置脚本）与 `skill-9gcyehoj`（测试用例合规性检查，含 2 个受控内置脚本），分别绑定到对应专家。
- 提供 QQbot 知识库的幂等导入工具 `tools/iwarden/import_kb.py`，只通过现有 REST API 上传与建索引。
- 其余 Agent、5 个多文件 Skill 包、MCP 连接器、Workflow 与 Forgeax 知识库保持只读目录或跳过，不进入运行时。

本期没有新增 REST/WS 路径、数据库表或迁移。`/api/admin/skills` 的既有目录响应新增四个已登记条目及 `kind` 取值 `review`、`test_plan`、`case_convert`、`case_compliance`，字段结构不变。

## 2. 已接入运行时

### 2.1 新增专家

| expert_id | 名称 | 来源 | 工具视野 | 绑定技能 |
| --- | --- | --- | --- | --- |
| `code-impact-analyst` | 代码影响面评估 | `agent-9o8nzits` | `read`、`glob`、`grep`、`bash`、`ask_user_question`、`history.read` | `skill-lv7tfcwu` |
| `prd-gap-reviewer` | PRD 与交互稿差异审查 | `skill-7vb8ftm4` 的角色化封装 | `read`、`read_image`、`glob`、`grep`、`write`、`ask_user_question`、`history.read` | `skill-7vb8ftm4` |
| `xmind-to-testcase` | XMind 用例转换 | `skill-6w14lym8` 的角色化封装 | `read`、`glob`、`grep`、`write`、`edit`、`bash`、`ask_user_question`、`history.read` | `skill-6w14lym8` |
| `testcase-compliance-checker` | 用例合规检查 | `skill-9gcyehoj` 的角色化封装 | `read`、`glob`、`grep`、`write`、`edit`、`bash`、`ask_user_question`、`history.read` | `skill-9gcyehoj` |

- 四个专家均不持有 `task.create`，不能创建或入队后台用例生成任务。
- `ExpertDef.skill_id` 显式声明主运行要注入的技能；主运行每回合读取一次完整正文与修订指纹，子专家运行不注入技能。
- `general`、`testcase-agent` 等既有专家行为保持不变：未声明 `skill_id` 时仍按“工具视野包含 `task.create` 才加载 `skill-testcase`”的既有门控执行。
- 四个专家可被 `agent.spawn` 委派；子运行仅保留 `SUBAGENT_TOOLS` 交集内的只读/工作区工具，且提示词要求注明未加载完整技能流程；子运行不注入技能参考文件或脚本。

### 2.2 新增技能

| skill_id | 名称 | kind | 版本 | 来源与适配 |
| --- | --- | --- | --- | --- |
| `skill-lv7tfcwu` | 变更回归测试方案 | `test_plan` | 1.0.0 | 由 `change-test-plan` 适配：移除 kubee/GitNexus/TAPD 等不可用依赖，改用只读 git（`bash`）与 `read`/`glob`/`grep`；保留五段式方案、分类与缺口声明。 |
| `skill-7vb8ftm4` | PRD 与交互稿差异审查 | `review` | 1.0.0 | 由 `prd-vs-interaction-gap` 适配：移除不存在的子技能与外部模板引用，改用 `read`/`read_image`/`glob`/`grep`/`write`；保留六维度双向对照与八章节报告。 |
| `skill-6w14lym8` | XMind 转测试用例 | `case_convert` | 1.0.0 | 由 `xmind-to-testcase` 适配：保留 `run.py`/`parse_xmind.py`/`xmind_to_excel.py`（仅做 ruff 机械风格修正），SKILL.md 重写为平台工作区脚本路径与八列/优先级/失败约束；脚本经既有 `bash` 在 Runner 沙箱执行。 |
| `skill-9gcyehoj` | 测试用例合规性检查 | `case_compliance` | 1.1.0 | 由 `testcase-compliance-checker` 适配：保留 `check_compliance.py`/`reorder_and_fill.py`（不收录带内部人员映射的 `add_owner.py`），`用例分类` 加入优先级同义列/重排别名；SKILL.md 重写为平台八列约定与受控脚本边界。 |

安全与运行边界：

- 四个技能均通过当前六字段头、`## 工作流` 正文与 20,000 字符上限校验；`SKILL.md` 均通过 `assert_no_secret_leak` 与 `assert_no_takeover`，不含凭据占位或接管性措辞。脚本文件不注入提示词，按内置代码审查与语法预检管理（`skill-6w14lym8` 中 `token` 为解析循环变量，不是凭据）。
- 四个技能只在对应专家的主运行回合注入；`kind` 不是 `testcase`，因此即使被错误路由到 Workflow，`W0 select_skill` 与 `W3 validate_gates` 也会以 `VALIDATION` 拒绝，不会生成确认卡或入队。
- 原始导出中命中安全校验的 `skill-c6jkh2so`（collect-tapd-requirements）、`skill-hguit6ok`（tapd-owner-batch-transfer）未导入，也未删除原始规则来规避校验。
- 管理员可在“管理端 → 协议档 → Agent 技能”查看和编辑四个 `SKILL.md`；修改下回合生效，修订指纹与审计保护沿用既有实现（`references/` 与 `scripts/` 暂不提供管理端在线编辑）。

### 2.3 QQbot 知识库导入工具

工具：`tools/iwarden/import_kb.py`（仅标准库；用法见 `tools/iwarden/README.md`）。

- **输入**：`normalized/knowledge-bases.json` 中 `corpusState=normalized_text_candidate` 的 `QQbot代码库` 两份 Markdown（由 593 个原始 chunk 去重合并，字符数 12,892 与 833,854）。
- **校验**：文档存在、位于导出目录内、UTF-8 可读、非空、不超过 20MiB，并与归一化清单及原始 RAG 清单的字符数一致。
- **执行**：默认 dry-run；`--apply` 才登录平台并调用既有 `POST /api/kb`、`POST /api/kb/{id}/documents`，由平台按既有流程异步建索引，不直接写数据库或 LightRAG 存储。
- **幂等**：`<export-dir>/kb-import-state.json` 记录文件名、SHA-256、文档 ID 与状态；重复执行不重复上传；已有同名但无状态记录的文档跳过并提示；上传/索引失败的文档标为 `needs_attention`，需先删除失败文档再重导。
- **Forgeax**：只有元数据、无可用语料，输出在 `skipped` 中，不创建空知识库。

### 2.4 技能参考文件只读运行时（第二阶段安全切片）

- **存储与同步**：`harness/skills/storage.py` 识别技能包内 `references/*.md|txt`（单文件 ≤64KiB、≤32 个文件）；启动时把内置参考补齐到运行时技能目录，原子写入且永不覆盖管理员已有文件。
- **只读访问**：`harness/skills/references.py` 只允许枚举/读取当前已登记技能的 `references/` 文本；拒绝路径越界、隐藏路径、符号链接、非 UTF-8、超限以及命中凭据/接管校验的内容。
- **动态工具 `skill.read`**：主运行绑定技能确实带参考文件时，`agent/skill_tools.py` 为该回合注册只读原生工具并加入本轮白名单；省略 `path` 列出可用文件，提供 `path` 时分页返回正文（默认 2000、上限 4000 字符，`next_offset` 续读）。该工具不进入静态 `ALLOWED_TOOLS`、专家声明或 MCP 目录，子专家不注册；权限档 tier1/tier2/tier3 均为只读自动放行。
- **已接回模板**：`skill-7vb8ftm4` 新增 `references/gap-report-template.md`（4,535 字符），工作流与 `prd-gap-reviewer` 提示词说明可通过 `skill.read` 读取；模板只提供章节骨架，不替代材料证据。
- **仍不支持**：未经审查的第三方脚本包解包/执行、脚本依赖安装、在沙箱内挂载技能目录。经审查的内置脚本仅支持 `skill-6w14lym8`（3 个）与 `skill-9gcyehoj`（2 个）的 `.py` 文件，按 2.5/2.6 的受控方式同步执行；其余 5 个多文件技能继续只读目录。

### 2.5 受控脚本与 XMind 转用例（第二阶段切片）

- **技能脚本存储**：`storage.py` 仅同步 `scripts/*.py`（≤8 个、单文件 ≤128KiB、UTF-8、`compile` 语法预检、拒绝符号链接/越界路径）；启动时以发布版本原子覆盖运行时陈旧副本。与 `references/` 不同，脚本属于可执行内置代码，不保留旧副本。
- **会话工作区同步**：`harness/skills/scripts.py` 的 `materialize_skill_scripts` 只写入当前主运行会话工作区 `.aieval/skills/<skill_id>/scripts/`，逐级拒绝符号链接；同名脚本原子覆盖为平台版本。`loop_wiring` 仅在主运行、绑定技能且确有脚本时经 `require_visible_session` + `resolve_session_sandbox` 同步，并在技能段追加 `【技能脚本副本】` 真实路径提示；子专家与无脚本技能不触发，不触碰数据库/磁盘。
- **执行边界**：API 进程从不直接运行脚本；模型只能通过既有 `bash` 工具执行 `python3 .aieval/skills/skill-6w14lym8/scripts/run.py ...`，继续受会话权限档审批与 Runner `unshare` 沙箱（断网/路径/资源限制）约束。不新增原生工具或权限类型。
- **依赖**：`backend/runner/Dockerfile` 固定安装 `openpyxl==3.1.5`（与 API 同版本）供脚本写出 Excel；不安装 Pillow，缺省仍嵌入图片但不保证压缩。脚本仅使用标准库 + `openpyxl`，测试锁定不含网络、子进程、动态执行原语。
- **已验证流程**：测试以真实子进程运行同步后的 `run.py`，把合成 `.xmind` 转为 `.xlsx`，并用 `openpyxl` 校验八列表头、用例描述、前提/步骤/预期与优先级输出。Windows 本地测试按脚本文档设置 `PYTHONIOENCODING=utf-8`，Linux Runner 默认 UTF-8。
- **安全边界**：`.aieval/skills/` 是平台管理的隐藏工作区目录；脚本不会自动执行，需模型显式调用 `bash` 并按权限档获得授权；生成的 Excel 是工作区文件，不等于平台用例库草稿。

### 2.6 测试用例合规校验脚本（第二个受控脚本样例，V2.99）

- **收录范围**：`skill-9gcyehoj` 收录 `check_compliance.py`（只读校验并输出报告）与 `reorder_and_fill.py`（默认输出修复副本）；**不收录** `add_owner.py`（含内部人员/团队映射，且非合规校验必需）。
- **平台兼容补丁**：`check_compliance.py` 将 `用例分类` 加入 `优先级` 同义列；`reorder_and_fill.py` 将 `用例分类 → 优先级` 加入旧列名重命名。平台八列工作簿（`模块/子模块/测试点描述/用例描述/前提条件/操作步骤/预期结果/用例分类`）可直接通过校验；修复副本输出 `模块/子模块/功能点/测试点/前提条件/测试步骤/预期结果/优先级`，平台 Excel 导入同时接受新旧列名。
- **规则与输出**：校验当前团队命名模板（N1 `【app】/【web】`、N2 `【kubee】/【造化】`、N3 模块关键字）、八列表头顺序与同义词、`HX/FHX/BJ/YC/BL/ZD` 值域；支持单文件/目录批量、`--strict`、`--brand-filter`，按 `--output` 后缀输出 Markdown 或 Excel 报告。`reorder_and_fill.py` 默认生成副本，`--inplace` 仅在用户明确要求时使用；无法推断的前提/步骤/预期保持为空。
- **执行边界**：沿用 `.aieval/skills/skill-9gcyehoj/scripts/` 同步与 `bash`/Runner 沙箱/权限档审批；API 不直接执行脚本，子专家不同步，不新增工具或权限类型。脚本仅做 ruff 机械风格修复与别名补丁，测试锁定不含网络/子进程/动态执行原语。

## 3. 只读目录 / 暂不启用

以下资源保留在本地归一化导出中，供后续阶段使用；当前没有对应运行时、表结构或凭据，不进入 Agent 工具目录。

### 3.1 MCP 连接器模板（6 个）

`kubee@testcase-delivery`、`kubee@lightrag`、`iwardenSkill上传Mcp`、`基于缺陷的用例增强服务-V1.0`、`基于缺陷的用例增强服务`、`前台性能知识库`。

- 含 Authorization 的条目在导出时已替换为占位符，仓库中不保存真实凭据。
- 当前 `external_mcp_enabled=False`，MCP 中心只读，仅受控内部 MCP 与媒体 MCP 可接入；导入模板不自动出网、不注册工具。

### 3.2 Workflow（4 条 / 24 个版本 / 16 个节点定义）

`智能用例管线`、`XTR & XUI 自动化用例跑测 - Kubee`、`需求审核和用例生成`、`用例生成评审全流程`。

- 当前 Workflow 是固定用例任务 DAG，没有通用 Workflow 表、画布或任意 DAG 执行器；导入定义只作只读结构参考，不能启动运行。

### 3.3 其余 Agent 与 Skill

- 原始导出 10 个 Agent：本期启用 4 个（`code-impact-analyst`、`prd-gap-reviewer`、`xmind-to-testcase`、`testcase-compliance-checker`）；其余 6 个保留为目录，其中 `agent-73stdbpg_pz`（光子适配助手）命中当前敏感词校验、`agent-9owbwd6b`（分支diff分析专家）命中接管性措辞校验；`XUC3智能用例生成`、`XTR用例管家` 等依赖大量缺失 Skill、MCP 或知识库；`场景法agent` 依赖不可用的知识库/代码图工具，待后续适配。
- 原始导出 9 个 Skill：本期导入 4 个（2 个 prompt-only + XMind 与合规校验两个受控脚本技能）；其余 5 个为多文件包或命中安全校验，尚未适配与启用，保留为目录。
- `Forgeax_code代码库` 仅保留元数据，不创建伪知识库。

## 4. 验证与验收

已新增回归：

- `backend/api/tests/test_agent_experts.py`：新专家投影、绑定技能存在、工具视野不获得 `task.create`、提示词安全校验。
- `backend/api/tests/test_harness_skills.py`：技能目录与 kind、两个适配技能的自包含约束、初始化目录不被停用文件污染。
- `backend/api/tests/test_loop_wiring.py`：主运行按专家绑定注入技能、子运行不注入、`ADVISORY_SKILL_PREFIX` 的 token 归因。
- `backend/api/tests/test_hybrid_h2_workflow.py`：非 `testcase` 技能在 W0/W3 被拒绝，不能入队。
- `backend/api/tests/test_iwarden_import.py`：归一化校验、路径越界、字符数不一致、UTF-16 清单口径、幂等、已有未跟踪文档跳过、失败收敛，以及本地回环 HTTP 下的 Cookie 登录与 multipart 上传。
- `backend/api/tests/test_skill_references.py`：内置参考清单、12 类越界/隐藏/缺失路径拒绝、运行时自定义参考不被覆盖、敏感词拒绝、符号链接拒绝（Linux）、`skill.read` 列表/分页/上下文校验/权限档自动放行。
- `backend/api/tests/test_loop_wiring.py`：仅绑定带参考文件的技能主运行注册 `skill.read`、子专家不注册、经真实 Bridge/调度器执行 `platform_skill_read` 并返回分页。
- `backend/api/tests/test_skill_scripts.py`：XMind 脚本清单/路径拒绝、同步到工作区与陈旧副本覆盖、缺失工作区拒绝、Linux 符号链接逃逸拒绝、真实子进程执行 `run.py` 端到端转换并用 `openpyxl` 校验输出。
- `backend/api/tests/test_skill_scripts.py`（新增）：合规脚本清单/路径拒绝与真实子进程端到端：平台八列工作簿 → `check_compliance.py` 得“完全合规”且 `| 优先级 | ✅ | 用例分类 |` → `reorder_and_fill.py` 输出规范八列副本并保留值。
- `backend/api/tests/test_loop_wiring.py`：`xmind-to-testcase` 与 `testcase-compliance-checker` 主运行脚本落盘与 `【技能脚本副本】` 路径提示、子专家不同步。
- `test_harness_skills.py`：锁定 XMind 内置脚本禁用的网络/子进程/动态执行原语与 Runner `openpyxl==3.1.5` 同步；技能目录/类型断言更新为 4 个技能。
- 前端 `frontend/tests/skillLabels.test.mjs`、`frontend/tests/adminMock.test.mjs` 与 `agentSkills.spec.ts` 同步四个技能、五个可选专家与目录文案。

验收标准：

1. Agent 页“本轮专家”选择器出现新增四个专家；选择后系统段注入对应技能正文与修订指纹，不出现 `task.create`；`xmind-to-testcase` 同步 3 个脚本到 `.aieval/skills/skill-6w14lym8/scripts/`，`testcase-compliance-checker` 同步 2 个脚本到 `.aieval/skills/skill-9gcyehoj/scripts/` 并给出真实路径。
2. 管理端技能目录展示 5 个技能（`testcase` / `review` / `test_plan` / `case_convert` / `case_compliance`），均可预览与编辑 `SKILL.md`，保存遵循修订指纹。
3. 对 `QQbot代码库` 运行 dry-run 显示 2 份文档与 SHA-256；对运行中的平台执行 `--apply` 后文档进入索引流程，重复执行不再上传。
4. `prd-gap-reviewer` 可通过 `skill.read` 分页读取模板；`xmind-to-testcase` 产出标准八列 Excel；`testcase-compliance-checker` 能校验平台八列工作簿并生成修复副本；子专家不注册 `skill.read`、不同步脚本。
5. MCP、Workflow、其余多文件 Skill 与 Forgeax 不产生运行时入口、不出网、不创建空库。

本机验证结果：使用临时 Python 3.12 虚拟环境（不写入仓库）执行，`ruff check . ../shared` 通过；定向后端回归 321 passed / 3 skipped / 1 deselected（含 XMind 与合规校验真实子进程端到端、`skill.read` 调度器路径；3 skipped 为 Linux 文件锁、参考目录符号链接、工作区符号链接逃逸用例，1 deselected 为 Windows 缺 `os.O_DIRECTORY`）；完整 API 套件复跑 3479 passed / 139 skipped / 15 failed，15 项均为 Windows 既有 `O_DIRECTORY`/符号链接权限限制。真实导出 `--export-dir data/iwarden-export-20261219` dry-run 成功（2 份文档，清单字符数按 JavaScript UTF-16 码元口径为 12892/833854）。前端单测 450/450、typecheck、lint `--quiet`、build 与产物扫描通过；本轮未改管理端页面组件，未复跑浏览器专项（上一轮 `agentSkills` 4/4、`adminProfilesSkills` 9/9）。

未在本机执行：面向运行中平台的 `--apply` 实际导入（本机无可用 Docker/后端实例与管理员凭据）、真实模型试跑四个新专家、含 `openpyxl` 的 Runner 镜像构建与容器内 `bash` 执行联调。这些需要在隔离/预发/CI 环境完成。

## 5. 后续阶段（未开始）

1. 通用 Agent 注册表：静态 `EXPERTS` 之外支持导入卡片、依赖缺失状态与受控启用，模型统一映射到现有协议档。
2. 多文件 Skill 包运行器：`references/` 只读读取（V2.97）与内置 `scripts/*.py` 受控同步执行（V2.98 XMind、V2.99 合规校验）已落地；剩余 5 个技能包的适配、第三方脚本包信任/依赖边界与 Runner 实际镜像验证。
3. 提示词敏感词策略重构：区分真实密钥格式与业务名词（登录、口令、会话等），需单独安全评审。
4. MCP Connector Registry：连接器表、权限、加密凭据、URL allowlist/SSRF 防护、工具发现与熔断。
5. 通用 Workflow Runtime：先拆 Workflow/WorkflowVersion/WorkflowRun 与节点类型，再考虑只读查看与受控发布。
