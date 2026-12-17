"""用例 Worker 的来源权限、文件格式、模型数据和确认超时回归。"""

from datetime import timedelta
from io import BytesIO
from threading import Event, Lock
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from shared.case_model_binding import GENERATION_BINDING_KEY, generation_binding
from sqlalchemy import event
from sqlalchemy.dialects import postgresql

from app import main, task_state, testcase
from app.models import (
    CaseItem,
    CaseSet,
    ProtocolProfile,
    Setting,
    StoredFile,
    Task,
    TaskEvent,
    utcnow,
)


def _file(path, filename="requirements.xlsx", kind="xlsx", owner="owner"):
    """构造与真实上传相同的无扩展名存储文件元数据。"""
    return StoredFile(
        id="file", filename=filename, kind=kind, storage_path=str(path),
        size_bytes=1, sha256="0" * 64, uploaded_by=owner,
    )


def test_excel_source_reads_uuid_storage_path(worker_db_factory, tmp_path):
    """Excel 类型取自上传元数据，不能把 UUID 文件路径当 UTF-8 文本。"""
    path = tmp_path / "upload-uuid"
    workbook = Workbook()
    workbook.active.append(["支付", "订单创建成功"])
    workbook.save(path)
    workbook.close()
    with worker_db_factory() as db:
        db.add(_file(path))
        db.commit()
        assert testcase._read_source(db, {"file_id": "file"}, "owner") == "支付 订单创建成功"
        with pytest.raises(FileNotFoundError):
            testcase._read_source(db, {"file_id": "file"}, "other")


def test_docx_source_reads_original_type_and_full_text(worker_db_factory, tmp_path):
    """Worker 对 UUID 文件也使用共享 Word 解析，完整正文由上层统一裁剪。"""
    data = BytesIO()
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    text = "需求说明" * 5100 + " FR-999 末尾需求"
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{namespace}"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    path = tmp_path / "upload-uuid"
    path.write_bytes(data.getvalue())
    with worker_db_factory() as db:
        db.add(_file(path, filename="需求.docx", kind="docx"))
        db.commit()
        assert testcase._read_source(db, {"file_id": "file"}, "owner") == text


def test_missing_source_reports_safe_error_without_internal_storage_path(worker_db_factory, tmp_path):
    """排队后文件被移除时只展示安全失败文案，不回显 FileNotFoundError 内部路径。"""
    path = tmp_path / "private-storage-marker"
    with worker_db_factory() as db:
        db.add(_file(path, filename="需求.docx", kind="docx"))
        db.commit()
        with pytest.raises(FileNotFoundError) as caught:
            testcase._read_source(db, {"file_id": "file"}, "owner")
        assert str(caught.value) == "来源文件已从磁盘移除"
        assert "private-storage-marker" not in str(caught.value)


@pytest.mark.parametrize("suffix,content", [
    ("docx", b"corrupt-docx"), ("xlsx", b"corrupt-xlsx"),
    ("pdf", b"corrupt-pdf"), ("txt", b"\xffbinary"), ("doc", b"old-office"),
])
def test_invalid_document_fails_before_worker_provider_call(worker_db_factory, tmp_path, monkeypatch, suffix, content):
    """历史队列中的损坏/旧 Office/二进制文本也不能静默读取后继续生成。"""
    path = tmp_path / "source-uuid"
    path.write_bytes(content)
    with worker_db_factory() as db:
        db.add(_file(path, filename=f"需求.{suffix}", kind=suffix))
        db.add(Task(id="task", kind="testcase", status="running", created_by="owner",
                    config={"case_source": {"file_id": "file"}}))
        db.commit()
    provider = Mock(side_effect=AssertionError("不得调用供应商"))
    monkeypatch.setattr(testcase, "call_protocol", provider)
    testcase.run_testcase("task")
    provider.assert_not_called()
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed" and task.result["error_code"] == "VALIDATION"
        assert "corrupt-" not in task.result["error_message"]
        assert db.query(CaseSet).count() == 0


def test_worker_rechecks_source_owner_before_any_provider_call(worker_db_factory, tmp_path, monkeypatch):
    """历史任务或排队后撤权也不能把他人文件发送给模型。"""
    path = tmp_path / "source"
    path.write_text("另一个成员的需求", encoding="utf-8")
    with worker_db_factory() as db:
        db.add(_file(path, filename="requirements.txt", kind="txt"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="other",
            config={"case_source": {"file_id": "file"}},
        ))
        db.commit()
    provider = Mock(side_effect=AssertionError("不得调用供应商"))
    monkeypatch.setattr(testcase, "call_protocol", provider)
    testcase.run_testcase("task")
    provider.assert_not_called()
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "failed"
        assert db.get(Task, "task").result["error_code"] == "VALIDATION"
        assert db.query(CaseSet).count() == 0


