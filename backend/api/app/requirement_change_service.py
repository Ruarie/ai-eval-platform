"""需求基线版本链、差异与影响分析（N-04 MVP）。

边界：
- 新版本必须从已有基线派生，保留 ``parent_id``；首版不能凭空覆盖旧版；
- 版本创建只解析编号条目，确认仍走 N-01 的人工确认接口；
- 影响分析只读：按旧基线绑定的用例集与关联，列出受变更影响的用例；
- 本期不自动创建/修改用例草稿，避免“分析即改库”。
"""

from __future__ import annotations

from typing import Any

from shared.case_review_terminal import confirmation_expired
from shared.requirements import diff_requirements, extract_requirements
from sqlalchemy import and_, func, literal, select, true, union_all
from sqlalchemy.orm import Session

from .errors import AppError, ErrorCode
from .models import (
    AuditLog,
    CaseItem,
    CaseRequirementLink,
    CaseReviewRequest,
    CaseSet,
    RequirementBaseline,
    RequirementItem,
    User,
    utcnow,
)
from .permissions import role_of
from .schemas import (
    RequirementBaselineCreate,
    RequirementDiffOut,
    RequirementImpactCaseOut,
    RequirementImpactOut,
    RequirementImpactSetOut,
)

MAX_IMPACT_CASES = 1000
MAX_IMPACT_SETS = 100
MAX_DIFF_ITEMS = 500


def baseline_items(db: Session, baseline_id: str) -> list[RequirementItem]:
    """按稳定顺序读取基线条目。"""
    return (
        db.query(RequirementItem)
        .filter(RequirementItem.baseline_id == baseline_id)
        .order_by(RequirementItem.sort_order.asc(), RequirementItem.created_at.asc())
        .all()
    )


def _item_dict(item: RequirementItem) -> dict[str, Any]:
    """转换为 diff 纯函数需要的结构。"""
    return {
        "id": item.id,
        "req_no": item.req_no,
        "title": item.title,
        "priority": item.priority,
        "module": item.module,
        "description": item.description,
    }


def create_version(
    db: Session,
    base: RequirementBaseline,
    payload: RequirementBaselineCreate,
    *,
    user: User,
    ip: str | None,
) -> RequirementBaseline:
    """从已确认基线派生一个新版本草稿。"""
    if base.status != "confirmed":
        raise AppError(ErrorCode.VALIDATION, "只有已确认的需求基线才能创建新版本")
    parsed = extract_requirements(payload.source_text)
    if not parsed:
        raise AppError(
            ErrorCode.VALIDATION,
            "未识别到需求编号（FR-/NFR-/BR-/SR-）；请先给需求条目编号后重试",
        )

    version = RequirementBaseline(
        parent_id=base.id,
        name=payload.name.strip(),
        source_kind=payload.source_kind,
        source_name=payload.source_name.strip(),
        status="draft",
        revision=base.revision + 1,
        requirement_count=len(parsed),
        created_by=user.id,
    )
    db.add(version)
    db.flush()
    for index, item in enumerate(parsed):
        db.add(
            RequirementItem(
                baseline_id=version.id,
                req_no=item.req_no,
                title=item.title,
                description="",
                priority=item.priority,
                module=item.module,
                source_ref=item.source_ref,
                sort_order=index,
            )
        )
    db.add(
        AuditLog(
            user_id=user.id,
            action="requirement_baseline_version_create",
            target_type="requirement_baseline",
            target_id=version.id,
            detail={
                "parent_id": base.id,
                "name": version.name,
                "requirement_count": len(parsed),
                "actor_role": role_of(user),
            },
            ip=ip,
        )
    )
    db.commit()
    db.refresh(version)
    return version


def diff_baselines(
    db: Session,
    base: RequirementBaseline,
    target: RequirementBaseline,
) -> RequirementDiffOut:
    """比较两个版本；目标版本可以是草稿，方便确认前预览。"""
    diff = diff_requirements(
        [_item_dict(item) for item in baseline_items(db, base.id)],
        [_item_dict(item) for item in baseline_items(db, target.id)],
        limit=MAX_DIFF_ITEMS,
    )
    return RequirementDiffOut(
        base_id=base.id,
        target_id=target.id,
        base_name=base.name,
        target_name=target.name,
        **diff,
    )


