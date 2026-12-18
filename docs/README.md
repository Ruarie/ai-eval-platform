# 文档索引

> 版本：V1.10 ｜ 审查日期：2026-12-18
> 本索引覆盖 `docs/` 下的全部文档（含本索引；数量以 `ls docs/*.md | wc -l` 为准，不在索引里硬编码）。**权威优先级**：根目录 `AGENTS.md`（实现状态地图）> 本目录核心契约 > 其他设计稿。
> 含历史实现引用（`agent/react.py`、`plan_solve.py`、`reflect.py`、`clarify.py` 等已删除模块）的文档已在文首加维护标注，请以标注为准。
> 引用路径失效检查：`python tools/check-doc-links.py`（报告模式）；严格模式尚未接入 CI。

## 核心契约（权威）

| 文档 | 说明 |
| --- | --- |
| [API.md](./AI测试与评估平台-API.md) | 前后端接口契约 V2.108，含角色可见范围、草稿生命周期、评审通知与导入恢复 |
| [PRD.md](./AI测试与评估平台-PRD.md) | 产品需求（功能唯一权威）V1.106 编排修订 r1，含三端角色矩阵与回归验收条件 |
| [三端角色需求文档](./AI测试与评估平台-三端角色需求文档.md) | V0.3：Admin / Owner / User 需求、权限矩阵、迁移与验收；实施状态见文首 |
| [Agent 开发文档](./AI测试与评估平台-Agent开发文档.md) | Agent 运行时说明书（AgentLoop 单入口） |
| [设计规范](./AI测试与评估平台-设计规范.md) | V1.41 错误码文案、确认卡字段名、调度中心规范、评审与导入提示 |
| [数据库设计](./AI测试与评估平台-数据库设计.md) | 表结构与迁移约定 |
| [内部 MCP 与工具契约设计规范](./AI测试与评估平台-内部MCP与工具契约设计规范.md) | 工具契约与命名规范 |

## 产品评审与历史归档

- [PRD 评审与重构建议](./AI测试与评估平台-PRD评审与重构建议.md)：对 V1.103 的问题诊断、用户故事、验收、重构结构和待决策问题。
- [PRD V1.103 归档原文](./archive/AI测试与评估平台-PRD-V1.103-归档原文.md)：仅保留追加式历史全文用于追溯，不再作为现行规范直接执行。

## Harness 层设计

| 文档 | 说明 |
| --- | --- |
| [六层架构](./AI测试与评估平台-Harness-六层架构.md) | 总览与分层职责 |
| [跨层契约层](./AI测试与评估平台-Harness-跨层契约层.md) / [跨层安全](./AI测试与评估平台-Harness-跨层安全.md) | 跨层约束 |
| [记忆层](./AI测试与评估平台-Harness-记忆层.md) / [上下文工程层](./AI测试与评估平台-Harness-上下文工程层.md) / [提示词工程层](./AI测试与评估平台-Harness-提示词工程层.md) | 数据与提示词 |
| [编排层](./AI测试与评估平台-Harness-编排层.md) / [执行层](./AI测试与评估平台-Harness-执行层.md) / [反馈层](./AI测试与评估平台-Harness-反馈层.md) | 编排与执行 |
| [技能体系](./AI测试与评估平台-Harness-技能体系.md) / [运行时基础设施](./AI测试与评估平台-Harness-运行时基础设施.md) / [协议探针](./AI测试与评估平台-Harness-协议探针.md) | 支撑能力 |
| [Harness 需求文档](./AI测试与评估平台-Harness需求文档.md) | 需求基线；V1.6.0（2026-12-13 状态回写） |

## 沙箱与工作区（现行方案）

- [工作区与沙箱设计方案](./AI测试与评估平台-工作区与沙箱设计方案.md)
- [沙箱方案-G2G3 实施评估与 PoC 结论](./AI测试与评估平台-沙箱方案-G2G3实施评估与PoC结论.md)
- [沙箱执行方案重设计](./AI测试与评估平台-沙箱执行方案重设计.md)（含废弃稿标注）
- [工作区与沙箱方案-团队评审记录](./AI测试与评估平台-工作区与沙箱方案-团队评审记录.md)
- [Agent 原生工具装配方案](./AI测试与评估平台-Agent原生工具装配方案.md) / [P1 冒烟清单](./AI测试与评估平台-原生工具装配-P1冒烟清单.md)

## 实施与联调记录

