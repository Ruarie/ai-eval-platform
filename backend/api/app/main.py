import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from shared.role_notifications import notify_role_changed
from sqlalchemy import text

from .config import settings
from .db import SessionLocal
from .errors import SafeErrorLogMiddleware, log_exception_safely, register_error_handlers
from .harness.execution.registry import build_default_registry
from .harness.orchestration.agents import (
    get_default_agent_registry,
    validate_agent_registry_integrity,
)
from .harness.skills.registry import SKILL_CATALOG
from .harness.skills.storage import ensure_skill_files
from .models import AuditLog, ProtocolProfile, User
from .platform_model import bootstrap_platform_model
from .routers import (
    admin,
    agent_memories,
    agent_prefs,
    agents,
    auth,
    case_assets,
    case_reviews,
    cases,
    collaborations,
    dataset_catalog,
    datasets,
    dispatch,
    files,
    kb,
    mcp,
    metrics,
    notifications,
    owner,
    pilot,
    profiles,
    reports,
    requirements,
    search,
    sessions,
    tasks,
    traces,
    usage,
    user_workspaces,
    users,
    workspace_guards,
    ws,
    ws_v2,
)
from .security import hash_password, verify_password
from .security_headers import SecurityHeadersMiddleware
from .seed import bootstrap_preview_data, preview_seed_allowed
from .session_connections import SESSION_CONNECTION_HUB
from .startup_security import (
    bootstrap_admin_finding,
    collect_config_findings,
    enforce,
    is_weak_admin_password,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-eval")

APP_VERSION = "0.1.0"
# 镜像构建时注入的运行版本（CI / deploy.sh 的 build-arg），本地源码直跑时为 unknown。
BUILD_VERSION = os.environ.get("BUILD_VERSION", "").strip() or "unknown"
BUILD_TIME = os.environ.get("BUILD_TIME", "").strip()
# 部署目标提交可指向复用镜像的目标版本；镜像提交单独保留，便于区分“代码变更”与“仅配置重放”。
DEPLOY_COMMIT = os.environ.get("DEPLOY_COMMIT", "").strip() or BUILD_VERSION


def _bootstrap_admin() -> None:
    """创建管理端引导账号，并把该账号的早期 member 角色提升为 admin。

    创建前经启动安全守卫：生产环境禁止用公开默认/弱口令创建引导管理员；
    存量账号仍可用弱引导口令登录时只告警，不阻止启动。
    """
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == settings.bootstrap_admin_username).first()
        # 只有引导口令本身是弱值时才做一次 bcrypt 比对，避免每次启动的无谓开销。
        still_default = False
        if (
            existing is not None
            and not existing.disabled
            and is_weak_admin_password(settings.bootstrap_admin_password)
        ):
            still_default = verify_password(settings.bootstrap_admin_password, existing.password_hash)
        finding = bootstrap_admin_finding(
            settings,
            admin_exists=existing is not None,
            admin_uses_bootstrap_password=still_default,
        )
        if finding is not None:
            enforce([finding])
        if not existing:
            db.add(
                User(
                    username=settings.bootstrap_admin_username,
                    password_hash=hash_password(settings.bootstrap_admin_password),
                    display_name=settings.bootstrap_admin_username,
                    role="admin",
                    # V1.83 起机制废除：引导成员同样不再强制首次改密。
                    must_change_password=False,
                )
            )
            db.commit()
            logger.info("已创建引导管理端账号 %s", settings.bootstrap_admin_username)
        elif existing.role != "admin":
            # R-ROLE-10：仅在系统中没有其他活跃 Admin 时才恢复引导账号为管理员，
            # 避免重启把显式设置的 owner/member 静默改回 admin。
            has_active_admin = (
                db.query(User.id)
                .filter(User.role == "admin", User.disabled.is_(False))
                .first()
                is not None
            )
            if not has_active_admin:
                old_role = existing.role
                existing.role = "admin"
                existing.auth_version += 1
                notify_role_changed(
                    db,
                    user_id=existing.id,
                    old_role=str(old_role or "unknown"),
                    new_role="admin",
                    event_version=existing.auth_version,
                )
                db.add(
                    AuditLog(
                        user_id=existing.id,
                        action="bootstrap_admin_restore",
                        target_type="user",
                        target_id=existing.id,
                        detail={
                            "actor_id": existing.id,
                            "actor_role": "system",
                            "target_id": existing.id,
                            "old_role": old_role,
                            "new_role": "admin",
                        },
                    )
                )
                db.commit()
                SESSION_CONNECTION_HUB.revoke_user(existing.id)
                logger.info("已将引导账号 %s 恢复为管理端", settings.bootstrap_admin_username)
            else:
                logger.info("引导账号 %s 保持显式角色 %s", settings.bootstrap_admin_username, existing.role)
    finally:
        db.close()


