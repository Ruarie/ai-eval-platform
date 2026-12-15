# AI 测试与评估平台 — 代码质量报告

> 版本：V1.2 ｜ 审查日期：2026-11-27 ｜ 审查基线：`main@0884772`（工作区无未提交改动）
> V1.1：P0 安全项与 README 已在分支 `fix/security-p0-hardening` 修复，见第 8 节。
> V1.2：P1 质量治理（XSS 消毒、死代码、同步 DB 阻塞、工程化）已在分支 `refactor/p1-quality` 修复，见第 9 节。
> V1.3：P2 优化（用例生成分批与线上超时根因、前端弹窗回归与竞态、事件循环阻塞、内存增长、索引、生产包剔除 mock）已在分支 `refactor/p2-optimization` 处理，见第 10 节。
> V1.4：P3 优化（WS v2 数据库负载、回合写者连接池隔离、上传与附件解析移出事件循环、空闲运行时回收、报告明细大字段、前端类型债）已在分支 `refactor/p3-optimization` 处理，见第 11 节。
> V1.5：P4 优化（同步模型接口并发闸门、删除草稿释放任务、黄金 QA 摘录只读前缀、远程命令并发上限、前端 catch any 清零）已在分支 `refactor/p4-optimization` 处理，见第 12 节。
> V1.6：P5 优化（移除 Worker 停用执行器约 2800 行、Worker 空闲轮询退避、智能体组件不再改写 props）已在分支 `refactor/p5-optimization` 处理，见第 13 节。
> 审查方式：静态阅读 + 本地可执行门禁。范围包括 `backend/`、`frontend/`、`deploy/`、`.github/workflows/`、`docker-compose.yml` 和文档。

---

## 1. 总体结论

| 维度 | 评分（5 分制） | 一句话结论 |
| --- | :---: | --- |
| 架构与分层 | 4.0 | API、Worker、Runner、LightRAG 职责清晰；沙箱隔离做得到位；新旧两套 WS/Agent 栈并存，负担较重 |
| 代码可维护性 | 2.5 | 上帝文件多，前后端各有多个文件超过 1500 行；超长闭包函数；停用功能和死代码体量大 |
| 安全 | 3.0 | 异常不外泄、Runner 鉴权 fail-closed、路径防穿越都做到了；默认凭据没有启动校验，Cookie 和 nginx 安全头缺失 |
| 可靠性与并发 | 3.0 | 任务领取用 `SKIP LOCKED`，WS 事件持久化后可补发；但 async 函数里有同步 DB/行锁，进程内状态较多 |
| 测试 | 3.5 | 后端用例超过 2500 条，前端单测 168 条、e2e 27 个 spec；缺组件测试和覆盖率统计，部分子服务测试没进 CI |
| 工程化与 CI/CD | 4.0 | 增量部署、迁移单 head 守卫、PR 分流都已具备；Python 版本不统一，lint 只开了基础规则 |
| 文档 | 3.0 | 契约文档齐全，但体积过大（API.md 约 432KB）；README 与当前产品边界不一致 |

**综合：3.3 / 5。** 功能交付和工程纪律都比较扎实。主要短板是**安全默认值**、**大文件/历史包袱**、**多副本一致性**三类。建议先按第 6 节的 P0 清单处理。

---

## 2. 项目规模概览

| 项 | 数据 |
| --- | --- |
| 后端 Python 文件 | 约 560 个（`api` 486 / `worker` 39 / `shared` 17 / `runner` 5 / `lightrag` 8） |
| 数据表 / 迁移 | 61 张表（`shared/models.py`）/ 46 个 Alembic 迁移，单 head `c4d8e2a1f6b3` |
| 前端源码 | `src/` 下 153 个 `.vue/.ts`（views 25、components 79、stores 3、api 9） |
| 测试 | api 约 196 个测试文件；worker 17 个 / 80 例；runner 35 例；lightrag 46 例；media_mcp 5 例；前端单测 22 个文件 / 168 例，e2e 27 个 spec |
| 文档 | `docs/` 下 45 篇 Markdown；`AGENTS.md` 约 75KB |
| 提交数 | 1137 |

---

## 3. 本地门禁执行结果

| 检查项 | 结果 | 备注 |
| --- | --- | --- |
| 前端 `npm run lint` | 通过（0 error / **238 warning**） | warning 基本都是 `no-explicit-any` |
| 前端 `npm run typecheck` | 通过 | `strict: true` |
| 前端 `npm test` | **168 / 168 通过** | Node 原生 `node --test` |
| 迁移链守卫 `tools/check_migration_heads.py` | 通过 | 46 个迁移，唯一 head |
| 部署单测 `deploy/tests` | **39 / 39 通过** | — |
| Shell 语法 `bash -n deploy/*.sh` | 6 / 6 通过 | — |
| 后端 `ruff` / `pytest` | **未执行** | 本机是 Python 3.11，没有安装 ruff/pytest；项目要求 3.12+。AGENTS.md 记录的最近门禁为 api 2547 passed / 97 skipped |

---

## 4. 做得好的地方

1. **异常契约执行到位**：没有裸 `except:`；全局 500 处理器不回显详情（`api/app/errors.py:118-125`）；没发现 traceback 或 SQL 返回给浏览器。
2. **沙箱边界清晰**：bash 统一经 Runner 执行，Runner 不可达时直接拒绝（`harness/execution/sandbox.py:126-128`）；Runner 未配置令牌时 fail-closed，令牌用 `compare_digest` 校验（`runner/main.py:319-324`）；Runner 只读 rootfs，网络与 postgres/redis 结构性隔离（`docker-compose.yml:186-234, 358-363`）。
3. **没有 SQL 注入面**：应用代码里没有 `text(f"...")` 拼接，也没有 `shell=True` / `os.system`。
4. **本地文件路径防穿越**：realpath 加前缀逐段校验（`dispatch.py:115-141`），上传文件只取 basename（`files.py:53`）。
5. **前端工程化**：TS strict；路由全部懒加载；manualChunks 分包；定时器和监听器都成对清理；生产环境默认关闭 Mock（`http.ts:116`）；用 Cookie 会话，本地不存 token。
6. **部署链路成熟**：按 Dockerfile 输入增量构建（`deploy/plan_services.py`）；迁移单 head 守卫同时接入 CI、部署 preflight 和单测；有备用巡检和部署互斥锁。

---

## 5. 问题清单

严重程度：**高**（安全或数据风险，应尽快修）、**中**（影响稳定性或可维护性）、**低**（规范和体验）。

### 5.1 安全

