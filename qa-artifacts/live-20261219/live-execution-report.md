# 线上自动化测试执行报告

- 执行日期：2026-12-19（Asia/Shanghai）
- 目标环境：http://47.119.132.83/
- 浏览器：ego-browser（ego lite），桌面 1536×740 与移动 390×844，浅色/深色主题
- 测试方式：真实线上页面交互 + 页面上下文请求 + SSH 只读运行状态核对
- 首轮结果汇总：已执行/尝试 **36** 条；通过 **35**；失败/兼容风险 **1**；另有 8 类高成本或破坏性测试保留在隔离环境执行
- 修复后状态：首轮 3 项发现通过 PR #448 修复并复验；另完成 **AI 回复/恢复 WebSocket 抓包专项**（4 个真实模型场景）及 **试点反馈真实写入/更新/聚合/清理复验**

> 下方 36 条表格记录 **首轮线上执行快照**（当时 Web `6aec859b`、API 镜像 `df8e228a`）。修复后状态见 [fix-verification.md](fix-verification.md)、[ws-ai-reply-verification.md](ws-ai-reply-verification.md) 和 [findings.md](findings.md)；首轮的 35 项通过不等同于修复后版本已全量重跑。

## 环境基线

| 项目 | 观测值 |
| --- | --- |
| Web | http://47.119.132.83/，Nginx，前端页显示构建版本 6aec859b（12/18） |
| API 健康 | commit=df8e228a1b3ce7311e97906e7b5d5fa900c9c0ad，build_time=2026-12-18T03:29:21Z |
| 就绪检查 | status=ok，database=ok，redis=ok |
| SSH 只读核对 | 服务器源码工作树 HEAD=6aec859b；api/worker/runner/media-mcp/lightrag/postgres/redis 容器健康 |
| 当前本地代码 | 分支 feat/pilot-readiness，HEAD=7e2a0afc，工作树有未提交/未跟踪改动；origin/main 本地引用为 1b58f84e |
| 账号与数据策略 | 新建专用临时 member 执行权限/CRUD/试点测试，结束后停用；所有可删除测试资产均回收 |

### 修复后线上基线（2026-12-19 15:59 +08:00 复核）

| 项目 | 观测值 |
| --- | --- |
| 部署目标 | `/api/health.commit=926f5c8010238181e12d3d6e88a7e7c5b5b20f0e`；服务器 `.deploy-success-sha` 同值 |
| API/Worker/Runner 镜像 | `a9a25d6133d39b32e2d85e863bc34c87f8da0383`；Web 提交未改后端，健康接口以 `image_commit` 单列 |
| Web 镜像 | `926f5c8010238181e12d3d6e88a7e7c5b5b20f0e` |
| 工作树 | HEAD=926f5c80，仅 `.deploy-mode` 未跟踪；无服务器本地源码修复残留 |
| `/metrics` 安全复核 | Web `/metrics` 为 200 `text/html` 前端 SPA 回退，不是指标；API `/metrics` 404；`/api/agent/metrics`、`/api/mcp/metrics` 未登录均 401 |
| HTTPS 状态 | 公网仅 HTTP 80；`https` 容器只绑定 `127.0.0.1:8443`，公网 443/8443 均不可用；证书为 `CN=127.0.0.1` 自签证书。需外部可信域名/证书后再切换，详见 `findings.md` F-05 |
| 全量测试点重扫 | 以线上提交 `926f5c80` 干净工作树扫描：387 个测试文件、3555 个静态测试定义、239 条源码路由；历史首轮 36 条执行快照仍保留在下方 |

## 执行结果

