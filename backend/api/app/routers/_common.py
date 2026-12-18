"""路由层共享小工具：客户端 IP、审计写入与目录校验的唯一实现。

收敛前 ``_request_ip``/``_client_ip`` 在 7 个 router 内各自重复定义，
目录校验（cases/datasets）与审计写入（dataset_catalog/user_workspaces）
各存两份；本模块为上述工具的单一事实源。
"""

from typing import Any, TypeVar

from fastapi import Request
from sqlalchemy.orm import Session

from ..errors import AppError, ErrorCode
from ..models import AuditLog, User
from ..permissions import role_of

FolderT = TypeVar("FolderT")

# Owner 审计与灰度报告只投影结构化字段：ID、角色、状态、计数和动作码。
# 自由文本、请求正文、提示词、原因、错误摘要及任何凭据字段一律不返回。
_SAFE_AUDIT_KEYS = frozenset(
    {
        "actor_id",
        "actor_role",
        "actual_role",
        "method",
        "route_template",
        "resource_type",
        "resource_id",
        "required_role",
        "required_capability",
        "mode",
        "ts",
        "target_id",
        "old_role",
        "new_role",
        "role",
        "username",
        "ok",
        "confirmation_method",
        "decision",
        "revision",
        "request_id",
        "assignee_id",
        "previous_assignee_id",
        "case_set_id",
        "baseline_id",
        "baseline_revision",
        "requirement_count",
        "requirement_id",
        "link_count",
        "filename",
        "rows",
        "staging_revision",
        "dataset_id",
        "kb_id",
        "version",
        "disabled",
        "self",
        "source_set_id",
        "source_version",
        "previous_state",
        "requests",
        "resolved_requests",
        "import_id",
        "previous_import_id",
        "row_count",
        "case_count",
        "event",
        "op",
        "reused",
        "kind",
        "previous_status",
        "next_status",
        "manifest_hash",
        "license_status",
        "task_id",
        "status",
        "name",
        "fields",
        "source_kind",
    }
)
_SENSITIVE_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "cookie",
    "api_key",
    "authorization",
    "credential",
    "prompt",
    "content",
    "text",
    "body",
    "note",
    "reason",
    "message",
    "summary",
)


def safe_audit_detail(
    detail: Any, *, owner_safe: bool = False, depth: int = 0
) -> dict[str, Any]:
    """按安全白名单裁剪审计 detail；Owner 模式只保留结构化字段。"""
    if not isinstance(detail, dict) or depth > 2:
        return {}
    result: dict[str, Any] = {}
    for raw_key, value in detail.items():
        key = str(raw_key)
        lowered = key.lower()
        if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
            continue
        if owner_safe and key not in _SAFE_AUDIT_KEYS:
            continue
        if isinstance(value, dict):
            nested = safe_audit_detail(value, owner_safe=owner_safe, depth=depth + 1)
            if nested:
                result[key] = nested
        elif isinstance(value, list):
            if len(value) <= 20 and all(
                isinstance(item, str | int | float | bool) or item is None for item in value
            ):
                result[key] = [str(item)[:128] if isinstance(item, str) else item for item in value]
        elif isinstance(value, str):
            result[key] = value[:160]
        elif isinstance(value, int | float | bool) or value is None:
            result[key] = value
    return result


def client_ip(request: Request) -> str | None:
    """提取本次请求的直连地址，供安全审计使用。"""
    return request.client.host if request.client else None


def write_audit(
    db: Session,
    request: Request,
    user: User,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """写入不含凭据、上游正文或制品内容的通用审计记录（调用方负责 commit）。"""
    payload = dict(detail or {})
    payload.setdefault("actor_role", role_of(user) or "unknown")
    db.add(
        AuditLog(
            user_id=user.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=payload,
            ip=client_ip(request),
        )
    )


def get_folder_or_404(db: Session, model: type[FolderT], folder_id: str) -> FolderT:
    """读取目录或抛出 NOT_FOUND。"""
    folder = db.query(model).filter(model.id == folder_id).first()
    if not folder:
        raise AppError(ErrorCode.NOT_FOUND, "目录不存在")
    return folder


def assert_folder_exists(db: Session, model: type[FolderT], folder_id: str) -> None:
    """校验挂载目标目录存在，不存在按入参错误 VALIDATION 处理。"""
    if not db.query(model).filter(model.id == folder_id).first():
        raise AppError(ErrorCode.VALIDATION, "目标目录不存在")