| # | 严重 | 问题 | 证据 | 建议 |
| --- | :---: | --- | --- | --- |
| S1 | 高 | 默认密钥和口令启动时**不做校验**：`SECRET_KEY=dev-secret-change-me`、`admin123`、`aieval_pass`、`dev-lightrag-internal`；引导管理员 `must_change_password=False` | `api/app/config.py:9-13`；`main.py:67-90`；`docker-compose.yml:13,52,54,108`；`deploy/server-setup.sh:107`；`.env.example:21` | 在 lifespan 里加生产启动守卫：检测到默认值或空 KEK 时拒绝启动（可用 `APP_ENV=dev` 豁免）；`server-setup.sh` 改为随机生成管理员口令；引导管理员首次登录强制改密，或至少在 UI 上告警 |
| S2 | 高 | `KEY_ENCRYPTION_KEY` 默认为空时，Fernet 密钥由 `secret_key.ljust(32)` 派生，不是正规 KDF；再叠加 S1，协议档密文实际等于用公开默认值加密 | `api/app/security.py:63-69`；`worker/app/crypto.py:20` | 生产环境强制要求 KEK；派生改用 HKDF/PBKDF2；api 与 worker 的加解密收敛到 `shared` 共用一份 |
| S3 | 高 | 生产 Cookie 默认**不带 Secure**，compose 也没有覆盖 | `config.py:38`；`routers/auth.py:97-104` | compose 注入 `COOKIE_SECURE`，HTTPS 入口下置 true；`.env.example` 补上该项与 `CORS_ORIGINS` |
| S4 | 高 | 前端 SSH 密码只做 base64 就存进 sessionStorage，并随每个工作区请求带上 | `UserWorkspaces.vue:891`；`http.ts:156-165` | 改为服务端短期会话令牌（TTL，只存内存或 Redis），前端只持有不透明 token；至少改成只放在内存变量里，不落 Storage |
| S5 | 中 | nginx **没有任何安全响应头**（CSP、X-Frame-Options、X-Content-Type-Options、Referrer-Policy、HSTS），也没有 `server_tokens off` | `frontend/nginx.conf:22-78`；`deploy/https/nginx.conf` | 补齐安全头；HTTPS 入口加 HSTS；CSP 先用 Report-Only 模式观察 |
| S6 | 中 | 渲染 Markdown 和高亮靠手写转义，**没用 DOMPurify**，ESLint 也关闭了 `vue/no-v-html`；`escapeHtml` 有 3 份实现；Dispatch 页插值未转义 | `MarkdownView.vue:15,225-243`；`eslint.config.js:47-48`；`Dispatch.vue:854,883,1109`；`utils/render.ts:35` | `renderedHtml` 输出前过一遍 DOMPurify；统一用 `utils/render.ts` 的 `escapeHtml`；恢复 lint 规则，对白名单处逐行 disable |
| S7 | 中 | SSH 远程工作区边界弱：known_hosts 缺失时退回 `AutoAddPolicy`；主机白名单默认不限制（可被用来探测内网）；远端路径只做 normpath，`root="/"` 时不受限 | `remote_workspace.py:140-146,228-239`；`config.py:98-104`；`docker-compose.yml:60` | 生产强制配置 known_hosts 和主机白名单；禁止 `remote_root="/"`；远端路径用 `realpath` 校验 |
| S8 | 中 | 反代后取不到真实客户端 IP：`request.client.host` 恒为网关地址，登录限流和审计 IP 都失真 | `routers/_common.py:19-21`；`api/entrypoint.sh:98` | uvicorn 加 `--proxy-headers --forwarded-allow-ips=<web 网段>` |
| S9 | 低 | `AGENTS.md` 写明了生产公网 IP、SSH 用户 root 和默认管理员口令 | `AGENTS.md:106-114,325-328` | 敏感运维信息移到私有运维文档；仓库里只保留占位符 |
| S10 | 低 | 没有 CSRF token 或 Origin 校验，只靠 `SameSite=lax` | `main.py:235-241` | 对写操作加 Origin/Referer 校验，或用双提交 Cookie |
| S11 | 低 | LightRAG 的 `fastapi==0.115.6` 会连带 starlette<0.42，正好落在 api 依赖注释里点名要避开的漏洞区间 | `backend/lightrag/requirements.txt`；`api/requirements.txt:1-2` | 升级 LightRAG 服务的 fastapi/starlette，或在 `constraints.txt` 里钉住安全版本 |

### 5.2 可靠性与并发

| # | 严重 | 问题 | 证据 | 建议 |
| --- | :---: | --- | --- | --- |
| R1 | 高 | async 函数里直接执行同步 DB 操作，包括 `SELECT ... FOR UPDATE` 和 commit；等行锁时会**阻塞整个事件循环** | `routers/ws.py:405,502,686,845-899,1454-1535`；`agent/ws_connection.py:25`；`files.py:77-120`；`sessions.py:660-704` | 改成 `asyncio.to_thread`/`run_in_threadpool` 包裹（`kb.py` 已有范例），或把这些路由改为同步 `def` 交给线程池 |
| R2 | 中 | 进程内全局状态多，多副本下语义失效：登录限流、WS 短票回退、远程命令审批单、回合互斥 / abort、默认内存 Checkpointer | `auth.py:35`；`ws_tickets.py:17`；`workspace_exec_approval.py:46-47`；`ws.py:107-135`；`checkpoint.py:558`；compose `AGENT_CHECKPOINTER=memory` | 登录限流和审批统一放 Redis；推进 `AGENT_CHECKPOINTER=postgres` 切换（AGENTS.md 已列为 H5 未完成项）；在文档里明确“当前只支持单副本” |
| R3 | 中 | 每次建立 WS 连接都**新建一个 Redis 连接池**，同步调用，Redis 故障时每次阻塞约 0.8s | `ws_tickets.py:52-71` | 用模块级单例连接池，改为异步客户端 |
| R4 | 中 | 附件鉴权每次都遍历所有可见会话的消息附件，是 O(N) 全表扫描 | `routers/files.py:158-172` | 给附件建索引表或 `file_id → session_id` 映射 |
| R5 | 低 | 5 处 `except Exception: pass` 没有任何日志 | `session_connections.py:177`；`profile_probe.py:95`；`profile_tool_probe.py:60`；`profile_check.py:39`；`agent/graph.py:378` | 至少记一条 debug 日志和异常类型名 |
| R6 | 低 | 部分接口把 `str(exc)` 直接透传给前端；按中文子串区分 400/502 | `lightrag/app.py:167-228`；`user_workspaces.py:151-162`；`media_mcp/app/server.py:84-118` | 统一改成 `{code,message}` 固定文案；用异常子类区分错误类型 |

### 5.3 可维护性

