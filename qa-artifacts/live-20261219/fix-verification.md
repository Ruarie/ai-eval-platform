# 线上 QA 发现修复复验（2026-12-19）

## 修复与发布

- PR：#448 `fix(pilot): 持久化试点反馈并校正线上运行契约`
- 合并提交：`a9a25d6133d39b32e2d85e863bc34c87f8da0383`
- 主干 CI：success
- Deploy：success，目标提交 `a9a25d61`

## 三项问题处理

1. **部署版本可观测性**：`/api/health` 现在区分部署目标 `commit` 与镜像构建 `image_commit`；复用未变化 API 镜像时，部署脚本会补一次运行环境刷新。线上已返回 `commit=image_commit=a9a25d61`。
2. **试点反馈服务端化**：新增 `pilot_feedback` 单成员表、迁移 `c8f4a7e2b901` 与三个反馈接口；`/pilot` 保存账号反馈，本地仅保留最多 20 条运行报告。线上未登录读取 `mine/summary` 均为 401；Admin 读取 `mine` 为 200 `null`，`summary` 为 200 且字段完整。
3. **旧 WS 关闭码**：旧 `/ws/agent` 在短票和账号校验通过后先握手，再对缺少历史会话的连接返回 4400。线上复验得到 `opened=true`、`close_code=4400`、原因“新会话请使用 AgentLoop WS v2 协议”；`/ws/agent/v2` 仍正常打开并正常关闭 1000。

## 验证证据

- PR：#448
- 主干 CI：backend、frontend、worker、runner、lightrag、media-mcp、deploy-scripts、migration-heads 全部通过
- 前端本地：typecheck、ESLint、459 项单测、生产构建与产物扫描通过；试点 Playwright 9/9 通过
- 线上页面：`/pilot` 正常加载
- 复验脚本与截图：`D:/code/ai-eval-platform-live-qa-fixes/qa-artifacts/fix-verify-20261219/`

## 试点反馈真实写入复验（2026-12-19 16:23 +08:00）

- 通过服务器回环新建两个随机强口令临时账号（普通成员 + 管理员），真实调用登录、`POST /api/pilot/feedback`、`GET /api/pilot/feedback/mine`、管理员 `GET /api/pilot/feedback/summary`。
- 成员首次提交 200，`mine` 从 `null` 变为该记录；管理员聚合 `total=1`、`average_rating=4.0`、`review=1`；成员访问 `summary` 为 403。
- 同成员再次提交更新同一 `id`，用户侧回读更新后的 5 分/30 分钟/`generation`，管理员聚合变为 `average_rating=5.0`、`generation=1`；数据库该成员仅 1 行。
- 清理：删除测试反馈，库内 `feedback_count=0`；两个临时账号均 `disabled=true` 且 `auth_version` 递增，禁用后的旧会话请求返回 401。证据见 [data/pilot-feedback-e2e.json](data/pilot-feedback-e2e.json)。
- 说明：临时账号因平台无账号删除 API，保留为停用审计行；没有改动任何真实成员反馈。

## 最终生产基线复核（15:59 +08:00）

- 部署目标 `GET /api/health.commit` 与服务器 `.deploy-success-sha` 均为 `926f5c8010238181e12d3d6e88a7e7c5b5b20f0e`，对应后续合并的 Web 视觉提交；`image_commit` 仍为 `a9a25d6133d39b32e2d85e863bc34c87f8da0383`，因为 `926f5c80` 未改动 API 镜像。两者分别表示部署目标与镜像自身提交，当前组合符合部署脚本契约。
- 服务器 `/opt/ai-eval-platform` 工作树仅有未跟踪的 `.deploy-mode`，没有待提交的本地源码修复。
- 公网 `/metrics` 是前端 SPA 回退 HTML，不是指标端点；API `/metrics` 为 404，`/api/agent/metrics`、`/api/mcp/metrics` 未登录为 401。详见 `findings.md` 的 F-04。