def _bootstrap_preview() -> None:
    """仅开发/测试环境播种预览数据；生产等环境只清理旧演示节点，失败不阻塞启动。"""
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == settings.bootstrap_admin_username).first()
        # 清理旧演示节点不依赖引导管理员；缺少管理员时由播种函数跳过演示数据。
        bootstrap_preview_data(db, admin, seed_preview=preview_seed_allowed(settings.app_env))
    except Exception as exc:
        db.rollback()
        log_exception_safely(
            logger, logging.ERROR, "预览种子数据播种与清理失败（不影响服务运行）", exc=exc
        )
    finally:
        db.close()


def _validate_agent_registry() -> None:
    """H0：Agent Registry 启动期一致性校验（strict 下缺项即阻止启动）。

    校验 ``allowed_tools ⊆ ToolRegistry``、``skill_ids ⊆ SKILL_CATALOG`` 与
    ``model_profile_id``（非空时）的协议档存在性。数据库暂不可用（首启迁移
    前）时仅跳过协议档维度，静态引用校验始终执行。
    """
    db_profile_ids: frozenset[str] | None = frozenset()
    try:
        db = SessionLocal()
        try:
            db_profile_ids = frozenset(
                str(row[0]) for row in db.query(ProtocolProfile.id).all()
            )
        finally:
            db.close()
    except Exception:
        db_profile_ids = None
        logger.warning("Agent Registry 协议档校验跳过：数据库暂不可用")
    validate_agent_registry_integrity(
        get_default_agent_registry(),
        tool_names=frozenset(build_default_registry().names()),
        skill_ids=frozenset(SKILL_CATALOG),
        db_profile_ids=db_profile_ids,
        strict=settings.agent_registry_strict,
    )


def _validate_hitl_checkpointer() -> None:
    """H5 批次 2：HITL 持久化启动门禁。

    混合引擎开启（``hybrid_engine_enabled=true``）时，Agent 分支的危险 bash 会
    触发图内 ``interrupt()`` 审批；审批回执需以原 ``thread_id`` 经
    ``Command(resume=...)`` 恢复检查点。``memory`` 检查点为进程内单例，api 重启
    或多副本轮询即丢失待恢复线程，用户点「批准」时找不到中断点（审计矛盾
    C-7 / ADR-7）。

    - ``agent_hitl_strict_pg=true``（生产部署）：混合引擎 + memory 检查点 →
      抛 ``AppError(VALIDATION)`` 阻止启动（fail-fast）；
    - ``agent_hitl_strict_pg=false``（默认，单副本/测试）：仅 ``logger.warning``
      告警，便于用 ``memory`` 验证 interrupt 语义；正式发布 HITL 前必须切
      ``AGENT_CHECKPOINTER=postgres`` 并完成重启恢复演练（开发计划 §3 H5）。
    """
    if not settings.hybrid_engine_enabled:
        return
    mode = str(settings.agent_checkpointer or "memory").strip().lower()
    if mode == "postgres":
        return
    msg = (
        "混合引擎已开启但检查点为 memory：HITL 审批 resume 无法跨进程重启恢复，"
        "正式发布前必须设 AGENT_CHECKPOINTER=postgres 并完成重启恢复演练"
    )
    if settings.agent_hitl_strict_pg:
        from .errors import AppError, ErrorCode

        raise AppError(ErrorCode.VALIDATION, msg)
    logger.warning(msg)


def _resolve_instance_id() -> str:
    """H5 批次 2：派生 API 实例标识（粘性路由用，暴露于 /api/health）。

    优先使用 ``AGENT_INSTANCE_ID`` 显式配置；为空时以 ``hostname:pid`` 派生，
    同一进程内稳定、跨重启变化——多副本部署时网关按 ``session_id`` 粘性路由
    到同一实例，保证会话级 abort dict 与 interrupt ``thread_id`` 可寻址。
    """
    explicit = (settings.agent_instance_id or "").strip()
    if explicit:
        return explicit
    import os
    import socket

    return f"{socket.gethostname()}:{os.getpid()}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 表结构由 Alembic 管理（启动前执行 alembic upgrade head），此处只做引导数据
    # 首次启动只补齐缺失的运行时技能文件，已有管理员修改绝不覆盖。
    from .workspace_exec_approval import try_enable_redis

    # 启动安全守卫必须最先执行：生产环境下默认签名密钥等致命项直接阻止启动，
    # 不能等引导账号、后台任务都起来之后才发现。
    enforce(collect_config_findings(settings))
    try_enable_redis(settings.redis_url)
    ensure_skill_files()
    _bootstrap_admin()
    _bootstrap_preview()
    # Alembic 已建表，此处只登记环境内置模型元数据，不持久化任何 Key。
    with SessionLocal() as db:
        bootstrap_platform_model(db)
    # H0：Agent Registry 静态引用校验在引导数据之后执行；strict 模式抛
    # AppError(VALIDATION) 阻止进程启动（fail-fast），见 AGENTS.md H0 硬门槛。
    _validate_agent_registry()
    # H5 批次 2：HITL 持久化门禁——混合引擎开启时检查点必须可跨进程恢复。
    _validate_hitl_checkpointer()
    from .agent.pending_approvals import approval_expiry_loop
    from .runtime import checkpoint_ttl_loop

    cleanup_task = asyncio.create_task(checkpoint_ttl_loop())
    # #3（V1.73）：审批卡 TTL 扫描（过期 tool_approval 卡清卡 + expired 终态）
    approval_expiry = asyncio.create_task(approval_expiry_loop())
    # 进程级 WS 事件轮询：替代「每条连接各自轮询 ws_events」，经连接 Hub 广播。
    from .agent.ws_event_poller import WS_EVENT_POLLER

    WS_EVENT_POLLER.start()
    from .agent.loop_service import LoopService

    app.state.loop_service = LoopService()
    from .harness.execution import workspace_guard

    workspace_guard.configure(SessionLocal)
    try:
        yield
    finally:
        try:
            await app.state.loop_service.close()
        finally:
            # 关闭退场必须 fail-closed，不能沿用 configure(None) 的直通语义：
            # 此刻线程池里可能仍有旧执行器在跑，拿不到工厂也不能绕过工作区互斥。
            workspace_guard.shutdown()
            await WS_EVENT_POLLER.close()
            for task in (cleanup_task, approval_expiry):
                task.cancel()
            for task in (cleanup_task, approval_expiry):
                with suppress(asyncio.CancelledError):
                    await task


