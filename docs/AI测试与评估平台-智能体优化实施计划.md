# AI 测试与评估平台 — 智能体优化实施计划

> 版本：V1.1 ｜ 日期：2026-12-08 ｜ 状态：基础闭环实现，隔离验证已记录；完整阶段验收未完成
> 设计：[智能体优化方案](AI测试与评估平台-智能体优化方案.md)；本轮实现 I0、I1 的基础闭环，完整阶段验收尚未完成。I2、I3 依赖真实脱敏试点结果。

**目标**：接通任务卡到真实用例草稿或生成记录，向用户显示 Agent 任务的真实分批与裁剪范围，并复用已有人工确认和补生成入口。

**边界**：沿用 Task 和 CaseSet 权限、状态与入库门禁；先修订 PRD/API 文档，再扩展可选响应字段；不得将原文、来源标题、密钥或错误原文写入新范围摘要；历史记录显示未知。独立 worktree 基于最新 `origin/main`，不访问生产或真实模型。

## 任务一：任务卡和确认卡

文件：`frontend/src/agent/loop/taskPresentation.ts`、`frontend/src/components/agent/loop/TaskRunCard.vue`、`ToolInteraction.vue`、`frontend/tests/agentLoop.test.mjs` 及相关 E2E。

- [x] 先增加失败测试：关联的 Worker 事实有集合 ID 则指向 `/cases?set_id=…`；待确认时使用可信任务 ID 交由用例页解析，其余指向生成记录；恶意、缺失或参数预览里的 ID 不生成导航。查询参数通过路由对象编码。
- [x] 运行 `node --loader ./tests/typescript-loader.mjs --test tests/agentLoop.test.mjs`，确认新增断言因功能缺失失败；按结果实现并再次运行。
- [x] 确认卡以现有规格显示来源类型、数量和策略；对未知来源和处理范围明确标未知，不能把待确认规格当作已处理事实。浏览器回归覆盖任务链接及既有用例页任务深链解析。

## 任务二：范围摘要和用例草稿

文件：`backend/shared/case_preview.py`、`backend/worker/app/testcase.py`、`backend/api/app/{schemas/cases.py,routers/cases.py}`、`frontend/src/{api/types.ts,views/Cases.vue,components/cases/}`、对应测试。

- [x] 更新 PRD、API，定义 `CaseSetDetailOut.agent_generation_scope` 可选，结构为 `source_truncated: bool` 和 `batches: [{status, candidate_count}]`；状态只接受 `completed/partial/failed/not_run`，候选数表示分批整理前数量；没有事实即 `null`，不输出正文及标题。
- [x] Worker 测试先断言部分失败和模型输出截断下的持久结果，再实现按现有 `_generation_scope` 状态口径构造安全摘要；确认取消或租约丢失不会写入新结果。
- [x] API 测试先断言详情从关联任务投影白名单字段、校验集合归属，旧记录或不合法数据为 `null`，以及其他接口不受影响；再实现。
- [x] Web 测试先验证完成、部分和来源裁剪提示及历史未知；再显示摘要并指向既有需求覆盖及补生成入口，不猜测未读内容。补生成必须沿用现有保存/请求代数保护。

## 任务三：联调与验证

- [x] 执行 Worker 和 API 对应回归、前端单测、typecheck/build、浏览器回归、ruff 与 `git diff --check`；Windows API 全量的失败已与同环境基线比较，仍需 Linux CI 验证。
- [x] 更新 PRD、API、Agent 开发文档、设计规范与 `AGENTS.md` 的版本和变更清单，说明实际验证与未运行的真实试点。
- [x] 核对本轮 diff 与现有权限、旧数据、断线和取消保护；不提交、不推送、不部署。真实试点和原方案完整阶段验收仍待后续完成。

验证结果：Worker 全量 100 passed/1 skipped，API 相关专项 44 passed；前端单测 259/259、浏览器回归 465/465、typecheck/build 通过，lint 0 error、64 条存量 warning；API/shared 与 Worker/shared Ruff、离线评测工具 17/17 及合成演练通过。Windows Python 3.14 API 全量 2916 passed/102 skipped/65 failed；同环境基线 2914 passed/102 skipped/65 failed，按测试名和参数数量比较无新增失败。附件测试已复现平台缺少 `os.O_DIRECTORY`，不能据此声称所有失败原因相同；Linux CI 全量仍待验证。

### 修改文件与作用清单（V1.0）

- `docs/AI测试与评估平台-智能体优化实施计划.md`：记录本轮范围、测试步骤和验证边界。

### 修改文件与作用清单（V1.1）

- 任务卡及确认卡、Worker/API 摘要、用例草稿补生成和相应测试已落在独立工作区。
- 真实脱敏试点、收益评估及依赖试点证据的 I2/I3 均未执行；测试不代表模型质量或上线。

### 与原方案的差距

- 当前摘要只有来源裁剪标志、批次状态与整理前候选数，没有来源版本、授权引用、原文位置或逐条候选的来源证据，不能定位具体未处理分支。用户需自行核对原文，必要时手动提供片段补生成。
- I0 的真实脱敏样本配对、人工复核和收益测量尚未执行；I1 的来源可回查、逐条来源线索及原方案中各项完整验收仍需后续完成。
- I2 的优化方向需先由试点定位主要损失，I3 需试点通过后推进；本轮未实施，不能用隔离测试代替真实样本结论。