- [AgentLoop 后端实施记录](./AI测试与评估平台-AgentLoop后端实施记录.md) / [AgentLoop 后端架构设计](./AI测试与评估平台-AgentLoop后端架构设计.md) / [AgentLoop 前端重写与联调计划](./AI测试与评估平台-AgentLoop前端重写与联调计划.md)
- [H5 持久化 HITL 收尾演练](./AI测试与评估平台-H5持久化HITL收尾演练.md)
- [混合引擎 H0H3 预发 Smoke 清单](./AI测试与评估平台-混合引擎H0H3预发Smoke清单.md)
- [智能体优化方案](./AI测试与评估平台-智能体优化方案.md)：V0.2，基础闭环设计；实施状态以实施计划与最新契约为准
- [智能体优化实施计划](./AI测试与评估平台-智能体优化实施计划.md)：V1.1（2026-12-08），I0/I1 基础闭环已实现，完整阶段验收未完成

## 验证与审查记录

> 记录某次改造的验证范围与结论，不构成新的契约；发布状态以主干 CI、Deploy 与线上版本核验为准。

- [项目审查与修复记录](./AI测试与评估平台-项目审查与修复记录.md)：V1.2，全模块审查与修复清单
- [项目优化验证报告](./AI测试与评估平台-项目优化验证报告.md)：V1.1（2026-12-04）
- [用例生成审查修复记录](./AI测试与评估平台-用例生成审查修复记录.md)：V1.0（2026-09-26）
- [用例生成质量修复验证报告](./AI测试与评估平台-用例生成质量修复验证报告.md)：V1.0（2026-12-02），对应 API V2.78 / PRD V1.73
- [双模型对比验证报告](./AI测试与评估平台-双模型对比验证报告.md)：V1.1（2026-12-04）
- [知识库优化验证报告](./AI测试与评估平台-知识库优化验证报告.md)：V1.0（2026-12-04）
- [审计日志整理验证报告](./AI测试与评估平台-审计日志整理验证报告.md)：V1.1（2026-12-04）
- [MCP 中心整改验证报告](./AI测试与评估平台-MCP中心整改验证报告.md)：V1.1（2026-12-04）

## 接入规范与设计草案

- [LightRAG 接入技术方案](./AI测试与评估平台-LightRAG接入技术方案.md)：V1.0 已实施；`lightrag-hku==1.5.7` 适配层、异步建索引与状态收敛、按知识库过滤、降级口径与已知限制。
- [模型思考模板自动继承实施方案](./AI测试与评估平台-模型思考模板自动继承实施方案.md)：V1.0 待实施；供应商与协议模板自动继承、模型级覆盖、请求快照与验收，不代表已生效接口。
- [MCP 接入与媒体生成规范](./AI测试与评估平台-MCP接入与媒体生成规范.md)：V0.3，Streamable HTTP 媒体 MCP、协议档模型配置、AgentLoop 图片/视频预览；媒体任务持久化和资产归档待实现。
- [专家 Subagent 与多 Agent 协作技术方案](./AI测试与评估平台-专家Subagent与多Agent协作技术方案.md)：V0.9.1；P1 与准备阶段首批已实现，完整修订链、计划交接、真实模型试点与 P2/P3 仍待完成。
- [Agent 性能与服务器减负优化方案](./AI测试与评估平台-Agent性能与服务器减负优化方案.md)：V0.7；S1 与残留清理已完成本地检查，合入/CI/部署状态以 PR 与 Actions 为准，生产速度与资源联合验收待执行。
- [大模型基准测试方法与榜单建设方案](./AI测试与评估平台-大模型基准测试方法与榜单建设方案.md)：V0.6，**冻结**；评测能力按现行产品边界停用，在 `D-01` 裁决前不作为排期依据（方法与题库设计可复用）。

## 已删除的历史方案（Git 留档）

> 以下 19 份文档原已被本索引列为历史归档，本次从工作目录删除。链接固定到清理前的 Git 提交，仅供追溯旧决策，不作为现行实施依据。
> 尚存文档中的旧文件名、章节号和版本号可能属于历史叙述；需查阅原稿时使用以下链接。当前 Agent 实现查阅 AgentLoop 系列和 API 契约。

