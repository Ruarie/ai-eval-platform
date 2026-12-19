"""两类协议档的安全 CRUD 和真实连通性检查接口。"""

import ipaddress
import logging
import socket
from contextlib import AbstractContextManager
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query
from fastapi import Request as FastApiRequest
from shared.model_headers import sanitize_custom_headers
from shared.model_urls import same_origin
from shared.profile_env import PLATFORM_MODEL_PROFILE_ID, platform_model_ready
from sqlalchemy.orm import Session

from ..adapters import DEFAULT_TIMEOUT_S, fetch_remote_models
from ..agent.log import agent_trace
from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..llm.contracts import ModelConfig
from ..llm.loop_contracts import LlmRequestError
from ..llm.providers.catalog import detect_provider
from ..llm.providers.common import normalize_base_url
from ..llm.providers.reasoning_templates import (
    ensure_template_compatible,
    get_template,
    list_templates,
)
from ..model_catalog import get_or_load_catalog, resolve_model_metadata
from ..model_quota import query_profile_quota
from ..models import AuditLog, ProtocolProfile, Setting, User
from ..profile_access import (
    PERSONAL,
    PLATFORM,
    assert_create_scope,
    can_check_profile,
    can_manage_profile,
    can_use_profile,
    require_checkable_profile,
    require_manageable_profile,
    require_visible_profile,
    visible_profiles_query,
)
from ..profile_check import check_model_connection
from ..profile_env import (
    ProfileEnvSnapshot,
    read_global_llm_env,
    read_profile_env,
    remove_profile_env,
    restore_snapshot,
    write_profile_env,
)
from ..profile_probe import probe_reasoning_template
from ..profile_reasoning import profile_reasoning
from ..schemas import (
    FetchModelsIn,
    ModelMetadataIn,
    ProfileCreate,
    ProfileOut,
    ProfileProbeCreate,
    ProfileProbeOut,
    ProfileProbeUpdate,
    ProfileUpdate,
)
from ..security import decrypt_secret
from ._common import client_ip

router = APIRouter(prefix="/api/profiles", tags=["profiles"])
logger = logging.getLogger("ai-eval.profiles")

# 页面探活会触发一次真实模型推理，必须与协议调用共用 30 秒上限，避免冷启动被误判为不可用。
PROFILE_CHECK_TIMEOUT_S = DEFAULT_TIMEOUT_S

# 更新协议档时禁止显式传 null 的必填字段及其中文名称；可选字段（如清空
# reasoning_template_id、anthropic_version 或空 api_key）保持原有语义。
_REQUIRED_PROFILE_FIELD_LABELS: dict[str, str] = {
    "name": "名称",
    "protocol": "协议类型",
    "base_url": "服务地址",
    "model": "模型 ID",
    "usages": "用途",
    "context_window": "上下文窗口",
    "max_output_tokens": "输出上限",
    "tool_call_mode": "工具调用模式",
}


def _model_call_slot() -> AbstractContextManager[None]:
    """返回同步模型调用并发名额上下文，函数内延迟导入避免循环依赖。

    ``llm_client`` 顶层反向导入本模块的 ``_profile_connection``，若在模块顶层
    导入会形成循环；探活、模板探测与模型目录请求都属于同步等待上游的调用，
    统一接入既有闸门，名额耗尽时抛出 429 ``RATE_LIMITED``。
    """
    from ..llm_client import sync_model_slot

    return sync_model_slot()


def _reuse_api_key(current_url: str | None, next_url: str | None, current_key: str | None,
                  explicit_key: str | None) -> str | None:
    """跨源编辑必须重新提供凭据，在探测、获取模型和保存前统一拒绝隐式转发。"""
    if explicit_key:
        return explicit_key
    if current_key and not same_origin(current_url, next_url):
        raise AppError(ErrorCode.VALIDATION, "服务地址的协议、主机或端口已变更，请重新填写 API Key")
    return current_key


def _reject_link_local_target(host: str) -> None:
    """模型端点 SSRF 收敛：无条件拒绝链路本地/云元数据地址。

    内网 RFC1918 与回环是真实的 Ollama/自建网关需求，默认放行；需要更严格
    边界时由 ``MODEL_BLOCK_PRIVATE_ENDPOINTS=true`` 走完整内网拦截。
    域名解析失败不在此处伪装成功，交给后续请求返回连接错误。
    """
    try:
        addresses = {host}
        ipaddress.ip_address(host)
    except ValueError:
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
        except OSError:
            return
    for raw in addresses:
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        if addr.is_link_local:
            raise AppError(ErrorCode.VALIDATION, "禁止访问链路本地/元数据地址")


def _private_host_allowed(host: str) -> bool:
    """严格模式白名单：逗号分隔的精确主机名/IP，大小写不敏感。"""
    allowed = {
        item.strip().lower()
        for item in str(settings.model_allowed_private_hosts or "").split(",")
        if item.strip()
    }
    return host.strip().lower() in allowed


def _validate_profile_url(url: str, protocol: str, full_url: bool) -> None:
    """保存/探测前验证 URL，并对模型端点做 SSRF 收敛。"""
    try:
        normalize_base_url(url, protocol, full_url=full_url)
    except LlmRequestError as exc:
        raise AppError(ErrorCode.VALIDATION, "请填写合法的模型服务地址") from exc
    host = urlsplit(url.strip()).hostname
    if not host:
        return
    if settings.model_block_private_endpoints:
        # 链路本地/元数据地址无条件拒绝；白名单只放行 RFC1918/回环等内网模型。
        _reject_link_local_target(host)
        if not _private_host_allowed(host):
            from ..harness.execution.dispatch_common import _reject_internal_target

            _reject_internal_target(host)
    else:
        _reject_link_local_target(host)