def test_generated_items_protect_identity_and_mark_missing_expected(worker_db_factory):
    """模型的系统字段不进入 extras；合法扩展列保留，缺预期行正确标为待补全。"""
    rows = testcase._to_case_items("set", [{
        "id": "model-id", "case_set_id": "foreign-set", "mapped": True,
        "pending_complete": False, "extras": {"id": "nested-id"},
        "sort_order": 100, "created_at": "bad", "updated_at": "bad",
        "name": "正常登录", "strategy": "正向", "priority": "HX", "负责人": "QA",
    }])
    with worker_db_factory() as db:
        db.add(CaseSet(id="set", name="生成集"))
        db.add_all(rows)
        db.commit()
        item = db.query(CaseItem).one()
        assert item.id != "model-id" and item.case_set_id == "set"
        assert item.mapped is False and item.pending_complete is True
        assert item.sort_order == 0
        assert item.extras == {"负责人": "QA"}


@pytest.mark.parametrize("interruption", [None, "cancelled", "expired"])
def test_generation_persists_only_while_task_still_owns_execution(
    worker_db_factory, monkeypatch, interruption,
):
    """真实执行入口正确落库；模型等待期间取消或回收租约时丢弃迟到结果。"""
    with worker_db_factory() as db:
        db.add(ProtocolProfile(
            id="profile", name="local", protocol="openai_chat",
            base_url="https://example.test", model="local",
        ))
        db.add(Setting(key="agent_profile_id", value="profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={"case_source": {"text": "登录需求"}},
        ))
        db.commit()
    monkeypatch.setattr(testcase, "profile_connection", lambda *_args, **_kwargs: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))

    # 三个批次并发时只模拟一次外部操作。其余调用可能在续租失效时提前结束。
    interrupt_lock, committed = Lock(), Event()

    def interrupt_once():
        """提交取消或完成一次超时回收，成功后再允许读取终态。"""
        with interrupt_lock:
            if committed.is_set():
                return
            with worker_db_factory() as db:
                task = db.get(Task, "task")
                if interruption == "cancelled":
                    task.status = "cancelled"
                else:
                    task.claim_expires_at = utcnow() - timedelta(seconds=1)
                db.commit()
                if interruption == "expired":
                    assert task_state.recover_expired_task_leases(db) == 1
            committed.set()

    def complete_model(**_kwargs):
        """在模型返回边界模拟另一事务的取消或租约回收，不发网络请求。"""
        if interruption:
            interrupt_once()
        return SimpleNamespace(text='[{"id":"model-id","name":"登录成功","strategy":"正向","priority":"HX","steps":"1.填写账号；2.提交登录","expected":"进入工作台"}]')

    monkeypatch.setattr(testcase, "call_protocol", complete_model)
    testcase.run_testcase("task")
    if interruption:
        # 主循环发现已过期即可返回，外部事务可能还在提交 failed 状态。
        assert committed.wait(timeout=10)
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        if interruption:
            assert task.status == ("cancelled" if interruption == "cancelled" else "failed")
            assert db.query(CaseSet).count() == 0
            assert db.query(CaseItem).count() == 0
        else:
            assert task.status == "awaiting_case_confirm"
            case_set = db.query(CaseSet).one()
            item = db.query(CaseItem).one()
            assert case_set.created_by == "owner" and case_set.task_id == task.id
            assert case_set.expires_at is not None and case_set.generated_count == 1
            assert item.id != "model-id" and item.pending_complete is False


