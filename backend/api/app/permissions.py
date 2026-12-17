"""API 侧权限判定的统一入口。

三端纯判定位于 ``backend/shared/authz.py``（Worker 共用同一实现）；本模块只做
稳定导出，避免 API 各路由直接依赖包路径漂移。
"""

from shared.authz import (  # noqa: F401
    PERMISSION_MIN_ROLE,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    ROLE_RANK,
    ROLES,
    can_cancel_task,
    can_decide_review,
    can_edit_case_set,
    can_manage_account,
    can_manage_baseline,
    can_manage_catalog_submission,
    can_reassign_review,
    can_view_task_source,
    can_view_trace,
    can_withdraw_review,
    case_set_is_editable,
    has_permission,
    has_role,
    is_admin,
    is_owner,
    is_owner_or_admin,
    required_role_label,
    role_of,
)
