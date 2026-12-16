"""旧版 /ws/agent 连接存续期的成员状态复验回归。

只使用临时 SQLite 与假 WebSocket，不访问生产数据库、Redis 或真实模型。
"""

from __future__ import annotations

import asyncio
import json
from uuid import uuid4

from fastapi import WebSocketDisconnect
from sqlalchemy import JSON, ForeignKeyConstraint, MetaData, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker

from app.agent.ws_connection import handle_connection
from app.models import Session as AgentSession
from app.models import User
from app.routers import ws

MEMBER = "u-member"
LEGACY = "s-legacy"


def _legacy_factory(tmp_path):
    """建立只含成员与会话两表的临时 SQLite，供旧协议建连与逐条复验。"""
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
        f"sqlite:///{tmp_path / f'legacy-ws-{uuid4().hex}.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        db.add(User(
            id=MEMBER, username="member", password_hash="x",
            role="member", disabled=False, auth_version=1,
        ))
        db.add(AgentSession(
            id=LEGACY, user_id=MEMBER, title="旧协议会话",
            visibility="private", engine_version="legacy",
        ))
    return factory


class LegacySocket:
    """可驱动旧协议收包循环的假 WebSocket，记录关闭码与下行帧。"""

    def __init__(self, session_id=LEGACY, ticket="ticket"):
        """保留 query_params 形状，不依赖真实网络握手。"""
        self.query_params = {"ticket": ticket, "session_id": session_id}
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []
        self.closed = None
        self.reason = ""
        self.accepted = False

    async def accept(self):
        """记录握手完成。"""
        self.accepted = True

    async def receive_text(self):
        """None 模拟网络断开。"""
        value = await self.incoming.get()
        if value is None:
            raise WebSocketDisconnect()
        return value

    async def send_json(self, value):
        """记录下行帧副本。"""
        self.sent.append(json.loads(json.dumps(value)))

    async def close(self, code, reason=""):
        """记录关闭原因并唤醒收包循环。"""
        self.closed = code
        self.reason = reason
        await self.incoming.put(None)

    async def push(self, event, payload=None):
        """推送一条客户端事件。"""
        await self.incoming.put(json.dumps({
            "event": event, "payload": {} if payload is None else payload,
        }))


def _patch_handlers(monkeypatch, factory):
    """替换短票消费、回放与心跳，并记录消息处理探针是否被调用。"""
    probes = {"user_message": [], "confirm_ack": []}
    monkeypatch.setattr(ws, "SessionLocal", factory)
    monkeypatch.setattr(ws, "_consume_ws_ticket", lambda db, ticket: db.get(User, MEMBER))
    monkeypatch.setattr(ws, "_heartbeat_interval", lambda db: 60)

    async def fake_replay(*_args, **_kwargs):
        """回放不是本用例关注点。"""
        return None

    async def probe_user(*args, **_kwargs):
        """记录进入用户消息处理器的调用。"""
        probes["user_message"].append(args[5])
        return None

    async def probe_confirm(*args, **_kwargs):
        """记录进入确认回执处理器的调用。"""
        probes["confirm_ack"].append(args[4])

    monkeypatch.setattr(ws, "_replay_events", fake_replay)
    monkeypatch.setattr(ws, "_handle_user_message", probe_user)
    monkeypatch.setattr(ws, "_handle_confirm_ack", probe_confirm)
    return probes


async def _until(predicate):
    """等待有限测试条件，失败不无限挂住 pytest。"""
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.001)


async def _start(monkeypatch, factory):
    """启动旧协议连接并等待握手完成（首帧 pong 已发送）。"""
    _patch_handlers(monkeypatch, factory)
    socket = LegacySocket()
    task = asyncio.create_task(handle_connection(socket))
    await _until(lambda: socket.accepted and bool(socket.sent))
    return socket, task


def test_legacy_connection_rejects_disabled_and_stale_version_without_probes(monkeypatch, tmp_path):
    """停用与认证版本变化都在解析前拦截，消息处理器与确认回执处理器均为零调用。"""
    async def scenario(mutation, event):
        """建立有效连接，修改成员状态后推送事件。"""
        factory = _legacy_factory(tmp_path)
        probes = _patch_handlers(monkeypatch, factory)
        socket = LegacySocket()
        task = asyncio.create_task(handle_connection(socket))
        await _until(lambda: socket.accepted and bool(socket.sent))
        with factory.begin() as db:
            user = db.get(User, MEMBER)
            if mutation == "disabled":
                user.disabled = True
            else:
                user.auth_version = 2
        if event == "confirm_ack":
            await socket.push("confirm_ack", {})
        else:
            await socket.push("user_message", {"text": "继续执行"})
        await asyncio.wait_for(task, 2)
        assert (socket.closed, socket.reason) == (4401, "成员不可用")
        assert probes == {"user_message": [], "confirm_ack": []}

    asyncio.run(scenario("disabled", "user_message"))
    asyncio.run(scenario("auth_version", "confirm_ack"))


def test_legacy_connection_allows_valid_member_messages(monkeypatch, tmp_path):
    """未失效成员的消息仍正常进入既有处理器，合法路径不回归。"""
    async def scenario():
        """推送一条用户消息后正常断开。"""
        factory = _legacy_factory(tmp_path)
        probes = _patch_handlers(monkeypatch, factory)
        socket = LegacySocket()
        task = asyncio.create_task(handle_connection(socket))
        await _until(lambda: socket.accepted and bool(socket.sent))
        await socket.push("user_message", {"text": "你好"})
        await _until(lambda: len(probes["user_message"]) == 1)
        assert probes["user_message"][0]["text"] == "你好"
        await socket.incoming.put(None)
        await asyncio.wait_for(task, 2)
        assert socket.closed is None

    asyncio.run(scenario())


def test_legacy_connection_closes_internal_error_when_recheck_fails(monkeypatch, tmp_path):
    """状态复核查询异常按 1011 关闭且只记录异常类型，不暴露数据库原文。"""
    async def scenario():
        """建连后把 SessionLocal 替换为抛错工厂。"""
        factory = _legacy_factory(tmp_path)
        socket, task = await _start(monkeypatch, factory)

        def broken_factory():
            """模拟携带敏感连接串的数据库故障。"""
            raise RuntimeError("postgres://user:SECRET-PASSWORD@db/internal")

        monkeypatch.setattr(ws, "SessionLocal", broken_factory)
        await socket.push("user_message", {"text": "继续执行"})
        await asyncio.wait_for(task, 2)
        assert (socket.closed, socket.reason) == (1011, "成员状态复核失败")
        assert "SECRET-PASSWORD" not in json.dumps(socket.sent)

    asyncio.run(scenario())


def test_hub_revoke_user_closes_only_target_member_connections():
    """停用/改密的成员旧协议连接立即关闭，其他成员连接不受影响。"""
    from app.session_connections import SessionConnectionHub

    class _State:
        """最小连接状态：只需要锁与游标。"""

        def __init__(self):
            self.lock = asyncio.Lock()
            self.cursor = 0

    class _Socket:
        """记录 close 参数的假 WebSocket。"""

        def __init__(self):
            self.closed = None

        async def close(self, code, reason=""):
            self.closed = (code, reason)

    async def scenario():
        hub = SessionConnectionHub()
        first, second = _Socket(), _Socket()
        hub.register("c1", "s1", "u-target", first, _State())
        hub.register("c2", "s2", "u-other", second, _State())
        hub.revoke_user("u-target")
        await _until(lambda: first.closed is not None)
        assert first.closed == (4401, "成员不可用")
        assert second.closed is None
        assert hub.has_connections()

    asyncio.run(scenario())
