# AI 测试与评估平台 — 上线运维手册（备份恢复 / 监控告警 / 回滚）

> 版本：V1.1 ｜ 审查日期：2026-12-19
> 适用范围：Linux + Docker Compose 生产拓扑（`/opt/ai-eval-platform`），与
> `AI测试与评估平台-生产审查整改与安全部署方案.md`、`AI测试与评估平台-备用自动部署方案.md` 配套。
> 本手册不新增 REST/WS 契约或数据库迁移；命令中的 `<...>` 需按实际环境替换，禁止把密钥值写入工单或日志。

## 1. 上线前只读检查

```bash
cd /opt/ai-eval-platform
git status --short; git branch --show-current; git rev-parse HEAD
cat .deploy-success-sha 2>/dev/null
docker compose ps
# 关键配置存在性（只输出长度/设置状态，不打印密文）
python3 - <<'PY'
from pathlib import Path
secret_keys = {"SECRET_KEY","POSTGRES_PASSWORD","BOOTSTRAP_ADMIN_PASSWORD","KEY_ENCRYPTION_KEY",
               "RUNNER_INTERNAL_TOKEN","LIGHTRAG_API_KEY","PLATFORM_MODEL_API_KEY"}
plain_keys = {"APP_ENV","API_BIND_HOST","API_DOCS_ENABLED","COOKIE_SECURE","CORS_ORIGINS",
              "MODEL_BLOCK_PRIVATE_ENDPOINTS","MODEL_ALLOWED_PRIVATE_HOSTS",
              "AGENT_CHECKPOINTER","AGENT_HITL_STRICT_PG","HYBRID_ENGINE_ENABLED",
              "AGENT_DRILL_SANDBOX_ENABLED"}
vals = {}
for line in Path(".env").read_text(encoding="utf-8").splitlines():
    s = line.strip()
    if s and not s.startswith("#") and "=" in s:
        k, v = s.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
for k in sorted(secret_keys):
    v = vals.get(k, "")
    print(f"{k}: {'set' if v else 'EMPTY'} len={len(v)}")
for k in sorted(plain_keys):
    print(f"{k}={vals.get(k, '<missing>')}")
PY
```

- 生产 DNS/证书与访问范围：面向非信任网络时必须先完成可信 HTTPS 网关、`COOKIE_SECURE=true` 与端口收口；仅内网时必须有 VPN/安全组/白名单证据。
- 外部端口（从受权测试主机）：8000、5432、6379、9621、8001、8002 不得公网可达。
- Runner：在目标 Linux 主机或 CI 手动触发 `Runner namespace validation`（`deploy/check-runner-isolation.sh`），记录通过结果。
- 发布计划：`python3 deploy/plan_services.py --base <生产成功标记> --target HEAD --format json`；首次跨 15 个提交升级会全量构建 6 个镜像。

## 2. 备份与恢复

### 2.1 安装定时备份（建议 root 每日低峰）

```bash
install -m 700 -d /var/backups/ai-eval-platform /etc/ai-eval-backup
cat > /etc/ai-eval-backup/env <<'EOF'
# 仅 root 可读；必须配置 age 或 gpg 公钥之一
# 二选一：使用 age 保持下面一行生效；只用 gpg 时注释掉 AGE 行并取消 GPG 行注释
BACKUP_AGE_RECIPIENT=age1...
# BACKUP_GPG_RECIPIENT=<keyid>
BACKUP_ROOT=/var/backups/ai-eval-platform
BACKUP_RETENTION_DAYS=7
# 可选：异地同步命令，$1 为本次备份目录；失败会使脚本返回非零触发告警
# BACKUP_UPLOAD_CMD='rclone copy "$1" remote:ai-eval-backup/ && rclone check "$1" remote:ai-eval-backup/'
EOF
chmod 600 /etc/ai-eval-backup/env
cat > /etc/cron.d/ai-eval-backup <<'EOF'
15 3 * * * root set -a; . /etc/ai-eval-backup/env; set +a; /opt/ai-eval-platform/deploy/backup.sh >> /var/log/ai-eval-backup.log 2>&1
EOF
chmod 644 /etc/cron.d/ai-eval-backup
```

`deploy/backup.sh` 默认加密后的实际产物为 `postgres.sql.gz.age`（或 `.gpg`）、`files.tar.gz.age`（或 `.gpg`）与未加密的 `manifest.txt`（UTC 时间、Git 提交、Alembic 版本、明文归档 SHA-256）；仅本地演练设 `BACKUP_ALLOW_UNENCRYPTED=1` 时才保留 `.gz` 明文。备份目录默认位于 `/var/backups/...`，不要放在 `./data` 下。