def impact_baselines(
    db: Session,
    base: RequirementBaseline,
    target: RequirementBaseline,
) -> RequirementImpactOut:
    """按旧基线的用例关联列出受变更影响的用例。"""
    diff = diff_baselines(db, base, target)
    base_items = baseline_items(db, base.id)
    item_by_req_no = {item.req_no.strip().upper(): item for item in base_items}
    affected_req_ids: set[str] = set()
    change_type: dict[str, str] = {}
    # diff 响应有展示上限，影响计算必须使用全部修改和删除项。
    if diff.truncated:
        target_items = baseline_items(db, target.id)
        complete_diff = diff_requirements(
            [_item_dict(item) for item in base_items],
            [_item_dict(item) for item in target_items],
            limit=max(len(base_items), len(target_items)),
        )
        changed_req_nos = [item["req_no"] for item in complete_diff["changed"]]
        removed_req_nos = [item["req_no"] for item in complete_diff["removed"]]
    else:
        changed_req_nos = [item.req_no for item in diff.changed]
        removed_req_nos = [item.req_no for item in diff.removed]

    for req_no in changed_req_nos:
        requirement = item_by_req_no.get(req_no.strip().upper())
        if requirement:
            affected_req_ids.add(requirement.id)
            change_type[requirement.id] = "changed"
    for req_no in removed_req_nos:
        requirement = item_by_req_no.get(req_no.strip().upper())
        if requirement:
            affected_req_ids.add(requirement.id)
            change_type[requirement.id] = "removed"

    if not affected_req_ids:
        return RequirementImpactOut(
            base_id=base.id,
            target_id=target.id,
            diff=diff,
            affected_set_count=0,
            affected_case_count=0,
        )

    # 统计与两个展示窗口合并为一条 SQL，避免并发修改导致总数和明细来自不同快照。
    valid_links = (
        db.query(
            CaseRequirementLink.case_set_id.label("set_id"),
            CaseRequirementLink.case_item_id.label("case_id"),
            CaseSet.name.label("set_name"),
            CaseSet.status.label("set_status"),
            CaseSet.created_at.label("set_created"),
            CaseSet.revision.label("set_revision"),
            CaseSet.review_state.label("review_state"),
            CaseSet.expires_at.label("set_expires"),
            CaseItem.name.label("case_name"),
            CaseItem.module.label("case_module"),
            CaseItem.submodule.label("case_submodule"),
            CaseItem.feature_point.label("case_feature_point"),
            CaseItem.priority.label("case_priority"),
            CaseRequirementLink.requirement_id.label("requirement_id"),
            CaseRequirementLink.id.label("link_id"),
        )
        .join(CaseSet, CaseSet.id == CaseRequirementLink.case_set_id)
        .join(
            CaseItem,
            and_(
                CaseItem.id == CaseRequirementLink.case_item_id,
                CaseItem.case_set_id == CaseSet.id,
            ),
        )
        .filter(
            CaseSet.requirement_baseline_id == base.id,
            CaseSet.deleted_at.is_(None),
            CaseRequirementLink.requirement_id.in_(affected_req_ids),
            CaseRequirementLink.verified_current.is_(True),
        )
        .cte("impact_links")
    )
    # 先在完整有效关联中按集合及用例去重，再统计；不能先截取最近集合。
    distinct_cases = db.query(valid_links.c.set_id, valid_links.c.case_id).distinct().cte("impact_cases")
    per_set = (
        db.query(
            distinct_cases.c.set_id,
            func.count().label("case_count"),
        )
        .group_by(distinct_cases.c.set_id)
        .cte("impact_counts")
    )
    totals = db.query(
        func.count(per_set.c.set_id).label("set_count"),
        func.coalesce(func.sum(per_set.c.case_count), 0).label("case_count"),
    ).cte("impact_totals")
    sets_page = (
        db.query(
            CaseSet.id.label("set_id"), CaseSet.name.label("set_name"),
            CaseSet.status.label("set_status"), CaseSet.created_at.label("set_created"),
            CaseSet.revision.label("set_revision"), CaseSet.review_state.label("review_state"),
            CaseSet.expires_at.label("set_expires"),
            per_set.c.case_count.label("set_case_count"),
        )
        .join(per_set, per_set.c.set_id == CaseSet.id)
        .order_by(CaseSet.created_at.desc(), CaseSet.id.asc())
        .limit(MAX_IMPACT_SETS + 1)
        .cte("impact_sets_page")
    )
    # 一条用例可以由多个需求触发；明细按关联保留所有原因。
    links_page = (
        db.query(valid_links)
        .order_by(
            valid_links.c.set_created.desc(), valid_links.c.set_id.asc(), valid_links.c.case_id.asc(),
            valid_links.c.requirement_id.asc(), valid_links.c.link_id.asc(),
        )
        .limit(MAX_IMPACT_CASES + 1)
        .cte("impact_links_page")
    )
    set_query = select(
        literal("set").label("kind"), sets_page.c.set_id, sets_page.c.set_name,
        sets_page.c.set_status, sets_page.c.set_created, sets_page.c.set_revision,
        sets_page.c.review_state, sets_page.c.set_expires,
        literal(None).label("case_id"), literal(None).label("case_name"),
        literal(None).label("case_module"), literal(None).label("case_submodule"),
        literal(None).label("case_feature_point"), literal(None).label("case_priority"),
        literal(None).label("requirement_id"), literal(None).label("link_id"),
        sets_page.c.set_case_count, totals.c.set_count, totals.c.case_count,
    ).select_from(sets_page.join(totals, true()))
    link_query = select(
        literal("link").label("kind"), links_page.c.set_id, links_page.c.set_name,
        links_page.c.set_status, links_page.c.set_created,
        links_page.c.set_revision, links_page.c.review_state, links_page.c.set_expires,
        links_page.c.case_id, links_page.c.case_name, links_page.c.case_module,
        links_page.c.case_submodule, links_page.c.case_feature_point, links_page.c.case_priority,
        links_page.c.requirement_id, links_page.c.link_id,
        literal(None).label("set_case_count"), totals.c.set_count, totals.c.case_count,
    ).select_from(links_page.join(totals, true()))
    result = db.execute(union_all(set_query, link_query)).all()
    sets = [row for row in result if row.kind == "set"]
    links = [row for row in result if row.kind == "link"]
    # 子查询确定窗口，Python 再稳定排序，避免依赖数据库 UNION 的输出顺序。
    sets.sort(key=lambda row: row.set_id)
    sets.sort(key=lambda row: row.set_created, reverse=True)
    links.sort(key=lambda row: (row.set_id, row.case_id, row.requirement_id, row.link_id))
    links.sort(key=lambda row: row.set_created, reverse=True)
    set_count = result[0].set_count if result else 0
    case_count = result[0].case_count if result else 0
    requirement_by_id = {item.id: item for item in base_items}
    # 先完成影响快照，再读取 pending 评审。该字段只用于展示和按钮预判；真正发起评审时，
    # 既有路由仍会在用例集行锁内复核状态、修订与在途请求，避免把只读提示当成并发保证。
    set_ids = [case_set.set_id for case_set in sets[:MAX_IMPACT_SETS]]
    active_by_set: dict[str, str] = {}
    if set_ids:
        active_rows = (
            db.query(CaseReviewRequest.case_set_id, CaseReviewRequest.id)
            .filter(
                CaseReviewRequest.case_set_id.in_(set_ids),
                CaseReviewRequest.status == "pending",
            )
            .order_by(CaseReviewRequest.created_at.desc(), CaseReviewRequest.id.desc())
            .all()
        )
        for set_id, request_id in active_rows:
            active_by_set.setdefault(set_id, request_id)

    rows = [
        RequirementImpactCaseOut(
            case_set_id=link.set_id,
            set_name=link.set_name,
            set_status=link.set_status,
            case_item_id=link.case_id,
            case_name=link.case_name,
            module=link.case_module,
            submodule=link.case_submodule,
            feature_point=link.case_feature_point,
            priority=link.case_priority,
            req_no=requirement_by_id[link.requirement_id].req_no,
            req_title=requirement_by_id[link.requirement_id].title,
            change_type=change_type[link.requirement_id],
        )
        for link in links[:MAX_IMPACT_CASES]
    ]
    sets_out = []
    for case_set in sets[:MAX_IMPACT_SETS]:
        active_request_id = active_by_set.get(case_set.set_id)
        sets_out.append(RequirementImpactSetOut(
            case_set_id=case_set.set_id,
            name=case_set.set_name,
            status=case_set.set_status,
            affected_cases=case_set.set_case_count,
            revision=case_set.set_revision,
            review_state=case_set.review_state,
            expires_at=case_set.set_expires,
            active_review_request_id=active_request_id,
            can_request_review=(
                case_set.set_status == "generated"
                and active_request_id is None
                and not confirmation_expired(case_set.set_expires, utcnow())
            ),
        ))
    return RequirementImpactOut(
        base_id=base.id,
        target_id=target.id,
        diff=diff,
        affected_set_count=set_count,
        affected_case_count=case_count,
        sets=sets_out,
        cases=rows,
        truncated=len(sets) > MAX_IMPACT_SETS or len(links) > MAX_IMPACT_CASES,
    )


def resolve_pair(
    db: Session,
    target: RequirementBaseline,
    base_id: str | None,
) -> tuple[RequirementBaseline, RequirementBaseline]:
    """确定比较基准：显式 base_id 优先，其次 parent_id。"""
    resolved = base_id or target.parent_id
    if not resolved:
        raise AppError(ErrorCode.VALIDATION, "该基线没有父版本，无法做变更分析")
    base = db.query(RequirementBaseline).filter(RequirementBaseline.id == resolved).first()
    if not base:
        raise AppError(ErrorCode.NOT_FOUND, "对比基准版本不存在")
    if base.id == target.id:
        raise AppError(ErrorCode.VALIDATION, "对比基准不能是当前版本")
    return base, target