def _validated_custom_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """校验自定义请求头；非法输入归一为业务 VALIDATION 错误。"""
    try:
        return sanitize_custom_headers(headers)
    except ValueError as exc:
        raise AppError(ErrorCode.VALIDATION, str(exc)) from exc


def _legacy_api_key(profile: ProtocolProfile) -> str | None:
    """兼容迁移前的历史密文；新建和更新协议档不会再写入该列。"""
    if not profile.encrypted_key:
        return None
    try:
        return decrypt_secret(profile.encrypted_key)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("协议档历史密文解密失败 type=%s", type(exc).__name__)
        raise AppError(ErrorCode.INTERNAL, "协议档凭据读取失败") from exc


def _same_endpoint(left: str | None, right: str | None) -> bool:
    """判断两个上游地址是否指向同一端点（忽略大小写与结尾斜杠）。"""
    if not left or not right:
        return False
    return left.strip().rstrip("/").lower() == right.strip().rstrip("/").lower()


def _alias_allowed(profile: ProtocolProfile) -> bool:
    """只有平台模型可继承部署级 LLM_* 别名；个人模型不得借用平台凭据。"""
    return (getattr(profile, "visibility", None) or PLATFORM) == PLATFORM


def _profile_connection(
    profile: ProtocolProfile,
    *,
    allow_global_alias: bool = False,
) -> tuple[str, str, str | None]:
    """读取环境文件中的 URL、模型 ID、Key，历史密文仅作一次性回退。"""
    try:
        env_values = read_profile_env(profile.id)
        if profile.id == PLATFORM_MODEL_PROFILE_ID:
            if not platform_model_ready(env_values):
                return "", "", None
            return env_values.base_url or "", env_values.model or "", env_values.api_key
        global_values = read_global_llm_env()
        profile_env_configured = any((env_values.base_url, env_values.model, env_values.api_key))
        global_base_url = (
            global_values.anthropic_base_url
            if profile.protocol == "anthropic_messages"
            else global_values.openai_base_url
        )
        base_url = (
            env_values.base_url
            or (global_base_url if allow_global_alias and not profile_env_configured else None)
            or profile.base_url
        )
        model = (
            env_values.model
            or (global_values.model if allow_global_alias and not profile_env_configured else None)
            or profile.model
        )
        api_key = env_values.api_key or _legacy_api_key(profile)
        if not api_key and allow_global_alias and global_values.api_key:
            # 全局密钥只允许配它自己的地址：部分配置（有 URL/模型但漏填 Key）时，
            # 地址与全局地址一致才复用，否则等于把密钥发往无关域名。
            if global_base_url and _same_endpoint(base_url, global_base_url):
                api_key = global_values.api_key
        return base_url, model, api_key
    except AppError:
        raise
    except Exception as exc:
        logger.warning("协议档环境配置读取失败 type=%s", type(exc).__name__)
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置读取失败") from exc


def _migrate_profile_to_env(profile: ProtocolProfile) -> ProfileEnvSnapshot | None:
    """把历史数据库字段迁移到环境文件并清空历史密文列。"""
    if profile.id == PLATFORM_MODEL_PROFILE_ID:
        return None
    env_values = read_profile_env(profile.id)
    global_values = read_global_llm_env()
    global_base_url = (
        global_values.anthropic_base_url
        if profile.protocol == "anthropic_messages"
        else global_values.openai_base_url
    )
    legacy_key = (
        _legacy_api_key(profile)
        if not env_values.api_key and not global_values.api_key
        else None
    )
    updates: dict[str, str] = {}
    if not env_values.base_url and not global_base_url and profile.base_url:
        updates["base_url"] = profile.base_url
    if not env_values.model and not global_values.model and profile.model:
        updates["model"] = profile.model
    if not env_values.api_key and not global_values.api_key and legacy_key:
        updates["api_key"] = legacy_key
    snapshot = None
    if updates:
        snapshot = write_profile_env(profile.id, **updates)
    # 只有密文确实迁移到环境文件（本次写入或环境里已有同档 Key）才清空历史列。
    # 存在全局 LLM_API_KEY 时旧逻辑会跳过解密却无条件清空，导致该档丢失自己的
    # 凭据；保留密文作为 _profile_connection 的回退。
    if profile.encrypted_key and ("api_key" in updates or env_values.api_key):
        profile.encrypted_key = None
    return snapshot