def test_generation_honors_snapshot_count_and_weights(worker_db_factory, monkeypatch):
    """对话任务的数量与策略快照同时进入提示词和落库后处理。"""
    with worker_db_factory() as db:
        db.add(ProtocolProfile(
            id="profile", name="local", protocol="openai_chat",
            base_url="https://example.test", model="local",
        ))
        db.add(Setting(key="agent_profile_id", value="profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={"case_source": {"text": "登录需求"}, "max_count": 2,
                    "strategy_weights": {"positive": 100}},
        ))
        db.commit()
    monkeypatch.setattr(testcase, "profile_connection", lambda *_args, **_kwargs: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    calls = []

    def complete_model(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=(
            '[{"name":"正向1","strategy":"正向","priority":"HX","expected":"成功"},'
            '{"name":"正向2","strategy":"正向","priority":"HX","expected":"成功"},'
            '{"name":"反向","strategy":"反向","priority":"YC","expected":"拒绝"},'
            '{"name":"未知","strategy":"其他","priority":"FHX","expected":"结果"}]'
        ))

    monkeypatch.setattr(testcase, "call_protocol", complete_model)
    testcase.run_testcase("task")
    assert len(calls) == 1
    assert "不超过 2 条" in calls[0]["messages"][0]["content"]
    assert "正向 100%" in calls[0]["messages"][0]["content"]
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        assert [row.name for row in db.query(CaseItem).order_by(CaseItem.sort_order)] == ["正向1", "正向2"]


@pytest.mark.parametrize("max_count,batches", [(10, 1), (45, 3), (80, 6)])
def test_generation_keeps_short_model_output_with_target_quota(
    worker_db_factory, monkeypatch, max_count, batches,
):
    """按每批 ≤15 条拆分、每批预算不触顶；重复的短输出去重后按目标配比保留。

    旧口径把 45/80 条当一批、预算顶到 16384，只够约 34 条，必然截断或超时。
    """
    with worker_db_factory() as db:
        db.add(ProtocolProfile(
            id="profile", name="local", protocol="openai_chat",
            base_url="https://example.test", model="local",
        ))
        db.add(Setting(key="agent_profile_id", value="profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={"case_source": {"text": "登录需求"}, "max_count": max_count},
        ))
        db.commit()
    monkeypatch.setattr(testcase, "profile_connection", lambda *_args, **_kwargs: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    calls = []

    def fake_model(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=(
            '[{"name":"正向1","strategy":"正向","priority":"HX","expected":"成功"},'
            '{"name":"正向2","strategy":"正向","priority":"HX","expected":"成功"},'
            '{"name":"正向3","strategy":"正向","priority":"HX","expected":"成功"}]'
        ))

    monkeypatch.setattr(testcase, "call_protocol", fake_model)

    testcase.run_testcase("task")
    assert len(calls) == batches
    assert all(call["max_tokens"] < 16384 for call in calls)
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        assert sorted(row.name for row in db.query(CaseItem)) == ["正向1", "正向2", "正向3"]


def _plain_task(db, text: str, max_count: int):
    """登记协议档与一条无标题需求的用例任务（线上故障同形态）。"""
    db.add(ProtocolProfile(
        id="profile", name="local", protocol="openai_chat",
        base_url="https://example.test", model="local",
    ))
    db.add(Setting(key="agent_profile_id", value="profile"))
    db.add(Task(
        id="task", kind="testcase", status="running", created_by="owner",
        claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
        config={"case_source": {"text": text}, "max_count": max_count},
    ))
    db.commit()


def _stub_connection(monkeypatch):
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))


def _batch_output(serial, count: int) -> str:
    """每批返回带新需求编号的用例，避免被名称或近似去重吞掉。"""
    import json

    rows = []
    for _ in range(count):
        number = next(serial)
        rows.append({
            "name": f"规则 {number} 的校验", "strategy": "正向", "priority": "HX",
            "feature_point": f"FR-{number:03d}", "expected": "提示保存成功",
        })
    return json.dumps(rows, ensure_ascii=False)