| # | 严重 | 问题 | 证据 | 建议 |
| --- | :---: | --- | --- | --- |
| M1 | 中 | 后端上帝文件：`ws.py` 1547 行、`models.py` 约 1529 行（61 张表）、`cases.py` 1288 行、`dispatch.py` 1142 行；`agent/` 下约 103 处 `ws_router.X` 反向引用（为了保留测试打桩点） | `agent/ws_connection.py:20-23` | `models.py` 按领域拆包后在 `__init__` 中 re-export；`cases.py` 拆成 CRUD、AI、导入导出三块；测试改为依赖注入，消除反向引用 |
| M2 | 中 | 超长函数：`build_agent` 约 690 行，其中内嵌的 `call_model` 约 448 行；`_build_dependencies` 约 354 行；`make_orchestrator_node` 约 332 行 | `agent/loop.py:259-774`；`loop_wiring.py:276-630`；`taor_nodes.py:215-547` | 把闭包拆成类或独立函数，逐段补单测 |
| M3 | 中 | 前端上帝组件：`UserWorkspaces.vue` 2694 行、`Cases.vue` 2678 行（82 个函数）、`Datasets.vue` 2304 行、`AgentWorkspace.vue` 1784 行；`http.ts` 2201 行，含 153 处 Mock 分支 | — | 按功能抽 composable 和子组件；`http.ts` 按领域拆模块，Mock 改用 MSW 或按需动态 import |
| M4 | 中 | 停用功能残留：worker 中的 benchmark/rag/stress 执行器约 2068 行仍在分派；旧版 LangGraph WS 栈超过 5000 行；`backend/stress` Go 服务；worker 测试中约 42% 测的是停用功能 | `worker/app/main.py:16,27-28,110-138` | 归档到 `legacy/` 或单独的历史分支；worker 只保留 testcase；制定旧会话迁移到 v2 后下线旧 WS 栈的计划 |
| M5 | 中 | 前端死代码：`components/workflow/` 整个目录约 3.8k 行没有被引用；`ShareModal.vue`、`ErrorStrip.vue` 也没有被引用；vite 里配置了 katex 分包，但源码并没有 import katex | `WorkflowDesigner.vue` 等；`vite.config.js:68` | 直接删除；启用 `knip`/`ts-prune` 之类的未使用代码检测 |
| M6 | 中 | Mock 数据和仿真引擎打进生产包：`mockData.ts` 951 行被静态 import，并在模块顶层初始化 | `http.ts:97-112,225`；`Dispatch.vue:937-1019` | 改为 `if (import.meta.env.DEV) await import('./mockData')` |
| M7 | 低 | 重复实现：`formatTime/formatBytes` 至少 12 份、`highlightMatch` 2 份、树宽拖拽逻辑 2 份；Fernet 解密前后端各一份；`profile_env` 三份 | 见前端 `utils/format.ts:40-90` | 统一收敛到 utils 或 shared |
| M8 | 低 | 类型债：前端约 194 处显式 `any`（lint 只告警）；后端 54 处 `# type: ignore`；约 76 处 `noqa` 引用了 ruff 没启用的规则 | `eslint.config.js:43-44`；`api/pyproject.toml:21-23` | `catch (err: any)` 改成 `unknown` 加类型守卫；按目录逐步把 `no-explicit-any` 升级为 error |
| M9 | 低 | 死代码：`sandbox.probe_sandbox` 没有调用方，而且请求不带鉴权头，必然失败；`sandbox_bash_default_mode` 已废弃；Login 页“记住我”复选框不起作用 | `sandbox.py:173-195`；`config.py:67-69`；`Login.vue:444` | 删除，或补上实现 |

### 5.4 测试

| # | 严重 | 问题 | 建议 |
| --- | :---: | --- | --- |
| T1 | 中 | 前端**组件测试为零**，也没有覆盖率工具；`http.ts`、`MarkdownView.vue`（XSS 防线）、stores、`ModelCompare.vue`、`MyModels.vue` 都没有测试 | 引入 Vitest + @vue/test-utils；优先给 `MarkdownView` 补 XSS 用例，给 `http.ts` 的拦截器补测试 |
| T2 | 中 | 27 个 e2e spec 全部 `page.route` 模拟后端，没有任何真实联调冒烟测试 | 增加 1 到 3 条基于 docker compose 的真实端到端冒烟测试（登录 → 建会话 → 生成用例） |
| T3 | 中 | `lightrag`、`media_mcp` 的测试**没进 CI**；`runner`、`worker` 作业只在 push main 时运行，PR 阶段不跑 | `ci.yml` 补这两个作业，并按 `classify_changes.py` 的分流规则在 PR 阶段触发 |
| T4 | 中 | 核心模块缺测试：`requirement_change_service.py`（268 行）、`worker/app/case_ai.py`（297 行）、`dataset_catalog.py`（928 行）、`adapters.py` | 补单测；引入 `pytest-cov` 并在 CI 输出覆盖率 |
| T5 | 低 | 沙箱集成测试在 unshare 不可用时会静默 skip；e2e 有 4 处 `waitForTimeout` 硬等待 | CI 里断言 unshare 可用；把硬等待改为等待具体条件 |

### 5.5 工程化与依赖

| # | 严重 | 问题 | 证据 | 建议 |
| --- | :---: | --- | --- | --- |
| E1 | 中 | Python 版本混用：api/runner 用 3.12，**worker 镜像用 3.13 而 CI 用 3.12 测**，lightrag 用 3.11；没有 `requires-python` | `worker/Dockerfile:1`；`lightrag/Dockerfile:1`；`ci.yml:207` | 统一到 3.12；各服务的 pyproject 声明 `requires-python` |
| E2 | 中 | ruff 只开了 `E,F,I,UP`，只检查 api 和 shared；worker、lightrag、media_mcp 没有 lint；没有 mypy | `api/pyproject.toml:21-23`；`ci.yml:125` | 根目录建统一的 ruff 配置，逐步启用 `B`、`S`、`BLE`、`ASYNC`（ASYNC 正好能查出 R1）；CI 覆盖全部 Python 服务 |
| E3 | 低 | Python 依赖只锁直接依赖，没有传递依赖锁和哈希；CI 里的 `pip install pytest` 没锁版本 | `ci.yml:163,211` | 引入 `uv`/`pip-tools` 生成锁文件 |
| E4 | 低 | 前端没有 Prettier、`.editorconfig`、`.nvmrc`；CI 用 Node 20，Dockerfile 用 node:22，版本不一致 | `ci.yml:235`；`frontend/Dockerfile` | 统一 Node 版本并加 `.nvmrc` |
| E5 | 低 | 前端 Dockerfile 没有 `HEALTHCHECK`；`https` 服务镜像没有锁到小版本 | `docker-compose.yml:295` | 补健康检查；镜像锁到 `nginx:1.27.x-alpine` |
| E6 | 低 | 迁移问题：`01b89a06eb4b` 在迁移里 import 应用代码并改写宿主机 `.env`；`d9f4a6c2e801` 在事务性 DDL 里吞异常；有 5 个修订号是手工编造的（如 `a1b2c3d4e5f6`） | `migrations/versions/` | 今后禁止迁移产生文件副作用；修订号一律由 Alembic 自动生成 |

### 5.6 文档与仓库卫生

| # | 严重 | 问题 | 建议 |
| --- | :---: | --- | --- |
| D1 | 中 | **README 与当前产品边界冲突**：README 把基准评测、RAG 评测、共享压测写成核心功能和亮点，而 PRD 和 AGENTS.md 已声明 2026-09-28 起这些功能全部停用、产品转向测试用例生成 Agent；README 里的 WS 路径还是 `/ws/agent?ticket`，实际已改为 `/ws/agent/v2`；目录结构缺 `media_mcp`、`tools` | 按当前定位重写 README 的“功能/亮点/架构”三节 |
| D2 | 中 | 文档体积失控：`API.md` 约 432KB，`PRD.md` 约 146KB；`AGENTS.md` 头部堆了 50 多条版本变更记录（约 75KB），AI Agent 和新人都难以快速获取有效规范 | 版本历史移到 `CHANGELOG.md`；AGENTS.md 只保留当前规范；API.md 按模块拆分，或由 OpenAPI 自动生成 |
| D3 | 低 | AGENTS.md 内部有自相矛盾的描述，例如 §1.2 写“Python Worker 执行三协议评测 / LightRAG / 派生压测”，§2 写“全栈六件套”，与当前服务拓扑不符；版本号 V2.49 重复出现两次 | 一次性校对 |
| D4 | 低 | 仓库根目录有临时文件入库：`.git-pr-body.txt`、`design-qa.md` | 删除或移入 `docs/` |
| D5 | 低 | README 的本地命令混用 PowerShell 写法（`$env:PYTHONPATH`），与 AGENTS.md 的 Bash 写法不一致 | 统一给出 Bash 和 PowerShell 两种写法 |

---

## 6. 改进路线建议