def _profile_out(
    profile: ProtocolProfile,
    connection: tuple[str, str, str | None] | None = None,
    *,
    db: Session | None = None,
    user: User | None = None,
) -> ProfileOut:
    """构造永不回显 Key 的协议档响应，连接参数以环境文件为准。"""
    owner_id = getattr(profile, "owner_id", None)
    owner_username = None
    if owner_id and db is not None:
        owner = db.get(User, owner_id)
        owner_username = owner.username if owner else None
    visibility = getattr(profile, "visibility", PLATFORM) or PLATFORM
    can_use = user is not None and can_use_profile(profile, user)
    can_manage = can_manage_profile(profile, user)
    can_check = user is not None and can_check_profile(profile, user)
    if not can_use:
        # Admin 对他人个人模型仅返回归属与模型元数据。这里不读取环境文件、
        # 不解析 Base URL 或凭据，也不返回探活/连接配置字段，避免把“元数据可见”
        # 变成可读取端点或探测凭据状态。
        return ProfileOut(
            id=profile.id,
            name=profile.name,
            protocol=profile.protocol,
            base_url="",
            full_url=False,
            model=getattr(profile, "model", "") or "",
            usages=list(profile.usages or []),
            anthropic_version=profile.anthropic_version,
            has_api_key=False,
            custom_header_names=[],
            embedding_base_url=None,
            embedding_model=None,
            has_embedding_api_key=False,
            reranker_base_url=None,
            reranker_model=None,
            has_reranker_api_key=False,
            context_window=int(getattr(profile, "context_window", 0) or 200000),
            max_output_tokens=int(getattr(profile, "max_output_tokens", 0) or 8192),
            reasoning_template_id=None,
            reasoning_template_name=None,
            reasoning_probe_status="unverified",
            tool_probe_status="unverified",
            tool_call_mode=getattr(profile, "tool_call_mode", "native") or "native",
            visibility=visibility,
            owner_id=owner_id,
            owner_username=owner_username,
            can_manage=can_manage,
            can_use=False,
            can_check=False,
            is_builtin=profile.id == PLATFORM_MODEL_PROFILE_ID,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )
    try:
        base_url, model, api_key = connection or _profile_connection(profile)
        env_values = read_profile_env(profile.id)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("协议档响应环境读取失败 type=%s", type(exc).__name__)
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置读取失败") from exc
    reasoning = profile_reasoning(
        profile.protocol,
        base_url,
        model,
        getattr(profile, "max_output_tokens", 8192) or 8192,
        full_url=env_values.full_url,
        reasoning_template_id=getattr(profile, "reasoning_template_id", None),
        reasoning_probe=getattr(profile, "reasoning_probe", None),
    )
    template_id = getattr(profile, "reasoning_template_id", None)
    try:
        template_name = get_template(template_id).name if template_id else None
    except LlmRequestError:
        template_name = None
    probe = getattr(profile, "reasoning_probe", None)
    probe_status = (
        str(probe.get("status"))
        if isinstance(probe, dict) and probe.get("status") in {"passed", "partial", "failed"}
        else "unverified" if template_id else "legacy"
    )
    if template_id and probe_status in {"passed", "partial"} and not reasoning["allowed_efforts"]:
        probe_status = "unverified"
    tool_probe = probe.get("tool_probe", {}) if isinstance(probe, dict) else {}
    tool_status = tool_probe.get("status") if isinstance(tool_probe, dict) else None
    if probe_status not in {"passed", "partial"} or tool_status not in {"passed", "failed", "skipped"}:
        tool_status = "unverified"
    elif tool_status in {"passed", "failed"} and tool_probe.get("effort") not in reasoning["allowed_efforts"]:
        tool_status = "unverified"
    return ProfileOut(
        **reasoning,
        full_url=env_values.full_url,
        id=profile.id,
        name=profile.name,
        protocol=profile.protocol,
        base_url=base_url,
        model=model,
        usages=profile.usages or [],
        anthropic_version=profile.anthropic_version,
        has_api_key=bool(api_key),
        custom_header_names=sorted(getattr(env_values, "custom_headers", {}) or {}),
        embedding_base_url=env_values.embedding_base_url,
        embedding_model=env_values.embedding_model,
        has_embedding_api_key=bool(env_values.embedding_api_key),
        reranker_base_url=env_values.reranker_base_url,
        reranker_model=env_values.reranker_model,
        has_reranker_api_key=bool(env_values.reranker_api_key),
        context_window=getattr(profile, "context_window", 200000) or 200000,
        max_output_tokens=getattr(profile, "max_output_tokens", 8192) or 8192,
        reasoning_template_id=template_id,
        reasoning_template_name=template_name,
        reasoning_probe_status=probe_status,
        tool_probe_status=tool_status,
        tool_call_mode=getattr(profile, "tool_call_mode", "native") or "native",
        visibility=visibility,
        owner_id=owner_id,
        owner_username=owner_username,
        can_manage=can_manage,
        can_use=True,
        can_check=can_check,
        is_builtin=profile.id == PLATFORM_MODEL_PROFILE_ID,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.get("")
def list_profiles(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """列出当前账号可见的协议档：平台模型 + 本人私有模型（管理端可见全部）。"""
    rows = (
        visible_profiles_query(db, user)
        .order_by(ProtocolProfile.created_at.desc())
        .all()
    )
    snapshots: list[ProfileEnvSnapshot] = []
    db_changed = False
    try:
        for row in rows:
            if not can_use_profile(row, user):
                # Admin 仅查看他人个人模型元数据，不迁移或读取其连接凭据。
                continue
            had_legacy_key = bool(row.encrypted_key)
            snapshot = _migrate_profile_to_env(row)
            if snapshot:
                snapshots.append(snapshot)
            db_changed = db_changed or had_legacy_key or bool(snapshot)
        if db_changed:
            db.commit()
    except Exception as exc:
        db.rollback()
        for snapshot in reversed(snapshots):
            restore_snapshot(snapshot)
        # 仅记录异常类型名，不记录可能含协议档地址或密钥的异常原文（AGENTS.md §5.2.1）。
        agent_trace(f"协议档环境配置读写失败 type={type(exc).__name__}")
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置读写失败") from exc
    return {
        "items": [
            _profile_out(row, db=db, user=user).model_dump(mode="json")
            for row in rows
        ],
        "total": len(rows),
    }


@router.get("/reasoning-templates")
def get_reasoning_templates(
    provider: str,
    protocol: str,
    model: str = Query(min_length=1, max_length=256),
    user: User = Depends(get_current_user),
):
    """返回当前供应商、协议和模型可选择的受控思考模板，不返回可执行请求体。"""
    if protocol not in {"openai_chat", "openai_responses", "anthropic_messages"}:
        raise AppError(ErrorCode.VALIDATION, "协议类型不支持")
    normalized_provider = provider.strip().lower()
    if not normalized_provider or len(normalized_provider) > 64:
        raise AppError(ErrorCode.VALIDATION, "供应商标识不合法")
    items = [template.summary() for template in list_templates(normalized_provider, protocol, model)]
    return {"items": items, "total": len(items)}


@router.post("/model-metadata")
def get_model_metadata(
    body: ModelMetadataIn,
    user: User = Depends(get_current_user),
):
    """返回能力登记表与 models.dev 目录元数据；外部目录不可用时自动降级。"""
    del user  # 仅要求已登录；目录为公共只读数据，不读取任何协议档凭据。
    base_url = body.base_url.strip()
    if not base_url:
        raise AppError(ErrorCode.VALIDATION, "请提供模型服务地址")
    snapshot = get_or_load_catalog()
    items: dict[str, object] = {}
    for raw_model in list(dict.fromkeys(model.strip() for model in body.models if model.strip()))[:200]:
        metadata = resolve_model_metadata(
            raw_model,
            base_url,
            snapshot=snapshot,
            protocol=body.protocol,
        )
        if metadata is not None:
            items[raw_model] = metadata
    return {
        "items": items,
        "pricing_available": snapshot is not None,
        "synced_at": snapshot.synced_at.isoformat() if snapshot is not None else None,
    }


def _probe_model_config(
    body: ProfileProbeCreate,
    *,
    api_key: str | None,
) -> dict[str, object]:
    """用待保存配置执行真实模板探测；返回内容仅含安全状态与通过档位。"""
    _validate_profile_url(body.base_url, body.protocol, body.full_url)
    provider = detect_provider(str(body.base_url).strip(), body.model, body.protocol)
    try:
        template = ensure_template_compatible(
            body.reasoning_template_id, provider, body.protocol, body.model,
        )
    except LlmRequestError as exc:
        raise AppError(ErrorCode.VALIDATION, "所选思考模板与供应商或协议不兼容") from exc
    if not api_key or not api_key.strip():
        raise AppError(ErrorCode.VALIDATION, "测试并添加需要当前模型的 API Key")
    config = ModelConfig(
        protocol=body.protocol,
        base_url=str(body.base_url).strip(),
        model=body.model,
        api_key=api_key,
        anthropic_version=body.anthropic_version,
        max_tokens=body.max_output_tokens,
        timeout_s=PROFILE_CHECK_TIMEOUT_S,
        reasoning_enabled=template.default_effort != "off",
        reasoning_effort=(template.default_effort if template.default_effort != "off" else "medium"),
        tool_call_mode=body.tool_call_mode,
        full_url=body.full_url,
        reasoning_template_id=template.id,
        custom_headers=_validated_custom_headers(body.custom_headers),
    )
    try:
        # 仅包裹真实出站探测，参数校验与占槽失败都不伪装成模板配置错误。
        with _model_call_slot():
            return probe_reasoning_template(config, check_tools="agent" in body.usages)
    except LlmRequestError as exc:
        raise AppError(ErrorCode.VALIDATION, "模型思考模板配置无效") from exc


def _probe_message(probe: dict[str, object]) -> str:
    """把非敏感探测结果转换为配置页可读提示，不泄露上游正文。"""
    supported = probe.get("supported_efforts")
    count = len(supported) if isinstance(supported, list) else 0
    if probe.get("status") in {"passed", "partial"}:
        label = "验证通过" if probe["status"] == "passed" else "部分通过"
        message = f"模型模板{label}，已确认 {count} 个思考档位"
        tool_status = (probe.get("tool_probe") or {}).get("status")
        if tool_status == "passed":
            return message + "；原生工具调用及结果回填已通过"
        if tool_status == "failed":
            return message + "；原生工具往返未通过，已保存但用于 Agent 前请检查模型或通道配置"
        return message + "；原生工具未验证"
    # 仅解释平台安全分类，不展示上游正文；便于用户选其他方言或重试。
    labels = {
        "NO_REASONING_EVIDENCE": "本次未观察到思考证据",
        "THINKING_NOT_DISABLED": "关闭后仍返回思考内容",
        "EMPTY_RESPONSE": "未返回正文",
        "TIMEOUT": "验证超时",
        "UPSTREAM": "上游拒绝请求或未正常完成",
        "VALIDATION": "所选参数不兼容",
        "AUTH_FAILED": "模型服务鉴权失败，请检查 API Key、令牌分组及模型访问权限",
        "MODEL_OR_ENDPOINT_UNAVAILABLE": "模型或接口不可用，请核对模型 ID、Base URL 和通道支持的协议",
        "RATE_LIMITED": "模型服务限流，请检查令牌并发限制或稍后重试",
        "UPSTREAM_UNAVAILABLE": "网关或上游通道暂时不可用，请检查通道状态",
        "CONNECTION_FAILED": "无法连接模型服务，请检查服务器到 Base URL 的网络与证书",
        "PARAMETERS_REJECTED": "请求参数或协议被拒绝，请核对通道是否支持当前协议及思考模板",
        "INVALID_RESPONSE": "返回格式与所选协议不匹配，请核对接口地址、协议和流式支持",
        "INCOMPLETE_RESPONSE": "模型响应未正常结束，请检查输出上限或流式连接",
        "BUDGET_EXCEEDED": "模型服务额度不足，请检查令牌余额及上游通道额度",
    }
    reasons = list(dict.fromkeys(
        labels.get(item.get("error_code"), "所选参数未通过验证")
        for item in probe.get("attempts", []) if isinstance(item, dict) and not item.get("ok")
    ))
    detail = "；".join(reasons) or "所选模板未通过验证"
    return f"{detail}，未保存协议档；可选择其他模板或重试"


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """读取单个协议档，仍不返回 API Key；不可见按不存在处理。"""
    profile = require_visible_profile(db, profile_id, user)
    if can_use_profile(profile, user):
        snapshot = None
        had_legacy_key = bool(profile.encrypted_key)
        try:
            snapshot = _migrate_profile_to_env(profile)
            if snapshot or had_legacy_key:
                db.commit()
        except Exception as exc:
            db.rollback()
            if snapshot:
                restore_snapshot(snapshot)
            # 仅记录异常类型名，不记录可能含协议档地址或密钥的异常原文。
            agent_trace(f"协议档环境配置读写失败 type={type(exc).__name__}")
            raise AppError(ErrorCode.INTERNAL, "协议档环境配置读写失败") from exc
    return _profile_out(profile, db=db, user=user)


def _create_profile(
    body: ProfileCreate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    *,
    reasoning_probe: dict[str, object] | None = None,
):
    """创建协议档并把 URL、模型 ID、API Key 写入受控环境文件。"""
    _validate_profile_url(body.base_url, body.protocol, body.full_url)
    custom_headers = _validated_custom_headers(body.custom_headers)
    visibility = assert_create_scope(user, body.visibility)
    profile = ProtocolProfile(
        name=body.name,
        protocol=body.protocol,
        base_url=str(body.base_url).strip(),
        model=body.model,
        usages=body.usages,
        anthropic_version=body.anthropic_version,
        # API Key 严禁写入数据库；这里只保留数据库模型兼容列的空值。
        encrypted_key=None,
        context_window=body.context_window,
        max_output_tokens=body.max_output_tokens,
        tool_call_mode=body.tool_call_mode,
        reasoning_template_id=body.reasoning_template_id,
        reasoning_probe=reasoning_probe,
        reasoning_config_version=1,
        visibility=visibility,
        owner_id=user.id if visibility == PERSONAL else None,
        created_by=user.id,
    )
    db.add(profile)
    snapshot: ProfileEnvSnapshot | None = None
    try:
        db.flush()
        snapshot = write_profile_env(
            profile.id,
            base_url=str(body.base_url).strip(),
            model=body.model,
            full_url=body.full_url,
            api_key=body.api_key or None,
            embedding_base_url=(
                str(body.embedding_base_url).rstrip("/") if body.embedding_base_url else None
            ),
            embedding_model=body.embedding_model,
            embedding_api_key=body.embedding_api_key or None,
            reranker_base_url=(
                str(body.reranker_base_url).rstrip("/") if body.reranker_base_url else None
            ),
            reranker_model=body.reranker_model,
            reranker_api_key=body.reranker_api_key or None,
            custom_headers=custom_headers or None,
            protocol=body.protocol,
            # 只有平台模型才同步全局别名；个人模型绝不能覆盖平台默认端点与密钥。
            write_global_aliases=visibility == PLATFORM,
        )
        db.add(
            AuditLog(
                user_id=user.id,
                action=(
                    "key_change"
                    if body.api_key or body.embedding_api_key or body.reranker_api_key
                    else "profile_create"
                ),
                target_type="profile",
                target_id=profile.id,
                detail={
                    "name": profile.name,
                    "visibility": visibility,
                    "has_api_key": bool(body.api_key),
                    "has_embedding_api_key": bool(body.embedding_api_key),
                    "has_reranker_api_key": bool(body.reranker_api_key),
                    "custom_header_names": sorted(custom_headers),
                    "reasoning_template_id": body.reasoning_template_id,
                    "reasoning_probe_status": reasoning_probe.get("status") if reasoning_probe else None,
                },
                ip=client_ip(request),
            )
        )
        db.commit()
        db.refresh(profile)
    except AppError:
        # 业务错误保留原错误码；回滚与环境文件恢复和下方一致（AGENTS.md §5.2.1）。
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        raise
    except Exception as exc:
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        # 仅记录异常类型名：异常原文可能回显环境文件路径或凭据。
        agent_trace(f"协议档环境配置写入失败 type={type(exc).__name__}")
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置写入失败") from exc
    return _profile_out(profile, db=db, user=user)


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(
    body: ProfileCreate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """三字段即可创建 OpenAI 兼容个人模型；显式模板仍须真实探测。"""
    if body.reasoning_template_id:
        raise AppError(ErrorCode.VALIDATION, "使用思考模板的新模型请先测试并添加")
    return _create_profile(body, request, db, user)


@router.post("/probe-create", response_model=ProfileProbeOut)
def probe_create_profile(
    body: ProfileProbeCreate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """逐档真实验证供应商模板；成功后才创建协议档与受控环境配置。"""
    probe = _probe_model_config(body, api_key=body.api_key)
    message = _probe_message(probe)
    if probe.get("status") == "failed":
        return ProfileProbeOut(ok=False, profile=None, probe=probe, message=message)
    profile = _create_profile(body, request, db, user, reasoning_probe=probe)
    return ProfileProbeOut(ok=True, profile=profile, probe=probe, message=message)


def _update_profile(
    profile_id: str,
    body: ProfileUpdate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    *,
    reasoning_probe: dict[str, object] | None = None,
):
    """更新协议档并安全刷新环境文件中的 URL、模型 ID、API Key。"""
    profile = require_manageable_profile(db, profile_id, user)
    values = body.model_dump(exclude_unset=True)
    # 必填字段显式传 null 会在落库时触发 NOT NULL IntegrityError（500），必须在
    # 读取连接、校验地址或写环境文件之前统一按 VALIDATION（400）拒绝；只拦截
    # 明确列出的必填字段，保留清空可选/辅助字段的既有语义。
    for field in _REQUIRED_PROFILE_FIELD_LABELS:
        if field in values and values[field] is None:
            raise AppError(ErrorCode.VALIDATION, f"协议档字段 {_REQUIRED_PROFILE_FIELD_LABELS[field]} 不能为 null")
    # 归属创建后不可变：改档不能把个人模型抬成平台模型（或反向降级）。
    values.pop("visibility", None)
    api_key = values.pop("api_key", None)
    embedding_api_key = values.pop("embedding_api_key", None)
    reranker_api_key = values.pop("reranker_api_key", None)
    custom_headers_provided = "custom_headers" in values
    next_custom_headers: dict[str, str] | None = (
        _validated_custom_headers(values.pop("custom_headers", None))
        if custom_headers_provided
        else None
    )
    changed_reasoning_inputs = bool(
        {"protocol", "base_url", "full_url", "model", "max_output_tokens", "reasoning_template_id", "anthropic_version"}
        & set(values)
    ) or bool(api_key) or custom_headers_provided  # 新凭据/请求头可能路由到不同通道，不能复用旧验证结果。
    current_env = read_profile_env(profile.id)
    full_url = values.pop("full_url", None)
    full_url = current_env.full_url if full_url is None else full_url
    # 编辑旧单模型环境配置时允许从全局别名读取一次，随后固化为本 profile 变量。
    current_base_url, current_model, current_api_key = _profile_connection(
        profile, allow_global_alias=_alias_allowed(profile)
    )
    next_base_url = current_base_url
    next_model = current_model
    if values.get("base_url") is not None:
        next_base_url = str(values["base_url"]).strip()
    if values.get("model") is not None:
        next_model = values["model"]
    _validate_profile_url(next_base_url, values.get("protocol") or profile.protocol, full_url)
    next_api_key = _reuse_api_key(current_base_url, next_base_url, current_api_key, api_key)
    next_embedding_base_url = current_env.embedding_base_url
    next_embedding_model = current_env.embedding_model
    next_reranker_base_url = current_env.reranker_base_url
    next_reranker_model = current_env.reranker_model
    if "embedding_base_url" in values:
        raw_val = values.pop("embedding_base_url")
        next_embedding_base_url = str(raw_val).rstrip("/") if raw_val and str(raw_val).strip() else None
    if "embedding_model" in values:
        raw_model = values.pop("embedding_model")
        next_embedding_model = str(raw_model).strip() if raw_model and str(raw_model).strip() else None
    if "reranker_base_url" in values:
        raw_val = values.pop("reranker_base_url")
        next_reranker_base_url = str(raw_val).rstrip("/") if raw_val and str(raw_val).strip() else None
    if "reranker_model" in values:
        raw_model = values.pop("reranker_model")
        next_reranker_model = str(raw_model).strip() if raw_model and str(raw_model).strip() else None
    next_embedding_api_key = _reuse_api_key(
        current_env.embedding_base_url or current_base_url, next_embedding_base_url or next_base_url,
        current_env.embedding_api_key, embedding_api_key,
    )
    next_reranker_api_key = _reuse_api_key(
        current_env.reranker_base_url or current_base_url, next_reranker_base_url or next_base_url,
        current_env.reranker_api_key, reranker_api_key,
    )
    key_changed = bool(api_key or embedding_api_key or reranker_api_key)
    snapshot: ProfileEnvSnapshot | None = None
    for field, value in values.items():
        if field == "base_url" and value is not None:
            value = str(value).strip()
        setattr(profile, field, value)
    if reasoning_probe is not None:
        profile.reasoning_probe = reasoning_probe
        profile.reasoning_config_version = int(getattr(profile, "reasoning_config_version", 0) or 0) + 1
    elif changed_reasoning_inputs:
        # 兼容旧 API 编辑时不偷偷沿用已验证的结果；必须重新走测试并更新。
        profile.reasoning_probe = None
        profile.reasoning_config_version = int(getattr(profile, "reasoning_config_version", 0) or 0) + 1
    profile.encrypted_key = None
    try:
        snapshot = write_profile_env(
            profile.id,
            base_url=next_base_url,
            full_url=full_url,
            model=next_model,
            # 编辑其它字段时保留现有 Key，并把旧全局/历史密文 Key 固化到本 profile 变量。
            api_key=next_api_key,
            embedding_base_url=next_embedding_base_url,
            embedding_model=next_embedding_model,
            embedding_api_key=next_embedding_api_key,
            reranker_base_url=next_reranker_base_url,
            reranker_model=next_reranker_model,
            reranker_api_key=next_reranker_api_key,
            custom_headers=next_custom_headers if custom_headers_provided else None,
            protocol=profile.protocol,
            # 个人模型不写平台全局别名，避免覆盖其他成员的默认模型与密钥。
            write_global_aliases=getattr(profile, "visibility", PLATFORM) == PLATFORM,
        )
        db.add(
            AuditLog(
                user_id=user.id,
                action="key_change" if key_changed else "profile_update",
                target_type="profile",
                target_id=profile.id,
                detail={
                    "name": profile.name,
                    "has_api_key": bool(next_api_key),
                    "has_embedding_api_key": bool(next_embedding_api_key),
                    "has_reranker_api_key": bool(next_reranker_api_key),
                    "custom_header_names": (
                        sorted(next_custom_headers or {})
                        if custom_headers_provided
                        else sorted(getattr(current_env, "custom_headers", {}) or {})
                    ),
                    "reasoning_template_id": getattr(profile, "reasoning_template_id", None),
                    "reasoning_probe_status": reasoning_probe.get("status") if reasoning_probe else None,
                },
                ip=client_ip(request),
            )
        )
        db.commit()
        db.refresh(profile)
    except AppError:
        # 业务错误保留原错误码；回滚与环境文件恢复和下方一致（AGENTS.md §5.2.1）。
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        raise
    except Exception as exc:
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        # 仅记录异常类型名：异常原文可能回显环境文件路径或凭据。
        agent_trace(f"协议档环境配置写入失败 type={type(exc).__name__}")
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置写入失败") from exc
    return _profile_out(profile, db=db, user=user)


@router.put("/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: str,
    body: ProfileUpdate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """保留 legacy 编辑入口；模板模型的连接变更必须先重新验证。"""
    if profile_id == PLATFORM_MODEL_PROFILE_ID:
        require_manageable_profile(db, profile_id, user)
    if body.reasoning_template_id:
        raise AppError(ErrorCode.VALIDATION, "使用思考模板的模型请先测试并更新")
    return _update_profile(profile_id, body, request, db, user)


@router.post("/{profile_id}/probe-update", response_model=ProfileProbeOut)
def probe_update_profile(
    profile_id: str,
    body: ProfileProbeUpdate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """用完整的拟更新配置验证模板，失败时不改动已保存的协议档。"""
    profile = require_manageable_profile(db, profile_id, user)
    current_base_url, _model, current_api_key = _profile_connection(
        profile, allow_global_alias=_alias_allowed(profile)
    )
    api_key = _reuse_api_key(current_base_url, body.base_url, current_api_key, body.api_key)
    probe = _probe_model_config(body, api_key=api_key)
    message = _probe_message(probe)
    if probe.get("status") == "failed":
        return ProfileProbeOut(ok=False, profile=None, probe=probe, message=message)
    updated = _update_profile(profile_id, body, request, db, user, reasoning_probe=probe)
    return ProfileProbeOut(ok=True, profile=updated, probe=probe, message=message)


@router.delete("/{profile_id}")
def delete_profile(
    profile_id: str,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除未被 Agent 默认配置引用的协议档（API §3.6：被引用的协议档禁止删除）。"""
    profile = require_manageable_profile(db, profile_id, user)
    # Agent 核心驱动档不允许直接删除：需先在系统设置中解除 agent_profile_id 引用
    setting_row = db.query(Setting).filter(Setting.key == "agent_profile_id").first()
    if setting_row and setting_row.value == profile_id:
        raise AppError(ErrorCode.VALIDATION, "该协议档正被 Agent 后端引用，请先在设置页解除引用后再删除")
    snapshot: ProfileEnvSnapshot | None = None
    try:
        snapshot = remove_profile_env(profile_id)
        db.delete(profile)
        db.add(
            AuditLog(
                user_id=user.id,
                action="profile_delete",
                target_type="profile",
                target_id=profile_id,
                detail={"name": profile.name},
                ip=client_ip(request),
            )
        )
        db.commit()
    except AppError:
        # 业务错误保留原错误码；回滚与环境文件恢复和下方一致（AGENTS.md §5.2.1）。
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        raise
    except Exception as exc:
        db.rollback()
        if snapshot:
            restore_snapshot(snapshot)
        # 仅记录异常类型名，不记录可能含协议档地址或密钥的异常原文。
        agent_trace(f"协议档环境配置删除失败 type={type(exc).__name__}")
        raise AppError(ErrorCode.INTERNAL, "协议档环境配置删除失败") from exc
    return {"ok": True}


@router.get("/{profile_id}/models")
def get_profile_models(
    profile_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """根据已有协议档 ID 直接获取该目标端点可用模型列表。"""
    # 权限必须先于读取环境文件、读取凭据与任何出站请求。
    profile = require_checkable_profile(db, profile_id, user)
    env_values = read_profile_env(profile.id)
    if env_values.full_url:
        raise AppError(ErrorCode.VALIDATION, "完整 URL 模式请手动填写模型标识")
    env_base_url, _model, env_api_key = _profile_connection(
        profile, allow_global_alias=_alias_allowed(profile)
    )
    base_url = env_base_url
    if not base_url:
        raise AppError(ErrorCode.VALIDATION, "该协议档未配置目标服务的 Base URL")
    _validate_profile_url(base_url, profile.protocol, False)
    api_key = env_api_key

    def validate_target(target: str) -> None:
        """重定向目标沿用初始端点同一套 SSRF 与格式校验。"""
        _validate_profile_url(target, profile.protocol, False)

    with _model_call_slot():
        models = fetch_remote_models(
            protocol=profile.protocol,
            base_url=base_url,
            api_key=api_key,
            anthropic_version=profile.anthropic_version,
            validate_url=validate_target,
            custom_headers=getattr(env_values, "custom_headers", {}) or {},
        )
    return {"ok": True, "models": models, "total": len(models)}


@router.post("/models")
@router.post("/fetch-models")
def fetch_models(
    body: FetchModelsIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """获取指定模型端点的目录；个人模型与未保存配置绝不借用其他模型凭据。"""
    if body.full_url:
        raise AppError(ErrorCode.VALIDATION, "完整 URL 模式请手动填写模型标识")
    api_key = body.api_key
    protocol = body.protocol
    base_url = body.base_url
    anthropic_version = body.anthropic_version
    stored_headers: dict[str, str] = {}

    if body.profile_id:
        # 使用已保存协议的凭据拉目录同样受限：仅管理端或本人个人模型可发起。
        profile = require_checkable_profile(db, body.profile_id, user)
        profile_env = read_profile_env(profile.id)
        if body.full_url is None and profile_env.full_url:
            raise AppError(ErrorCode.VALIDATION, "完整 URL 模式请手动填写模型标识")
        protocol = profile.protocol
        # 兼容旧单模型环境；若该 profile 已有任一独立变量，则不会串用全局 Key。
        env_base_url, _model, env_api_key = _profile_connection(
            profile, allow_global_alias=_alias_allowed(profile)
        )
        if not base_url:
            base_url = env_base_url
        anthropic_version = profile.anthropic_version
        api_key = _reuse_api_key(env_base_url, base_url, env_api_key, api_key)
        # 已保存的自定义请求头同样只在同源目标复用，不能随 URL 覆盖发给其它站点。
        if env_base_url and base_url and same_origin(env_base_url, base_url):
            stored_headers = getattr(profile_env, "custom_headers", {}) or {}

    if not base_url:
        raise AppError(ErrorCode.VALIDATION, "请提供目标服务的 Base URL")
    _validate_profile_url(base_url, protocol, False)
    models_url = body.models_url.strip() if body.models_url else None
    if models_url:
        # 显式目录地址可能携带查询参数（如 Gemini pageSize），按完整地址校验格式与
        # SSRF；必须与 base_url 同源，禁止把已保存的 Key 转发到其它站点。
        if not same_origin(base_url, models_url):
            raise AppError(ErrorCode.VALIDATION, "模型目录地址必须与服务地址同源")
        _validate_profile_url(models_url, protocol, True)
    request_headers = (
        _validated_custom_headers(body.custom_headers)
        if body.custom_headers is not None
        else stored_headers
    )
    # 不按 URL 扫描全库凭据：同一个网关下也可能存着其他成员的私有 Key。

    def validate_target(target: str) -> None:
        """重定向目标沿用初始端点同一套 SSRF 与格式校验。"""
        _validate_profile_url(target, protocol, False)

    with _model_call_slot():
        models = fetch_remote_models(
            protocol=protocol,
            base_url=base_url,
            api_key=api_key,
            anthropic_version=anthropic_version,
            validate_url=validate_target,
            models_url=models_url,
            custom_headers=request_headers,
        )
    return {"ok": True, "models": models, "total": len(models)}



@router.post("/{profile_id}/check")
def check_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """以已保存模板及默认档位执行流式探活，参数与实际对话同源。"""
    # 权限校验先于读取环境文件、校验地址与占用模型调用名额，避免越权触发 429。
    profile = require_checkable_profile(db, profile_id, user)
    # 旧单模型部署可直接用服务器 LLM_* 别名探活；已配置 profile 变量时优先 profile。
    base_url, model, api_key = _profile_connection(
        profile, allow_global_alias=_alias_allowed(profile)
    )
    if not api_key:
        raise AppError(ErrorCode.VALIDATION, "协议档未配置 API Key")
    env_values = read_profile_env(profile.id)
    full_url = env_values.full_url
    _validate_profile_url(base_url, profile.protocol, full_url)
    max_tokens = getattr(profile, "max_output_tokens", 8192) or 8192
    template_id = getattr(profile, "reasoning_template_id", None)
    reasoning = profile_reasoning(profile.protocol, base_url, model, max_tokens, full_url=full_url,
                                  reasoning_template_id=template_id,
                                  reasoning_probe=getattr(profile, "reasoning_probe", None))
    if template_id and not reasoning["allowed_efforts"]:
        return {"ok": False, "code": "VALIDATION", "message": "思考模板尚未验证或已失效，请编辑协议档重新测试并保存"}
    effort = reasoning["reasoning_effort"]
    with _model_call_slot():
        return check_model_connection(ModelConfig(
            protocol=profile.protocol, base_url=base_url, model=model, api_key=api_key,
            full_url=full_url, max_tokens=max_tokens, anthropic_version=profile.anthropic_version,
            timeout_s=PROFILE_CHECK_TIMEOUT_S, reasoning_template_id=template_id,
            reasoning_enabled=effort != "off", reasoning_effort=effort if effort != "off" else "medium",
            reasoning_allowed_efforts=tuple(reasoning["allowed_efforts"]) if template_id else None,
            custom_headers=getattr(env_values, "custom_headers", {}) or {},
        ))


@router.post("/{profile_id}/quota")
def get_profile_quota(
    profile_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """查询已支持供应商的余额/Coding Plan 额度；不支持时返回控制台提示。"""
    profile = require_checkable_profile(db, profile_id, user)
    base_url, _model, api_key = _profile_connection(
        profile, allow_global_alias=_alias_allowed(profile)
    )
    if not base_url:
        raise AppError(ErrorCode.VALIDATION, "该协议档未配置目标服务 Base URL")
    if not api_key:
        raise AppError(ErrorCode.VALIDATION, "该协议档未配置 API Key")
    return query_profile_quota(base_url, api_key)