| 用例 | 级别 | 模块 | 标题 | 结果 | 证据 |
| --- | --- | --- | --- | --- | --- |
| LIVE-01 | P0 | 环境与部署 | 生产服务健康与就绪 | 通过 | data/unauth-api-audit.json；SSH 只读输出 |
| LIVE-02 | P1 | 登录 | 登录页、API 状态与表单渲染 | 通过 | evidence/01-login-final.png；data/login-validation.json |
| LIVE-03 | P0 | 登录 | 空表单字段校验 | 通过 | data/login-validation.json；ego/round-22-login-final.mjs |
| LIVE-04 | P0 | 登录 | 错误凭据被拒绝 | 通过 | ego/round-03-login-flow.mjs；后续现场快照 |
| LIVE-05 | P0 | 登录 | 成功登录、记住用户名与安全 returnTo | 通过 | data/member-login-rbac.json |
| LIVE-06 | P0 | 认证守卫 | 未登录访问受保护页面 | 通过 | data/logout-relogin.json |
| LIVE-07 | P0 | 登录安全 | 拒绝外部 returnTo | 通过 | data/logout-relogin.json |
| LIVE-08 | P1 | 认证 | 退出确认与退出后状态 | 通过 | data/logout-relogin.json |
| LIVE-09 | P1 | 三端入口 | 按角色落地页 | 通过 | data/admin-session.json；data/member-login-rbac.json |
| LIVE-10 | P0 | 权限控制 | 成员调用管理员/Owner 接口被拒绝 | 通过 | data/member-login-rbac.json |
| LIVE-11 | P0 | 路由权限 | 成员直访管理路由被拦截 | 通过 | data/member-login-rbac.json |
| LIVE-12 | P0 | 隐私 | 成员目录字段分级 | 通过 | data/member-login-rbac.json |
| LIVE-13 | P0 | 凭据安全 | 协议档不回显密钥 | 通过 | data/member-crud-ui.json |
| LIVE-14 | P1 | 页面巡检 | 管理员 24 个路由桌面端渲染 | 通过 | data/route-sweep.json；evidence/route-*.png |
| LIVE-15 | P0 | API 契约 | 管理员登录态 GET 路由巡检 | 通过 | data/auth-api-audit.json |
| LIVE-16 | P0 | 账号 | 弱口令、开户与重复用户名校验 | 通过 | data/temp-member-create.json |
| LIVE-17 | P1 | 个人记忆 | 记忆创建、页面展示、乐观锁冲突与撤回 | 通过 | data/member-crud-ui.json；evidence/09-memories.png |
| LIVE-18 | P0 | 工作区 | 工作区/文件 CRUD、路径穿越、会话绑定与彻底清理 | 通过 | data/member-crud-ui.json；evidence/09-workspaces.png |
| LIVE-19 | P1 | 用例工作台 | 用例集创建、保存、版本冲突与删除 | 通过 | data/member-crud-ui.json |
| LIVE-20 | P0 | 受控试点 | 内置合成需求解析 | 通过 | ego/round-10c-pilot-after-parse.mjs 现场输出 |
| LIVE-21 | P0 | 真实模型 | Worker 真实生成 20 条目标候选 | 通过 | data/pilot-start.json；data/pilot-save-complete.json；evidence/11-pilot-saved-complete.png |
| LIVE-22 | P0 | 受控试点 | 候选保存为待确认草稿 | 通过 | data/pilot-save-complete.json；data/pilot-case-workbench.json |
| LIVE-23 | P1 | 受控试点 | 试点页 Excel 下载 | 通过 | data/pilot-export.json；evidence/pilot-export.xlsx |
| LIVE-24 | P1 | 导出 | 完整用例工作台 XLSX/XMind 导出 | 通过 | data/pilot-case-workbench.json；evidence/cases-export.xlsx；evidence/cases-export.xmind |
| LIVE-25 | P1 | 用例工作台 | 试点草稿进入完整工作台 | 通过 | data/pilot-case-workbench.json；data/mobile-cases-recheck.json；evidence/14-pilot-case-workbench.png |
| LIVE-26 | P2 | 受控试点 | 试点证据保存 | 首轮通过；修复后复验通过（服务端反馈接口 200，未登录 401） | data/pilot-feedback.json；../fix-verify-20261219/evidence.json |
| LIVE-27 | P1 | 全局搜索 | Ctrl+K 正向/无结果搜索 | 通过 | data/search-ui-recheck.json；evidence/17-global-search-positive.png |
| LIVE-28 | P2 | 通知 | 通知入口只读打开 | 通过 | evidence/16-notifications.png |
| LIVE-29 | P1 | 兼容入口 | 旧 /tasks 深链映射 | 通过 | data/search-notify-legacy.json |
| LIVE-30 | P0 | WebSocket | WS v2 握手与短票单次消费 | 通过 | data/websocket-auth.json |
| LIVE-31 | P1 | WebSocket | 旧 /ws/agent 兼容关闭 | 首轮失败；修复后复验通过（opened=true、close_code=4400） | data/websocket-auth.json；../fix-verify-20261219/evidence.json |
| LIVE-32 | P2 | 响应式/主题 | 成员端 390×844 深色主题 8 页巡检 | 通过 | data/mobile-dark.json；evidence/15-mobile-dark-*.png |
| LIVE-33 | P2 | 响应式/主题 | 管理员/Owner 端 390×844 深色主题 9 页巡检 | 通过 | data/admin-mobile.json；evidence/20-admin-mobile-dark-*.png |
| LIVE-34 | P1 | 成员管理 | Owner 成员目录搜索过滤 | 通过 | data/admin-mobile.json；evidence/20-owner-members-search.png |
| LIVE-35 | P0 | 测试清理 | 临时资产回收与停用账号验证 | 通过 | data/cleanup.json；data/member-crud-ui.json |
| LIVE-36 | P0 | 未登录安全 | 未登录 GET 路由批量拒绝 | 通过 | data/unauth-api-audit.json |

