# AI 测试与评估平台 — 用例生成质量修复验证报告

> 版本：V1.0
> 审查日期：2026-12-02
> 验证代码：`fix/casegen-quality`，基线 `fcf8236` 之后的四项修复（提交前验收）。
> 对应契约：API V2.78、PRD V1.73、Agent 开发文档 V1.7.18、AGENTS V2.59。
> 状态：四项修复、隔离测试和真实模型复验完成。本报告记录提交前验收，实际发布状态以 GitHub 部署流水线及线上运行版本为准。

## 1. 结论

思考参数已接到实际 HTTP 请求，误去重已收敛为完全相同业务字段去重，需求文档统一安全解析，确认入库新增正文、策略、评审修订和完整评审条数门禁。

同一份 887 字需求、目标 30 条的真实 hy4 复验，修复后 3 批全部成功，30 条原始结果全部保留。12 个 FR 编号均出现、9 个 P0 编号无缺口，但 AI 评审为 **78 分 / needs_fix**，仍存在时序、边界和状态恢复缺口。该实际样本的隔离 ORM 回归已确认入库被拒绝、状态仍为草稿、30 条不丢失。生成成功不等于质量通过，编号覆盖不等于分支完整。

AI 评审沿用可选规则，不新增“所有草稿必须 AI 评审”的产品要求；一旦存在评审，失败、过期或未评审全部实际用例均不可确认。结构校验和模型评分不能证明全部业务语义正确，正式用例仍需人工复核需求、预期、风险和覆盖。

## 2. 四项修复及边界

### 2.1 思考参数接线

- API、Agent 与 Worker 复用共享模板映射；后台调用固化模板及探测快照，严格检查探测状态、模板 ID/版本和已验证档位。
- 后台结构化用例输出优先已验证 `off`；无法关闭时选择最低已验证档位，为正文保留更高输出预算。没有模板的三字段模型保留原协议行为，不新增按模型名猜测关闭参数的逻辑。
- 最终 JSON 按 Chat 的 `reasoning_effort`、Responses 的 `reasoning.effort`、Messages 及 Google 对应方言投影，不发送内部标记，不保留模板不兼容的 temperature。
- 不自动换模型，不修改用户对话的默认思考档位，个人模型不借用平台或其他模型凭据。
- 真正捕获 SDK 最终 HTTP JSON 的回归覆盖参数接线；真实联调只验证本次 hy4 配置，不代表所有供应商均已联通。

### 2.2 误去重与软配额

- 只删除全部业务字段完全相同的条目；名称与业务扩展列参与比较，忽略服务端保留身份/状态字段。
- 不归一大小写或内部空白，不因名称相似、同一 FR、步骤措辞接近而删除角色/输入/状态/预期不同的业务分支。
- 总数未超用户上限时不因单策略超过软配额删用例；超总数才按策略偏好选择并补满可用条数。
- 自检使用实际策略和目标规模，小规模不提出无法满足的六策略要求。
- 两份脱敏真实样本纳入固定回归，分别验证旧原始 30 条不误删和新样本的入库拒绝。

### 2.3 文档解析与 Agent 长文读取

- API、Worker、Agent 附件共用 `shared.document_text`，按上传原始名称/类型识别格式，不依赖 UUID 存储名。
- 严格 UTF-8 文本；DOCX 提取段落和需求表格行；Excel 读取全部工作表及第 80 行之后的正文，不信任伪造工作表尺寸；PDF 仅支持文字层，依赖固定为 `pypdf==7.2.0`。
- 需求解析硬上限：输入及 ZIP 展开各 32 MiB、ZIP 2000 条目、正文 100 万字符、Excel 累计 10 万行/1024 列、PDF 500 页。拒绝 Office DTD/ENTITY，PDF 限制解压和解析工作量、禁用外部解码命令；不执行宏。
- 损坏、加密、无文字扫描件、无效编码、二进制文本或超限文件明确失败，不回显内部路径或解析器原始异常。没有新增 OCR，旧 DOC/XLS 不被当作成功解析。
- Agent 将 Office/PDF 正文发布为独立 txt 副本，通过目录 FD/O_NOFOLLOW 和原子非覆盖发布隔离上传原件；真实 `read_file_safe` 回归可读取长 DOCX 后半段，并覆盖并发发布、符号链接及失败清理。
- 前端 DOCX/PDF 的选择范围与实际上传校验已一致，界面明确告知扫描件不支持 OCR。
- **后台生成仍只用前 20000 字符**，并返回/展示截断信号；Agent 能分段读取长文不代表后台生成已消除此上限。

### 2.4 入库质量门禁

- 服务端读取真实 CaseItem 行，不信任 `generated_count` 或前端 `pending_complete`；空集、空名称、空步骤、空预期和显式待澄清占位均拒绝确认，允许先存草稿。
- 已知任务策略时重新计算可达缺项和反向/边界占比；无配比的手工用例不强套默认六策略。
- 已有 AI 评审必须是当前整数 `revision`、`verdict=pass`、有效 80–100 分，且显式整数 `case_count` 等于当前全部实际用例数；布尔值、字符串、缺失条数或部分评审不能充当完整评审。
- 保存、导入、改列保留旧评审并使其过期；存在历史时清空 `checks` 也不能绕过。P0 编号豁免不绕过正文或 AI 评审门禁。
- 异步评审入队和完成时均复核 revision；期间编辑以 `CONCURRENCY` 拒绝旧结果，不写入新版本评审及历史。
- 评审输入包含功能点/前置/步骤/预期，分别保留至 1000/2000/4000/4000 字符，超限明确标注；默认需求复用任务配置里的来源，不读取不存在的 `Task.file_id`。
- 页面分别展示结构检查和 AI 评审，不把“结构无提示”冒充“AI 评审通过”；保存修改后需再次确认。

