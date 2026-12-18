"""用例工作台路由（API V1.3 §3.8）。

包含两组 router：
- ``router``：/api/case-sets 用例集 CRUD、用例行批量保存、确认/废弃/映射、
  AI 候选生成、双模型对比与行级补全、xlsx 导入/模板、xlsx/xmind 导出；
- ``folders_router``：/api/case-folders 用例目录树管理（在 main.py 单独注册）。

AI 候选生成（ai-generate）与行级补全（ai-fill）只返回未落库候选，前端人工
确认后必须再经 PUT /api/case-sets/{id}/cases 保存；confirmed 用例集为版本
快照，任何写操作一律拒绝。expires_at 由任务域在关联任务进入
awaiting_case_confirm 时写入（+72h），本域不主动维护。
"""

import asyncio
import json
import logging
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from fastapi import Request as FastApiRequest
from pydantic import ValidationError
from shared.case_compare_workbench import prepare_source, source_digest, validate_evidence
from shared.case_preview import PreviewError, generate_candidates, run_compare
from shared.case_review import CASE_DIFF_FIELDS, serialize_case
from shared.case_review_terminal import close_pending_reviews, confirmation_expired
from shared.case_task_progress import public_generation_scope
from shared.casegen import (
    MAX_COUNT,
    STRATEGY_WEIGHTS,
    TARGET_COUNT,
    build_coverage_prompt,
    clip_source,
    incomplete_case_fields,
    missing_p0_ids,
    parse_coverage,
    selfcheck,
    validate_strategy_weights,
)
from shared.document_text import MAX_DOCUMENT_BYTES, DocumentTextError, extract_document_text
from shared.role_notifications import notify_case_set_terminal, notify_pending_case_confirm
from sqlalchemy import String, and_, cast, func, or_
from sqlalchemy.orm import Session

from ..case_asset_service import materialize_case_set
from ..case_excel import (
    IMPORT_MAX_BYTES,
    build_import_template,
    parse_cases_xlsx,
    xlsx_media_type,
)
from ..case_review_service import (
    create_version,
    current_human_approval,
    generation_origin,
    invalidate_review_for_edit,
    latest_review_request,
    outstanding_requests,
    restore_origin,
)
from ..case_task_progress import record_case_outcome
from ..db import get_db
from ..deps import get_current_user
from ..errors import AppError, ErrorCode
from ..llm_client import (
    call_agent_model,
    call_profile_model,
    extract_json_array,
    sync_model_slot,
)
from ..models import (
    AuditLog,
    CaseAdoptionReceipt,
    CaseAiJob,
    CaseFolder,
    CaseItem,
    CaseRequirementLink,
    CaseReviewRequest,
    CaseReviewRun,
    CaseSet,
    ProtocolProfile,
    RequirementBaseline,
    RequirementItem,
    Task,
    User,
    utcnow,
    uuid_str,
)
from ..permissions import (
    ROLE_OWNER,
    can_edit_case_set,
    case_set_is_editable,
    is_owner_or_admin,
    role_of,
)
from ..profile_access import require_profile_usable
from ..role_guard import enforce_or_audit, require_role_or_audit
from ..schemas import (
    CaseAiCompareIn,
    CaseAiFillIn,
    CaseAiGenerateIn,
    CaseAiReviewIn,
    CaseCancelIn,
    CaseCompareSourceIn,
    CaseConfirmIn,
    CaseCoverageIn,
    CaseIn,
    CaseMapIn,
    CaseSetAccessOut,
    CaseSetCreate,
    CaseSetDetailOut,
    CaseSetFromCandidatesIn,
    CaseSetOut,
    CaseSetUpdate,
    CasesPayload,
    FolderIn,
    FolderOut,
)
from ..services.adoption_intents import reserve_intent
from ..services.case_io import (  # noqa: F401  对外重导出（路由与测试沿用旧名）
    _RESERVED_EXTRA_KEYS,
)
from ..services.case_io import (
    build_xlsx as _build_xlsx,
)
from ..services.case_io import (
    build_xmind as _build_xmind,
)
from ..services.case_io import (
    case_to_item as _case_to_item,
)
from ..services.generation_records import (
    list_generation_records,
    lock_adoption_job,
    public_error,
    public_job_request,
    record_adoption,
)
from ..task_policy import require_owned_source_file
from ..upload_guard import read_upload_limited, upload_slot
from ._common import assert_folder_exists, client_ip, get_folder_or_404

router = APIRouter(prefix="/api/case-sets", tags=["case-sets"])
folders_router = APIRouter(prefix="/api/case-folders", tags=["case-folders"])
logger = logging.getLogger("ai-eval.cases")

# 用例行响应的固定字段键；扩展列同名键不写入 extras，避免平铺时覆盖固定字段
# 6 大策略英文键 -> 中文策略名；默认配比对齐 API §3.8（正向40/反向25/边界15/等价类10/状态迁移5/场景5）
_STRATEGY_NAMES = {
    "positive": "正向",
    "negative": "反向",
    "boundary": "边界",
    "equivalence": "等价类",
    "state": "状态迁移",
    "scenario": "场景",
}
# 未传分页时的返回上限：列表页按需全量拉取，行数无界增长会拖慢首屏并放大内存。
MAX_LIST_ROWS = 500

# 需求覆盖复审仍在请求内完成：输入是清单，预算单独一档。
# 生成、对比和评审已改由 Worker 执行，超时在 shared.case_preview 与 worker.case_ai。
COVERAGE_TIMEOUT_S = 120.0
COVERAGE_MAX_TOKENS = 2048

_DEFAULT_STRATEGY_WEIGHTS = {
    "positive": 40,
    "negative": 25,
    "boundary": 15,
    "equivalence": 10,
    "state": 5,
    "scenario": 5,
}

# 来源文档注入 prompt 的最大字符数，防止超大文档撑爆模型上下文
_SOURCE_DOC_MAX_CHARS = 20_000

_XLSX_MEDIA_TYPE = xlsx_media_type()
_XMIND_MEDIA_TYPE = "application/vnd.xmind.workbook"


def _get_case_set_or_404(db: Session, set_id: str, *, lock: bool = False) -> CaseSet:
    """读取用例集或抛出 NOT_FOUND。"""
    query = db.query(CaseSet).filter(CaseSet.id == set_id, CaseSet.deleted_at.is_(None))
    if lock:
        query = query.populate_existing().with_for_update()
    case_set = query.first()
    if not case_set:
        raise AppError(ErrorCode.NOT_FOUND, "用例集不存在")
    return case_set


def _agent_generation_scope(db: Session, case_set: CaseSet) -> dict | None:
    """只投影本集合关联任务的有效批次摘要，不返回原文、标题或错误。"""
    if not case_set.task_id:
        return None
    task = db.get(Task, case_set.task_id)
    if task is None or task.kind != "testcase" or not isinstance(task.result, dict):
        return None
    result = task.result
    if result.get("case_set_id") != case_set.id:
        return None
    return public_generation_scope(result.get("generation_scope"))


def _assert_editable(case_set: CaseSet) -> None:
    """终态或超过确认期限的用例集不能再修改或确认。"""
    if case_set.status in {"confirmed", "cancelled"}:
        raise AppError(ErrorCode.VALIDATION, "用例集已终态，不可修改")
    if confirmation_expired(case_set.expires_at, utcnow()):
        raise AppError(ErrorCode.VALIDATION, "用例确认已超时，请重新生成")


def _lock_editable_case_set(db: Session, set_id: str) -> tuple[CaseSet, Task | None]:
    """与超时扫描保持 CaseSet→Task 锁序，并在持锁后复验编辑状态。"""
    case_set = _get_case_set_or_404(db, set_id, lock=True)
    task = None
    if case_set.task_id:
        task = db.query(Task).filter(Task.id == case_set.task_id).populate_existing().with_for_update().first()
    _assert_editable(case_set)
    if task is not None and task.status != "awaiting_case_confirm":
        raise AppError(ErrorCode.VALIDATION, "关联任务已不在等待确认状态")
    return case_set, task


def _generation_source(db: Session, case_set: CaseSet, user_id: str) -> tuple[str, bool]:
    """复用任务的文本/文件来源并保留截断信号，已知来源不可读时不得伪装无需求。"""
    task, restored = generation_origin(db, case_set)
    config = (task.config or {}) if task else {}
    source = config.get("case_source") or {}
    text = str(source.get("text") or "").strip()
    # 来源 ID 始终属于任务 JSON 快照，Task ORM 没有 file_id 列。
    file_id = str(source.get("file_id") or config.get("file_id") or "").strip()
    if not text and file_id:
        # 用例集是全员只读资产：来源文件属于生成任务，按任务创建者读取，
        # 不要求当前操作者就是上传者。否则成员 B 打开成员 A 的文件来源
        # 草稿时，保存/确认/评审都会因为文件归属校验被 403 拒绝。
        owner_id = str(getattr(task, "created_by", "") or user_id)
        text = _read_stored_file_text(db, file_id, owner_id)
    if not text:
        if restored and task is not None:
            raise AppError(ErrorCode.VALIDATION, "原生成任务缺少可核验需求，不能以无来源稿件入库")
        return "", False
    return clip_source(text)


def _generation_source_text(db: Session, case_set: CaseSet, user_id: str) -> str:
    """P0 门禁使用参与生成的需求窗口，不把手工用例集当成缺 P0。"""
    return _generation_source(db, case_set, user_id)[0]