### P0（建议 1 周内）
1. **S1/S2**：生产启动守卫（默认密钥、口令、空 KEK 时拒绝启动）+ `server-setup.sh` 随机生成管理员口令。
2. **S3/S5**：`COOKIE_SECURE` 接入 compose；nginx 补安全响应头。
3. **S4**：SSH 密码不再落 sessionStorage。
4. **S8**：uvicorn 开启 `--proxy-headers`，修正限流和审计 IP。
5. **D1**：README 对齐当前产品边界。

### P1（建议 2 到 4 周）
1. **R1**：消除 async 路由里的同步 DB/行锁；ruff 启用 `ASYNC` 规则做持续防护。
2. **S6**：MarkdownView 接入 DOMPurify，补 XSS 单测。
3. **T3/E1/E2**：lightrag、media_mcp 测试纳入 CI；统一 Python 3.12；ruff 规则扩展到全部服务。
4. **M5/M6**：删除前端死代码；Mock 改为按需加载。
5. **R2/R3**：登录限流和审批单迁到 Redis；Redis 连接池改单例。

### P2（持续治理）
1. **M1–M4**：拆分上帝文件和超长函数；归档 benchmark/rag/stress 与旧 WS 栈。
2. **T1/T2/T4**：引入 Vitest 组件测试和覆盖率；补真实联调冒烟测试；给核心模块补测试。
3. **D2**：精简 AGENTS.md，拆分 API.md。
4. **M7/M8**：收敛重复工具函数；按目录清理 `any`。

---

## 7. 附：审查限制

- 后端 `ruff`/`pytest` 因本机 Python 3.11 且没有安装依赖而未执行，相关结论来自静态分析和 AGENTS.md 记录的门禁数据。
- 行号以基线提交 `0884772` 为准，后续改动可能导致偏移。
- 本报告不涉及运行时性能压测和渗透测试。

---

## 8. 修复记录（V1.1，分支 `fix/security-p0-hardening`）

### 8.1 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| S1 | 已修复 | 新增启动安全守卫：`APP_ENV=production`（Compose 默认）时，默认或短于 32 位的 `SECRET_KEY`、全新部署的弱引导口令直接阻止启动；存量管理员仍用默认口令时只告警。`server-setup.sh` 改为随机生成引导口令 |
| S2 | 部分处理 | KEK 为空时启动告警。派生算法**未改**：存量协议档密文由当前派生密钥加密，改算法前需要先有一套重新加密的迁移方案 |
| S3 | 部分处理 | `COOKIE_SECURE` 接入 Compose（此前宿主 `.env` 中的值根本传不进容器），生产未开启时启动告警。默认仍为 false：生产同时保留 HTTP(80) 入口，强制 Secure 会导致 HTTP 下无法登录 |
| S4 | 已修复 | SSH 密码改存页面内存（`utils/sshPasswordVault.ts`），不再写入 sessionStorage；登出时清空；升级时清理旧残留 |
| S5 | 已修复 | web Nginx 新增安全响应头片段与 `server_tokens off`；HTTPS 入口同样关闭版本号。未加 HSTS（生产保留 HTTP 入口，443 被占用） |
| S8 | 已修复 | 配置 `FORWARDED_ALLOW_IPS`（默认本机加私有网段），uvicorn 显式开启 `--proxy-headers`；`API_BIND_HOST` 真正接入端口映射 |
| D1 | 已修复 | README 按当前产品边界重写（定位为用例生成 Agent；评测、压测已停用；WS 路径改为 `/ws/agent/v2`；目录结构补齐） |

### 8.2 行为变化提示

- **API 端口默认只绑 127.0.0.1**：README 和 `.env.example` 早已这样描述，但 Compose 此前从未使用 `API_BIND_HOST`，实际绑定的是 0.0.0.0。需要从其它机器直连 `:8000` 或 Swagger 的环境，请在 `.env` 中显式设置 `API_BIND_HOST=0.0.0.0`。
- **生产启动守卫**：全新部署时如果 `.env` 中仍为示例 `SECRET_KEY` 或弱引导口令，API 会拒绝启动，日志会给出检查项编码（如 `SECRET_KEY_WEAK`）。仅本地体验时可设 `APP_ENV=development`。
- **SSH 密码**：刷新页面后需要重新输入。

### 8.3 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/api/app/startup_security.py`（新） | 启动安全守卫：致命项与告警项的分级判定，日志不回显密钥 |
| `backend/api/app/config.py` | 新增 `app_env` 配置 |
| `backend/api/app/main.py` | lifespan 最先执行配置检查；创建引导管理员前检查口令 |
| `backend/api/tests/test_startup_security.py`（新） | 守卫判定与 lifespan 接线，共 27 项用例 |
| `backend/api/entrypoint.sh` | uvicorn 显式 `--proxy-headers` |
| `docker-compose.yml` | 注入 `APP_ENV`、`COOKIE_SECURE`、`FORWARDED_ALLOW_IPS`；端口映射使用 `API_BIND_HOST` |
| `.env.example` | 补充上述变量说明，引导口令示例改为占位值 |
| `deploy/server-setup.sh` | 随机生成引导口令，写入 `APP_ENV=production` 与 `COOKIE_SECURE` |
| `frontend/security-headers.conf`（新）、`frontend/nginx.conf`、`frontend/Dockerfile` | 安全响应头片段，并在 server 与带 `add_header` 的 location 中引入 |
| `deploy/https/nginx.conf` | `server_tokens off` |
| `frontend/src/utils/sshPasswordVault.ts`（新） | SSH 密码页面内存保管、请求头编码、旧残留清理 |
| `frontend/src/api/http.ts`、`frontend/src/views/UserWorkspaces.vue` | 改用内存保管；登出时清空 |
| `frontend/tests/sshPasswordVault.test.mjs`（新）、`frontend/tests/e2e/workspaceSshPassword.spec.ts` | 单测 5 项；e2e 覆盖不写存储、刷新失效、旧残留清理 |
| `README.md`、`AGENTS.md` | 产品边界对齐；版本 V2.51 登记；初始管理员说明更正 |

### 8.4 门禁结果

- api：`ruff` 通过；`pytest` 2592 passed / 89 skipped（Python 3.12.14）。
- 前端：lint 0 error（238 条既有 warning，没有新增）；typecheck 和 build 通过；单测 173/173；e2e 169/169。
- 部署：单测 39 项；`bash -n` 全部通过；`docker compose config` 通过；迁移链只有一个 head。
- Nginx：用 `nginx:1.27-alpine` 执行 `nginx -t` 通过；`/`、`/assets/*`、`/api/*` 三类响应实测都带上了安全头。
- 代理 IP：用 uvicorn 0.34 中间件验证了单级反代、两级反代、客户端伪造 XFF、公网直连伪造 4 种场景，取到的都是真实客户端 IP。
- 未执行：worker 测试（本批没有改动 worker 代码）。

---

## 9. 修复记录（V1.2，分支 `refactor/p1-quality`）