def test_unheaded_60_case_request_is_split_and_keeps_partial_success(worker_db_factory, monkeypatch):
    """线上故障复现：无标题需求 60 条不再单批；一批超时只损失该批，其余照常落库。"""
    import itertools
    import threading

    from app.protocol import ProtocolCallError

    lines = "\n".join(f"{index}. 登录规则 {index}：密码错误 5 次锁定" for index in range(1, 25))
    with worker_db_factory() as db:
        _plain_task(db, lines, 60)
    _stub_connection(monkeypatch)
    calls = []
    lock = threading.Lock()
    serial = itertools.count(1)

    def model(**kwargs):
        content = kwargs["messages"][0]["content"]
        with lock:
            calls.append(kwargs)
            # 批次并发执行，按本批负责的条目决定失败批次，不依赖调用先后。
            if "- 1. 登录规则 1：" in content:
                raise ProtocolCallError("TIMEOUT", "上游调用超时")
            return SimpleNamespace(text=_batch_output(serial, 5), finish_reason="stop")

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")

    assert len(calls) == 4
    assert all("不超过 15 条" in call["messages"][0]["content"] for call in calls)
    # 每个子批次只负责一部分条目，减少跨批重复。
    assert all("本批只负责以下条目" in call["messages"][0]["content"] for call in calls)
    # 无标题需求不能把「第 1 段」当模块名强加给模型。
    assert all("module 字段必须原样填" not in call["system"] for call in calls)
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "awaiting_case_confirm"
        assert db.query(CaseItem).count() == 15
        scope = task.result["generation_scope"]
        assert scope["source_truncated"] is False
        assert [row["status"] for row in scope["batches"]].count("failed") == 1
        assert [row["status"] for row in scope["batches"]].count("completed") == 3
        assert sum(row["candidate_count"] for row in scope["batches"]) == 15
        assert all(set(row) == {"status", "candidate_count"} for row in scope["batches"])
        messages = [row.message for row in db.query(TaskEvent)]
        assert any("3/4 批成功" in message and "TIMEOUT" in message for message in messages)


def test_all_batches_timing_out_reports_timeout_not_upstream(worker_db_factory, monkeypatch):
    """所有批次都超时时报 TIMEOUT；旧实现把它误报成 UPSTREAM「批失败」。"""
    from app.protocol import ProtocolCallError

    with worker_db_factory() as db:
        _plain_task(db, "登录需求：密码错误 5 次锁定账号", 30)
    _stub_connection(monkeypatch)

    def model(**_kwargs):
        raise ProtocolCallError("TIMEOUT", "上游调用超时")

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed"
        assert task.result["error_code"] == "TIMEOUT"
        assert "2/2 批超时" in task.result["error_message"]


def test_truncated_batch_keeps_complete_objects_when_retry_also_truncates(worker_db_factory, monkeypatch):
    """两次都被截断时保留已完整的用例，而不是把已付费输出整批丢弃。"""
    with worker_db_factory() as db:
        _truncation_task(db)
    _stub_connection(monkeypatch)
    partial = '[{"name":"正向1","strategy":"正向","priority":"HX","expected":"成功"},{"name":"半'

    monkeypatch.setattr(testcase, "call_protocol", lambda **_k: SimpleNamespace(
        text=partial, finish_reason="length",
    ))
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "awaiting_case_confirm"
        assert task.result["generation_scope"]["batches"] == [{"status": "partial", "candidate_count": 1}]
        assert [row.name for row in db.query(CaseItem)] == ["正向1"]
        assert any("长度上限截断" in row.message for row in db.query(TaskEvent))


def test_confirmation_expiry_only_cancels_eligible_locked_rows(worker_db_factory, monkeypatch):
    """只取消截止且未确认的行；既有成功任务不误报超时，锁顺序为用例集后任务。"""
    now = utcnow()
    with worker_db_factory() as db:
        db.add_all([
            Task(id="waiting", kind="testcase", status="awaiting_case_confirm", created_by="owner"),
            Task(id="finished", kind="testcase", status="succeeded", created_by="owner"),
            CaseSet(id="expired", task_id="waiting", name="过期", expires_at=now - timedelta(seconds=1)),
            CaseSet(id="confirmed", task_id="finished", name="确认", status="confirmed", expires_at=now - timedelta(seconds=1)),
            CaseSet(id="future", name="有效", expires_at=now + timedelta(hours=1)),
        ])
        db.commit()
    pushes = []
    monkeypatch.setattr(main, "push_ws", lambda *args, **kwargs: pushes.append((args, kwargs)))
    with worker_db_factory() as db:
        statements = []

        def record_statement(execution):
            """按 PostgreSQL 方言记录查询锁语义，SQLite 仅验证实际持久化状态。"""
            statements.append(str(execution.statement.compile(dialect=postgresql.dialect())))

        event.listen(db, "do_orm_execute", record_statement)
        assert main._expire_stale_case_confirmations(db) == 1
        assert db.get(CaseSet, "expired").status == "cancelled"
        assert db.get(Task, "waiting").status == "cancelled"
        assert db.get(CaseSet, "confirmed").status == "confirmed"
        assert db.get(Task, "finished").status == "succeeded"
        assert db.get(CaseSet, "future").status == "generated"
        assert db.query(TaskEvent).count() == 1
        locks = [sql for sql in statements if "FOR UPDATE" in sql]
        assert "case_sets" in locks[0] and "SKIP LOCKED" in locks[0]
        assert "tasks" in locks[1]
    assert pushes == []  # 无会话任务无需广播，更不能为 finished 误报取消。