def _require_p0_waiver(db: Session, case_set: CaseSet, user_id: str, reason: str | None) -> None:
    """来源需求里的 P0 编号没有对应用例时，必须写下豁免原因才能确认。"""
    source_text = _generation_source_text(db, case_set, user_id)
    if not source_text:
        return
    items = [_case_to_item(case) for case in _list_cases(db, case_set)]
    missing = missing_p0_ids(source_text, items)
    if not missing:
        return
    waiver = (reason or "").strip()
    if len(waiver) >= 4:
        return
    shown = "、".join(missing[:8])
    raise AppError(
        ErrorCode.VALIDATION,
        f"仍有 P0 未覆盖：{shown}。确认入库须填写至少 4 个字的豁免原因",
        fields={"p0_waiver_reason": "请填写豁免原因", "missing_p0": shown},
    )


def _list_cases(db: Session, case_set: CaseSet) -> list[CaseItem]:
    """按排序号与创建时间返回用例集内全部用例行。"""
    return (
        db.query(CaseItem)
        .filter(CaseItem.case_set_id == case_set.id)
        .order_by(CaseItem.sort_order.asc(), CaseItem.created_at.asc())
        .all()
    )


def _refresh_generated_count(db: Session, case_set: CaseSet) -> None:
    """按 case_items 实况重算用例集生成条数。"""
    case_set.generated_count = (
        db.query(CaseItem).filter(CaseItem.case_set_id == case_set.id).count()
    )


def _upsert_case(
    db: Session, case_set: CaseSet, case_in: CaseIn, case: CaseItem | None, sort_order: int
) -> CaseItem:
    """按用例 id 更新或插入单行；已有行上未提供的可空字段保留原值。"""
    provided = case_in.model_fields_set
    if case is None:
        case = CaseItem(
            id=case_in.id or uuid_str(),
            case_set_id=case_set.id,
            strategy=case_in.strategy,
            priority=case_in.priority,
            module=case_in.module,
            submodule=case_in.submodule or "",
            feature_point=case_in.feature_point or "",
            name=case_in.name,
            precondition=case_in.precondition or "",
            steps=case_in.steps or "",
            expected=case_in.expected or "",
            test_type=case_in.test_type or "",
            sort_order=sort_order,
        )
        db.add(case)
    else:
        case.sort_order = sort_order
        case.strategy = case_in.strategy
        case.priority = case_in.priority
        case.module = case_in.module
        case.name = case_in.name
        if "submodule" in provided:
            case.submodule = case_in.submodule or ""
        if "feature_point" in provided:
            case.feature_point = case_in.feature_point or ""
        if "precondition" in provided:
            case.precondition = case_in.precondition or ""
        if "steps" in provided:
            case.steps = case_in.steps or ""
        if "expected" in provided:
            case.expected = case_in.expected or ""
        if "test_type" in provided:
            case.test_type = case_in.test_type or ""
    extras = {k: v for k, v in (case_in.model_extra or {}).items() if k not in _RESERVED_EXTRA_KEYS}
    if extras:
        merged = dict(case.extras or {})
        merged.update(extras)
        case.extras = merged
    # 待补全标记与候选/确认门禁共用规则，缺步骤或明确待澄清也不能标成完整。
    case.pending_complete = bool(incomplete_case_fields({
        "name": case.name, "steps": case.steps, "expected": case.expected, "test_type": case.test_type,
    }))
    return case


def _coverage_content(case: CaseItem) -> str:
    """沿用业务快照口径，不把排序和运行状态当作需求证据变更。"""
    snapshot = serialize_case(case)
    return json.dumps([snapshot[key] for key in CASE_DIFF_FIELDS], sort_keys=True, ensure_ascii=False)


def _invalidate_case_links(db: Session, set_id: str, changed_ids: set[str]) -> None:
    """同一用例集事务内使旧证据失效，保留关联供人工重新核对。"""
    if changed_ids:
        db.query(CaseRequirementLink).filter(
            CaseRequirementLink.case_set_id == set_id,
            CaseRequirementLink.case_item_id.in_(changed_ids),
            CaseRequirementLink.verified_current.is_(True),
        ).update({CaseRequirementLink.verified_current: False}, synchronize_session="fetch")


def _merge_column_schema(case_set: CaseSet, extra_keys: list[str]) -> None:
    """把用例中未登记的扩展列并入 column_schema，已有 key 不覆盖。"""
    schema = [col for col in (case_set.column_schema or []) if isinstance(col, dict)]
    existing = {str(col.get("key") or "") for col in schema}
    for key in extra_keys:
        if not key or key in existing or key in _RESERVED_EXTRA_KEYS:
            continue
        schema.append({"key": key, "name": key, "type": "string", "sort_order": len(schema) + 1})
        existing.add(key)
    case_set.column_schema = schema


def _selfcheck_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """编辑/导入后重算确认页提示：无核心正向、缺约束反向。

    这里拿不到用户生成时的策略配比（用例集不持久化该配置），因此用 ``warning``
    而不是 ``error``：用户主动选「只生成正向」时，不能拿默认配比否定其配置。
    生成阶段的 ``selfcheck`` 有配比上下文，仍按 ``error`` 报缺项。
    """
    checks: list[dict[str, Any]] = []
    positives = [item for item in items if item.get("strategy") == "正向"]
    core_positives = [
        item
        for item in positives
        if item.get("priority") == "HX" or "核心" in str(item.get("test_type") or "")
    ]
    if not positives:
        checks.append({"level": "warning", "code": "no_core_positive", "message": "自检提示：未导入任何正向策略用例"})
    elif not core_positives:
        checks.append({"level": "warning", "code": "no_core_positive", "message": "自检提示：正向用例中没有 HX 核心用例"})
    if not any(item.get("strategy") == "反向" for item in items):
        checks.append({"level": "warning", "code": "missing_constraint_negative", "message": "自检提示：缺少反向（约束/异常）策略用例"})
    return checks


def _generation_strategy(task: Task | None) -> tuple[dict[str, int] | None, int | None]:
    """只有已知生成任务才恢复实际策略；手工或缺元数据的历史草稿不套默认配比。"""
    config = (task.config or {}) if task else {}
    if not config.get("case_source") and "strategy_weights" not in config:
        return None, None
    try:
        weights = validate_strategy_weights(config.get("strategy_weights"))
        target = int(config.get("max_cases") or config.get("max_count") or TARGET_COUNT)
    except (ValueError, TypeError) as exc:
        raise AppError(ErrorCode.VALIDATION, "生成策略配置不合法，请重新生成") from exc
    return weights, target


def _review_checks(db: Session, case_set: CaseSet) -> list[dict]:
    """旧恢复稿若没有自己的任何评审记录，不能展示原集合复制来的评分。"""
    reviews = [check for check in (case_set.checks or [])
               if isinstance(check, dict) and check.get("kind") == "ai_review"]
    if reviews and restore_origin(db, case_set.id) is not None:
        if not db.query(CaseReviewRun.id).filter_by(case_set_id=case_set.id).first():
            return []
    return reviews


def _refresh_case_checks(
    db: Session, case_set: CaseSet, items: list[dict], user_id: str = "",
) -> list[dict]:
    """重算策略与质量提示，但保留旧 AI 评审修订，保存不能借此绕过失败评审。

    生成任务的需求原文要传回自检。否则保存一次后，臆造节点和分支缺口会从确认页消失。
    入库门禁仍只看 error，这里多算的 warning 不改变能否确认。
    """
    task, _restored = generation_origin(db, case_set)
    weights, target = _generation_strategy(task)
    source_text = _generation_source_text(db, case_set, user_id) if user_id else ""
    checks = (selfcheck(items, weights=weights, target_count=target, source_text=source_text)
              if weights is not None else _selfcheck_items(items))
    return [*checks, *_review_checks(db, case_set)]


def _require_case_quality(db: Session, case_set: CaseSet, task: Task | None) -> list[CaseItem]:
    """入库前读取实际行，检查正文、已知策略及当前修订 AI 评审，不信任前端完整标记。"""
    cases = _list_cases(db, case_set)
    if not cases:
        raise AppError(ErrorCode.VALIDATION, "用例集至少需要一条用例才能确认入库")
    items = [_case_to_item(case) for case in cases]
    labels = {"name": "名称", "steps": "步骤", "expected": "预期", "clarification": "待澄清内容"}
    incomplete = []
    for index, item in enumerate(items, 1):
        fields = incomplete_case_fields(item)
        if fields:
            incomplete.append(f"第{index}条：" + "、".join(labels[field] for field in fields))
    if incomplete:
        shown = "；".join(incomplete[:8])
        raise AppError(ErrorCode.VALIDATION, f"请先补全用例再入库：{shown}", fields={"cases": shown})
    weights, target = _generation_strategy(task)
    if weights is not None:
        structural = selfcheck(items, weights=weights, target_count=target)
        errors = [str(check.get("message") or "") for check in structural if check.get("level") == "error"]
        if errors:
            shown = "；".join(errors[:8])
            raise AppError(ErrorCode.VALIDATION, shown, fields={"checks": shown})
    reviews = _review_checks(db, case_set)
    has_history = db.query(CaseReviewRun.id).filter(CaseReviewRun.case_set_id == case_set.id).first() is not None
    if reviews or has_history:
        current = reviews[-1] if reviews else {}
        if (current.get("case_set_id", case_set.id) != case_set.id
                or type(current.get("revision")) is not int
                or current["revision"] != case_set.revision):
            raise AppError(ErrorCode.VALIDATION, "AI 评审已过期，请对当前用例重新评审后入库",
                           fields={"ai_review": "请重新评审当前修订"})
        score = current.get("score")
        if (current.get("verdict") != "pass" or type(score) not in {int, float}
                or not 80 <= score <= 100):
            raise AppError(ErrorCode.VALIDATION, "AI 评审未通过（须 pass 且至少 80 分），请修复后重评",
                           fields={"ai_review": "请修复评审问题并重新评审"})
        if type(current.get("case_count")) is not int or current["case_count"] != len(cases):
            raise AppError(ErrorCode.VALIDATION, "AI 评审未覆盖当前全部用例，请拆分并重新评审",
                           fields={"ai_review": "请评审全部当前用例"})
    return cases