### 9.1 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| M5 | 已修复 | 删除 `components/workflow/`（约 4.2k 行，全仓只有一处 CSS 注释提到它）、`ShareModal.vue`、`ErrorStrip.vue`、`types.ts` 中的 Workflow* 类型，以及 vite 里永不命中的 katex 分包规则。删完构建产物哈希与删除前一致，说明这些代码本来就没进产物 |
| M7 | 部分修复 | 两处重复的 `highlightMatch` 收敛到 `utils/render.highlightText`；`formatTime/formatBytes`、树宽拖拽、Fernet 解密等多份实现仍在，留待后续 |
| R1 | 部分修复 | `delete_session`（含 `SELECT ... FOR UPDATE`）、文件上传落库、AI 标题行锁三处改走 `asyncio.to_thread`，`task.cancel()` 保留在事件循环线程；`ws_tickets` 的 Redis 调用是短超时网络 IO，不在本次范围 |
| R3 | 已修复 | Redis 改共享客户端 + 故障冷却 30 秒：原实现每次握手新建连接池，Redis 故障时每条连接都要各自阻塞约 0.8 秒 |
| R5 | 已修复 | 5 处 `except Exception: pass` 补上日志和异常类型名（只记类型，不记正文，避免泄露上游内容） |
| E2 | 已修复 | `worker`、`lightrag`、`media_mcp` 三个目录**都没有 ruff 配置文件**，此前实际按 ruff 内置默认规则检查（只覆盖极少几类问题），等于没有 lint。现各自建 `pyproject.toml`，与 api/runner 统一为 `E,F,I,UP` + `target-version=py312` + `line-length=100`，顺手修掉 22 处 import 排序。`B`/`S`/`BLE`/`ASYNC` 扩展规则集未启用，留待后续 |
| S6 | 已修复 | 新增 `utils/sanitizeHtml`（DOMPurify）作为 v-html 的最后一道防线，`vue/no-v-html` 升级为 error，12 处确需使用的逐行注明原因 |
| E1 | 已修复 | worker 镜像 3.13→3.12，lightrag 3.11→3.12（CI 一直用 3.12 测，镜像与测试环境不一致） |
| T3 | 已修复 | CI 新增 `lightrag`、`media-mcp` 两个作业，worker 补 ruff。`media_mcp` 原来缺 `asyncio_mode`，4 个 async 用例**从未真正执行**（只报 “not natively supported”），补 `pytest.ini` 与 `requirements-dev.txt` 后通过 |
| M8 | 部分改善 | 删除死代码后前端显式 `any` 告警从 238 降到 194；`no-explicit-any` 仍是 warn，未升级为 error |
| D2/D4 | 未处理 | `design-qa.md` 仍被《AgentLoop 前端重写与联调计划》多处引用，直接删除会让文档链接失效；建议随 D2 的文档拆分（版本历史移入 CHANGELOG、API.md 拆分）一并处理，本批不动 |

### 9.2 顺带发现并修复的问题

质量报告原有清单之外，本次改动中发现两个真实缺陷：

1. **`highlightText` 的转义顺序错误**（原 `Cases.vue` / `Datasets.vue`）：先整体转义再做正则替换，导致搜 `amp`/`quot` 时 `<mark>` 标签被插进 `&amp;` 实体中间；而含 `& < "` 的关键词永远匹配不到原文。已改为在原文上切分、逐段转义。
2. **`media_mcp` 的 4 个 async 用例从未执行**：`pytest.ini` 没开 `asyncio_mode`，也没装 `pytest-asyncio`，测试只会报 `async def functions are not natively supported` 而非失败，CI 从未覆盖这部分。
3. **`worker`/`lightrag`/`media_mcp` 三个目录没有 ruff 配置**：执行 `ruff check .` 时按内置默认规则跑，只查极少数问题，`F401`/`F841` 这类常见问题不会报。建配置后立即暴露 22 处 import 排序问题（均为 `I001`，自动修复，无真实缺陷）。

### 9.3 行为变化提示

- **`vue/no-v-html` 现在是 error**：新增 `v-html` 必须先转义或经 `sanitizeHtml`，并按现有 12 处的方式逐行写明为什么安全，否则 lint 失败。
- **`highlightText` 语义更正确**：含 `&`、引号的关键词现在能命中了，之前匹配不到。
- **`ws_tickets` 的 Redis 冷却期**：Redis 故障后 30 秒内不再尝试建连，直接走进程内存去重。多副本部署下这 30 秒内的一次性票据校验只在各自进程内生效。

### 9.4 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `frontend/src/utils/sanitizeHtml.ts`（新） | DOMPurify 消毒入口，禁用 form/style/iframe 等标签，为新窗口链接补 noopener |
| `frontend/src/utils/render.ts` | `escapeHtml` 补单引号；新增 `highlightText`（原文切分 + 逐段转义） |
| `frontend/src/components/agent/MarkdownView.vue`、`components/dispatch/DispatchAuditDock.vue` | v-html 输出前统一走 `sanitizeHtml` |
| `frontend/src/views/Cases.vue`、`views/Datasets.vue`、`components/datasets/DatasetRow.vue`、`components/ProviderLogo.vue` | 复用共享转义/高亮；确需 v-html 处逐行注明原因 |
| `frontend/src/views/Dispatch.vue` | 删除本地重复的 `escapeHtml`，改用共享实现 |
| `frontend/eslint.config.js` | `vue/no-v-html` 由 off 改为 error |
| `frontend/vite.config.js` | 删除永不命中的 katex 分包规则 |
| `frontend/package.json` / `package-lock.json` | `dompurify` 声明为直接依赖（3.4.18，与既有 override 一致） |
| 删除：`frontend/src/components/workflow/*`、`components/modals/ShareModal.vue`、`components/common/ErrorStrip.vue` | 无引用死代码 |
| `frontend/src/api/types.ts` | 删除无人使用的 Workflow* 类型 |
| `backend/api/app/ws_tickets.py` | Redis 共享客户端 + 故障冷却 + `reset_redis_client` 夹具 |
| `backend/api/app/routers/sessions.py`、`routers/files.py`、`routers/ws.py` | 同步 DB IO 移入 `asyncio.to_thread`（新增 `_load_deletable_session`、`_apply_session_soft_delete`、`_persist_stored_file`、`_apply_ai_title`） |
| `backend/api/app/profile_check.py`、`profile_probe.py`、`profile_tool_probe.py`、`session_connections.py`、`agent/graph.py` | 吞异常处补日志与异常类型名 |
| `backend/worker/Dockerfile`、`backend/lightrag/Dockerfile` | Python 版本统一到 3.12 |
| `backend/worker/pyproject.toml`、`backend/lightrag/pyproject.toml`、`backend/media_mcp/pyproject.toml`（新） | 统一 ruff 规则集（此前无配置，按内置默认规则等于未 lint）；worker 同时登记 pytest pythonpath |
| `backend/media_mcp/pytest.ini`、`requirements-dev.txt`（新） | 开启 asyncio 模式，补测试依赖 |
| `.github/workflows/ci.yml` | 新增 `lightrag`、`media-mcp` 作业；worker 补 ruff |
| 测试：`frontend/tests/renderHighlight.test.mjs`（新）、`tests/e2e/sanitizeHtml.spec.ts`（新）、`backend/api/tests/test_ws_tickets.py`、`tests/test_agent_title.py` | 新增 6 项高亮转义、2 项浏览器端消毒、3 项 Redis 共享/冷却、1 项行锁线程归属用例 |
| `AGENTS.md`、本文件 | 版本 V2.52 登记与本节修复记录 |

### 9.5 门禁结果

- api：ruff 通过；pytest 2582 passed / 89 skipped。
- worker：ruff 通过；pytest 98 passed（用临时 PostgreSQL 16 容器）。
- runner：44 passed / 1 skipped；lightrag：46 passed；media_mcp：5 passed。五个 Python 服务均按统一规则跑 ruff，全部通过。
- 配置自检：在各服务目录放入 `import os` + 未使用变量，`F401`/`F841` 均能报出，证明新配置确实生效（而非退回默认规则）。
- 部署：单测 39 项通过。
- 前端：lint 0 error（194 条既有 warning，比修复前少 44 条）；typecheck、build 通过；单测 179/179；e2e 171/171。
- 回归守卫自检：把 `asyncio.to_thread` 换成同步执行后，新增的行锁线程归属用例确实失败，证明该用例有区分能力。
- 未执行：lightrag 镜像构建（本机 BuildKit/buildx 不可用），改为在 Python 3.12 环境下按 `requirements.txt` + `constraints.txt` 完整解析安装并跑测试，确认 3.12 下依赖可解析。

