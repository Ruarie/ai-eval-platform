# 线上测试发现与风险

> **修复状态（2026-12-19 15:59 +08:00 最终复核）**：以下 F-01、F-02、F-03 已通过 PR #448 修复并部署至生产，线上复验记录见 [fix-verification.md](fix-verification.md)。生产随后自动部署到 `926f5c80`（Web），API 镜像仍为 `a9a25d61`，工作树仅剩 `.deploy-mode` 未跟踪，无服务器本地修复残留。下文保留为发现时快照。

## F-01（高）线上前后端版本不一致，且与当前本地代码基线不一致

- 线上前端登录页显示构建版本 `6aec859b`，Web 静态文件构建于 2026-12-18。
- 线上 `/api/health` 返回 API 提交 `df8e228a1b3ce7311e97906e7b5d5fa900c9c0ad`，构建时间 2026-12-18T03:29:21Z。
- SSH 只读核对：`/opt/ai-eval-platform` 工作树 HEAD 为 `6aec859b`，并存在未跟踪的 `.deploy-mode`。
- 本次审计开始时，本地工作树为 `feat/pilot-readiness` HEAD `7e2a0afc`（已有 63 项未提交/未跟踪变更），`origin/main` 本地引用为 `1b58f84e`。

**影响**：无法把本次线上通过结果直接等同于“当前本地分支全量通过”；前端/API 也可能存在接口契约错位。建议发布前固定同一提交，核对 GHCR 镜像 tag、Web dist 构建版本、API 健康 commit 与服务器部署标记四者一致。

## F-02（中）受控试点的反馈契约与当前本地代码不一致

- 线上存在 `/pilot` 页面，试点反馈保存到浏览器 `localStorage['ai-eval:pilot-runs-v1']`，页面明确写“仅保存在当前浏览器”。
- 当前本地代码新增的 `GET /api/pilot/feedback/mine` 与 `GET /api/pilot/feedback/summary` 在线上均返回 404；`POST /api/pilot/feedback` 也没有部署。

**影响**：若当前产品目标是服务端持久化试点反馈、管理员聚合和跨设备复盘，则线上版本尚未具备该能力；当前线上只能算浏览器本地演练版。该项与 F-01 同源，部署一致后应复验。

## F-03（中）旧 `/ws/agent` 握手失败，仅 `/ws/agent/v2` 可用

- 轮换新短票后，`/ws/agent/v2` 首次握手成功，复用同票失败，符合单次短票语义。
- 同一 member 账号用全新短票连接旧 `/ws/agent` 时握手失败（浏览器 `onerror`，close code 1006）。

**影响**：当前本地代码仍保留旧 WS 路由并约定停用/改密时关闭旧连接；若旧客户端仍需兼容，需要修复或明确下线版本。若线上三端分支已经正式删除旧协议，则应同步当前本地契约与迁移说明。

## 观察项（非缺陷）

- `GET /api/profiles/reasoning-templates` 不带 `provider/protocol/model` 时返回 400 `VALIDATION`，字段提示完整，属于必填查询参数校验。
- 线上成员访问管理/ Owner API 均被服务端以 403 `DENIED` 拒绝，直访管理路由回到 `/agent`；成员目录隐藏他人 email、最近登录时间与 IP；协议档不返回密钥原文。
- `/api/admin/overview`、`/api/mcp/health-check` 等 GET 巡检中，MCP 健康探测因可能触发外部检查而主动跳过，不计为通过或失败。
- 真实模型试点运行产生一次外部模型调用（目标 20 条，实际 14 条，8.3 秒完成）；所有测试资产已回收。

## F-04（安全复核，未见异常）：`/metrics` 未暴露业务对话

- 2026-12-19 15:59 对生产公网和服务器回环只读复核：`GET /metrics` 返回 `200 text/html`，内容为 665 字节的前端 SPA `index.html` 回退页，不含 Prometheus 指标、会话主题、SSE 或 AI 对话正文。
- 直连 API：`GET /metrics` 与 `GET /api/metrics` 均返回 404 JSON；`GET /api/agent/metrics`、`GET /api/mcp/metrics` 未登录均返回 401 `UNAUTHORIZED`。
- 服务器诊断：压测服务端口 `19090` 未监听、未对外发布；宿主 Nginx 只把 `47.119.132.83:80` 转发到 `127.0.0.1:8080` 的 Web 容器。
- 结论：当前部署不存在需要保留的 `/metrics` 服务器临时补丁，也未发现匿名指标/对话泄漏；若后续引入 Prometheus 端点，应继续限制在内网或独立鉴权。

## F-05（中，生产加固待外部条件）：公网仍为 HTTP，HTTPS 未切换

- 2026-12-19 16:13 线上复核：公网仅 `0.0.0.0:80` 监听；Compose `https` 容器只映射到 `127.0.0.1:8443`，公网访问 443 无 TLS 握手、8443 超时；证书为 `CN=127.0.0.1`、SAN 只有 `127.0.0.1/localhost` 的自签证书。
- 项目《生产审查整改与安全部署方案》明确要求：先取得可信域名与证书，再启用 `COOKIE_SECURE=true`、80 只做跳转；不得把自签证书入口作为普通用户替代方案。因此本项不是服务器配置遗漏，而是上线加固受外部证书条件阻塞。
- 风险：当前登录凭据与会话 Cookie 经明文 HTTP 传输；建议在获得受控域名与可信证书后，按方案一次性切换 443、`COOKIE_SECURE`、`X-Forwarded-Proto` 与 `wss://` 回归。

## F-06（低，运维清理）：初始管理员明文凭据文件已过期

- 服务器 `/root/ai-eval-admin-credentials.txt` 中记录的用户名/口令登录返回 401，`.env` 中仍保留 `BOOTSTRAP_ADMIN_PASSWORD` 键；该文件不是当前管理员口令，继续以明文留存会误导运维并扩大凭据暴露面。
- 建议由管理员确认后删除过期凭据文件，并将引导口令改由受控密码管理器/临时注入管理；不要把新口令写回仓库或报告。