def _parsed_row_to_case_in(item: dict[str, Any]) -> CaseIn:
    """把 Excel 解析行转为 CaseIn；extras 平铺为扩展列。"""
    payload = {key: value for key, value in item.items() if key != "extras"}
    payload.update(item.get("extras") or {})
    return CaseIn.model_validate(payload)








def _case_creator_names(db: Session, rows: list[CaseSet]) -> dict[str, str]:
    """批量解析用例集创建人显示名；缺失/已删账号返回空串（前端显示未知）。"""
    ids = {row.created_by for row in rows if row.created_by}
    if not ids:
        return {}
    users = db.query(User.id, User.display_name, User.username).filter(User.id.in_(ids)).all()
    return {row.id: (row.display_name or row.username or "") for row in users}


def _case_set_access(case_set: CaseSet, user: User) -> CaseSetAccessOut:
    """按当前调用者与集合状态计算能力位（R-BIZ-13）；仅作前端体验层，服务端仍复核。"""
    if case_set.deleted_at is not None:
        return CaseSetAccessOut()
    editable = case_set_is_editable(case_set)
    can_edit = editable and can_edit_case_set(user, case_set)
    owner_or_admin = is_owner_or_admin(user)
    creator = bool(case_set.created_by and case_set.created_by == user.id)
    return CaseSetAccessOut(
        can_edit=can_edit,
        can_confirm=editable and owner_or_admin,
        can_cancel=editable and (owner_or_admin or can_edit),
        can_delete=owner_or_admin or (creator and case_set.status == "generated"),
    )


def _case_set_out(case_set: CaseSet, user: User, names: dict[str, str]) -> CaseSetOut:
    """按查看者和集合当前状态构造列表项或写操作回执。"""
    out = CaseSetOut.model_validate(case_set)
    out.created_by_name = names.get(case_set.created_by or "", "")
    out.access = _case_set_access(case_set, user)
    return out


def _enforce_case_edit(
    db: Session, request: FastApiRequest | None, user: User, case_set: CaseSet,
    action: str = "case_set:edit",
) -> None:
    """编辑类写接口统一按本人草稿/Owner/Admin 判定；受 ROLE_ENFORCEMENT_MODE 灰度。"""
    enforce_or_audit(
        db, request, user, can_edit_case_set(user, case_set),
        required=ROLE_OWNER, action=action, target_type="case_set", target_id=case_set.id,
        message="只能修改本人创建的未入库草稿；已入库或他人集合由团队负责人维护",
    )


@router.get("")
def list_case_sets(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    page: int | None = Query(default=None, ge=1, description="当前页码（从1开始）"),
    page_size: int | None = Query(default=None, ge=1, le=500, description="每页条数"),
    q: str | None = Query(default=None, description="用例集名称检索关键字"),
    status: str | None = Query(default=None, description="按状态过滤：generated/confirmed/cancelled"),
    created_by: str | None = Query(default=None, max_length=128, description="按创建人过滤"),
    review_state: str | None = Query(default=None, description="按评审状态过滤"),
):
    """列出全部用例集，按契约返回 {items, total} 包装，支持分页、关键词与状态/创建人筛选。"""
    if status is not None and status not in {"generated", "confirmed", "cancelled"}:
        raise AppError(ErrorCode.VALIDATION, "status 过滤值不合法")
    if review_state is not None and review_state not in {"draft", "reviewing", "approved", "changes_requested"}:
        raise AppError(ErrorCode.VALIDATION, "review_state 过滤值不合法")
    query = db.query(CaseSet)
    filters = [CaseSet.deleted_at.is_(None)]
    if q and q.strip():
        filters.append(CaseSet.name.ilike(f"%{q.strip()}%"))
    if status is not None:
        filters.append(CaseSet.status == status)
    if created_by is not None and created_by.strip():
        filters.append(CaseSet.created_by == created_by.strip())
    if review_state is not None:
        filters.append(CaseSet.review_state == review_state)
    query = query.filter(*filters)
    # 只对主键做聚合，避免 count 包一层「全列子查询」。
    total = db.query(func.count(CaseSet.id)).filter(*filters).scalar() or 0
    query = query.order_by(CaseSet.created_at.desc(), CaseSet.id.desc())
    if page is not None and page_size is not None:
        rows = query.offset((page - 1) * page_size).limit(page_size).all()
    else:
        rows = query.limit(MAX_LIST_ROWS).all()
    names = _case_creator_names(db, rows)
    return {
        "items": [_case_set_out(row, user, names) for row in rows],
        "total": total,
        # 未分页且行数超过上限时明确告知，前端据此提示改用分页参数。
        "truncated": total > len(rows),
    }