> 状态为“通过（说明：…）”的用例表示功能本身通过，但暴露了版本或契约差异，详见 [findings.md](findings.md)。

## 未执行范围

| 编号 | 范围 | 未在本次线上执行的原因 |
| --- | --- | --- |
| NEX-01 | API 隔离全量 | 2178 个源码测试点，需临时 SQLite/PostgreSQL 与隔离数据目录；本次未用生产库跑大面积写/并发单测。 |
| NEX-02 | Worker / Runner / LightRAG / media MCP | 211 个源码测试点，需隔离任务队列、Linux/bwrap 沙箱、LightRAG 引擎与 MCP 进程。 |
| NEX-03 | 部署脚本与 CI 契约 | 135 个部署单测需临时 Git/Docker/Compose 环境，无法对生产主机做破坏性演练。 |
| NEX-04 | 前端单测与原仓库 E2E | 432 个单元/组件测试与 447 个 Playwright 源码测试点需本地构建和夹具；本次用 ego-browser 执行了线上冒烟子集。 |
| NEX-05 | 安全边界/并发/迁移 | SSRF、沙箱 userns、限流字典容量、PG 行锁/咨询锁、迁移回退再升级等，必须隔离 Linux/PostgreSQL 环境执行。 |
| NEX-06 | 上传与大数据边界 | 50MB 上传、Excel/CSV 严格解析、DOCX/PDF/Office ZIP 预算、KB 20MiB/10000 行等未向生产大批量投喂。 |
| NEX-07 | 知识库真实索引/检索/图谱 | KB 页面只读加载通过；未在生产创建大文档、触发真实索引或外部检索计费。 |
| NEX-08 | AI 评审/双模型对比/工具链 Agent | 首轮仅执行一条 20 目标真实模型生成以控制成本；后续已补做 AI 正常回复、多轮、流式中断恢复和取消专项（见 `ws-ai-reply-verification.md`），AI 评审、双模型对比、工具调用/审批链仍未执行。 |

## 产物与证据

- 全量源码测试点：[full-test-cases.md](full-test-cases.md)、[full-test-cases.csv](full-test-cases.csv)
- 线上功能用例（含步骤/预期/实际）：[live-test-cases.csv](live-test-cases.csv)
- 修复复验：[fix-verification.md](fix-verification.md)、[../fix-verify-20261219/evidence.json](../fix-verify-20261219/evidence.json)
- 试点反馈真实写入复验：[data/pilot-feedback-e2e.json](data/pilot-feedback-e2e.json)
- WebSocket AI 回复/恢复专项：[ws-ai-reply-verification.md](ws-ai-reply-verification.md)、[../ws-reply-recovery-20261219/evidence.json](../ws-reply-recovery-20261219/evidence.json)、[../ws-reply-recovery-20261219/extended-evidence.json](../ws-reply-recovery-20261219/extended-evidence.json)
- 原始结构化结果：[data/](data/)；页面与导出证据：[evidence/](evidence/)；可复现 ego 脚本：[ego/](ego/)
- 风险与版本差异：[findings.md](findings.md)

## 清理结果

- 真实模型试点草稿：删除 204，随后查询 404。
- 临时用例集：删除 204，随后查询 404；临时工作区软删后 purge 成功且 `residual_dir=false`；临时记忆撤回后不再列出；绑定会话删除成功。
- 临时账号 `qa-full-20261219`：已停用（`disabled=true`），停用后登录返回 401 `UNAUTHORIZED`。平台无删除账号 API，故保留停用审计行而不做绕过 Alembic 的物理删库。
- WebSocket 专项 3 个临时会话（正常/断线/取消各 1 个）：均在 `finally` 删除，`DELETE /api/sessions/{id}` 返回 204。
- ego-browser：已清除本平台 Cookie，移除本次 `ai-eval:pilot-runs-v1` 本地记录，恢复浅色主题与记住用户名 `admin`，并关闭本轮 TaskSpace。