def _docs_urls(config) -> dict[str, str | None]:
    """生产环境默认关闭交互文档与 OpenAPI；显式 API_DOCS_ENABLED 可覆盖。"""
    override = getattr(config, "api_docs_enabled", None)
    if isinstance(override, bool):
        enabled = override
    else:
        enabled = str(config.app_env or "").strip().lower() not in {"production", "prod"}
    if not enabled:
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


app = FastAPI(
    title="AI 测试与评估平台", version=APP_VERSION, lifespan=lifespan, **_docs_urls(settings)
)

register_error_handlers(app)

# 数据库异常日志脱敏中间件：先于 CORS/安全头注册，位于它们的内层，
# 这样 500 响应仍带安全头与 CORS，同时避免原始 SQL 异常冒泡到 uvicorn 日志。
app.add_middleware(SafeErrorLogMiddleware)

# 开发环境跨域由环境变量白名单控制，生产通常由 nginx 同源反代。
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# 加在 CORS 之后，成为最外层：能看见路由已经设置的 CSP，不会把附件的 sandbox 冲掉。
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(files.router)
app.include_router(sessions.router)
app.include_router(traces.router)
app.include_router(usage.router)
app.include_router(agent_prefs.router)
app.include_router(agent_memories.router)
app.include_router(tasks.router)
app.include_router(profiles.router)
app.include_router(datasets.router)
app.include_router(datasets.folders_router)
app.include_router(dataset_catalog.router)
app.include_router(cases.router)
app.include_router(case_assets.router)
app.include_router(case_reviews.router)
app.include_router(requirements.router)
app.include_router(search.router)
app.include_router(metrics.router)
app.include_router(notifications.router)
app.include_router(collaborations.router)
app.include_router(cases.folders_router)
app.include_router(admin.router)
app.include_router(owner.router)
app.include_router(pilot.router)
# P0-1：结果未知的工作区执行隔离需要可审计的人工解除入口（API.md §3.13）。
app.include_router(workspace_guards.router)
app.include_router(user_workspaces.router)
app.include_router(dispatch.router)
app.include_router(kb.router)
app.include_router(mcp.router)
# H1：Agent Worker 只读目录（API.md §3.6.3，登录可见的脱敏投影）
app.include_router(agents.router)
app.include_router(reports.router)
app.include_router(ws.router)

app.include_router(ws_v2.router)


@app.get("/api/health")
def health():
    # H5 批次 2：暴露实例标识，供网关按 session_id 粘性路由健康检查识别副本。
    # commit 为当前部署目标；image_commit/build_time 为实际镜像版本，复用镜像时二者可不同。
    return {
        "status": "ok",
        "version": app.version,
        "commit": DEPLOY_COMMIT,
        "image_commit": BUILD_VERSION,
        "build_time": BUILD_TIME,
        "instance_id": _resolve_instance_id(),
    }


@app.get("/api/ready")
def ready() -> JSONResponse:
    """就绪探针：数据库不可用时返回 503，供编排层决定是否承接流量。

    与 ``/api/health``（存活探针，永不做 IO）分工不同：本端点每次真实执行
    ``SELECT 1``。Redis 属可降级依赖（短票与审批单有内存回退），只作为
    附加字段报告，不参与就绪判定，避免缓存抖动导致容器被反复重启。
    """
    database_ok = True
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except Exception:
        # 不输出异常详情：连接串可能携带口令
        database_ok = False
        logger.warning("就绪探针：数据库不可用")
    try:
        from .workspace_exec_approval import redis_ready

        redis_state = redis_ready()
    except Exception:
        redis_state = None
    payload = {
        "status": "ok" if database_ok else "unavailable",
        "database": "ok" if database_ok else "unavailable",
        "redis": "ok" if redis_state else ("unavailable" if redis_state is False else "disabled"),
        "version": app.version,
    }
    return JSONResponse(payload, status_code=200 if database_ok else 503)