@router.post("", response_model=CaseSetOut, status_code=201)
def create_case_set(
    body: CaseSetCreate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建空用例集（status=generated，generated_count=0）；expires_at 留空由任务域写入。"""
    if body.folder_id:
        assert_folder_exists(db, CaseFolder, body.folder_id)
    case_set = CaseSet(
        name=body.name,
        folder_id=body.folder_id,
        column_schema=[col.model_dump() for col in body.column_schema or []],
        created_by=user.id,
    )
    db.add(case_set)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_create",
            target_type="case_set",
            target_id=case_set.id,
            detail={"name": case_set.name, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _case_set_out(case_set, user, _case_creator_names(db, [case_set]))


def _load_generation_request(
    body: CaseAiGenerateIn, db: Session, user: User
) -> tuple[str, bool, dict[str, int], int]:
    """读来源并裁剪。越权在入队前拒绝，不把文档正文交给队列。"""
    source_text = body.source_text or ""
    if body.source_doc_id:
        source_text = _read_stored_file_text(db, body.source_doc_id, user.id)
    if not source_text.strip():
        raise AppError(ErrorCode.VALIDATION, "需要提供需求文档内容 source_text 或来源文档 source_doc_id")
    source_text, source_truncated = clip_source(source_text)
    weights = dict(body.strategy_weights or STRATEGY_WEIGHTS)
    return source_text, source_truncated, weights, body.max_count


def _preview_error(exc: PreviewError) -> AppError:
    code = {
        "UPSTREAM": ErrorCode.UPSTREAM,
        "VALIDATION": ErrorCode.VALIDATION,
        "BUDGET_EXCEEDED": ErrorCode.BUDGET_EXCEEDED,
        "TIMEOUT": ErrorCode.TIMEOUT,
        "INTERNAL": ErrorCode.INTERNAL,
        "CONCURRENCY": ErrorCode.CONCURRENCY,
        "NOT_FOUND": ErrorCode.NOT_FOUND,
    }.get(exc.code, ErrorCode.INTERNAL)
    return AppError(code, exc.message)


def _enqueue_case_ai(db: Session, user: User, kind: str, payload: dict[str, Any]) -> dict[str, str]:
    """写入 Worker 队列。请求本身不等模型。"""
    capability = "case_set:review" if kind == "review" else "account:active"
    job = CaseAiJob(
        user_id=user.id,
        kind=kind,
        status="queued",
        required_capability=capability,
        payload=payload,
        result={},
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {"job_id": job.id, "status": job.status}


def _active_ai_review(db: Session, case_set_id: str, revision: int) -> CaseAiJob | None:
    """查询同修订有效在途作业；调用方需先锁用例集以串行化入队和确认。"""
    return (
        db.query(CaseAiJob)
        .filter(
            CaseAiJob.kind == "review",
            CaseAiJob.payload["case_set_id"].as_string() == case_set_id,
            cast(CaseAiJob.payload["revision"].as_string(), String) == str(revision),
            or_(CaseAiJob.status == "queued", and_(CaseAiJob.status == "running",
                                                   CaseAiJob.claim_expires_at > utcnow())),
        )
        .order_by(CaseAiJob.created_at, CaseAiJob.id)
        .first()
    )


def _enqueue_ai_review(db: Session, user: User, payload: dict[str, Any]) -> dict[str, str]:
    """复用本人在途任务；跨成员仅说明进行中，不暴露个人作业身份。"""
    active = _active_ai_review(db, payload["case_set_id"], payload["revision"])
    if active:
        result = ({"job_id": active.id, "status": active.status}
                  if active.user_id == user.id else {"status": "in_progress"})
        db.commit()
        return result
    return _enqueue_case_ai(db, user, "review", payload)


def execute_generate_cases(
    body: CaseAiGenerateIn,
    db: Session,
    user: User,
) -> dict[str, Any]:
    """同步生成候选。单测直接调用；线上请求改走 ``ai_generate_cases`` 入队。"""
    source_text, source_truncated, weights, max_count = _load_generation_request(body, db, user)

    def call_model(system: str, user_prompt: str, **kwargs: Any) -> Any:
        return call_agent_model(db, system, user_prompt, **kwargs)

    try:
        # call_agent_model 会用请求会话查协议档：串行执行，避免多线程共用一个会话。
        result = generate_candidates(source_text, max_count, weights, call_model, parallelism=1)
    except PreviewError as exc:
        raise _preview_error(exc) from exc
    result["source_truncated"] = source_truncated
    return result


# 固定路径必须声明在 /{set_id} 之前，避免被路径参数吞掉。
@router.get("/generation-records")
def get_generation_records(
    kind: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """在用例页统一查看生成记录，执行与权限仍由原有两条队列负责。"""
    return list_generation_records(
        db,
        user.id,
        kind=kind,
        status=status,
        q=q,
        offset=offset,
        limit=limit,
        can_cancel_any=is_owner_or_admin(user),
    )


@router.post("/ai-generate", status_code=202)
def ai_generate_cases(
    body: CaseAiGenerateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """把候选用例生成放进 Worker 队列。结果用 GET /ai-jobs/{job_id} 取回。"""
    source_text, source_truncated, weights, max_count = _load_generation_request(body, db, user)
    return _enqueue_case_ai(db, user, "generate", {
        "source_text": source_text,
        "source_truncated": source_truncated,
        "strategy_weights": weights,
        "max_count": max_count,
    })


def _public_review_diagnostics(result: Any) -> dict[str, Any] | None:
    """只展示评审实测耗时与用量，历史异常字段和未知数值不能透传。"""
    diagnostics = result.get("diagnostics") if isinstance(result, dict) else None
    if not isinstance(diagnostics, dict):
        return None

    def number(value: Any) -> int | None:
        return value if type(value) is int and value >= 0 else None

    def usage(value: Any) -> dict[str, int | None] | None:
        if not isinstance(value, dict):
            return None
        return {key: number(value.get(key)) for key in ("prompt_tokens", "completion_tokens", "total_tokens")}

    raw_attempts = diagnostics.get("attempts")
    attempts = [
        {"elapsed_ms": number(item.get("elapsed_ms")), "usage": usage(item.get("usage"))}
        for item in raw_attempts[:2] if isinstance(item, dict)
    ] if isinstance(raw_attempts, list) else []
    return {"elapsed_ms": number(diagnostics.get("elapsed_ms")), "attempts": attempts,
            "total_usage": usage(diagnostics.get("total_usage"))}


@router.get("/ai-jobs/{job_id}")
def get_case_ai_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """查询当前成员的用例 AI 任务。成功时 result 与原先同步响应相同。"""
    job = db.get(CaseAiJob, job_id)
    if job is None or job.user_id != user.id:
        raise AppError(ErrorCode.NOT_FOUND, "AI 任务不存在")
    body: dict[str, Any] = {"job_id": job.id, "kind": job.kind, "status": job.status,
                            "request": public_job_request(job.payload)}
    if job.status == "succeeded":
        body["result"] = job.result or {}
    if job.status == "failed":
        body["error"] = public_error(job.error_code, job.error_message or "AI 任务失败")
        if job.kind == "review":
            diagnostics = _public_review_diagnostics(job.result)
            if diagnostics is not None:
                body["diagnostics"] = diagnostics
    return body


@router.post("/ai-jobs/{job_id}/retry", status_code=202)
def retry_case_ai_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request: FastApiRequest = None,  # type: ignore[assignment]
) -> dict[str, str]:
    """明确确认后的重试创建新作业，复查原参数和当前权限，不等待模型或复活旧行。"""
    job = db.query(CaseAiJob).filter(CaseAiJob.id == job_id, CaseAiJob.user_id == user.id).first()
    if job is None:
        raise AppError(ErrorCode.NOT_FOUND, "AI 作业不存在")
    if job.status not in {"succeeded", "failed"}:
        raise AppError(ErrorCode.VALIDATION, "只能重试已结束的 AI 作业")
    payload = deepcopy(job.payload) if isinstance(job.payload, dict) else {}
    if not isinstance(payload.get("source_text"), str):
        raise AppError(ErrorCode.VALIDATION, "原作业缺少需求快照，请重新发起")
    if job.kind == "review":
        try:
            baseline_id = payload.get("source_baseline_id")
            if baseline_id:
                body = CaseAiReviewIn(source_baseline_id=baseline_id)
            elif payload.get("source_kind") == "generation":
                body = CaseAiReviewIn()
            else:
                body = CaseAiReviewIn(source_text=payload.get("source_text"))
        except ValidationError as exc:
            raise AppError(ErrorCode.VALIDATION, "原评审来源无效，请重新发起") from exc
        prepared = _prepare_review_payload(
            str(payload.get("case_set_id") or ""), body, db, user, request=request
        )
        prepared["source_truncated"] = prepared["source_truncated"] or bool(payload.get("source_truncated"))
        return _enqueue_ai_review(db, user, prepared)
    if job.kind not in {"generate", "compare"}:
        raise AppError(ErrorCode.VALIDATION, "作业类型不支持重试")
    if "max_count" not in payload or "strategy_weights" not in payload:
        raise AppError(ErrorCode.VALIDATION, "原作业缺少条数或策略快照，请重新发起")
    try:
        spec_type = CaseAiCompareIn if job.kind == "compare" else CaseAiGenerateIn
        values = {key: payload[key] for key in ("source_text", "strategy_weights", "max_count", "profile_ids",
                                               "source_sha256", "confirmed_requirements")
                  if key in payload and (key not in {"profile_ids", "source_sha256", "confirmed_requirements"} or job.kind == "compare")}
        spec = spec_type.model_validate(values)
    except ValidationError as exc:
        raise AppError(ErrorCode.VALIDATION, "原生成参数无效，请重新发起") from exc
    source, truncated, weights, count = _load_generation_request(spec, db, user)
    prepared = {"source_text": source, "source_truncated": truncated or bool(payload.get("source_truncated")),
                "strategy_weights": weights, "max_count": count}
    if job.kind == "compare":
        _load_compare_profiles(db, spec.profile_ids, user)
        prepared["profile_ids"] = list(spec.profile_ids)
        prepared["source_sha256"] = source_digest(source)
        prepared["confirmed_requirements"] = _validated_compare_requirements(spec, source)
    return _enqueue_case_ai(db, user, job.kind, prepared)


def _load_compare_profiles(
    db: Session, profile_ids: list[str], user: User
) -> list[ProtocolProfile]:
    """按请求顺序取出两个可用协议档，并校验平台/个人归属。"""
    profiles: list[ProtocolProfile] = []
    for profile_id in profile_ids:
        profile = require_profile_usable(db, profile_id, user.id)
        if "agent" not in (profile.usages or []):
            raise AppError(ErrorCode.VALIDATION, f"协议档「{profile.name}」未启用 agent 用途")
        profiles.append(profile)
    return profiles


def _profile_snapshot(profile: ProtocolProfile) -> Any:
    """复制线程需要的协议档字段，避免工作线程触发 ORM 懒加载。"""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=profile.id,
        name=profile.name,
        model=profile.model,
        protocol=profile.protocol,
        base_url=profile.base_url,
        usages=list(profile.usages or []),
        anthropic_version=profile.anthropic_version,
        encrypted_key=profile.encrypted_key,
        visibility=getattr(profile, "visibility", None),
        reasoning_template_id=getattr(profile, "reasoning_template_id", None),
        reasoning_probe=deepcopy(getattr(profile, "reasoning_probe", None)),
    )


def _prepare_compare(
    body: CaseAiCompareIn, db: Session, user: User
) -> tuple[str, bool, list[Any], dict[str, int], int]:
    """校验来源和两个协议档。线程启动前先复制 ORM 字段。"""
    source_text, source_truncated, weights, max_count = _load_generation_request(body, db, user)
    profiles = _load_compare_profiles(db, body.profile_ids, user)
    return source_text, source_truncated, [_profile_snapshot(profile) for profile in profiles], weights, max_count


def _validated_compare_requirements(body: CaseAiCompareIn, source: str) -> list[dict]:
    """来源漂移拒绝继续生成，确认条目的原文区间须真实匹配实际正文。"""
    if body.source_sha256 is not None and body.source_sha256 != source_digest(source):
        raise AppError(ErrorCode.CONCURRENCY, "需求来源已变化，请重新准备并确认规则")
    rows = [row.model_dump() for row in body.confirmed_requirements]
    try:
        validate_evidence(source, rows)
    except ValueError as exc:
        raise AppError(ErrorCode.VALIDATION, str(exc)) from exc
    return rows


@router.post("/compare-source")
def prepare_compare_source(
    body: CaseCompareSourceIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """只读解析本人来源及原文候选，复用生成安全解析，不调用模型或落库。"""
    request = CaseAiGenerateIn(source_doc_id=body.source_doc_id, source_text=body.source_text)
    source, truncated, _weights, _count = _load_generation_request(request, db, user)
    return prepare_source(source, truncated)


def execute_compare_cases(
    body: CaseAiCompareIn,
    db: Session,
    user: User,
) -> dict[str, Any]:
    """同步双模型对比。单测直接调用；线上请求入队后由 Worker 执行。"""
    source_text, source_truncated, snapshots, weights, max_count = _prepare_compare(body, db, user)

    def call_profile(profile: Any, system: str, user_prompt: str, **kwargs: Any) -> Any:
        return call_profile_model(profile, system, user_prompt, **kwargs)

    result = run_compare(snapshots, source_text, max_count, weights, call_profile,
                         confirmed_requirements=_validated_compare_requirements(body, source_text),
                         source_truncated=source_truncated)
    result["source_truncated"] = source_truncated
    return result


@router.post("/ai-compare", status_code=202)
def ai_compare_cases(
    body: CaseAiCompareIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """登记双模型对比。两侧仍并行，但是在 Worker 里，不再占住这条请求。"""
    source_text, source_truncated, snapshots, weights, max_count = _prepare_compare(body, db, user)
    return _enqueue_case_ai(db, user, "compare", {
        "source_text": source_text,
        "source_truncated": source_truncated,
        "strategy_weights": weights,
        "max_count": max_count,
        "profile_ids": [profile.id for profile in snapshots],
        "source_sha256": source_digest(source_text),
        "confirmed_requirements": _validated_compare_requirements(body, source_text),
    })


@router.post("/ai-coverage")
def check_case_coverage(
    body: CaseCoverageIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """需求覆盖自检：找出需求中有、候选里没有的功能点。

    独立请求而非塞进生成流程：生成已占 280 秒预算，再叠加一次模型调用会突破
    反向代理的读超时。这里只做一次轻量复审，失败直接报错由用户重试。
    """
    source_text = body.source_text or ""
    if body.source_doc_id:
        source_text = _read_stored_file_text(db, body.source_doc_id, user.id)
    if not source_text.strip():
        raise AppError(ErrorCode.VALIDATION, "需要提供需求文档内容 source_text 或来源文档 source_doc_id")
    source_text, source_truncated = clip_source(source_text)
    cases = [case.model_dump() for case in body.cases]
    system, user_prompt = build_coverage_prompt(source_text, cases)
    with sync_model_slot():
        result = call_agent_model(db, system, user_prompt, temperature=0.1,
                                  max_tokens=COVERAGE_MAX_TOKENS,
                                  timeout_s=COVERAGE_TIMEOUT_S)
    try:
        coverage = parse_coverage(result.text)
    except (ValueError, json.JSONDecodeError) as exc:
        raise AppError(ErrorCode.UPSTREAM, "覆盖检查输出无法解析，请重试") from exc
    return {**coverage, "source_truncated": source_truncated, "case_count": len(cases)}


@router.get("/adoption-intents/{intent_id}")
def get_adoption_intent(intent_id: str, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """仅核对本人已提交的采纳入口；未找到不代表另一个请求已经结束。"""
    receipt = (db.query(CaseAdoptionReceipt)
               .filter_by(user_id=user.id, intent_id=intent_id).first())
    if not receipt or not receipt.result_set_id or receipt.result is None:
        raise AppError(ErrorCode.NOT_FOUND, "没有找到已提交的保存回执")
    _get_case_set_or_404(db, receipt.result_set_id)
    return {"operation": receipt.operation, "case_set_id": receipt.result_set_id}


@router.post("/from-candidates", response_model=CaseSetDetailOut, status_code=201)
def create_case_set_from_candidates(
    body: CaseSetFromCandidatesIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """一次事务保存人工采纳的候选、用例集和自检结果，失败不留空草稿。"""
    name = body.name.strip()
    if not name:
        raise AppError(ErrorCode.VALIDATION, "用例集名称不能为空")
    try:
        receipt, replay = reserve_intent(db, user.id, body.save_intent_id, "create", None, body)
        if replay:
            _get_case_set_or_404(db, receipt.result_set_id)
            return CaseSetDetailOut.model_validate(receipt.result)
        source_job = lock_adoption_job(db, body.source_job_id, user.id)
        if body.folder_id:
            assert_folder_exists(db, CaseFolder, body.folder_id)
        case_set = CaseSet(name=name, folder_id=body.folder_id, created_by=user.id, revision=1)
        db.add(case_set)
        db.flush()
        extra_keys = [key for case_in in body.cases for key in (case_in.model_extra or {})]
        _merge_column_schema(case_set, extra_keys)
        for index, case_in in enumerate(body.cases):
            # 候选不能指定持久身份；只采纳正文和业务扩展列。
            _upsert_case(db, case_set, case_in.model_copy(update={"id": None}), None, index)
        db.flush()
        items = [_case_to_item(case) for case in _list_cases(db, case_set)]
        case_set.generated_count = len(items)
        case_set.checks = _selfcheck_items(items)
        record_adoption(source_job, case_set.id)
        notify_pending_case_confirm(db, case_set)
        db.add(AuditLog(
            user_id=user.id, action="case_set_create", target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "source": "ai_candidates",
                "case_count": len(items),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        ))
        db.flush()
        db.refresh(case_set)
        detail = CaseSetDetailOut.model_validate(case_set)
        detail.cases = items
        if receipt is not None:
            receipt.result_set_id = case_set.id
            receipt.result = detail.model_dump(mode="json")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return detail


def _read_stored_file_text(db: Session, file_id: str, user_id: str) -> str:
    """校验来源归属并共用安全解析器，读取层不隐瞒正文截断。"""
    from pathlib import Path

    stored = require_owned_source_file(db, file_id, user_id)
    if not stored.storage_path:
        raise AppError(ErrorCode.NOT_FOUND, "来源文档不存在或已删除")
    path = Path(stored.storage_path)
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_DOCUMENT_BYTES + 1)
        # 存储路径使用 UUID；格式只取原始上传元数据。clip_source 在调用方统一标记截断。
        return extract_document_text(content, filename=stored.filename, kind=stored.kind)
    except FileNotFoundError as exc:
        raise AppError(ErrorCode.NOT_FOUND, "来源文档已从磁盘移除") from exc
    except DocumentTextError as exc:
        raise AppError(ErrorCode.VALIDATION, str(exc)) from exc
    except OSError as exc:
        logger.debug("来源文档读取失败 type=%s", type(exc).__name__)
        raise AppError(ErrorCode.INTERNAL, "读取来源文档失败") from exc


@router.get("/import-template")
def download_import_template(
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """下载平台标准列 Excel 模板（含填写说明工作表）。"""
    content = build_import_template()
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_import_template",
            target_type="case_set",
            target_id="template",
            detail={"fmt": "xlsx"},
            ip=client_ip(request),
        )
    )
    db.commit()
    filename = quote("用例导入模板.xlsx")
    return Response(
        content=content,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


# 固定路径 /import 必须在 /{set_id} 路由前声明，避免被当作用例集 ID。
@router.post("/import", status_code=201)
async def create_case_set_from_excel(
    request: FastApiRequest,
    file: UploadFile = File(...),
    name: str = Form(...),
    folder_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """单事务创建用例集并导入 Excel；失败时不留下空草稿。"""
    name = name.strip()
    if not name or len(name) > 100:
        raise AppError(ErrorCode.VALIDATION, "用例集名称长度须为 1 至 100 字")
    parsed, fmt, skipped = await _read_import_file(file)

    def write() -> dict[str, Any]:
        """逐行写入与提交是阻塞 DB IO（最多 80 行 upsert），在线程池执行。"""
        try:
            if folder_id:
                assert_folder_exists(db, CaseFolder, folder_id)
            case_set = CaseSet(name=name, folder_id=folder_id, created_by=user.id)
            db.add(case_set)
            db.flush()
            imported = _write_imported_cases(
                db, case_set, parsed, fmt, skipped, "replace", file.filename, request, user,
            )
            notify_pending_case_confirm(db, case_set)
            db.add(AuditLog(
                user_id=user.id, action="case_set_create", target_type="case_set",
                target_id=case_set.id,
                detail={"name": case_set.name, "actor_role": role_of(user)},
                ip=client_ip(request),
            ))
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(case_set)
        return {"case_set_id": case_set.id, **_import_result(case_set, fmt, "replace", imported, skipped)}

    return await asyncio.to_thread(write)


@router.delete("/{set_id}", status_code=204, response_class=Response)
def delete_case_set(
    set_id: str,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除用例集：只打软删标记，版本快照与评审记录保留供审计。

    草稿与已入库走同一套语义——列表与详情不再返回，历史版本仍可按需回溯。
    """
    case_set = _get_case_set_or_404(db, set_id, lock=True)
    enforce_or_audit(
        db,
        request,
        user,
        is_owner_or_admin(user) or can_edit_case_set(user, case_set),
        required=ROLE_OWNER,
        action="case_set:delete",
        target_type="case_set",
        target_id=case_set.id,
        message="只能删除本人未入库草稿；已入库集合由团队负责人维护",
    )
    case_set.deleted_at = datetime.now(UTC)
    # 删除待确认草稿时同步取消关联任务（与废弃、超时扫描同一 CaseSet→Task 锁序）。
    # 旧实现只打删除标记：任务仍停在 awaiting_case_confirm，而一个会话同时只能有
    # 一个未完成任务，该会话要等 72 小时超时扫描后才能再发起生成。
    cancelled_task_id = None
    if case_set.task_id and case_set.status == "generated":
        task = (
            db.query(Task)
            .filter(Task.id == case_set.task_id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if task is not None and task.status == "awaiting_case_confirm":
            task.status = "cancelled"
            task.finished_at = utcnow()
            cancelled_task_id = task.id
            record_case_outcome(db, task, "cancelled")
    if case_set.status == "generated":
        case_set.status = "cancelled"
    close_pending_reviews(db, case_set, actor_id=user.id, reason="用例集已删除，评审请求关闭")
    notify_case_set_terminal(db, case_set, event="deleted", actor_id=user.id)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_delete",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "status": case_set.status,
                "confirmed_count": case_set.confirmed_count,
                "actor_role": role_of(user),
                **({"cancelled_task_id": cancelled_task_id} if cancelled_task_id else {}),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    return Response(status_code=204)


@router.get("/{set_id}", response_model=CaseSetDetailOut)
def get_case_set(
    set_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """读取用例集详情，含全部用例行（固定字段 + 扩展列平铺）。"""
    case_set = _get_case_set_or_404(db, set_id)
    detail = CaseSetDetailOut.model_validate(case_set)
    detail.created_by_name = _case_creator_names(db, [case_set]).get(case_set.created_by or "", "")
    detail.access = _case_set_access(case_set, user)
    detail.checks = [
        check for check in (detail.checks or []) if check.get("kind") != "ai_review"
    ] + _review_checks(db, case_set)
    detail.cases = [_case_to_item(case) for case in _list_cases(db, case_set)]
    detail.agent_generation_scope = _agent_generation_scope(db, case_set)
    return detail


@router.put("/{set_id}", response_model=CaseSetOut)
def update_case_set(
    set_id: str,
    body: CaseSetUpdate,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按提供的字段更新用例集；column_schema 整体替换，confirmed 集拒绝修改。"""
    case_set, _task = _lock_editable_case_set(db, set_id)
    _enforce_case_edit(db, request, user, case_set, "case_set:update")
    values = body.model_dump(exclude_unset=True)
    expected_revision = values.pop("expected_revision", None)
    # 名称列为 NOT NULL：显式 null 在写库前返回 VALIDATION，不能留给 commit 抛 500。
    if "name" in values and values["name"] is None:
        raise AppError(ErrorCode.VALIDATION, "用例集名称不能为空")
    if "column_schema" in values and values["column_schema"] is None:
        raise AppError(ErrorCode.VALIDATION, "column_schema 不能为 null，请传空数组清空扩展列")
    if "column_schema" in values and expected_revision != case_set.revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例列已由其他操作更新，请刷新后再保存")
    if "folder_id" in values:
        folder_id = values.pop("folder_id")
        if folder_id is not None:
            assert_folder_exists(db, CaseFolder, folder_id)
        case_set.folder_id = folder_id
    if "column_schema" in values:
        case_set.column_schema = values.pop("column_schema")
        case_set.revision += 1
        invalidate_review_for_edit(db, case_set, user.id)
    for field, value in values.items():
        setattr(case_set, field, value)
    # 用例集元信息变更写审计（与 dataset_update / folder_update 口径一致）
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_update",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "fields": sorted(body.model_fields_set),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _case_set_out(case_set, user, _case_creator_names(db, [case_set]))


@router.put("/{set_id}/cases")
def save_cases(
    set_id: str,
    body: CasesPayload,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request: FastApiRequest = None,  # type: ignore[assignment]
):
    """按用例 id 批量 upsert 用例行与扩展列；id 缺省时服务端生成，保存后重算 generated_count。"""
    receipt, replay = reserve_intent(db, user.id, body.save_intent_id, "append", set_id, body)
    if replay:
        _get_case_set_or_404(db, receipt.result_set_id)
        return receipt.result
    case_set, _task = _lock_editable_case_set(db, set_id)
    _enforce_case_edit(db, request, user, case_set, "case_set:save")
    if case_set.revision != body.expected_revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已由其他操作更新，请刷新后再保存")
    source_job = lock_adoption_job(db, body.source_job_id, user.id)
    if body.column_schema is not None:
        case_set.column_schema = [column.model_dump() for column in body.column_schema]
    existing = {
        case.id: case
        for case in db.query(CaseItem).filter(CaseItem.case_set_id == case_set.id).all()
    }
    # 当前视图保存语义：载荷中未包含的现有用例视为已删除（前端"批量删除→保存修改"依赖此行为）
    payload_ids = {case_in.id for case_in in body.cases if case_in.id}
    for case_id, case in existing.items():
        if case_id not in payload_ids:
            db.delete(case)
    # 显式 id 未命中时按插入处理；被其它用例集占用则统一查一次后拒绝，避免逐行回查。
    missing_ids = payload_ids - set(existing)
    clashes = {
        case.id
        for case in db.query(CaseItem).filter(CaseItem.id.in_(missing_ids)).all()
    } if missing_ids else set()
    changed_ids: set[str] = set()
    for index, case_in in enumerate(body.cases):
        target = existing.get(case_in.id) if case_in.id else None
        if case_in.id and target is None and case_in.id in clashes:
            raise AppError(ErrorCode.VALIDATION, f"用例 {case_in.id} 不属于该用例集")
        previous = _coverage_content(target) if target is not None else None
        saved = _upsert_case(db, case_set, case_in, target, index)
        if previous is not None and previous != _coverage_content(saved):
            changed_ids.add(saved.id)
    _invalidate_case_links(db, set_id, changed_ids)
    db.flush()
    _refresh_generated_count(db, case_set)
    cases = _list_cases(db, case_set)
    case_set.checks = _refresh_case_checks(db, case_set, [_case_to_item(case) for case in cases], user.id)
    case_set.revision += 1
    invalidate_review_for_edit(db, case_set, user.id)
    record_adoption(source_job, case_set.id)
    result = {"items": [_case_to_item(case) for case in cases], "total": len(cases),
              "checks": case_set.checks, "revision": case_set.revision}
    if receipt is not None:
        receipt.result_set_id = case_set.id
        receipt.result = result
    db.commit()
    return result


def _baseline_review_source(db: Session, baseline_id: str) -> tuple[str, bool]:
    """已确认基线与需求详情接口同权，只将人工校对后的条目送入评审。"""
    baseline = db.get(RequirementBaseline, baseline_id)
    if baseline is None:
        raise AppError(ErrorCode.NOT_FOUND, "需求基线不存在")
    if baseline.status != "confirmed":
        raise AppError(ErrorCode.VALIDATION, "只能选择已确认的需求基线")
    items = db.query(RequirementItem).filter_by(baseline_id=baseline_id).order_by(
        RequirementItem.sort_order, RequirementItem.id,
    )
    source = ""
    for item in items.yield_per(100):
        source += f"{item.req_no} {item.priority} {item.title}\n{item.description}\n"
        if len(source) > _SOURCE_DOC_MAX_CHARS:
            break
    if not source.strip():
        raise AppError(ErrorCode.VALIDATION, "该基线没有已确认的需求条目")
    return clip_source(source)


def _prepare_review_payload(
    set_id: str,
    body: CaseAiReviewIn,
    db: Session,
    user: User,
    request: FastApiRequest | None = None,
) -> dict[str, Any]:
    """首次评审与记录重试共用存在性、来源、非空和当前修订校验。"""
    case_set, _task = _lock_editable_case_set(db, set_id)
    _enforce_case_edit(db, request, user, case_set, "case_set:ai_review")
    case_count = db.query(CaseItem.id).filter(CaseItem.case_set_id == set_id).count()
    if not case_count:
        raise AppError(ErrorCode.VALIDATION, "用例集为空，没有可评审的内容")
    # Worker 单次评审只送 MAX_COUNT 条，并回报实际覆盖条数；入库门禁要求
    # 覆盖条数等于全部用例。超限集合若先评审再确认，会永久停在“未覆盖全部”
    # 且没有拆分入口。入队前明确拒绝，避免形成无法自解的循环。
    if case_count > MAX_COUNT:
        raise AppError(
            ErrorCode.VALIDATION,
            f"AI 评审最多覆盖 {MAX_COUNT} 条用例，当前 {case_count} 条；请拆分为更小的用例集后再评审",
            fields={"ai_review": f"最多 {MAX_COUNT} 条"},
        )

    source_text = (body.source_text or "").strip()
    doc_id = body.source_doc_id
    baseline_id = body.source_baseline_id
    if baseline_id and (source_text or doc_id):
        raise AppError(ErrorCode.VALIDATION, "需求基线、文本和文件来源不能同时选择")
    source_kind = "structure"
    source_truncated = False
    if baseline_id:
        source_text, source_truncated = _baseline_review_source(db, baseline_id)
        source_kind = "baseline"
    elif not source_text and not doc_id:
        source_text, source_truncated = _generation_source(db, case_set, user.id)
        if source_text:
            source_kind = "generation"
    elif doc_id and not source_text:
        source_text = _read_stored_file_text(db, doc_id, user.id)
        source_kind = "document"
    else:
        source_kind = "text"
    if source_text.strip():
        source_text, truncated = clip_source(source_text)
        source_truncated = source_truncated or truncated
    task, _restored = generation_origin(db, case_set)
    weights, _target = _generation_strategy(task)
    return {
        "case_set_id": set_id,
        "revision": case_set.revision,
        "source_text": source_text,
        "source_truncated": source_truncated,
        "source_kind": source_kind,
        "source_baseline_id": baseline_id,
        "strategy_weights": weights,
    }


@router.post("/{set_id}/ai-review", status_code=202)
def ai_review_case_set(
    set_id: str,
    body: CaseAiReviewIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request: FastApiRequest = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """只登记评审；打分及版本证据仍由 Worker 执行，不在请求线程等待模型。"""
    return _enqueue_ai_review(
        db, user, _prepare_review_payload(set_id, body, db, user, request=request)
    )


@router.post("/{set_id}/confirm", response_model=CaseSetOut)
def confirm_case_set(
    set_id: str,
    body: CaseConfirmIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """确认用例入库（ok=true）或废弃（ok=false），并联动关联 testcase 任务状态。

    edits / mapping_target / target_id 为兼容字段，仅记入审计明细；
    旧评测数据集映射已停用。
    """
    case_set, task = _lock_editable_case_set(db, set_id)
    if body.ok:
        enforce_or_audit(
            db,
            request,
            user,
            is_owner_or_admin(user),
            required=ROLE_OWNER,
            action="case_set:confirm",
            target_type="case_set",
            target_id=case_set.id,
            message="需要团队负责人或管理员确认入库",
        )
    else:
        enforce_or_audit(
            db,
            request,
            user,
            can_edit_case_set(user, case_set),
            required=ROLE_OWNER,
            action="case_set:reject",
            target_type="case_set",
            target_id=case_set.id,
            message="只能废弃本人未入库草稿",
        )
    if case_set.revision != body.expected_revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已由其他操作更新，请刷新后再审核")
    method = None
    if body.ok:
        if _active_ai_review(db, case_set.id, case_set.revision):
            raise AppError(ErrorCode.VALIDATION, "当前修订的 AI 评审正在进行，请完成后再确认入库")
        # 人工评审结论必须约束确认：评审人明确要求修改时，作者不能直接入库。
        if case_set.review_state == "changes_requested" or outstanding_requests(db, case_set.id):
            raise AppError(ErrorCode.VALIDATION, "评审要求修改，请先处理评审意见或重新发起评审")
        if db.query(CaseReviewRequest.id).filter(
            CaseReviewRequest.case_set_id == case_set.id, CaseReviewRequest.status == "pending"
        ).first():
            raise AppError(ErrorCode.VALIDATION, "人工评审仍在进行，请先完成评审或明确关闭请求")
        close_pending_reviews(db, case_set, actor_id=user.id, reason="确认入库时关闭未完成的评审请求")
        quality_task, _restored = generation_origin(db, case_set)
        cases = _require_case_quality(db, case_set, quality_task)
        _require_p0_waiver(db, case_set, user.id, body.p0_waiver_reason)
        case_set.generated_count = len(cases)
        case_set.checks = _refresh_case_checks(db, case_set, [_case_to_item(case) for case in cases], user.id)
        if (body.p0_waiver_reason or "").strip():
            case_set.p0_waiver_reason = body.p0_waiver_reason.strip()[:500]
        # 入库即形成不可变版本；后续回滚只新建草稿，不改写该快照。
        create_version(db, case_set, user_id=user.id, reason="confirm")
        case_set.status = "confirmed"
        case_set.confirmed_count = case_set.generated_count
        latest = latest_review_request(db, case_set.id)
        method = "human_review" if current_human_approval(case_set, latest) else "direct"
        case_set.review_state = "approved"
        # N-05：确认入库即物化为跨用例集资产；重复确认幂等。
        materialize_case_set(db, case_set, user_id=user.id)
        notify_case_set_terminal(db, case_set, event="confirmed", actor_id=user.id)
        task_status = "succeeded"
    else:
        close_pending_reviews(db, case_set, actor_id=user.id, reason="用例集废弃时关闭评审请求")
        case_set.status = "cancelled"
        notify_case_set_terminal(db, case_set, event="cancelled", actor_id=user.id)
        task_status = "cancelled"
    # 仅当关联任务仍在等待用例确认时联动流转，其余状态由任务域自行负责。
    # 进度里的「等待确认入库」是生成当时的句子，入库或废弃后要改成当前结果。
    if task:
        task.status = task_status
        task.finished_at = utcnow()
        record_case_outcome(db, task, case_set.status)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_confirm",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "ok": body.ok,
                "confirmation_method": method,
                "mapping_target": body.mapping_target,
                "target_id": body.target_id,
                "p0_waiver_reason": (body.p0_waiver_reason or "").strip() or None,
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _case_set_out(case_set, user, _case_creator_names(db, [case_set]))


@router.post("/{set_id}/cancel", response_model=CaseSetOut)
def cancel_case_set(
    set_id: str,
    body: CaseCancelIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """废弃用例集；关联的 awaiting_case_confirm 任务同步置 cancelled。"""
    case_set, task = _lock_editable_case_set(db, set_id)
    enforce_or_audit(
        db,
        request,
        user,
        can_edit_case_set(user, case_set),
        required=ROLE_OWNER,
        action="case_set:cancel",
        target_type="case_set",
        target_id=case_set.id,
        message="只能废弃本人未入库草稿",
    )
    if case_set.revision != body.expected_revision:
        raise AppError(ErrorCode.CONCURRENCY, "用例已由其他操作更新，请刷新后再废弃")
    close_pending_reviews(db, case_set, actor_id=user.id, reason="用例集废弃时关闭评审请求")
    case_set.status = "cancelled"
    notify_case_set_terminal(db, case_set, event="cancelled", actor_id=user.id)
    if task:
        task.status = "cancelled"
        task.finished_at = utcnow()
        record_case_outcome(db, task, case_set.status)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_cancel",
            target_type="case_set",
            target_id=case_set.id,
            detail={"name": case_set.name, "reason": body.reason, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(case_set)
    return _case_set_out(case_set, user, _case_creator_names(db, [case_set]))


@router.post("/{set_id}/map")
def map_cases(
    set_id: str,
    body: CaseMapIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """历史评测数据集映射已停用；用例审核后仅在用例域入库。"""
    raise AppError(ErrorCode.VALIDATION, "评测数据集映射已停用，请在用例页审核入库")


@router.post("/{set_id}/ai-fill")
def ai_fill_cases(
    set_id: str,
    body: CaseAiFillIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request: FastApiRequest = None,  # type: ignore[assignment]
):
    """按 Agent 协议档补全指定用例缺失字段；返回 {id, ...补全字段} 候选，不直接落库。"""
    case_set, _task = _lock_editable_case_set(db, set_id)
    _enforce_case_edit(db, request, user, case_set, "case_set:ai_fill")
    # 补全只生成候选，调用供应商期间释放行锁，避免阻塞取消和超时扫描。
    db.commit()
    cases = (
        db.query(CaseItem)
        .filter(CaseItem.case_set_id == set_id, CaseItem.id.in_(body.case_ids))
        .all()
    )
    if len(cases) != len(set(body.case_ids)):
        raise AppError(ErrorCode.VALIDATION, "部分用例不存在")

    payload = json.dumps(
        [_case_to_item(case) for case in sorted(cases, key=lambda c: c.sort_order)],
        ensure_ascii=False,
    )
    fields_hint = (
        "、".join(body.fields) if body.fields else "name/expected/precondition/steps/module/submodule/feature_point/test_type/priority"
    )
    instruction = body.instruction or "请结合用例已有内容，补全缺失字段"
    system = (
        "你是资深测试设计专家，负责补全测试用例。只输出一个 JSON 数组，"
        "每条必须含 id 与补全后的字段，保持字段名与输入一致，不要输出解释文字或代码围栏。"
    )
    user_prompt = (
        f"{instruction}。请补全以下用例中缺失的 {fields_hint} 字段，"
        f"已有内容保持不变，只输出 JSON 数组（每条含 id）。\n\n用例：\n{payload}"
    )
    with sync_model_slot():
        result = call_agent_model(db, system, user_prompt, temperature=0.2, max_tokens=8192)
    items = extract_json_array(result.text)
    # 模型仅能补全请求范围内的正文/扩展列，不能替换身份、流程状态或已有内容。
    by_id = {case.id: _case_to_item(case) for case in cases}
    allowed_fields = set(CaseIn.model_fields) - {"id"}
    allowed_fields.update(
        str(column["key"]) for column in case_set.column_schema or []
        if isinstance(column, dict) and column.get("key") and column["key"] not in _RESERVED_EXTRA_KEYS
    )
    if body.fields is not None:
        allowed_fields.intersection_update(body.fields)
    filled = []
    seen_ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        case_id = item["id"]
        if case_id not in by_id or case_id in seen_ids:
            continue
        updates = {
            key: value for key, value in item.items()
            if key in allowed_fields and not by_id[case_id].get(key)
        }
        try:
            CaseIn.model_validate({**by_id[case_id], **updates})
        except ValidationError:
            continue
        if updates:
            filled.append({"id": case_id, **updates})
            seen_ids.add(case_id)
    _lock_editable_case_set(db, set_id)
    if not filled:
        raise AppError(ErrorCode.UPSTREAM, "模型未返回可识别的补全结果")
    return {"items": filled}


async def _read_import_file(file: UploadFile) -> tuple[list[dict[str, Any]], str, int]:
    """读取并解析 Excel，写库前完成格式与规模校验。

    openpyxl 解析 10MB 工作簿是秒级 CPU 工作：放线程池执行，不卡住事件循环；
    读取与解析期间持有上传并发闸门，避免多个大上传同时驻留内存。
    """
    filename = (file.filename or "").lower()
    if not filename.endswith((".xlsx", ".xlsm")):
        raise AppError(ErrorCode.VALIDATION, "仅支持 .xlsx，请将 .xls 另存为 .xlsx 后再导入")
    with upload_slot():
        content = await read_upload_limited(file, IMPORT_MAX_BYTES, "文件大小超过 10MB 上限")
        if not content:
            raise AppError(ErrorCode.VALIDATION, "上传文件为空")
        return await asyncio.to_thread(parse_cases_xlsx, content)


def _write_imported_cases(
    db: Session, case_set: CaseSet, parsed: list[dict[str, Any]],
    fmt: str, skipped: int, mode: str, filename: str | None,
    request: FastApiRequest, user: User,
) -> int:
    """在调用方事务中写入导入行与审计；创建新集时由调用方一并提交。"""
    extra_keys: list[str] = []
    for item in parsed:
        extra_keys.extend((item.get("extras") or {}).keys())
    _merge_column_schema(case_set, extra_keys)

    existing = {
        case.id: case
        for case in db.query(CaseItem).filter(CaseItem.case_set_id == case_set.id).all()
    }
    if mode == "replace":
        db.query(CaseItem).filter(CaseItem.case_set_id == case_set.id).delete(synchronize_session=False)
        db.flush()
        existing = {}
    # 导入行可能带跨集编号：一次查出被占用的 id，循环内不再逐行回查。
    incoming_ids = {
        str(item.get("id")) for item in parsed if isinstance(item, dict) and item.get("id")
    }
    foreign_ids = incoming_ids - set(existing)
    occupied = {
        row[0]
        for row in db.query(CaseItem.id).filter(CaseItem.id.in_(foreign_ids)).all()
    } if foreign_ids else set()

    sort_base = 0 if mode == "replace" else len(existing)
    imported = 0
    changed_ids: set[str] = set()
    for offset, item in enumerate(parsed):
        try:
            case_in = _parsed_row_to_case_in(item)
        except ValidationError as exc:
            raise AppError(ErrorCode.VALIDATION, f"第 {offset + 1} 条用例字段不合法") from exc
        source_id = case_in.id
        target = existing.get(source_id) if source_id else None
        if case_in.id and target is None and case_in.id in occupied:
            # 其他用例集占用该编号时改为新 id，避免跨集串行
            case_in.id = None
        previous = _coverage_content(target) if target is not None else None
        saved = _upsert_case(db, case_set, case_in, target, sort_base + offset)
        if previous is not None and previous != _coverage_content(saved):
            changed_ids.add(saved.id)
        # 包含尚未 flush 的新行；跨集编号重建后也按原编号复用本批副本。
        if source_id:
            existing[source_id] = saved
        imported += 1
    _invalidate_case_links(db, case_set.id, changed_ids)
    db.flush()
    _refresh_generated_count(db, case_set)
    case_set.checks = _refresh_case_checks(
        db, case_set, [_case_to_item(case) for case in _list_cases(db, case_set)], user.id,
    )
    case_set.revision += 1
    invalidate_review_for_edit(db, case_set, user.id)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_import",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "filename": filename,
                "mode": mode,
                "format": fmt,
                "imported_count": imported,
                "skipped_count": skipped,
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    return imported


def _import_result(case_set: CaseSet, fmt: str, mode: str, imported: int, skipped: int) -> dict[str, Any]:
    """返回新建导入和原有集导入共用的响应字段。"""
    return {
        "ok": True,
        "format": fmt,
        "mode": mode,
        "imported_count": imported,
        "skipped_count": skipped,
        "generated_count": case_set.generated_count,
        "checks": case_set.checks,
        "revision": case_set.revision,
    }


@router.post("/{set_id}/import")
async def import_case_set(
    set_id: str,
    request: FastApiRequest,
    file: UploadFile = File(...),
    mode: str = Query("append"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    expected_revision: int = Query(..., ge=0),
):
    """从 Excel 导入用例行。mode=append 追加（同 id 则更新），replace 先清空再写入。"""
    case_set = _get_case_set_or_404(db, set_id)
    _assert_editable(case_set)
    if mode not in {"append", "replace"}:
        raise AppError(ErrorCode.VALIDATION, "mode 仅支持 append 或 replace")
    parsed, fmt, skipped = await _read_import_file(file)

    def write() -> dict[str, Any]:
        """行锁等待、逐行写入与提交都是阻塞 DB IO，在线程池执行，等锁时不卡事件循环。"""
        # 上传和解析期间不占业务行锁；写入前再获取最新状态并校验确认期限。
        case_set, _task = _lock_editable_case_set(db, set_id)
        _enforce_case_edit(db, request, user, case_set, "case_set:import")
        if case_set.revision != expected_revision:
            raise AppError(ErrorCode.CONCURRENCY, "用例已由其他操作更新，请刷新后再导入")
        imported = _write_imported_cases(
            db, case_set, parsed, fmt, skipped, mode, file.filename, request, user,
        )
        db.commit()
        db.refresh(case_set)
        return _import_result(case_set, fmt, mode, imported, skipped)

    return await asyncio.to_thread(write)


@router.get("/{set_id}/export")
def export_case_set(
    set_id: str,
    request: FastApiRequest,
    fmt: str = Query(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出用例集为 xlsx 或 xmind 文件流；generated/confirmed 均可导出，fmt 必填。"""
    case_set = _get_case_set_or_404(db, set_id)
    cases = _list_cases(db, case_set)
    if fmt == "xlsx":
        content, media_type, suffix = _build_xlsx(case_set, cases), _XLSX_MEDIA_TYPE, ".xlsx"
    elif fmt == "xmind":
        content, media_type, suffix = _build_xmind(case_set, cases), _XMIND_MEDIA_TYPE, ".xmind"
    else:
        raise AppError(ErrorCode.VALIDATION, "fmt 仅支持 xlsx 或 xmind")
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_set_export",
            target_type="case_set",
            target_id=case_set.id,
            detail={
                "name": case_set.name,
                "fmt": fmt,
                "case_count": len(cases),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    # 中文文件名按 RFC 5987 编码，避免 Content-Disposition 乱码
    filename = quote(f"{case_set.name}{suffix}")
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@folders_router.get("")
def list_case_folders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """按排序号返回全部用例目录节点，前端自行组装树。"""
    rows = (
        db.query(CaseFolder)
        .order_by(CaseFolder.sort_order.asc(), CaseFolder.created_at.asc())
        .all()
    )
    return {"items": [FolderOut.model_validate(row) for row in rows], "total": len(rows)}


@folders_router.post("", response_model=FolderOut, status_code=201)
def create_case_folder(
    body: FolderIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建用例目录节点；parent_id 缺省表示根目录。"""
    if not body.name:
        raise AppError(ErrorCode.VALIDATION, "目录名称不能为空")
    if body.parent_id:
        assert_folder_exists(db, CaseFolder, body.parent_id)
    folder = CaseFolder(
        name=body.name,
        parent_id=body.parent_id,
        sort_order=body.sort_order or 0,
    )
    db.add(folder)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_folder_create",
            target_type="case_folder",
            target_id=folder.id,
            detail={"name": folder.name, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(folder)
    return folder


@folders_router.put("/{folder_id}", response_model=FolderOut)
def update_case_folder(
    folder_id: str,
    body: FolderIn,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "case_folder:update")),
):
    """按提供的字段更新用例目录；移动时校验父目录存在且不构成环。"""
    folder = get_folder_or_404(db, CaseFolder, folder_id)
    values = body.model_dump(exclude_unset=True)
    if "parent_id" in values:
        parent_id = values.pop("parent_id")
        if parent_id is not None:
            assert_folder_exists(db, CaseFolder, parent_id)
            # 沿祖先链向上检查，防止把目录挂到自身或后代节点下形成环
            current = parent_id
            while current:
                if current == folder.id:
                    raise AppError(ErrorCode.VALIDATION, "不能把目录移动到自身或其子目录下")
                node = db.query(CaseFolder).filter(CaseFolder.id == current).first()
                current = node.parent_id if node else None
        folder.parent_id = parent_id
    for field, value in values.items():
        if value is not None:
            setattr(folder, field, value)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_folder_update",
            target_type="case_folder",
            target_id=folder.id,
            detail={
                "name": folder.name,
                "fields": sorted(body.model_fields_set),
                "actor_role": role_of(user),
            },
            ip=client_ip(request),
        )
    )
    db.commit()
    db.refresh(folder)
    return folder


@folders_router.delete("/{folder_id}")
def delete_case_folder(
    folder_id: str,
    request: FastApiRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_role_or_audit(ROLE_OWNER, "case_folder:delete")),
):
    """删除空目录；仍含用例集或子目录时返回 VALIDATION。"""
    folder = get_folder_or_404(db, CaseFolder, folder_id)
    if db.query(CaseFolder).filter(CaseFolder.parent_id == folder.id).first():
        raise AppError(ErrorCode.VALIDATION, "目录下仍有子目录，无法删除")
    if db.query(CaseSet).filter(
        CaseSet.folder_id == folder.id, CaseSet.deleted_at.is_(None)
    ).first():
        raise AppError(ErrorCode.VALIDATION, "目录下仍有用例集，无法删除")
    db.delete(folder)
    db.add(
        AuditLog(
            user_id=user.id,
            action="case_folder_delete",
            target_type="case_folder",
            target_id=folder_id,
            detail={"name": folder.name, "actor_role": role_of(user)},
            ip=client_ip(request),
        )
    )
    db.commit()
    return {"ok": True}