### 2.2 恢复演练（在隔离主机执行，禁止直接覆盖生产）

1. 解密（按备份时的加密方式，age 或 gpg 二选一）：
   ```bash
   age -d -i <private-key> -o postgres.sql.gz postgres.sql.gz.age
   age -d -i <private-key> -o files.tar.gz files.tar.gz.age
   # gpg: gpg --batch --decrypt --output postgres.sql.gz postgres.sql.gz.gpg
   ```
2. 启动空白 `pgvector/pgvector:0.8.0-pg16` 实例，导入数据库并校验：
   ```bash
   gunzip -c postgres.sql.gz | docker exec -i <restore-pg> psql -U postgres -d postgres -v ON_ERROR_STOP=1
   docker exec <restore-pg> psql -U aieval -d aieval -Atc 'SELECT version_num FROM alembic_version'
   ```
3. 解压 `files.tar.gz` 到临时目录，核对工作区/上传样例文件与 `.env` 可读；核对关键表行数、样例用例与登录。
4. 记录恢复耗时（RTO）、恢复点（RPO）、Alembic 版本与结果；演练完成后销毁临时卷。
5. 上线前至少确认一份迁移前 dump 通过 `gzip -t`；生产升级前 `deploy.sh` 仍会自动备份到 `./data/backups`。

## 3. 监控与告警

仓库不内置常驻监控进程；至少配置以下外部探活/告警（可由主机 cron 调用企业微信/钉钉 webhook）：

| 检查项 | 命令/阈值 | 告警条件 |
| :--- | :--- | :--- |
| API 就绪 | `curl -fsS -m 5 http://127.0.0.1/api/ready` | 连续 3 次非 200 |
| Web 入口 | `curl -fsS -m 5 -o /dev/null http://127.0.0.1/` | 非 200 或超时 |
| 容器状态 | `docker compose ps` / `docker inspect` 健康字段 | 任一带 healthcheck 容器 `unhealthy` 或退出 |
| 磁盘水位 | `df -h / /var/lib/docker /opt/ai-eval-platform` | 可用 <20% 或 /data 增长异常 |
| 备份 | 最近备份时间与脚本退出码 | 超过 24h 无新备份或非零退出 |
| 部署停滞 | `auto-deploy.log` 中“待部署”与 `.deploy-success-sha` | 主干新提交超过约定时限未上线 |
| 证书到期 | `openssl x509 -enddate -noout -in data/https/server.crt` | 剩余 <30 天 |

- 访问日志：Nginx 使用 `main_safe` 格式只记 `$uri`，uvicorn 已加 `--no-access-log`；如仍需集中日志，采集容器 stdout 前确认不包含请求查询串或业务正文。
- 故障注入验收：在预发停止 API 容器，确认告警 5 分钟内送达；备份脚本配置错误/上传失败也必须能被 cron 邮件或包装告警捕获。

## 4. 发布、排空与回滚

### 4.1 发布行为

- `deploy.sh` 在更新前先排空 API Agent 回合（`.agent-deploy.lock` 排他锁），再在 `UPDATE_SERVICES` 包含 `worker` 时等待 `tasks/case_ai_jobs/dataset_imports` 在途任务清零；Worker 领取前尝试共享锁，部署期间不领新任务。
- 更新后依次校验 API `/api/ready`、Worker 心跳、**经 web 入口**的首页与 `/api/health.commit`（仅本轮重建 API 时要求 commit 等于目标提交；仅更新 web/worker 时 API 保持上一成功镜像），全部通过才写成功标记。
- 若本轮不重建 Runner 且已持有部署准入锁，部署会调用 `POST /executions/recycle`（经 `python -m runner.recycle`）回收空闲收据并轮换代次；仍有运行中执行时只告警、不阻塞部署。
- `.env` 变更不会自动触发服务重建：修改后按需 `docker compose up -d <service>`，避免无关变更引发代价较大的全量构建。

### 4.2 迁移版本核对与回滚

在待发布工作树的仓库根目录执行 `python tools/check_migration_heads.py`。在运行中的 API 容器执行 `docker compose exec -T api alembic current`，核对实际版本。下表按 2026-12-19 已发布的迁移记录列出，后续允许在这条链上追加迁移。