- **Agent 系列**：[内容块交错流式调用规划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E5%86%85%E5%AE%B9%E5%9D%97%E4%BA%A4%E9%94%99%E6%B5%81%E5%BC%8F%E8%B0%83%E7%94%A8%E8%A7%84%E5%88%92.md) / [混合范式与架构完善](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E6%B7%B7%E5%90%88%E8%8C%83%E5%BC%8F%E4%B8%8E%E6%9E%B6%E6%9E%84%E5%AE%8C%E5%96%84.md) / [框架 LangGraph 与 WebSocket 重设计](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E6%A1%86%E6%9E%B6LangGraph%E4%B8%8EWebSocket%E9%87%8D%E8%AE%BE%E8%AE%A1.md) / [消息链路兼容修复](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E6%B6%88%E6%81%AF%E9%93%BE%E8%B7%AF%E5%85%BC%E5%AE%B9%E4%BF%AE%E5%A4%8D.md) / [优化遗留项与 SDK 迁移方案](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E4%BC%98%E5%8C%96%E9%81%97%E7%95%99%E9%A1%B9%E4%B8%8ESDK%E8%BF%81%E7%A7%BB%E6%96%B9%E6%A1%88.md) / [重设计工作区](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Agent%E9%87%8D%E8%AE%BE%E8%AE%A1%E5%B7%A5%E4%BD%9C%E5%8C%BA.md)
- **Harness 系列**：[团队开发与联调规划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-Harness%E5%9B%A2%E9%98%9F%E5%BC%80%E5%8F%91%E4%B8%8E%E8%81%94%E8%B0%83%E8%A7%84%E5%88%92.md) / [dsh 借鉴与 AgentHarness 改进方案](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-dsh%E5%80%9F%E9%89%B4%E4%B8%8EAgentHarness%E6%94%B9%E8%BF%9B%E6%96%B9%E6%A1%88.md) / [dsh 借鉴与 AgentHarness 开发计划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-dsh%E5%80%9F%E9%89%B4%E4%B8%8EAgentHarness%E5%BC%80%E5%8F%91%E8%AE%A1%E5%88%92.md)
- **引擎系列**：[混合驱动引擎架构](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E6%B7%B7%E5%90%88%E9%A9%B1%E5%8A%A8%E5%BC%95%E6%93%8E%E6%9E%B6%E6%9E%84.md) / [环境审计](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E6%B7%B7%E5%90%88%E9%A9%B1%E5%8A%A8%E5%BC%95%E6%93%8E%E7%8E%AF%E5%A2%83%E5%AE%A1%E8%AE%A1.md) / [开发计划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E6%B7%B7%E5%90%88%E9%A9%B1%E5%8A%A8%E5%BC%95%E6%93%8E%E5%BC%80%E5%8F%91%E8%AE%A1%E5%88%92.md) / [模型调用层 LangGraph 重设计](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E6%A8%A1%E5%9E%8B%E8%B0%83%E7%94%A8%E5%B1%82LangGraph%E9%87%8D%E8%AE%BE%E8%AE%A1.md) / [ReAct 与 MCP 工具调用重构方案](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-ReAct%E4%B8%8EMCP%E5%B7%A5%E5%85%B7%E8%B0%83%E7%94%A8%E9%87%8D%E6%9E%84%E6%96%B9%E6%A1%88.md)
- **SessionState 系列**：[结构化任务状态机升级方案](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-SessionState%E7%BB%93%E6%9E%84%E5%8C%96%E4%BB%BB%E5%8A%A1%E7%8A%B6%E6%80%81%E6%9C%BA%E5%8D%87%E7%BA%A7%E6%96%B9%E6%A1%88.md) / [与任务看板修改文件清单](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-SessionState%E4%B8%8E%E4%BB%BB%E5%8A%A1%E7%9C%8B%E6%9D%BF%E4%BF%AE%E6%94%B9%E6%96%87%E4%BB%B6%E6%B8%85%E5%8D%95.md)
- **计划系列**：[开发计划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E5%BC%80%E5%8F%91%E8%AE%A1%E5%88%92.md) / [前端开发计划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E5%89%8D%E7%AB%AF%E5%BC%80%E5%8F%91%E8%AE%A1%E5%88%92.md) / [后端开发计划](https://github.com/Rue1218/ai-eval-platform/blob/45a7f49260c37b986d19c3b880e5d2d9cf1a1692/docs/AI%E6%B5%8B%E8%AF%95%E4%B8%8E%E8%AF%84%E4%BC%B0%E5%B9%B3%E5%8F%B0-%E5%90%8E%E7%AB%AF%E5%BC%80%E5%8F%91%E8%AE%A1%E5%88%92.md)

## 其他

- [测试数据集与黄金集采集技术方案](./AI测试与评估平台-测试数据集与黄金集采集技术方案.md)
- [上下文双圆环与容量度量技术方案](./AI测试与评估平台-上下文双圆环与容量度量技术方案.md)：**已废弃/被取代**（2026-12-13 标注），由 `LoopContextMeter` 承载，仅作历史追溯
- [协议档供应商思考适配](./AI测试与评估平台-协议档供应商思考适配.md)
- [原型图设计方案](./AI测试与评估平台-原型图设计方案.md)
- [备用自动部署方案](./AI测试与评估平台-备用自动部署方案.md)
- [代码质量报告](./AI测试与评估平台-代码质量报告.md)：V1.2/V1.3，安全与质量治理的审查基线与整改记录
- [用例质量试点手册](./AI测试与评估平台-用例质量试点手册.md)：V1.0（2026-12-07），迭代 I0 的合成复核演练与脱敏试点模板
- [需求规划与优化建议](./AI测试与评估平台-需求规划与优化建议.md)：V1.12 提案稿；2026-12-13 全文回写现状基线、技术债与附录证据，§10.5 为进展复核与下一轮分工建议；不改变现行 PRD/API 契约

## 修改文件与作用清单（V1.1）

- 删除上述 19 份已归档的旧方案与开发计划，历史内容保留于 Git。
- 更新本索引的数量、历史文档入口和追溯说明。
- 将保留 Markdown 文档中指向已删除文件的链接改为固定提交链接，保留原有标题与历史章节定位。
- 保留核心契约、AgentLoop、Harness 分层文档、沙箱安全方案及尚未确认废弃的设计稿；本次不改变产品范围或实现状态。

## 修改文件与作用清单（V1.2）

- 新增模型思考模板自动继承方案入口，计数更新为 38 份；应用代码与现行契约不变。

## 修改文件与作用清单（V1.3）

- 新增 LightRAG 接入技术方案入口，计数更新为 39 份；同步 API 契约 V2.46 的知识库索引语义，其余设计与契约不变。

## 修改文件与作用清单（V1.4）

- 新增《需求规划与优化建议》入口，计数更新为 45 份；该文为提案稿，汇总新功能候选、已有功能优化、技术债与分期路线，不改变现行 PRD/API 契约。

## 修改文件与作用清单（V1.6）

- 同步三份文档的 2026-12-13 状态回写：《Harness 需求文档》V1.6.0、《需求规划与优化建议》V1.12、《上下文双圆环与容量度量技术方案》加废弃标注。
- 更新对应索引入口的一行说明；本次不改变 PRD/API/AGENTS 的现行效力，不涉及代码与迁移。

## 修改文件与作用清单（V1.5）

- 补全索引：新增 15 份此前未登记的文档入口（验证与审查记录 8 份、实施记录 2 份、设计草案 3 份、质量与试点 2 份）。
- 新增「验证与审查记录」分区，并注明该类文档不构成契约、发布状态以 CI/Deploy/线上版本为准。
- 修正头部文档数量表述：不再写死份数，以 `ls docs/*.md | wc -l` 为准。
- 给已冻结的基准方案补「冻结」标注，避免被当作现行排期依据。
- 本次仅索引与文案，不改变 PRD/API/AGENTS 的现行效力，不涉及代码。

## 修改文件与作用清单（V1.7）

- 将 V1.103 追加式原文移入 `docs/archive/` 并加历史使用说明。
- 重建现行 PRD：移除与当前范围冲突的旧评测规范，统一指标、评审、模型、通知、分享与调度口径，补充验收、边界和决策台账。
- 新增 PRD 评审与重构建议，登记现行版、归档原文和评审入口；未更改业务代码、API、数据库或现行功能状态。

## 修改文件与作用清单（V1.8）

- 登记《三端角色需求文档》V0.3 与实施状态；API 升 V2.106、PRD 升 V1.104、设计规范升 V1.40，数据库历史横幅更新到迁移 head `7f3c4d9e2a11`。
- 三端角色采用 V0.3 默认方案；未纳入的远程 SSH 收紧、KB 重建索引与 P2/目录撤销等保持明确边界。

## 修改文件与作用清单（V1.9）

- 三端角色开发评审修订：API 升 V2.107、PRD 升 V1.105、AGENTS 升 V3.01；无新增迁移。
- 记录任务取消联动、Owner 成员审计白名单、管理概览角色分布、个人模型元数据边界、Worker 最终持锁复查与目录导入/发布工作台修订。

## 修改文件与作用清单（V1.10）

- 更新 API V2.108、PRD V1.106、设计规范 V1.41 与 AGENTS V3.02，记录三端角色回执、历史覆盖证据、评审通知和数据集导入恢复规则。
