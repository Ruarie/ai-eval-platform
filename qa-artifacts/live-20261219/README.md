# 2026-12-19 全量测试用例与线上 ego-browser 执行包

## 先看什么

1. [live-execution-report.md](live-execution-report.md)：本次线上执行汇总、结果与清理状态。
2. [fix-verification.md](fix-verification.md)：PR #448 三项修复的线上复验记录。
3. [ws-ai-reply-verification.md](ws-ai-reply-verification.md)：AI 正常回复、多轮、断线恢复与取消的 WebSocket 抓包专项。
4. [findings.md](findings.md)：首轮发现、修复状态与最终生产安全复核。
5. [full-test-cases.md](full-test-cases.md) / [full-test-cases.csv](full-test-cases.csv)：按当前线上提交 `926f5c80` 重新扫描的 3555 个测试点追踪矩阵。
6. [live-test-cases.csv](live-test-cases.csv)：36 条线上功能用例的前置、步骤、预期、实际与首轮结果。
7. [evidence/](evidence/)：截图、下载的 XLSX/XMind 证据；[data/](data/)：原始 JSON 结果；[ego/](ego/)：本次 ego-browser 自动化脚本。

> `live-test-cases.csv` 与首轮列表保留发现时实际结果；修复后的复验状态以 `fix-verification.md`、`ws-ai-reply-verification.md` 和本目录关联证据为准。

## 复现

```powershell
# 在当前工作树重新生成测试点清单（不访问网络）
node qa-artifacts/live-20261219/build_catalog.mjs

# 仅用于重建首轮报告快照；会覆盖后续手工补充的修复复验说明
node qa-artifacts/live-20261219/generate_reports.mjs
```

要按指定线上提交重新扫描，可把 `CATALOG_ROOT` 指向该提交的干净 worktree，并设置 `CATALOG_OUT`、`CATALOG_BASELINE_HEAD`、`CATALOG_BASELINE_LABEL`；本次 `926f5c80` 清单即按此方式生成。

ego 脚本按 `round-01` 到 `round-23` 顺序记录了本次线上操作。脚本从工作区外的临时凭据文件读取登录信息，仓库内不保存密码、JWT 或 API Key。
