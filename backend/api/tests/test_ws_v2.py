"""WS v2 传输层专项回归（routers/ws_v2）。

在既有 test_loop_ws_protocol（协议解析）与 test_loop_ws_handler（回放/幂等/背压）之外，
补齐三件事：
1. 正常路径：握手通告、订阅/判活/退订、瞬态分发与发送侧授权缓存；
2. 权限边界：未登录（缺票、坏票、过期票、重放票）一律关闭 4401；普通成员、会话属主
   与管理员的差异由真实 ``LoopService.authorize`` 决定，传输层只按授权结果裁剪；
3. 错误路径：命令拒绝只投影白名单原因，内部异常与上游原文不出连接，失败按关闭码收口。

测试使用内存替身承接流与回执，不调用真实模型、Redis 或生产数据库。
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import JSON, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ws_tickets
from app.agent.events import frame, schema_catalog
from app.agent.loop_service import LoopService
from app.errors import AppError, ErrorCode
from app.models import Session as AgentSession
from app.models import User
from app.routers import ws_v2
from app.routers.ws_v2 import (
    _DATA_TYPES,
    StreamSnapshot,
    WsAccess,
    WsPrincipal,
    WsV2Connection,
    agent_websocket_v2,
    parse_command,
)
from app.security import TOKEN_TYPE_ACCESS, TOKEN_TYPE_WS, create_token
from tests.test_loop_ws_handler import FakeService, FakeSocket, disconnect, until
from tests.test_loop_ws_protocol import command

# 三名成员与一个已停用账号：权限差异只来自账号状态、会话归属与角色。
MEMBER, THIRD, ADMIN, DISABLED = "u-member", "u-third", "u-admin", "u-disabled"
# 会话 ``s`` 是属主（MEMBER）的团队共享会话，其余成员可读写但默认没有诊断权。
TEAM, PRIVATE, LEGACY, DELETED = "s", "s-private", "s-legacy", "s-deleted"


def _access_factory():
    """建立真实 ``LoopService.authorize`` 所需的最小 SQLite 表：成员与会话。"""
    metadata = MetaData()
    for model in (User, AgentSession):
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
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
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        db.add_all(
            [
                User(
                    id=MEMBER, username="member", password_hash="x",
                    role="member", disabled=False, auth_version=1,
                ),
                User(
                    id=THIRD, username="third", password_hash="x",
                    role="member", disabled=False, auth_version=1,
                ),
                User(
                    id=ADMIN, username="admin", password_hash="x",
                    role="admin", disabled=False, auth_version=1,
                ),
                User(
                    id=DISABLED, username="disabled", password_hash="x",
                    role="member", disabled=True, auth_version=1,
                ),
            ]
        )
        db.add_all(
            [
                AgentSession(id=TEAM, user_id=MEMBER, title="团队会话", visibility="team"),
                AgentSession(id=PRIVATE, user_id=MEMBER, title="私有会话", visibility="private"),
                AgentSession(
                    id=LEGACY, user_id=MEMBER, title="旧协议会话", visibility="team",
                    engine_version="legacy",
                ),
                AgentSession(
                    id=DELETED, user_id=MEMBER, title="已删除会话", visibility="team",
                    deleted_at=datetime.now(UTC),
                ),
            ]
        )
    return factory


class ReasonSocket(FakeSocket):
    """在既有假 socket 之上记录关闭原因，用于核对入口的提示文案。"""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.reason = None

    async def close(self, code, reason="") -> None:
        self.reason = reason
        await super().close(code, reason)


class RealAccessService(FakeService):
    """鉴权走真实 ``LoopService.authorize``；流、回执与观察者登记仍用内存替身。"""

    def __init__(self, real: LoopService) -> None:
        super().__init__()
        self.real = real

    async def authorize(self, actor_id, session_id, *, auth_version=None):
        """不复用替身的固定授权，让真实的账号、认证版本、归属与角色判断生效。"""
        return await self.real.authorize(actor_id, session_id, auth_version=auth_version)


def _ticket(sub=MEMBER, **overrides) -> str:
    """签发一枚 WS 短票；参数用于构造过期、错类型、错认证版本等无效票据。"""
    payload = {
        "auth_version": 1,
        "token_type": TOKEN_TYPE_WS,
        "expires_minutes": 5,
        "jti": None,
    }
    payload.update(overrides)
    return create_token(sub=sub, **payload)


async def open_connection(
    service,
    actor_id="server-actor",
    *,
    subscribe=True,
    subscribe_data=None,
    session_id=TEAM,
    **kwargs,
):
    """以指定成员身份建立连接并完成回放边界；返回 (socket, 连接, 任务)。

    缺省身份沿用内存替身 ``FakeService`` 约定的 ``server-actor``；使用真实授权的用例
    自行传入成员 ID。
    """
    socket = FakeSocket(service)
    connection = WsV2Connection(socket, service, actor_id, poll_interval=0.001, **kwargs)
    task = asyncio.create_task(connection.run())
    if subscribe:
        await socket.push(data=subscribe_data, session_id=session_id)
        await until(lambda: any(f["type"] == "replay.completed" for f in socket.sent))
    return socket, connection, task


def _sent(socket, kind):
    """按类型取出连接已发送的帧。"""
    return [item for item in socket.sent if item["type"] == kind]


# ==== 一、入口握手与未登录边界 ====

def test_entry_closes_with_explicit_codes_when_service_or_ticket_is_missing():
    """未注入服务关闭 1013；缺少短票关闭 4401；两者都不会完成握手。"""
    async def scenario():
        missing = ReasonSocket()
        await agent_websocket_v2(missing)
        assert (missing.closed, missing.reason) == (1013, "Agent Loop 服务未启用")
        assert not missing.accepted

        no_ticket = ReasonSocket(FakeService(), ticket="")
        await agent_websocket_v2(no_ticket)
        assert (no_ticket.closed, no_ticket.reason) == (4401, "WebSocket 短票无效")
        assert not no_ticket.accepted
    asyncio.run(scenario())


def test_handshake_accepts_each_single_use_ticket_only_once(monkeypatch):
    """握手复用真实短票校验：一次性、五分钟有效、类型与认证版本都必须匹配。"""
    # 强制走进程内的一次性票据记录，不依赖本机 Redis。
    monkeypatch.setattr(ws_tickets, "_get_redis_client", lambda: None)
    ws_tickets.reset_memory_tickets()
    actors = []
    versions = []
    original = ws_v2.WsV2Connection

    class Recording(original):
        """记录握手解析出的服务端身份与认证版本。"""

        def __init__(self, websocket, service, actor_id, **kwargs):
            actors.append(actor_id)
            versions.append(kwargs.get("auth_version"))
            super().__init__(websocket, service, actor_id, **kwargs)

    monkeypatch.setattr(ws_v2, "WsV2Connection", Recording)
    async def scenario():
        """先验证合法短票与重放，再逐个验证无效票据。"""
        service = LoopService(_access_factory())
        valid = _ticket(jti="jti-once")

        first = ReasonSocket(service, ticket=valid)
        await first.incoming.put(None)
        await agent_websocket_v2(first)
        assert first.accepted and first.closed is None
        assert actors == [MEMBER] and versions == [1]

        # 同一枚短票只能连上一次。
        replay = ReasonSocket(service, ticket=valid)
        await agent_websocket_v2(replay)
        assert (replay.closed, replay.reason) == (4401, "WebSocket 短票无效")
        assert not replay.accepted and len(actors) == 1 and len(versions) == 1

        invalid = {
            "garbage": "not-a-token",
            "access-token": _ticket(jti="jti-access", token_type=TOKEN_TYPE_ACCESS),
            "no-jti": _ticket(),
            "expired": _ticket(jti="jti-expired", expires_minutes=-1),
            "wrong-auth-version": _ticket(jti="jti-av", auth_version=2),
            "unknown-user": _ticket(sub="u-missing", jti="jti-user"),
            "disabled-user": _ticket(sub=DISABLED, jti="jti-disabled"),
        }
        for index, (label, ticket) in enumerate(invalid.items()):
            socket = ReasonSocket(service, ticket=ticket)
            await agent_websocket_v2(socket)
            assert (socket.closed, socket.reason) == (4401, "WebSocket 短票无效"), label
            assert not socket.accepted, label
        assert len(actors) == 1
    asyncio.run(scenario())


# ==== 二、成员 / 属主 / 管理员的授权差异 ====

@pytest.mark.parametrize(
    ("actor", "session_id", "expected"),
    [
        # 属主：可写、可诊断、可看到思考增量；没有待处理卡时人人可交互。
        (MEMBER, TEAM, WsAccess(write=True, trace=True, reasoning=True, interactions=True)),
        (MEMBER, PRIVATE, WsAccess(write=True, trace=True, reasoning=True, interactions=True)),
        # 团队共享会话的普通成员：可写，但没有诊断权，也看不到属主的思考增量。
        (THIRD, TEAM, WsAccess(write=True, interactions=True)),
        # 管理员对他人会话只有诊断权：可写、可读 trace，仍看不到思考增量。
        (ADMIN, TEAM, WsAccess(write=True, trace=True, interactions=True)),
    ],
)
def test_authorize_derives_access_from_ownership_and_role(actor, session_id, expected):
    """写、诊断、思考三项权限分别由会话可见性、属主或管理员角色决定。"""
    access = asyncio.run(LoopService(_access_factory()).authorize(actor, session_id))
    assert access == expected


@pytest.mark.parametrize(
    ("actor", "session_id", "code"),
    [
        # 他人私有会话对普通成员和管理员都不存在，不泄露是否有该会话。
        (THIRD, PRIVATE, ErrorCode.NOT_FOUND),
        (ADMIN, PRIVATE, ErrorCode.NOT_FOUND),
        (MEMBER, DELETED, ErrorCode.NOT_FOUND),
        (MEMBER, "s-missing", ErrorCode.NOT_FOUND),
        # 旧协议会话必须走原入口。
        (MEMBER, LEGACY, ErrorCode.VALIDATION),
        # 已停用或已不存在的账号没有任何会话权限。
        (DISABLED, TEAM, ErrorCode.UNAUTHORIZED),
        ("u-missing", TEAM, ErrorCode.UNAUTHORIZED),
    ],
)
def test_authorize_rejects_invisible_sessions_and_unusable_accounts(actor, session_id, code):
    """不可见、已删除、旧协议的会话与不可用账号都按统一错误码拒绝。"""
    with pytest.raises(AppError) as exc_info:
        asyncio.run(LoopService(_access_factory()).authorize(actor, session_id))
    assert exc_info.value.code == code


def test_authorize_limits_interaction_cards_to_their_author():
    """待处理交互卡只对提出它的成员完整开放；没有卡时所有可见成员都可交互。"""
    async def scenario():
        """分别在没有卡、他人提卡两种状态下查询。"""
        factory = _access_factory()
        service = LoopService(factory)
        for actor in (MEMBER, THIRD, ADMIN):
            assert (await service.authorize(actor, TEAM)).interactions is True
        with factory.begin() as db:
            db.get(AgentSession, TEAM).pending_confirm_author_id = THIRD
        for actor, expected in ((MEMBER, False), (THIRD, True), (ADMIN, False)):
            access = await service.authorize(actor, TEAM)
            assert access.interactions is expected, actor
    asyncio.run(scenario())


def test_member_cannot_subscribe_trace_but_admin_gets_diagnostics():
    """普通成员订阅诊断被拒绝；管理员可读 trace；两者都看不到属主的思考增量。"""
    async def scenario():
        """三种身份各自建立连接，对照同一会话的输出。"""
        real = LoopService(_access_factory())

        member_service = RealAccessService(real)
        member, member_connection, member_task = await open_connection(member_service, THIRD)
        await member.push("trace.subscribe", {}, request_id="trace-member")
        await until(lambda: _sent(member, "command.rejected"))
        rejected = _sent(member, "command.rejected")[-1]
        assert rejected["data"] == {
            "code": "UNAUTHORIZED", "message": "当前账号没有操作该会话的权限"
        }
        assert rejected["request_id"] == "trace-member"
        assert not member_connection.trace_enabled

        admin_service = RealAccessService(real)
        admin, admin_connection, admin_task = await open_connection(admin_service, ADMIN)
        await admin.push("trace.subscribe", {}, request_id="trace-admin")
        await until(lambda: _sent(admin, "trace.event"))
        assert _sent(admin, "command.accepted")[-1]["request_id"] == "trace-admin"
        catalog = _sent(admin, "schema.catalog")[-1]
        assert catalog["data"]["etag"].startswith("sha256:")
        assert catalog["data"]["facts"] and catalog["data"]["stream"]
        assert _sent(admin, "trace.event")[-1]["data"]["event"]["seq"] == 0

        owner_service = RealAccessService(real)
        owner, owner_connection, owner_task = await open_connection(owner_service, MEMBER)

        # 同一批增量分别推给三种身份的连接。
        for connection in (member_connection, admin_connection, owner_connection):
            connection.enqueue(frame(
                "assistant.reasoning.delta", {"text": "属主的思考", "chunk_index": 1},
                session_id=TEAM,
            ))
            connection.enqueue(frame(
                "assistant.text.delta", {"text": "回答正文", "chunk_index": 2}, session_id=TEAM
            ))
        for socket in (member, admin, owner):
            await until(lambda: _sent(socket, "assistant.text.delta"))
        assert len(_sent(member, "assistant.text.delta")) == 1
        assert len(_sent(admin, "assistant.text.delta")) == 1
        assert len(_sent(owner, "assistant.text.delta")) == 1
        # 思考增量只发给属主；诊断帧只发给有诊断权的管理员。
        assert not _sent(member, "assistant.reasoning.delta")
        assert not _sent(admin, "assistant.reasoning.delta")
        assert len(_sent(owner, "assistant.reasoning.delta")) == 1
        assert not _sent(member, "trace.event") and not _sent(owner, "trace.event")
        for socket, task in ((member, member_task), (admin, admin_task), (owner, owner_task)):
            await disconnect(socket, task)
    asyncio.run(scenario())


def test_private_session_of_another_member_closes_without_leaking_content():
    """订阅他人私有会话一律按「不存在」关闭 4404，管理员也不能越权，且不返回任何内容帧。"""
    async def scenario():
        """普通成员与管理员分别尝试订阅同一私有会话。"""
        real = LoopService(_access_factory())
        for actor in (THIRD, ADMIN):
            service = RealAccessService(real)
            socket = FakeSocket(service)
            connection = WsV2Connection(socket, service, actor, poll_interval=0.001)
            task = asyncio.create_task(connection.run())
            await socket.push(session_id=PRIVATE)
            await asyncio.wait_for(task, 2)
            assert socket.closed == 4404, actor
            assert connection.session_id is None
            assert not service.attachments
            assert not _sent(socket, "subscribed")
            assert not any("cursor" in item for item in socket.sent)
    asyncio.run(scenario())


def test_disabled_member_cannot_subscribe_or_receive_content():
    """连接存续期间被停用的成员无法再订阅：请求被拒绝，不登记观察者，也不推送内容。"""
    async def scenario():
        """以已停用账号的身份直接订阅团队会话。"""
        service = RealAccessService(LoopService(_access_factory()))
        socket, connection, task = await open_connection(service, DISABLED, subscribe=False)
        await socket.push(request_id="sub-1")
        await until(lambda: _sent(socket, "command.rejected"))
        rejected = _sent(socket, "command.rejected")[-1]
        assert rejected["data"]["code"] == "UNAUTHORIZED"
        assert rejected["request_id"] == "sub-1"
        assert connection.session_id is None and not service.attachments
        assert not any(item["durability"] == "persistent" for item in socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_authenticate_returns_principal_with_auth_version(monkeypatch):
    """真实签票认证返回成员 ID 与握手认证版本，供连接存续期复验。"""
    monkeypatch.setattr(ws_tickets, "_get_redis_client", lambda: None)
    ws_tickets.reset_memory_tickets()
    service = LoopService(_access_factory())
    principal = asyncio.run(service.authenticate(_ticket(jti="jti-principal")))
    assert principal == WsPrincipal(MEMBER, 1)


def test_authorize_compares_connection_auth_version():
    """连接携带的认证版本与数据库不一致时按成员不可用拒绝，未携带时保持旧兼容。"""
    service = LoopService(_access_factory())
    assert asyncio.run(service.authorize(MEMBER, TEAM, auth_version=1)).write is True
    with pytest.raises(AppError) as exc_info:
        asyncio.run(service.authorize(MEMBER, TEAM, auth_version=2))
    assert exc_info.value.code == ErrorCode.UNAUTHORIZED


def test_auth_version_change_rejects_commands_then_closes_on_next_poll():
    """连接存续期改密/重置后，命令实时复验被拒；缓存 TTL 外轮询关闭连接且不再发帧。"""
    async def scenario():
        """以认证版本 1 建立订阅，再在数据库中递增版本模拟改密。"""
        factory = _access_factory()
        service = RealAccessService(LoopService(factory))
        socket, connection, task = await open_connection(
            service, MEMBER, auth_version=1, access_ttl=60,
        )
        with factory.begin() as db:
            db.get(User, MEMBER).auth_version = 2
        await socket.push("ping", {}, request_id="ping-stale")
        await until(
            lambda: any(item["request_id"] == "ping-stale" for item in _sent(socket, "command.rejected"))
        )
        rejected = next(
            item for item in _sent(socket, "command.rejected") if item["request_id"] == "ping-stale"
        )
        assert rejected["data"] == {
            "code": "UNAUTHORIZED", "message": "当前账号没有操作该会话的权限"
        }
        assert socket.closed is None and not _sent(socket, "pong")

        # 超过短时缓存后，轮询读流前的授权失败按现有路径关闭连接，不再输出新帧。
        sent_before = len(socket.sent)
        connection.access_ttl = 0
        await asyncio.wait_for(task, 2)
        assert socket.closed == 1011
        assert not any(item["durability"] == "persistent" for item in socket.sent[sent_before:])
        assert not _sent(socket, "pong")
    asyncio.run(scenario())


# ==== 三、正常路径 ====

def test_handshake_announces_protocol_and_command_catalog():
    """握手后先发 hello 与 capabilities：协议版本、可用的命令目录与流 schema 版本。"""
    async def scenario():
        """只握手不订阅，核对最先下发的两帧。"""
        socket, connection, task = await open_connection(FakeService(), subscribe=False)
        await until(lambda: len(socket.sent) >= 2)
        hello, capabilities = socket.sent[0], socket.sent[1]
        assert hello["type"] == "hello" and hello["durability"] == "control"
        assert hello["data"] == {"protocol_version": 2}
        assert capabilities["type"] == "capabilities"
        assert capabilities["data"] == {
            "commands": sorted(_DATA_TYPES),
            "stream_schema_version": schema_catalog()["version"],
        }
        assert not any(item["durability"] == "persistent" for item in socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_ping_unsubscribe_and_resubscribe_keep_client_identity():
    """订阅返回高水位；判活回显、退订注销观察者；同一连接不能更换客户端身份。"""
    async def scenario():
        """依次驱动订阅、判活、换身份、退订与重新订阅。"""
        service = FakeService()
        socket, connection, task = await open_connection(service, subscribe_data={"client_id": "tab-1"})
        subscribed = _sent(socket, "subscribed")[-1]
        assert subscribed["session_id"] == TEAM and subscribed["durability"] == "control"
        assert subscribed["data"] == {
            "cursor": 0,
            "controller": {"active": False, "owned_by_actor": False, "owned_by_connection": False},
        }

        await socket.push("ping", {"client_time": "2026-12-14T00:00:00Z"}, request_id="ping-1")
        await until(lambda: _sent(socket, "pong"))
        pong = _sent(socket, "pong")[-1]
        # pong 是控制回显：原样带回客户端时间，不携带 request_id，也不占游标。
        assert pong["data"] == {"client_time": "2026-12-14T00:00:00Z"}
        assert "request_id" not in pong and "cursor" not in pong

        # 同一连接更换 client_id 被拒绝，原有订阅不受影响。
        await socket.push(data={"client_id": "tab-2"}, request_id="sub-2")
        await until(
            lambda: any(item["request_id"] == "sub-2" for item in _sent(socket, "command.rejected"))
        )
        switched = next(item for item in _sent(socket, "command.rejected") if item["request_id"] == "sub-2")
        assert switched["data"]["code"] == "VALIDATION"
        assert connection.session_id == TEAM and connection.ready

        await socket.push("unsubscribe", {}, request_id="unsub-1")
        await until(
            lambda: any(item["request_id"] == "unsub-1" for item in _sent(socket, "command.accepted"))
        )
        assert connection.session_id is None and not connection.ready
        assert connection.connection_id in service.detached and not service.attachments

        # 用原 client_id 重新订阅后恢复回放。
        replayed = len(_sent(socket, "replay.completed"))
        await socket.push(data={"client_id": "tab-1"}, request_id="sub-3")
        await until(lambda: len(_sent(socket, "replay.completed")) > replayed)
        assert connection.session_id == TEAM and connection.ready
        assert connection.client_id == "tab-1"
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_transient_publish_requires_ready_subscription_and_matching_session():
    """瞬态帧只在订阅就绪且属于当前会话时分发；回放期间或别的会话的帧直接丢弃。"""
    async def scenario():
        """分别在没有订阅、已订阅两种状态下发布瞬态帧。"""
        service = FakeService()
        socket, connection, task = await open_connection(service, subscribe=False)
        connection.on_transient(frame(
            "assistant.text.delta", {"text": "回放期间", "chunk_index": 1}, session_id=TEAM
        ))
        await asyncio.sleep(0.01)
        assert not _sent(socket, "assistant.text.delta")

        await socket.push()
        await until(lambda: any(item["type"] == "replay.completed" for item in socket.sent))
        connection.on_transient(frame(
            "assistant.text.delta", {"text": "别的会话", "chunk_index": 2}, session_id="other"
        ))
        connection.on_transient(frame(
            "assistant.text.delta", {"text": "实时增量", "chunk_index": 3}, session_id=TEAM
        ))
        # 运行时的实际路径是调用登记在观察者上的回调。
        next(iter(service.attachments.values()))(frame(
            "assistant.text.delta", {"text": "观察者回调", "chunk_index": 4}, session_id=TEAM
        ))
        await until(lambda: len(_sent(socket, "assistant.text.delta")) == 2)
        deltas = _sent(socket, "assistant.text.delta")
        assert [item["data"]["text"] for item in deltas] == ["实时增量", "观察者回调"]
        assert all(item["durability"] == "transient" and item["session_id"] == TEAM for item in deltas)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_sender_drops_frames_of_other_sessions():
    """发送侧只输出当前订阅会话的帧，别的会话的排队帧被丢弃。"""
    async def scenario():
        """同一队列混入两个会话的增量。"""
        socket, connection, task = await open_connection(FakeService())
        connection.enqueue(frame(
            "assistant.text.delta", {"text": "别的会话", "chunk_index": 1}, session_id="other"
        ))
        connection.enqueue(frame(
            "assistant.text.delta", {"text": "本会话", "chunk_index": 2}, session_id=TEAM
        ))
        await until(lambda: _sent(socket, "assistant.text.delta"))
        assert [item["data"]["text"] for item in _sent(socket, "assistant.text.delta")] == ["本会话"]
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_send_side_access_cache_is_bounded_by_ttl_and_session():
    """发送侧授权在 TTL 内复用；换会话或订阅变化立即重查，失败结果不缓存。"""
    async def scenario():
        """直接驱动授权缓存，不启动收发任务。"""
        service = FakeService()
        calls = []
        original = service.authorize

        async def counting(actor_id, session_id, *, auth_version=None):
            """记录每次真实授权查询的会话。"""
            calls.append(session_id)
            return await original(actor_id, session_id, auth_version=auth_version)

        service.authorize = counting
        connection = WsV2Connection(FakeSocket(), service, "server-actor", access_ttl=60)
        assert (await connection.access_for_send(TEAM)).write is True
        assert (await connection.access_for_send(TEAM)).write is True
        assert calls == [TEAM]

        # 换会话不能沿用旧缓存：未知会话由服务判定为不存在。
        with pytest.raises(AppError) as exc_info:
            await connection.access_for_send("other")
        assert exc_info.value.code == ErrorCode.NOT_FOUND

        # 订阅变化后丢弃缓存；授权失败不缓存，权限恢复后下一次查询立即生效。
        service.visible = False
        connection.forget_access()
        with pytest.raises(AppError):
            await connection.access_for_send(TEAM)
        service.visible = True
        assert (await connection.access_for_send(TEAM)).write is True
        assert calls.count(TEAM) == 3
    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("code", "message", "expected"),
    [
        # 固定文案：并发、权限、预算与超时各有可操作的提示，不回显服务端原话。
        (
            ErrorCode.CONCURRENCY, "会话已有活动回合",
            "上一轮仍在收尾或会话正被占用，请稍后重试",
        ),
        (
            ErrorCode.UNAUTHORIZED, "当前连接不是该回合控制者",
            "当前账号没有操作该会话的权限",
        ),
        (
            ErrorCode.BUDGET_EXCEEDED, "内部预算说明",
            "当前对话超过模型上下文预算，请缩短内容后重试",
        ),
        (
            ErrorCode.TIMEOUT, "内部超时说明",
            "命令处理超时，请稍后使用原请求重试",
        ),
        # 未登记的错误码与原因一律回落为通用提示。
        (ErrorCode.NOT_FOUND, "内部说明", "命令暂时无法处理，请稍后重试"),
        (ErrorCode.INTERNAL, "内部说明", "命令暂时无法处理，请稍后重试"),
        (ErrorCode.UPSTREAM, "上游返回的原文", "命令暂时无法处理，请稍后重试"),
        (ErrorCode.DENIED, "内部说明", "命令暂时无法处理，请稍后重试"),
        (
            ErrorCode.VALIDATION, "内部未登记原因",
            "模型、思考档位或历史状态不兼容；请重新选择或新建会话",
        ),
        # 可能含凭据的校验原因同样不能原样下发。
        (
            ErrorCode.VALIDATION, "Authorization: Bearer SECRET-TOKEN",
            "模型、思考档位或历史状态不兼容；请重新选择或新建会话",
        ),
        # 白名单内的校验原因只含客户端可纠正的内容，原样投影。
        (ErrorCode.VALIDATION, "交互身份不匹配", "交互身份不匹配"),
        (ErrorCode.VALIDATION, "确认规格已变化", "确认规格已变化"),
        (ErrorCode.VALIDATION, "第 2 题的选项不在给定范围内", "第 2 题的选项不在给定范围内"),
        (
            ErrorCode.VALIDATION, "服务正在部署，当前回合可继续，请稍后发起新回合",
            "服务正在部署，当前回合可继续，请稍后发起新回合",
        ),
    ],
)
def test_rejection_projects_only_whitelisted_reasons(code, message, expected):
    """命令拒绝只输出固定文案或白名单内的校验原因，并带回原请求的 request_id。"""
    async def scenario():
        """连接对象需要在事件循环内构造。"""
        connection = WsV2Connection(FakeSocket(), FakeService(), "server-actor")
        parsed = parse_command(json.dumps(command("ping", {}, request_id="req-1")))
        connection.reject(AppError(code, message), parsed)
        rejection = connection.queue.get_nowait()
        assert rejection["type"] == "command.rejected"
        assert rejection["durability"] == "control"
        assert rejection["request_id"] == "req-1"
        assert rejection["data"] == {"code": code.value, "message": expected}
        assert "SECRET" not in json.dumps(rejection)
    asyncio.run(scenario())


def test_rejection_without_command_has_no_request_id():
    """没有对应命令时拒绝帧不带 request_id，客户端按连接级提示处理。"""
    async def scenario():
        """不传命令直接拒绝。"""
        connection = WsV2Connection(FakeSocket(), FakeService(), "server-actor")
        connection.reject(AppError(ErrorCode.CONCURRENCY, "占用中"))
        rejection = connection.queue.get_nowait()
        assert "request_id" not in rejection
        assert rejection["data"]["code"] == "CONCURRENCY"
    asyncio.run(scenario())


def test_command_without_subscription_closes_and_mutation_waits_for_replay():
    """未订阅时任何会话命令按不存在关闭 4404；回放完成前的写命令被拒绝且不产生副作用。"""
    async def scenario():
        """先验证未订阅，再用闸门卡住快照验证回放边界。"""
        service = FakeService()
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push("ping", {}, request_id="ping-1")
        await asyncio.wait_for(task, 2)
        assert socket.closed == 4404 and not _sent(socket, "pong")

        gate = asyncio.Event()
        original = service.snapshot

        async def delayed(*args, **kwargs):
            """快照读取被闸门挂起，回放无法完成。"""
            await gate.wait()
            return await original(*args, **kwargs)

        service.snapshot = delayed
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push()
        await until(lambda: connection.session_id == TEAM)
        payload = {"client_message_id": "m-1", "content": "x"}
        await socket.push("turn.submit", payload, request_id="submit-1")
        await until(
            lambda: any(item["request_id"] == "submit-1" for item in _sent(socket, "command.rejected"))
        )
        rejected = next(item for item in _sent(socket, "command.rejected") if item["request_id"] == "submit-1")
        assert rejected["data"] == {
            "code": "CONCURRENCY", "message": "上一轮仍在收尾或会话正被占用，请稍后重试"
        }
        assert not connection.ready and service.effects == 0

        # 回放完成后同一类命令被受理，回执带回 request_id 与关联信息。
        gate.set()
        await until(lambda: any(item["type"] == "replay.completed" for item in socket.sent))
        await socket.push(
            "turn.submit", {"client_message_id": "m-2", "content": "y"}, request_id="submit-2"
        )
        await until(
            lambda: any(item["request_id"] == "submit-2" for item in _sent(socket, "command.accepted"))
        )
        accepted = next(item for item in _sent(socket, "command.accepted") if item["request_id"] == "submit-2")
        assert accepted["data"] == {"turn_id": "t"}
        # 回执是控制帧：绑定当前会话与 request_id，不进入持久流游标。
        assert accepted["session_id"] == TEAM and accepted["durability"] == "control"
        assert "cursor" not in accepted
        # 执行身份来自握手解析出的服务端身份，而不是命令内容。
        assert service.effects == 1 and service.calls[-1][0] == "server-actor"
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_switching_session_requires_unsubscribe_first():
    """已就绪的连接不能直接改订另一个会话，必须先退订。"""
    async def scenario():
        """在已订阅状态下再次订阅别的会话。"""
        socket, connection, task = await open_connection(FakeService())
        await socket.push(session_id="s-other", request_id="sub-2")
        await until(
            lambda: any(item["request_id"] == "sub-2" for item in _sent(socket, "command.rejected"))
        )
        rejected = next(item for item in _sent(socket, "command.rejected") if item["request_id"] == "sub-2")
        assert rejected["data"] == {
            "code": "CONCURRENCY", "message": "上一轮仍在收尾或会话正被占用，请稍后重试"
        }
        assert connection.session_id == TEAM and connection.ready
        await disconnect(socket, task)
    asyncio.run(scenario())


# ==== 四、错误路径 ====

@pytest.mark.parametrize(
    "raw",
    [
        json.dumps(command("turn.submit", {
            "client_message_id": "m", "content": "x", "api_key": "SECRET-KEY",
        })),
        json.dumps(command("turn.cancel", {"turn_id": "t"}, actor_id="SECRET-ACTOR")),
        json.dumps(command("admin.exec", {"token": "SECRET-TOKEN"})),
        json.dumps(command("subscribe", {"view": "SECRET-VIEW"})),
        json.dumps(command(protocol_version=1)),
        json.dumps({
            "protocol_version": 2, "type": "ping", "request_id": "r", "session_id": "s",
            "data": "SECRET-DATA",
        }),
        '{"protocol_version":2,"protocol_version":2,"type":"ping","request_id":"SECRET"}',
        '{"protocol_version":2,"type":"subscribe","request_id":"r","session_id":"s",'
        '"data":{"after_cursor":NaN}}',
        "{not json",
        "",
        "x" * 65537,
    ],
    ids=[
        "extra-field", "actor-injection", "unknown-type", "unknown-view", "old-protocol",
        "data-not-object", "duplicate-key", "nan", "not-json", "empty", "oversized",
    ],
)
def test_invalid_frames_are_rejected_as_validation_without_echoing_input(raw):
    """畸形帧统一为 VALIDATION；拒绝原因不回显原始输入（其中可能含凭据或提示词）。"""
    with pytest.raises(AppError) as exc_info:
        parse_command(raw)
    assert exc_info.value.code == ErrorCode.VALIDATION
    assert exc_info.value.message == "WS v2 命令格式无效"
    assert "SECRET" not in str(exc_info.value)


def test_service_exception_becomes_sanitized_rejection():
    """命令路径的内部异常只变成通用 INTERNAL 拒绝；异常原文（可能含连接串）不出连接。"""
    async def scenario():
        """订阅完成后替换授权为抛出异常的实现。"""
        service = FakeService()
        # 普通读流与流式增量在 TTL 内复用已有授权；只有命令路径和受限/诊断帧实时授权。
        socket, connection, task = await open_connection(service, access_ttl=60)

        async def broken(actor_id, session_id, *, auth_version=None):
            """模拟携带连接串的数据库异常。"""
            raise RuntimeError("postgres://user:SECRET-PASSWORD@db/internal")

        service.authorize = broken
        await socket.push(
            "turn.submit", {"client_message_id": "m", "content": "x"}, request_id="submit-1"
        )
        await until(
            lambda: any(item["request_id"] == "submit-1" for item in _sent(socket, "command.rejected"))
        )
        rejected = next(item for item in _sent(socket, "command.rejected") if item["request_id"] == "submit-1")
        assert rejected["data"] == {"code": "INTERNAL", "message": "命令暂时无法处理，请稍后重试"}
        assert service.effects == 0
        assert "SECRET-PASSWORD" not in json.dumps(socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


@pytest.mark.parametrize("mutation", ["other-session", "bool-cursor"])
def test_malformed_persistent_rows_close_the_connection(mutation):
    """持久流行必须属于当前会话且游标为整数；格式错误时关闭 1011，且不转发该行。"""
    async def scenario():
        """读流返回一行格式不合法的持久事件。"""
        service = FakeService()
        row = frame("turn.start", {}, session_id=TEAM, cursor=1)
        if mutation == "other-session":
            row["session_id"] = "other"
        else:
            row["cursor"] = True
        service.rows = [row]
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push()
        await asyncio.wait_for(task, 2)
        assert socket.closed == 1011
        assert not connection.ready
        assert not any(item["type"] == "turn.start" for item in socket.sent)
        assert not any(item["durability"] == "persistent" for item in socket.sent)
    asyncio.run(scenario())


def test_missing_snapshot_prefix_or_read_failure_closes_connection():
    """快照前缀缺失或读流异常都不能静默跳过：连接以 1011 收口，异常原文不外泄。"""
    async def scenario():
        """先构造高水位领先于已提交行的快照，再让读流抛出异常。"""
        service = FakeService()

        async def ahead(*args, **kwargs):
            """高水位为 3，但已提交流里没有任何行。"""
            return StreamSnapshot(3, 1, {})

        service.snapshot = ahead
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push()
        await asyncio.wait_for(task, 2)
        assert socket.closed == 1011 and not connection.ready
        assert not any(item["type"] == "replay.completed" for item in socket.sent)

        service = FakeService()

        async def broken(*args, **kwargs):
            """模拟带有敏感信息的查询异常。"""
            raise RuntimeError("SELECT * FROM secrets -- SECRET-PASSWORD")

        service.read_stream = broken
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push()
        await asyncio.wait_for(task, 2)
        assert socket.closed == 1011
        assert "SECRET-PASSWORD" not in json.dumps(socket.sent)
    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        # 会话不可见按「不存在」关闭；其它业务错误按内部错误关闭。
        (AppError(ErrorCode.NOT_FOUND, "会话不存在"), 4404),
        (AppError(ErrorCode.VALIDATION, "请使用该会话对应的旧协议入口"), 1011),
    ],
    ids=["not-found", "validation"],
)
def test_snapshot_authorization_failures_map_to_close_codes(error, expected):
    """快照阶段授权失败按错误码选择关闭码，业务错误原因不随关闭下发。"""
    async def scenario():
        """用固定抛错替换快照读取。"""
        service = FakeService()

        async def failing(*args, **kwargs):
            """模拟授权失败。"""
            raise error

        service.snapshot = failing
        socket, connection, task = await open_connection(service, subscribe=False)
        await socket.push()
        await asyncio.wait_for(task, 2)
        assert socket.closed == expected
        assert not any(item["type"] == "replay.completed" for item in socket.sent)
    asyncio.run(scenario())


def test_send_failure_closes_connection_and_releases_subscription():
    """发送通道异常时连接以 1011 收口并注销订阅；异常原文不进入任何下行帧。"""
    async def scenario():
        """订阅完成后让发送抛出异常，再用判活触发一次发送。"""
        service = FakeService()
        socket, connection, task = await open_connection(service)

        async def broken(value):
            """模拟底层连接已断。"""
            raise RuntimeError("BrokenPipe SECRET-PASSWORD")

        socket.send_json = broken
        await socket.push("ping", {}, request_id="ping-1")
        await asyncio.wait_for(task, 2)
        assert socket.closed == 1011
        assert connection.connection_id in service.detached and not service.attachments
        assert "SECRET-PASSWORD" not in json.dumps(socket.sent)
    asyncio.run(scenario())