def _truncation_task(db):
    """登记协议档与待运行的用例任务（截断重试用例共用）。"""
    db.add(ProtocolProfile(
        id="profile", name="local", protocol="openai_chat",
        base_url="https://example.test", model="local",
    ))
    db.add(Setting(key="agent_profile_id", value="profile"))
    db.add(Task(
        id="task", kind="testcase", status="running", created_by="owner",
        claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
        config={"case_source": {"text": "登录需求"}, "max_count": 2},
    ))
    db.commit()


@pytest.mark.parametrize("change", [
    "protocol", "url", "model", "path", "owner", "usages", "missing", "empty", "invalid", "tampered",
])
def test_bound_task_refuses_changed_route_without_using_default(worker_db_factory, monkeypatch, change):
    """等待消费期间改路由、改用途、撤权限或破坏快照均不能改走默认档。"""
    with worker_db_factory() as db:
        _plain_task(db, "合成需求", 1)
        row = db.get(ProtocolProfile, "profile")
        row.usages = [] if change == "usages" else ["agent"]
        if change == "owner":
            row.visibility, row.owner_id = "personal", "other"
        if change == "protocol":
            row.protocol = "anthropic_messages"
        task = db.get(Task, "task")
        route = generation_binding(
            "profile", "openai_chat", "https://old.test" if change == "url" else "https://example.test",
            "other" if change == "model" else "local", change == "path",
        )
        ids = {"missing": [], "empty": [""], "invalid": [None]}.get(change, ["profile"])
        task.config = {**task.config, "profile_ids": ids,
                       GENERATION_BINDING_KEY: None if change == "tampered" else route}
        db.commit()
    _stub_connection(monkeypatch)
    provider = Mock(side_effect=AssertionError("禁止计费"))
    monkeypatch.setattr(testcase, "call_protocol", provider)
    testcase.run_testcase("task")
    provider.assert_not_called()
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed" and task.result["error_code"] == "VALIDATION"
        assert "重新发起" in task.result["error_message"] and "https://" not in str(task.result)
        assert db.query(CaseSet).count() == 0


def test_bound_task_stays_on_selected_profile_and_warns_on_partial_rows(worker_db_factory, monkeypatch):
    """全局默认变化不影响已确认任务。单条非法正文只影响该条，草稿须提示。"""
    with worker_db_factory() as db:
        _plain_task(db, "合成需求", 2)
        db.get(Setting, "agent_profile_id").value = "different"
        db.get(ProtocolProfile, "profile").usages = ["agent"]
        task = db.get(Task, "task")
        route = generation_binding("profile", "openai_chat", "https://example.test", "local", False)
        task.config = {**task.config, "profile_ids": ["profile"], GENERATION_BINDING_KEY: route}
        db.commit()
    _stub_connection(monkeypatch)
    monkeypatch.setattr(testcase, "call_protocol", lambda **kw: SimpleNamespace(
        text='[{"name":"合法","strategy":"正向","priority":"HX"},{"name":{"x":"无效"},"strategy":"正向"}]',
        finish_reason="stop",
    ))
    testcase.run_testcase("task")
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "awaiting_case_confirm" and task.result["profile_id"] == "profile"
        assert task.result["generation_scope"]["batches"] == [{"candidate_count": 1, "status": "partial"}]
        assert db.query(CaseItem).one().name == "合法"
        check = next(item for item in db.query(CaseSet).one().checks if item["code"] == "partial_generation")
        assert check["level"] == "warning" and "1 条字段异常" in check["message"]


def test_generation_uses_task_snapshot_profile_before_global_agent_profile(
    worker_db_factory, monkeypatch,
):
    """任务快照里用户选择的协议档优先；报告归因必须与实际调用模型一致。"""
    with worker_db_factory() as db:
        db.add(ProtocolProfile(
            id="snapshot-profile", name="快照档", protocol="openai_chat",
            base_url="https://example.test", model="snapshot-model",
        ))
        db.add(ProtocolProfile(
            id="global-profile", name="全局档", protocol="openai_chat",
            base_url="https://example.test", model="global-model",
        ))
        db.add(Setting(key="agent_profile_id", value="global-profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={
                "case_source": {"text": "登录需求"},
                "profile_ids": ["snapshot-profile"],
            },
        ))
        db.commit()
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "snapshot-model", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    monkeypatch.setattr(testcase, "call_protocol", lambda **_k: SimpleNamespace(
        text='[{"name":"登录成功","strategy":"正向","priority":"HX","expected":"进入工作台"}]',
        finish_reason="stop",
    ))

    testcase.run_testcase("task")

    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "awaiting_case_confirm"
        assert task.result["profile_id"] == "snapshot-profile"
        assert task.result["model_name"] == "snapshot-model"