---

## 10. 优化记录（V1.3，分支 `refactor/p2-optimization`，基线 `origin/main@a14fb9a`）

### 10.1 线上故障根因：用例生成单批超时

2026-11-30 线上唯一一次用例生成任务（1522 字、60 条）失败：`split_sections` 只认 2–4 级 Markdown 标题，无标题文本退化为 1 段；`testcase.py` 对单段直接构造「全文 60 条」**一批**。该批输出预算封顶 16384（按 420 token/条只够约 34 条），单次调用 280s 未返回，且单批 TIMEOUT 被误归为 `UPSTREAM`「1/1 批失败」。页面生成路径（`case_preview.generate_candidates`）完全没有分批，问题更彻底。

### 10.2 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| G1 用例生成单批 | 已修复 | 新增 `casegen.plan_generation_batches`：先分节，再按条数拆成每批 ≤15 条；多节时每节至少 6 条且总数受 80 约束（旧口径 2–5 节时每节封顶 10，60 条永远达不到）。无标题需求的子批次各分配一段需求条目（`focus`），减少跨批重复；按长度切出的「第 N 段」/合并节不再当 `module` 强加给模型 |
| G2 部分成功与归因 | 已修复 | `case_preview.run_generation_batches` 作为 API 与 Worker 共用执行器：最多 3 批并发、单批 180s、整单墙钟截止；任一批失败只损失该批；全部失败按真实原因返回 `TIMEOUT` / `BUDGET_EXCEEDED` / `VALIDATION` / `UPSTREAM`。页面候选 `checks` 追加 `partial_generation`（warning），任务时间线写明成功批次与失败原因 |
| G3 截断输出全丢 | 已修复 | `casegen.salvage_cases` 从被截断的 JSON 数组中保留已完整的用例对象；重试剩余时间不足 30s 时不再重试 |
| G4 无墙钟时限 | 已修复 | Worker `protocol._post_json` 分块读取并按墙钟截止；`urlopen` 的 timeout 只约束单次 socket 读，慢速吐字的上游可让任务永远 running。读到一半断开（`IncompleteRead` 等）归为 `UPSTREAM` 而非 `INTERNAL` |
| G5 页面任务租约 | 已修复 | `CASE_AI_LEASE_SECONDS` 由 420s 改为覆盖最坏执行时长；生成/对比的截断重试统一交给批次执行器，不再叠加两层重试 |
| G6 超 80 整单失败 | 已修复 | 计划总数受 `MAX_COUNT` 约束，合并后先去重再按配比裁剪，不再因多批合计略超 80 把已生成用例整单判失败 |
| F1 工作区弹窗截断 | 已修复 | `UserWorkspaces.vue` 的 `.modal-card` 无 `max-height/overflow`，1280×720 下 SSH 新建表单的「立即创建」被挤出视口（`7235333` 引入，主干 e2e 稳定复现）。背板可滚动、卡片限高并内部滚动、宽度自适应；新增 `workspaceModalOverflow.spec.ts` 覆盖 1280×720 与 360 宽 |
| F2 前端竞态 | 已修复 | `loadWorkspaces`（旧响应可误关当前文件）、`CaseAssets`、`NotificationCenter`、`CasegenQuality` 加请求序号，只采纳最后一次响应 |
| F3 统计误伤列表 | 已修复 | `CaseAssets` 统计接口失败不再清空已加载列表，也不再把已成功的标签保存报成「保存标签失败」 |
| F4 监听泄漏 | 已修复 | `Cases.vue`、`DatasetTreeSidebar.vue` 拖拽中卸载时解绑 `window` 的 mousemove/mouseup |
| F5 剪贴板 | 已修复 | 11 处直接调用 `navigator.clipboard` 统一走 `utils/clipboard.copyText`：HTTP 入口不再报错或「假成功」，复制结果如实提示 |
| F6 存储异常 | 已修复 | `getDataMode()` 访问 `localStorage` 抛 `SecurityError` 时收敛为 live，不再让所有 API 调用在发出前失败 |
| F7 生产包含 mock | 已修复 | mock 开关改由 `vite.config.js` 注入编译期字面量 `__MOCK_ENABLED__`，生产构建静态剔除 155 处 mock 分支与 `mockData`；入口 chunk 480,845 B → 442,650 B（gzip 152,363 → 141,195），产物中不再含演示数据与示例内网地址。dev server 与 `VITE_ENABLE_MOCK=1` 演示构建行为不变 |
| F7b 登录页与调度 mock 残留 | 已修复（2026-12-15） | 移除登录页模板中的演示账号口令；`Dispatch.vue` 的 mock 模式与演示工单改为编译期 `__MOCK_ENABLED__ ? ... : ...`，生产产物经 `npm run check:bundle` 确认不含演示凭据与 mock 标识，并接入 CI |
| F8 错误文案 | 部分改善 | 新增 `utils/error.getErrorMessage(unknown)`；本批涉及的文件改为 `catch (err: unknown)`，前端 `any` 告警 194 → 187。其余存量 `catch (err: any)` 留待按目录治理 |
| B1 v2 标题行锁 | 已修复 | `loop_service._maybe_schedule_title` 的行锁与提交改走 `asyncio.to_thread`（与 V1.2 修过的 v1 实现同构，此前 v2 照抄了旧写法） |
| B2 审批 TTL 扫描 | 已修复 | 每 30s 自动执行的审批过期扫描，行锁与逐卡提交移入线程池 |
| B3 内存无界增长 | 已修复 | 远程命令执行结果的内存回退加 900s 过期与 500 条上限（与 Redis 路径一致）；登录限流超过上限时淘汰最早失败的身份（旧逻辑只删 5 分钟外的记录，短时大量组合可持续增长） |
| B4 缺索引 | 已修复 | 迁移 `e6b2f4a8c1d3`：`audit_logs(ts)`、`messages(created_at)`、`agent_events(type, created_at)`、`case_items(case_set_id, sort_order)`，均对应每次请求都会执行的排序/区间查询 |
| B5 附件 N+1 | 已修复 | 会话历史一次批量取回全部附件元数据（`prefetch_history_files`），不再逐条消息查文件表 |
| B6 令牌缺 sub | 已修复 | 签名合法但缺 `sub` 的令牌返回 401，此前 `payload["sub"]` 抛 `KeyError` → 500 |
| B7 DOCX 实体膨胀 | 已修复 | 解析附件 DOCX 前拒绝含 `<!DOCTYPE` / `<!ENTITY` 的正文（Word 从不生成 DTD），防止 billion laughs 打满进程内存 |

### 10.3 行为变化提示

- **用例生成调用次数变多、单次变小**：60 条从 1 次调用变为 4 次（3 路并发），每批输出预算约 8.3K；总 token 用量与之前接近，但单批超时只损失该批。
- **页面候选可能带 `partial_generation` 警告**：部分批次失败时候选数会少于目标，采纳前可见原因。
- **错误码更准确**：全部超时报 `TIMEOUT`（此前多为 `UPSTREAM`），便于监控区分。
- **生产包不再支持 `?data=mock`**：此前已由运行时开关禁用，现为编译期剔除；演示构建仍可用 `VITE_ENABLE_MOCK=1`。

