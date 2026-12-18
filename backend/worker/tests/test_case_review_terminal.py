"""用例确认到期时评审与提醒的终态一致性。"""

from datetime import timedelta

import pytest
from shared.models import CaseReviewRequest

from app import main
from app.models import CaseSet, Notification, Task, TaskEvent, utcnow


@pytest.mark.parametrize("with_task", [False, True])
@pytest.mark.parametrize("assignee", ["reviewer", None])
def test_expiry_closes_review_once_and_retains_history(worker_db_factory, with_task, assignee):
    """到期扫描关闭待审，保留旧意见；重复扫描不产生第二条事件或通知。"""
    with worker_db_factory() as db:
        if with_task:
            db.add(Task(id="task", kind="testcase", status="awaiting_case_confirm", created_by="owner",
                        config={}, progress={}, result={}))
        db.add(CaseSet(id="set", name="到期草稿", task_id="task" if with_task else None,
                       status="generated", review_state="reviewing", review_assignee_id=assignee,
                       expires_at=utcnow() - timedelta(seconds=1)))
        db.add_all([
            CaseReviewRequest(id="pending", case_set_id="set", status="pending", assignee_id=assignee, note="保留说明"),
            CaseReviewRequest(id="old", case_set_id="set", status="changes_requested", decision_note="旧意见"),
            Notification(
                user_id=assignee or "owner",
                type="review_requested" if assignee else "review_unassigned",
                title="待评审", body="旧提醒", link="/cases?set_id=set",
                dedupe_key="review:pending:requested" if assignee else "review_unassigned:pending:owner",
            ),
        ])
        db.commit()
        assert main._expire_stale_case_confirmations(db) == 1
        assert main._expire_stale_case_confirmations(db) == 0
        db.expire_all()
        case_set = db.get(CaseSet, "set")
        assert (case_set.status, case_set.review_state, case_set.review_assignee_id) == ("cancelled", "draft", None)
        review = db.get(CaseReviewRequest, "pending")
        assert review.status == "cancelled" and review.decided_by is None
        assert review.note == "保留说明" and "超时" in review.decision_note
        assert db.get(CaseReviewRequest, "old").decision_note == "旧意见"
        notices = db.query(Notification).all()
        assert len(notices) == 1 and notices[0].type == "review_closed" and not notices[0].link
        if with_task:
            task = db.get(Task, "task")
            assert task.status == "cancelled" and "超时" in task.progress["message"]
            assert db.query(TaskEvent).filter_by(task_id="task", event="cancelled").count() == 1
