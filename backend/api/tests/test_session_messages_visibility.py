"""REST 会话历史对交互卡的可见性回归。"""

from types import SimpleNamespace

from app.models import User, WsEvent
from app.routers import sessions as sessions_router


def test_pending_confirm_is_only_visible_to_its_author(monkeypatch):
    """团队会话其他成员读 /messages 时不得看到待处理交互卡与 nonce。"""
    session = SimpleNamespace(
        id="s1",
        user_id="owner",
        visibility="team",
        pending_confirm={"meta": {"resume_nonce": "secret"}, "command": "rm -rf /"},
        pending_confirm_author_id="owner",
        compact_summary=None,
    )
    events = [
        SimpleNamespace(event_id=1, event="user_message", task_id=None, payload={"text": "hi"}, ts=None),
    ]

    class FakeQuery:
        """按模型返回固定结果的查询替身。"""

        def __init__(self, model):
            self.model = model

        def filter(self, *_args, **_kwargs):
            return self

        def order_by(self, *_args, **_kwargs):
            return self

        def all(self):
            if self.model is User:
                return [SimpleNamespace(id="owner", username="owner", display_name="属主")]
            if self.model is WsEvent:
                return events
            return []

    class FakeDb:
        """仅支持本路由所需的模型查询。"""

        def query(self, model):
            return FakeQuery(model)

    monkeypatch.setattr(sessions_router, "require_visible_session", lambda *_args: session)
    monkeypatch.setattr(sessions_router, "prefetch_history_files", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(sessions_router, "build_session_context_meter", lambda *_args: {"window": {}})
    db = FakeDb()

    other = sessions_router.get_session_messages(
        "s1", db, SimpleNamespace(id="viewer", role="member")
    )
    assert other["pending_confirm"] is None
    assert other["pending_confirm_author_id"] is None
    assert other["pending_confirm_author"] is None

    owner = sessions_router.get_session_messages(
        "s1", db, SimpleNamespace(id="owner", role="member")
    )
    assert owner["pending_confirm"]["meta"]["resume_nonce"] == "secret"
    assert owner["pending_confirm_author_id"] == "owner"
    assert owner["pending_confirm_author"]["username"] == "owner"

    # 历史无作者卡按旧兼容规则仍可读，避免升级后已有会话卡死。
    session.pending_confirm_author_id = None
    legacy = sessions_router.get_session_messages(
        "s1", db, SimpleNamespace(id="viewer", role="member")
    )
    assert legacy["pending_confirm"]["meta"]["resume_nonce"] == "secret"
