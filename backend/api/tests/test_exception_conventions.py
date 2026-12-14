"""异常处理冻结写法回归（AGENTS.md §5.2.1）。

覆盖 routers/ws.py、routers/profiles.py、routers/admin.py 中「把异常包装为 AppError」的位置。
两类用例的证明范围不同：

1. test_non_business_failure_keeps_code_and_traces_type_only（9 条）证明现有代码可达路径上的
   错误约定在收敛改动前后相同：非业务异常被包装成错误码、状态码和文案不变的 AppError
   （保留原因链），涉及写入的站点先回滚；控制台只记录异常类型名，不输出可能含凭据的
   异常原文。
2. test_business_error_keeps_its_own_code_after_cleanup（6 条）锁定新增的 except AppError 放行
   分支的行为，用来防止以后被回退，不是改前改后等价的证明：业务异常保留原错误码直接放行，
   并完成同样的回滚与环境文件恢复。这 6 条用例是靠替换 db.commit 和 ws.decode_token 才走进
   放行分支的；在现有代码里这两个调用不会抛出 AppError，所以放行分支在现有代码下不会
   执行到。

测试只读现有实现。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.errors import AppError, ErrorCode
from app.models import AuditLog, ProtocolProfile, Setting, User
from app.routers import admin, profiles, ws
from app.schemas import ProfileCreate, ProfileUpdate

# 失败注入用的异常原文：模拟带凭据的连接串，任何日志都不得出现它。
SECRET_MESSAGE = "postgres://user:SECRET-PASSWORD@db/internal"
# 仅提供 client 属性探测的最小请求桩。
REQUEST = SimpleNamespace(client=None)

_NEEDED_MODELS = (User, ProtocolProfile, Setting, AuditLog)

# 各站点的调用方式；「提交」类站点通过让 db.commit 抛异常触发失败。
_SITES = {
    "settings": lambda case, db: admin.put_settings(
        {"max_running_tasks": 3}, REQUEST, db, case.admin
    ),
    "agent-prompt": lambda case, db: admin.put_agent_prompt(
        "p-platform", admin.AgentPromptUpdateIn(overlay="团队术语"), REQUEST, db, case.admin
    ),
    "rag-models": lambda case, db: admin.put_rag_models(
        admin.RagModelsIn(embedding_base_url="https://embed.example.com/v1", embedding_model="e1"),
        REQUEST,
        db,
        case.admin,
    ),
    "profile-create": lambda case, db: profiles._create_profile(
        ProfileCreate(base_url="https://new.example.com/v1", model="m-new"), REQUEST, db, case.member
    ),
    "profile-update": lambda case, db: profiles._update_profile(
        "p-personal", ProfileUpdate(name="个人模型-改"), REQUEST, db, case.member
    ),
    "profile-delete": lambda case, db: profiles.delete_profile(
        "p-personal", REQUEST, db, case.member
    ),
    "profile-list": lambda case, db: profiles.list_profiles(db, case.member),
    "profile-get": lambda case, db: profiles.get_profile("p-platform", db, case.member),
    "ws-ticket": lambda case, db: ws._consume_ws_ticket(db, "not-a-token"),
}

# 非业务异常被包装后对外保留的错误码与文案（与改动前一致）。
_EXPECTED_ERROR = {
    "settings": (ErrorCode.INTERNAL, "运行时配置写入失败"),
    "agent-prompt": (ErrorCode.INTERNAL, "提示词配置写入失败"),
    "rag-models": (ErrorCode.INTERNAL, "全局 RAG 模型配置保存失败"),
    "profile-create": (ErrorCode.INTERNAL, "协议档环境配置写入失败"),
    "profile-update": (ErrorCode.INTERNAL, "协议档环境配置写入失败"),
    "profile-delete": (ErrorCode.INTERNAL, "协议档环境配置删除失败"),
    "profile-list": (ErrorCode.INTERNAL, "协议档环境配置读写失败"),
    "profile-get": (ErrorCode.INTERNAL, "协议档环境配置读写失败"),
    "ws-ticket": (ErrorCode.UNAUTHORIZED, "WebSocket 短票无效"),
}

# 这两个站点的失败发生在迁移历史密文时，不在提交阶段。
_MIGRATION_SITES = {"profile-list", "profile-get"}
# 已单独放行 AppError 的站点，以及放行时需要恢复环境文件快照的站点。
_PASSTHROUGH_SITES = {
    "agent-prompt": False,
    "rag-models": True,
    "profile-create": True,
    "profile-update": True,
    "profile-delete": True,
    "ws-ticket": False,
}


def _build_factory():
    """建立成员、协议档、设置与审计四张表的最小 SQLite 库。"""
    metadata = MetaData()
    for model in _NEEDED_MODELS:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                column.type = Integer()
            column.foreign_keys.clear()
        table.constraints = {
            constraint
            for constraint in table.constraints
            if not isinstance(constraint, ForeignKeyConstraint)
        }
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    return sessionmaker(engine, expire_on_commit=False)


def _raises(error):
    """返回一个固定抛出指定异常的可调用对象，用于替换依赖。"""
    def raise_error(*args, **kwargs):
        raise error
    return raise_error


def _arm_commit_failure(db, error):
    """让提交抛出指定异常，并记录回滚次数；返回记录对象。"""
    state = SimpleNamespace(rollbacks=0)

    def rollback():
        state.rollbacks += 1

    db.commit = _raises(error)
    db.rollback = rollback
    return state


@pytest.fixture
def error_case(tmp_path, monkeypatch):
    """内存库中的管理员、普通成员及两个协议档；环境文件指向临时目录。"""
    monkeypatch.setattr(settings, "profile_env_file", str(tmp_path / "profile.env"))
    factory = _build_factory()
    with factory.begin() as db:
        db.add_all(
            [
                User(id="u-admin", username="admin", password_hash="x", role="admin"),
                User(id="u-member", username="member", password_hash="x", role="member"),
            ]
        )
        db.add_all(
            [
                ProtocolProfile(
                    id="p-platform", name="平台模型", protocol="openai_chat",
                    base_url="https://platform.example.com/v1", model="m",
                    usages=["agent"], visibility="platform",
                ),
                ProtocolProfile(
                    id="p-personal", name="个人模型", protocol="openai_chat",
                    base_url="https://personal.example.com/v1", model="m",
                    usages=["agent"], visibility="personal",
                    owner_id="u-member", created_by="u-member",
                ),
            ]
        )
    return SimpleNamespace(
        factory=factory,
        admin=User(id="u-admin", username="admin", password_hash="x", role="admin"),
        member=User(id="u-member", username="member", password_hash="x", role="member"),
    )


@pytest.mark.parametrize("site", sorted(_SITES))
def test_non_business_failure_keeps_code_and_traces_type_only(
    error_case, monkeypatch, capsys, site
):
    """非业务异常：错误码、状态码、文案与原因链不变；控制台只出现异常类型名。"""
    db = error_case.factory()
    state = _arm_commit_failure(db, RuntimeError(SECRET_MESSAGE))
    if site in _MIGRATION_SITES:
        monkeypatch.setattr(
            profiles, "_migrate_profile_to_env", _raises(RuntimeError(SECRET_MESSAGE))
        )

    with pytest.raises(AppError) as exc_info:
        _SITES[site](error_case, db)

    error = exc_info.value
    expected_code, expected_message = _EXPECTED_ERROR[site]
    assert (error.code, error.message) == (expected_code, expected_message)
    # 未登录语义的短票失败沿用 401，其余内部错误为 500。
    assert error.status_code == (401 if expected_code == ErrorCode.UNAUTHORIZED else 500)
    # 原因链保留原始异常，供服务端排障；异常原文不出现在控制台。
    expected_type = "DecodeError" if site == "ws-ticket" else "RuntimeError"
    assert type(error.__cause__).__name__ == expected_type
    # 短票校验发生在任何写入之前，不需要回滚；其余站点都先回滚再抛出。
    assert state.rollbacks == (0 if site == "ws-ticket" else 1)

    stderr = capsys.readouterr().err
    assert f"type={expected_type}" in stderr
    assert "SECRET-PASSWORD" not in stderr
    assert "not-a-token" not in stderr


@pytest.mark.parametrize(("site", "restores_snapshot"), sorted(_PASSTHROUGH_SITES.items()))
def test_business_error_keeps_its_own_code_after_cleanup(
    error_case, monkeypatch, capsys, site, restores_snapshot
):
    """业务错误（AppError）保留原错误码直接放行：回滚，并恢复已写入的环境文件。"""
    business_error = AppError(ErrorCode.VALIDATION, "注入的业务错误")
    restored = []
    monkeypatch.setattr(admin, "restore_snapshot", restored.append)
    monkeypatch.setattr(profiles, "restore_snapshot", restored.append)
    db = error_case.factory()
    state = _arm_commit_failure(db, business_error)
    if site == "ws-ticket":
        monkeypatch.setattr(ws, "decode_token", _raises(business_error))

    with pytest.raises(AppError) as exc_info:
        _SITES[site](error_case, db)

    # 同一个业务错误原样抛出，没有被包装成 INTERNAL。
    assert exc_info.value is business_error
    assert exc_info.value.code == ErrorCode.VALIDATION
    assert state.rollbacks == (0 if site == "ws-ticket" else 1)
    assert len(restored) == (1 if restores_snapshot else 0)
    # 业务错误不是内部异常，不写控制台轨迹。
    assert capsys.readouterr().err == ""