### 10.4 未处理（需要单独排期）

以下问题有明确证据，但改动面大或需要架构决策，本批不动：

- WS v2 每帧做一次 DB 授权、流式期间每 100ms 取一次会话行锁（`ws_v2.py` / `loop_service.read_stream` / `agent_events._transaction`）；
- 每条持久事件一次 `UPDATE + INSERT + COMMIT` 且在事件循环内（`routers/ws.py:_emit_persistent`）；
- 每个活动回合独占一条 PG 连接、池上限 30（`db.py` / `SessionLog.claim`）；
- 数据集/用例 Excel 上传的解析、行锁与逐行写入仍在 async 路由中；覆盖检查、ai-fill 等同步 LLM 调用占用线程池 120–240s；
- `LoopService.entries` 只在 `close()` 回收，按会话数线性增长；
- 会话列表、会话消息、报告明细等接口无分页上限。

### 10.5 门禁结果

- 迁移链：唯一 head `e6b2f4a8c1d3`，共 48 个迁移；新迁移在 PostgreSQL 16 上 upgrade → downgrade → upgrade 验证通过。
- api：ruff 通过；pytest 2703 passed / 16 skipped（基线 2690，新增 13 项）。
- worker：ruff 通过；pytest 103 passed（基线 98）。runner 44 passed / 1 skipped；lightrag 46；media_mcp 5。
- 部署：单测 39 项；`bash -n` 全部通过。
- 前端：lint 0 error（187 条既有 warning，比修复前少 7 条）；typecheck、build 通过；单测 179/179；e2e 179/179（基线主干 176 passed / 1 failed，失败项即 F1 弹窗回归，本批修复并新增 2 项）。
- 回归守卫自检：把弹窗 CSS、审批扫描、v2 标题三处修复分别临时还原后，对应新增用例均失败，证明用例有区分能力。

---

## 11. 优化记录（V1.4，分支 `refactor/p3-optimization`，基线 `origin/main@b440ac4`）

本轮处理第 10.4 节列出的未处理项，改动不涉及 REST/WS 字段。

### 11.1 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| W1 WS v2 逐帧授权 | 已修复 | `WsV2Connection` 发送侧与轮询侧复用 1 秒内的授权结果（`access_ttl`），流式增量帧不再逐帧查库；命令路径每次实时授权并刷新缓存，撤权最迟 1 秒对下一帧生效。trace 诊断帧与已订阅 trace 的轮询保持逐次实时授权，契约「撤权立即停止 trace」不变 |
| W2 只读轮询加行锁 | 已修复 | `SessionLog.bridge_worker` 先做不加锁的只读预检（outbox 是否有新事件、终态任务是否缺结束/报告帧），无事可做直接返回；有待补帧才进入 `FOR UPDATE` 事务，锁内复核逻辑不变。此前每个订阅连接流式期间约每 100ms 取一次 `sessions` 行锁，与 Runtime 写事实争锁 |
| W3 回合独占请求池 | 已修复 | 新增 Agent 回合写者专用连接池 `writer_engine`（默认 20，`DB_WRITER_POOL_SIZE`），与 REST/WS 请求池（10+20）隔离。此前约 30 个并发回合即占满请求池，全站请求 30 秒后超时 |
| W4 上传阻塞事件循环 | 已修复 | 数据集 JSONL/CSV 上传（最多 50MB、2 万行）与用例 Excel 导入的解析、行锁等待和逐行写入移入线程池 |
| W5 附件解析阻塞 | 已修复 | v2 提交时附件校验、拷贝与 PDF/DOCX/XLSX 解析移入线程池 |
| W6 运行时无界增长 | 已修复 | `LoopService` 在最后一个订阅者离开且回合结束、写者已归还、无待回答交互时回收进程内 Runtime（并关闭其审批 broker 会话）；回合在所有连接离开后才结束时由清理任务回收。下次订阅按原路径重建，持久状态在数据库中 |
| W7 标题回填全量读 | 已修复 | 会话列表的标题回填改用 `DISTINCT ON` 每个会话只取首条用户消息，此前读回这些会话的全部用户消息 |
| W8 报告明细大字段 | 已修复 | `/api/reports/{id}/samples` 聚合与过滤时延迟加载 `raw`（单条可达 32KB），只为当前页一次性补读 |
| F9 前端类型债 | 已改善 | 102 处只读取 `message` 的 `catch (err: any)` 机械替换为 `catch (err: unknown)` + `getErrorMessage`，语义不变；剩余 14 处读取 `status/fields/code` 的保留原样。`no-explicit-any` 告警 187 → 85 |
| F10 重复格式化 | 部分修复 | 6 份逐字相同的 `formatTime` 收敛到 `utils/format.formatTimestamp`；删除全仓零调用的 `formatLatency`、`formatFileSize`。语义不同的本地实现（相对时间、视频秒数、epoch 秒）保留 |

### 11.2 行为变化提示

- **撤权生效时间**：成员被禁用或会话改为私有后，普通语义帧最迟 1 秒内停止下发（此前为下一帧）；命令、订阅与 trace 仍即时生效。
- **新增配置**：`DB_POOL_SIZE`、`DB_MAX_OVERFLOW`、`DB_WRITER_POOL_SIZE` 接入 Compose 与 `.env.example`，默认合计 50 条连接，低于 PostgreSQL 默认 `max_connections=100`。
- **空闲运行时回收**：对用户不可见；同一会话下次订阅会重新构建运行时（编译图约毫秒级）。

### 11.3 仍未处理

- v1 旧 WS 栈（`routers/ws.py`）每条持久事件的同步提交仍在事件循环内。前端与线上会话已全部使用 v2（生产 `engine_version` 统计全为 `agent_loop_v2`），建议直接排期下线 v1 栈，而不是继续优化；
- 覆盖检查、ai-fill 等同步 LLM 接口仍占用线程池，建议改为与 `ai-generate` 一致的 202 入队；
- 会话消息接口（`GET /api/sessions/{id}/messages`）仍全量返回；需要前端配合分页，属契约变更。

### 11.4 门禁结果

- 迁移链：唯一 head `e6b2f4a8c1d3`（本轮无迁移）。
- api：ruff 通过；pytest 2710 passed / 16 skipped（基线 2703，新增 7 项：ACL 短时复用、空闲桥接不加锁、写者池路由、标题回填 DISTINCT ON、报告分页补读 raw、空闲运行时回收两项）。
- worker 103 passed；runner 44 passed / 1 skipped；lightrag 46；media_mcp 5。五个 Python 服务 ruff 全部通过。
- 部署：单测 39 项；`bash -n` 全部通过；`docker compose config` 通过。
- 前端：lint 0 error（85 条 warning，修复前 187）；typecheck、build 通过；单测 184/184（新增 3 项）；e2e 179/179。
- 回归守卫自检：分别临时还原 ACL 缓存、桥接预检、运行时回收三处修复，对应新增用例均失败。

---

## 12. 优化记录（V1.5，分支 `refactor/p4-optimization`，基线 `origin/main@91bd5fa`）

