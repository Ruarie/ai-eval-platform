"""Owner 可读审计动作白名单与查询条件。

Owner 只能读取业务与成员治理类审计，不得通过任何成员审计入口看到平台配置、
提示词、密钥、MCP、灰度 would-deny 或引导账号恢复记录。本模块只构造 SQL
过滤条件，响应脱敏仍由调用方的 ``safe_audit_detail`` 完成。
"""

from __future__ import annotations

from sqlalchemy import and_, or_

from .models import AuditLog

# 精确动作与业务前缀共同构成 Owner 审计白名单；新增平台级动作默认不可见。
OWNER_AUDIT_EXACT = frozenset(
    {
        "role_change",
        "user_create",
        "user_update",
        "user_status_change",
        "password_reset",
        "login",
        "login_failed",
    }
)
OWNER_AUDIT_PREFIXES = (
    "case_set_",
    "case_review_",
    "case_asset_",
    "case_requirement_",
    "requirement_",
    "kb_",
    "gold_qa_",
    "dataset_",
    "user_",
)


def owner_audit_condition(action: str | None = None):
    """构造 Owner 审计动作白名单条件，显式动作必须同时命中白名单。"""
    parts = [AuditLog.action == item for item in sorted(OWNER_AUDIT_EXACT)]
    # action 名中的下划线按字面量匹配，避免 LIKE 通配扩大到白名单之外。
    for prefix in OWNER_AUDIT_PREFIXES:
        pattern = prefix.replace("_", "\\_") + "%"
        parts.append(AuditLog.action.like(pattern, escape="\\"))
    condition = or_(*parts)
    if action:
        return and_(condition, AuditLog.action == action)
    return condition