## 3. 真实模型对比

使用同一份 887 字、3 个模块、12 个 FR（9 个 P0）的需求，目标 30 条。新代码只读挂入独立容器，服务器环境配置只读使用，数据库事务只读；没有创建生产会话、任务或用例。未强制传入诊断关闭参数，未修改服务器 `.env`。

| 路径 | 原始 / 保留 | 去重删除 | 生成耗时 | 生成总 Token | AI 评审 |
| --- | --- | --- | --- | --- | --- |
| 旧正式路径 | 0 / 0 | 0 | 157.69 秒 | 80200 | 无可评审用例 |
| 旧代码人工强制 off 的诊断路径 | 30 / 13 | 17 | 14.63 秒 | 8270 | 65 分 / needs_fix |
| 新代码正式接线，无诊断覆盖 | 30 / 30 | 0 | 10.04 秒 | 7913 | 78 分 / needs_fix |

第二行只是定位原因的诊断，不是旧生产路径已支持正确接线。上述耗时和 Token 是单次样本事实，不是稳定性、吞吐或质量提升的统计承诺。

新正式路径实际发送模型 `hy4`，模板 `newapi-chat-effort-v1`，已验证 off/low/medium/high/max，未切换所选协议档；三批最终 HTTP 请求均为 `reasoning_effort=none`、输出预算 8192，正常终态、无输出截断、无思考正文。生成策略分布为正向 7、反向 8、边界 6、状态迁移 3、等价类 3、场景 3，反向与边界合计 46.67%，结构检查无错误。

评审耗时 21.35 秒、6529 Token；四维分数为覆盖 76、可执行性 82、去重 80、策略分布 74，总分 78。指出验证码到期、锁定恢复、超过 7 天登录到期、标题长度边界等缺口；部分预期信号也需对照原需求人工复核。未调低入库阈值、未反复调整提示词刷分、未把此结果改称通过。

证据目录为 `/data/tmp/ai-eval-agent-verify.shCQod/`：`normal.jsonl`、`diagnostic-normal.jsonl`、`fixed-normal.jsonl` 留存脱敏探针结果；两份仓库 golden fixture 留存业务数据及评审结果，不含凭据。真实样本拒绝入库属于隔离 ORM 回归，不冒充生产确认请求。

## 4. 已完成门禁

| 验证 | 实际结果 |
| --- | --- |
| API 全量 pytest | 2758 passed / 99 skipped |
| Worker 全量 pytest | 89 passed / 1 skipped |
| API/shared、Worker/shared ruff | 通过 |
| 前端 typecheck / build | 通过 |
| 前端 lint | 0 error / 65 warning |
| 前端单测 | 187 / 187 |
| `CI=1 npm run test:e2e` 全量 | 184 / 184 |
| 用例页定向 E2E | 49 / 49，已包含在全量结果内 |
| 最新 API 定向回归 | 208 passed，已包含在全量结果内 |
| 隔离浏览器检查 | 78 分失败提示、DOCX/PDF accept、OCR 提示均正常 |
| `git diff --check` | 通过 |

后端在既有隔离测试容器、仓库挂载代码下执行，未停止生产容器。真实模型探针未落生产业务数据；浏览器通过本地 Vite 与隔离响应验证，不使用生产登录、队列或业务写入。浏览器会话和本轮临时 Vite 服务已关闭，测试容器保留。

跳过项包含依赖外部环境的测试；不能将上述结果宣称为真实 PostgreSQL 并发、生产登录队列、所有供应商或端到端生产部署验收。此次不新增数据库列、迁移或 REST/WS 路径。

参数检查参考 `openai-docs` 技能提供的 SDK/协议检查方法，官方网页访问受到 403 限制，未声称联网核对成功；最终请求由真实 SDK 加 MockTransport 捕获，并另用 hy4 做真实联调。页面检查按 `agent-browser` 技能使用独立会话完成。

## 5. 修改代码文件与作用清单

- `backend/shared/reasoning_templates.py`、`model_provider.py` 及 API `llm/providers/reasoning_templates.py`、`catalog.py`、`profile_reasoning.py`：共享模板/供应商识别、验证修订和 API 兼容桥接。
- API `adapters.py`、`adapters_clients.py`、`responses_adapter.py`、`llm_client.py` 及 Worker `protocol.py`、`testcase.py`、`case_ai.py`：后台模板快照、凭据隔离、正文预算和真实请求参数。
- `backend/shared/document_text.py`、API `agent/attachments.py`、API/Worker `requirements.txt`：安全文档正文、PDF 依赖、沙箱派生正文和原件隔离。
- `backend/shared/casegen.py`、`case_preview.py`、API `routers/cases.py`、Worker `case_ai.py`：精确业务去重、软配额、策略/正文/评审条数门禁、来源修复和修订竞态。
- `frontend/src/views/Cases.vue`、`api/types.ts`、`api/http.ts`：来源格式、OCR 边界、质量状态和 Mock 修订。
- API `test_background_reasoning.py`、`test_document_text.py`、`test_casegen.py`、`test_cases_audit.py`，Worker `test_background_reasoning.py`、`test_case_ai_quality.py`、`test_testcase.py`、`conftest.py`，`frontend/tests/e2e/casesAudit.spec.ts`：最终 JSON、文档解析/安全/长文 read、去重、确认及并发回归。
- `backend/api/tests/fixtures/casegen_branch_golden.json`、`casegen_repaired_golden.json`：真实分支保留和 78 分样本拒绝确认的固定证据。
- `AGENTS.md`、API/PRD/Agent 开发文档及本报告：同步契约、产品边界、验证事实和未上线状态。
