# 2026-12-19 全量测试用例与线上 ego-browser 执行包

## 先看什么

1. [live-execution-report.md](live-execution-report.md)：本次线上执行汇总、结果与清理状态。
2. [fix-verification.md](fix-verification.md)：PR #448 三项修复的线上复验记录。
3. [ws-ai-reply-verification.md](ws-ai-reply-verification.md)：AI 正常回复、多轮、断线恢复与取消的 WebSocket 抓包专项。
4. [findings.md](findings.md)：首轮发现、修复状态与最终生产安全复核。
5. [full-test-cases.md](full-test-cases.md) / [full-test-cases.csv](full-test-cases.csv)：基于首轮源码基线抽取的 3420 个测试点追踪矩阵。
6. [live-test-cases.csv](live-test-cases.csv)：36 条线上功能用例的前置、步骤、预期、实际与首轮结果。
7. [evidence/](evidence/)：截图、下载的 XLSX/XMind 证据；[data/](data/)：原始 JSON 结果；[ego/](ego/)：本次 ego-browser 自动化脚本。

> `live-test-cases.csv` 与首轮列表保留发现时实际结果；修复后的复验状态以 `fix-verification.md`、`ws-ai-reply-verification.md` 和本目录关联证据为准。

## 复现

```powershell
# 重新生成测试点清单（不访问网络）
node qa-artifacts/live-20261219/build_catalog.mjs

# 重新生成本报告
node qa-artifacts/live-20261219/generate_reports.mjs
```

ego 脚本按 `round-01` 到 `round-23` 顺序记录了本次线上操作。脚本从工作区外的临时凭据文件读取登录信息，仓库内不保存密码、JWT 或 API Key。