### 12.1 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| C1 同步模型接口占满线程池 | 已修复 | 覆盖检查、AI 补全、数据集合成、黄金 QA 生成四个同步路由在请求线程里等待模型 120–240 秒，与登录、列表、鉴权共用 Starlette 的 40 线程池。新增进程内并发闸门 `llm_client.sync_model_slot`（默认 8，`SYNC_MODEL_CONCURRENCY`），只包住模型调用本身；名额占满且 2 秒内无空出时返回 429 `RATE_LIMITED`，不再拖垮整站。会话标题等后台调用不占名额 |
| C2 删除草稿不释放任务 | 已修复 | `DELETE /api/case-sets/{id}` 此前只打软删标记，待确认任务仍停在 `awaiting_case_confirm`；一个会话同时只能有一个未完成任务，用户删掉草稿后 72 小时内无法在该会话再次生成。现在删除 `generated` 草稿时按 CaseSet→Task 锁序同步取消任务，并写入审计 |
| C3 黄金 QA 摘录读全文 | 已修复 | 生成黄金 QA 时每篇正文（上限 20MB）全文读入内存，实际只用前 2000 字。改为在数据库里截取前缀与长度、排除空正文并按预算限制读取篇数；开头空白超过 200 字的罕见情况回读该篇全文。真实 PostgreSQL 上与旧实现逐字节一致（含前导空白、预算截断、截断标记） |
| C4 远程命令线程无上限 | 已修复 | 每次确认远程命令都新开线程（各占一条 SSH 连接与数据库会话），无并发上限。增加 8 个执行名额，先占名额再消费审批单：已满时返回 429 且审批单保留，可稍后再确认；任何失败路径都归还名额 |
| F11 前端 catch any 清零 | 已修复 | 剩余 13 处读取 `status/fields/code` 的 `catch (err: any)` 改为 `unknown`，新增 `getErrorStatus`、`getErrorFields` 类型安全取值；全仓 `catch (x: any)` 为 0。lint 告警 85 → 72 |

### 12.2 行为变化提示

- **新的 429 场景**：并发 AI 请求超过 8 个、或同时执行的远程命令超过 8 条时，用户会看到「当前 AI 请求较多 / 正在执行的远程命令过多，请稍后再试」。前端已有 `RATE_LIMITED` 文案映射，无需改动。
- **删除待确认草稿会取消任务**：任务中心里该任务变为「已取消」，会话可以立刻重新发起生成。已入库用例集的删除行为不变。

### 12.3 仍未处理

- v1 旧 WS 栈下线（需单独评估并更新 `tools/harness-ws-probe`，它仍按 `/ws/agent` 收发）；
- 会话消息接口全量返回（前端当前未调用 `getMessages`，v2 走 WS 快照；建议确认无外部调用后直接下线或加上限）；
- 前端剩余 66 处 `any` 集中在 `api/types.ts`、`http.ts` 与图表/调度组件；`AgentWorkspace`、`AgentComposer` 有 6 处直接修改 props（`vue/no-mutating-props`），属组件数据流设计问题，需单独重构。

### 12.4 门禁结果

- 迁移链：唯一 head `e6b2f4a8c1d3`（本轮无迁移）；`docker compose config` 通过。
- api：ruff 通过；pytest 2718 passed / 16 skipped（基线 2710，新增 8 项：并发闸门 3 项、删除草稿取消任务 2 项、黄金 QA 摘录等价 1 项、远程命令名额 2 项）。
- worker 103；runner 44 / 1 skipped；lightrag 46；media_mcp 5；部署单测 39。
- 前端：lint 0 error（72 条 warning）；typecheck、build 通过；单测 185/185；e2e 179/179。
- 回归守卫自检：分别临时还原并发闸门、删除取消任务、远程命令名额三处修复，对应新增用例均失败。

---

## 13. 优化记录（V1.6，分支 `refactor/p5-optimization`，基线 `origin/main@5df3627`）

### 13.1 处理状态

| 编号 | 状态 | 处理方式 |
| --- | --- | --- |
| M4 停用功能残留 | 已修复（Worker 部分） | 基准评测、RAG 评测、压测自 2026-09-28 停用，主循环只领取 `testcase`，但执行器仍随镜像发布。删除 `benchmark`、`rag`、`stress`、`stress_spawn`、`eval_graph`、`judge`、`scoring`、`sampling` 8 个模块（约 2100 行）及对应 6 个测试文件与 API 侧按路径加载 Worker 评分器的 `test_scoring.py`；Worker 依赖去掉 `langgraph`。在不含 `langgraph` 的全新 Python 3.12 环境中安装 `requirements.txt` 后 Worker 全部测试通过 |
| M4-b 无效的压测停止重试 | 已修复 | 压测引擎容器已于 V2.44 从 Compose 下线，但 Worker 每 30 秒仍对其地址发停止请求（每次最多阻塞 5 秒），API 取消运行中压测时还会登记 `stress_stop_pending` 供 Worker 重试。两端一并删除，遗留任务按普通取消收尾 |
| M4-c API 死分支 | 已修复 | `create_task` 在 `assert_task_creation_allowed`（只放行 testcase）之后仍保留压测父任务校验与评测数据集版本快照分支，永远不可达，删除 |
| W9 Worker 空闲轮询 | 已修复 | 主循环固定每秒一轮，空闲时每轮约 7 次查询（节点状态、调度设置、三条队列领取、运行数统计）。改为空闲指数退避（1s → 5s，倍率 1.5），领到任何工作立即回到 1s；新任务最多晚 5 秒被领取 |
| F12 组件改写 props | 已修复 | `vue/no-mutating-props` 6 处：`AgentWorkspace` 直接改写父组件传入的会话标题与 store 内部映射，改为 `session-title` 事件交给 `Agent.vue` 更新，store 新增 `adoptDraft`、`markControlled` 方法；`AgentComposer` 编辑 store 持有的草稿对象改为经 `computed` 引用显式写入。lint 告警 72 → 66 |

### 13.2 行为变化提示

- **Worker 镜像变小**：不再安装 `langgraph` 及其依赖。
- **新任务领取延迟**：Worker 空闲超过几秒后，新提交的用例生成任务最多等 5 秒被领取（此前 1 秒）。
- **遗留压测任务**：被取消时不再尝试联系已下线的压测引擎，日志里不再出现每 30 秒一次的停止失败告警。

### 13.3 仍未处理

- API 侧仍保留停用功能的只读路由（报告、数据集、知识库历史）与 `TaskCreate` 中旧 kind 的字段校验；DB 的 `ck_tasks_kind` 仍允许 4 种类型以兼容历史行，需要数据迁移方案后再收窄；
- v1 旧 WS 栈与 `tools/harness-ws-probe`；
- 前端剩余 66 处 `any`，集中在 `api/types.ts`、`http.ts`、`McpToolModal`、`Report`、调度星图组件。

### 13.4 门禁结果

- 迁移链：唯一 head `e6b2f4a8c1d3`（本轮无迁移）；`docker compose config` 通过。
- worker：ruff 通过；pytest 60 passed（删除停用执行器测试 45 项，新增空闲退避 2 项）；在不含 `langgraph` 的全新环境中同样通过。
- api：ruff 通过；pytest 2710 passed / 16 skipped（删除 `test_scoring.py` 8 项，改写 1 项压测取消断言）。
- runner 44 / 1 skipped；lightrag 46；media_mcp 5；部署单测 39。
- 前端：lint 0 error（66 条 warning）；typecheck、build 通过；单测 187/187（新增 2 项）；e2e 179/179。
- 回归守卫自检：临时把主循环改回固定 1 秒等待，新增的空闲退避用例失败。