| 当前版本 | 核对与处理 |
| --- | --- |
| `e596cd73d8ce` | 先在隔离副本验证升级。下一步 `7f3c4d9e2a11` 增加角色拒绝计数、查询索引与作业能力字段，既有评审作业应回填为 `case_set:review`。 |
| `7f3c4d9e2a11` | 下一步 `c8f4a7e2b901` 创建 `pilot_feedback`。如果表已存在，先核实版本来源，避免重复建表。 |
| `c8f4a7e2b901` | 已有反馈表和角色计数表。本次对齐复用已发布版本，无需重复迁移、改写版本号或回填反馈。 |
| 本地未发布的 `f4a7c2d9e1b6` | 该分支曾单独建反馈表，缺少角色迁移。先备份并保留原迁移脚本。可丢弃的测试库可另建空库重放主干迁移。需保留数据时先在副本核对反馈行、外键、唯一索引及作业能力列，单独评审迁移方案，禁止直接 `stamp head` 或删表重建。 |

1. 记录现场：`cat .deploy-success-sha`、`.deploy-images.env`、当前 `HEAD`、最近备份；若备用巡检在 `local` 模式，先 `echo actions > .deploy-mode`。
2. **优先回退业务改动**。在修复分支撤回有问题的业务逻辑，保留所有已执行迁移文件与部署保护，核对新旧作业能力字段后走 PR、CI 和发布流程。
3. **核对目标镜像能识别实际数据库版本**。旧镜像启动时会执行 `alembic upgrade head`，缺少已执行迁移会触发未知版本错误。禁止照搬旧版的 `downgrade 8b70d6c1a9f2`。从 `c8f4a7e2b901` 退到该版本会删除反馈表、角色计数表、作业能力字段和 `verified_current` 证据。确需恢复数据库时，先暂停写入与消费，保存最新备份，按 §2.2 在隔离库验证恢复并核算备份点后的写入，获准后再切换。
4. 应急本地回退（仅在 CI 不可用且已完成上一步数据库处理后）：先备份工作区本地改动，`git reset --hard <PREV_GOOD_SHA>`，使用与当前树兼容的 `deploy.sh`/助手脚本执行精确目标部署；本机本地构建前脚本会清除继承的 GHCR 标签，避免旧源码被打上坏提交 tag。禁止 `docker compose down -v`。
5. 回滚后按 §1/§5 验证 `/api/health.commit`、入口、任务与备份；保留时间线记录。

## 5. 上线后验收要点

- Deploy 成功且 `.deploy-success-sha` = 目标 SHA；经 web 入口 `/api/health` commit 一致；`/api/ready` 200；全部容器 running/healthy。
- 安全：外部仅计划端口可达；`/docs` 不可访问；安全头齐全；全 HTTPS 时 Cookie 带 `Secure`/`HttpOnly`。
- 数据：定时备份与异地副本可查；恢复演练完成并记录 RTO/RPO。
- 业务冒烟：登录 → WS v2 连接 → 小规模用例生成 `queued→succeeded` → 草稿可查看；知识库查询、上传、通知、审计正常。
- 观察 30–60 分钟：无 OOM/重启；磁盘与连接水位正常；错误日志无新增 `ERROR/Traceback`；告警通道可送达。

## 修改文件与作用清单（V1.0）

- `deploy/backup.sh`：数据库/业务文件/`.env` 加密备份、清单、保留期与异地上传钩子。
- `deploy/drain-agents.sh`、`deploy/deploy.sh`：新增 `drain_worker_tasks`/`recycle_idle_runner`/`verify_entry_health`，覆盖 Worker 排空、Runner 收据回收与入口冒烟（仅本轮重建 API 时比较 commit）。
- `backend/worker/app/deploy_guard.py`、`main.py`、`dispatch_presence.py`：Worker 共享部署锁与 SIGTERM 优雅停机。
- `backend/runner/main.py`、`recycle.py`：空闲执行收据轮换与 `/executions/recycle`。
- `backend/shared/error_log.py`、API/Worker 调用点：统一 SQLAlchemy 异常日志脱敏。
- `frontend/nginx.conf`、`deploy/https/nginx.conf`、`backend/api/entrypoint.sh`：访问日志去除查询串。

## 修改文件与作用清单（V1.1）

- 本手册 §4.2 更新已发布的迁移顺序、未发布本地版本的处置和跨版本回滚风险。`deploy/tests/test_ops_hardening_contract.py` 检查不再提供旧版破坏性降级命令。
- `backend/api/migrations/versions/` 沿用主干角色治理和试点反馈迁移。`deploy/tests/test_migration_heads.py` 检查历史父版本及反馈表的单次创建。
- `.github/workflows/ci.yml` 和 `deploy/classify_changes.py` 保留中文迁移文件名，检查移动前后路径，评审执行器变动时同时运行 API 和 Worker 测试。浏览器测试沿用主干的四分片配置。