def test_generation_survives_snapshot_profile_deleted_during_model_call(
    worker_db_factory, monkeypatch,
):
    """生成期间快照协议档被另一会话删除，仍按开始时的快照落库并保留归因字段。"""
    with worker_db_factory() as db:
        db.add(ProtocolProfile(
            id="snapshot-profile", name="快照档", protocol="openai_chat",
            base_url="https://example.test", model="snapshot-model",
            visibility="personal", owner_id="owner",
        ))
        db.add(ProtocolProfile(
            id="global-profile", name="全局档", protocol="openai_chat",
            base_url="https://example.test", model="global-model",
        ))
        db.add(Setting(key="agent_profile_id", value="global-profile"))
        db.add(Task(
            id="task", kind="testcase", status="running", created_by="owner",
            claimed_by_worker_id="worker", claim_expires_at=utcnow() + timedelta(minutes=1),
            config={
                "case_source": {"text": "登录需求"},
                "profile_ids": ["snapshot-profile"],
                "max_count": 1,
                "strategy_weights": {"positive": 100},
            },
        ))
        db.commit()
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "snapshot-model", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))

    def model(**_kwargs):
        """模型返回前由另一会话删除个人协议档，模拟生成期间档位被删除。"""
        with worker_db_factory() as db:
            db.delete(db.get(ProtocolProfile, "snapshot-profile"))
            db.commit()
        return SimpleNamespace(
            text='[{"name":"登录成功","strategy":"正向","priority":"HX","expected":"进入工作台"}]',
            finish_reason="stop",
        )

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")

    with worker_db_factory() as db:
        assert db.get(ProtocolProfile, "snapshot-profile") is None
        task = db.get(Task, "task")
        assert task.status == "awaiting_case_confirm"
        assert "error_code" not in (task.result or {})
        assert db.query(CaseSet).count() == 1
        assert db.query(CaseItem).count() == 1
        assert task.result["profile_id"] == "snapshot-profile"
        assert task.result["profile_name"] == "快照档"
        assert task.result["model_name"] == "snapshot-model"


def test_generation_retries_once_with_larger_budget_when_truncated(worker_db_factory, monkeypatch):
    """输出被 max_tokens 截断时抬预算重试一次，而不是直接判「无法解析」。"""
    with worker_db_factory() as db:
        _truncation_task(db)
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    calls = []

    def model(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return SimpleNamespace(text='[{"name":"正向1"', finish_reason="length")
        return SimpleNamespace(
            text='[{"name":"正向1","strategy":"正向","priority":"HX","expected":"成功"}]',
            finish_reason="stop",
        )

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")
    assert [call["max_tokens"] for call in calls] == [8192, 16384]
    with worker_db_factory() as db:
        assert db.get(Task, "task").status == "awaiting_case_confirm"
        assert [row.name for row in db.query(CaseItem)] == ["正向1"]


def test_generation_fails_with_budget_error_when_still_truncated(worker_db_factory, monkeypatch):
    """两次都被截断时必须报预算错误，让用户知道要减少条数而不是重试碰运气。"""
    with worker_db_factory() as db:
        _truncation_task(db)
    monkeypatch.setattr(testcase, "profile_connection", lambda *_a, **_k: (
        "https://example.test", "local", "local-test-placeholder",
    ))
    monkeypatch.setattr(testcase, "read_profile_env", lambda _id: SimpleNamespace(full_url=False))
    calls = []

    def model(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text='[{"name":"正向1"', finish_reason="length")

    monkeypatch.setattr(testcase, "call_protocol", model)
    testcase.run_testcase("task")
    assert len(calls) == 2
    with worker_db_factory() as db:
        task = db.get(Task, "task")
        assert task.status == "failed"
        assert task.result["error_code"] == "BUDGET_EXCEEDED"
        assert db.query(CaseSet).count() == 0
