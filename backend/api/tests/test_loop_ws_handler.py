"""注入服务的 WS 集成回归；模拟已提交存储，不调用真实模型或生产数据库。"""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import WebSocketDisconnect

from app.agent.events import frame
from app.errors import AppError, ErrorCode
from app.harness.execution.ask_user import validate_answers
from app.routers.ws_v2 import (
    CommandReceipt,
    StreamSnapshot,
    WsAccess,
    WsPrincipal,
    WsV2Connection,
    agent_websocket_v2,
)
from tests.test_loop_ws_protocol import command, fact


class FakeSocket:
    """可驱动完整 handler 的异步传输，显式记录发送和关闭结果。"""

    def __init__(self, service=None, ticket="ticket"):
        """保留应用注入形状，不依赖 main.py 接线。"""
        self.app = SimpleNamespace(state=SimpleNamespace(loop_service=service))
        self.query_params = {"ticket": ticket} if ticket else {}
        self.incoming = asyncio.Queue()
        self.sent = []
        self.closed = None
        self.accepted = False

    async def accept(self):
        """记录握手。"""
        self.accepted = True

    async def receive_text(self):
        """None 模拟网络断开。"""
        value = await self.incoming.get()
        if value is None:
            raise WebSocketDisconnect()
        return value

    async def send_json(self, value):
        """独立副本模拟网络序列化。"""
        self.sent.append(json.loads(json.dumps(value)))

    async def close(self, code, reason=""):
        """关闭同时唤醒收包循环。"""
        self.closed = code
        await self.incoming.put(None)

    async def push(self, kind="subscribe", data=None, **extra):
        """客户端命令不包含 actor。"""
        await self.incoming.put(json.dumps(command(kind, data, **extra)))


class FakeService:
    """事务服务替身：回执存储跨连接共享，用于验证 WS 不重复执行副作用。"""

    def __init__(self):
        """测试状态与 socket 生命周期分离，模拟持久幂等结果。"""
        self.tickets = set()
        self.access = WsAccess(write=True)
        self.visible = True
        self.rows = []
        self.facts = [fact("session/start")]
        self.receipts = {}
        self.messages = {}
        self.effects = 0
        self.cancelled = 0
        self.owner = None
        self.attachments = {}
        self.detached = []
        self.earliest = 1
        self.calls = []
        self.fail_execute = False

    async def authenticate(self, ticket):
        """模拟一次性票据；返回服务端固定身份与握手认证版本。"""
        if ticket in self.tickets or ticket == "invalid":
            raise AppError(ErrorCode.UNAUTHORIZED, "private token detail")
        self.tickets.add(ticket)
        return WsPrincipal("server-actor", 1)

    async def authorize(self, actor_id, session_id, *, auth_version=None):
        """权限变更即时影响下一次读取/发送；可选认证版本由真实服务复核。"""
        assert actor_id == "server-actor"
        if not self.visible or session_id != "s":
            raise AppError(ErrorCode.NOT_FOUND, "hidden")
        return self.access

    async def attach(
        self, actor_id, session_id, connection_id, on_transient, client_id=None,
        *, auth_version=None,
    ):
        """观察订阅不得启动回合或 claim writer。"""
        self.attachments[connection_id] = on_transient

    async def snapshot(self, actor_id, session_id, connection_id=None, *, auth_version=None):
        """读取绑定高水位的状态，仅供恢复，不执行任何命令。"""
        assert self.attachments
        high = max((row["cursor"] for row in self.rows), default=0)
        return StreamSnapshot(high, self.earliest, {
            "at_cursor": high,
            "controller": {
                "active": self.owner is not None,
                "owned_by_actor": self.owner is not None,
                "owned_by_connection": self.owner == connection_id,
            },
        })

    async def read_stream(self, session_id, after_cursor, limit):
        """模拟排序分页，存储是唯一持久实时来源。"""
        return [row for row in self.rows if row["cursor"] > after_cursor][:limit]

    async def read_trace(self, session_id, after_seq, limit):
        """从 seq=0 的事实读取诊断。"""
        return [row for row in self.facts if row["seq"] > after_seq][:limit]

    async def execute_command(self, actor_id, connection_id, value, *, auth_version=None):
        """模拟原子接受：去重发生在服务，不在连接缓存中。"""
        if self.fail_execute:
            raise RuntimeError("SQL password=private-secret")
        self.calls.append((actor_id, connection_id, value))
        key = (actor_id, value.session_id, value.request_id)
        if key in self.receipts:
            fingerprint, receipt = self.receipts[key]
            if fingerprint != value.fingerprint:
                raise AppError(ErrorCode.VALIDATION, "same id different input")
            return receipt
        if value.type == "turn.submit":
            message = value.data["client_message_id"]
            if message in self.messages:
                receipt = self.messages[message]
            else:
                if self.owner is not None:
                    raise AppError(ErrorCode.CONCURRENCY, "busy")
                self.effects += 1
                self.owner = connection_id
                receipt = CommandReceipt({"turn_id": "t"}, {"turn_id": "t", "source_seq": 0})
                self.messages[message] = receipt
        elif value.type == "turn.cancel":
            if value.data["turn_id"] != "t" or connection_id != self.owner:
                raise AppError(ErrorCode.CONCURRENCY, "stale turn or non controller")
            self.cancelled += 1
            self.owner = None
            receipt = CommandReceipt({"turn_id": "t"})
        else:
            receipt = CommandReceipt({"interaction_id": value.data["interaction_id"]})
        self.receipts[key] = (value.fingerprint, receipt)
        return receipt

    async def detach(self, actor_id, session_id, connection_id):
        """只取消实际控制连接，旁观者注销无副作用。"""
        self.detached.append(connection_id)
        self.attachments.pop(connection_id, None)
        if self.owner == connection_id:
            self.cancelled += 1
            self.owner = None


async def until(predicate):
    """等待有限测试条件，失败不无限挂住 pytest。"""
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.001)


async def connect(service, *, subscribe=True, **kwargs):
    """建立可直接测试限额的连接并完成回放边界。"""
    socket = FakeSocket(service)
    connection = WsV2Connection(socket, service, "server-actor", poll_interval=0.001, **kwargs)
    task = asyncio.create_task(connection.run())
    if subscribe:
        await socket.push()
        await until(lambda: any(f["type"] == "replay.completed" for f in socket.sent))
    return socket, connection, task


async def disconnect(socket, task):
    """测试结束等待连接清理，不等待模型回合。"""
    await socket.incoming.put(None)
    await asyncio.wait_for(task, 2)


def test_ticket_authentication_and_missing_service():
    """入口缺依赖关闭 1013；无效、重复票关闭 4401，绝不信任客户端 actor。"""
    async def scenario():
        """依次驱动独立握手。"""
        service = FakeService()
        for socket, code in [
            (FakeSocket(), 1013),
            (FakeSocket(service, ticket=""), 4401),
            (FakeSocket(service, ticket="invalid"), 4401),
        ]:
            await agent_websocket_v2(socket)
            assert socket.closed == code and not socket.accepted
        first = FakeSocket(service)
        await first.incoming.put(None)
        await agent_websocket_v2(first)
        assert first.accepted
        again = FakeSocket(service)
        await agent_websocket_v2(again)
        assert again.closed == 4401
    asyncio.run(scenario())


def test_command_requires_subscription_and_replay_has_no_effects():
    """回放和快照读取永不创建用户消息、启动工具或抢占控制权。"""
    async def scenario():
        """持久事件重放只发下行。"""
        service = FakeService()
        service.rows = [
            frame("turn.start", {}, session_id="s", cursor=1),
            frame("turn.end", {"reason": "completed"}, session_id="s", cursor=2),
        ]
        socket, connection, task = await connect(service)
        assert [f["cursor"] for f in socket.sent if "cursor" in f] == [1, 2]
        assert service.effects == 0 and service.owner is None
        assert connection.ready
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_replay_boundary_precedes_new_rows_and_duplicates_are_ignored():
    """快照后追加行不能越过 replay.completed，高水位与实时流严格衔接。"""
    async def scenario():
        """在快照读取后注入新事务，复现回放/实时竞争。"""
        service = FakeService()
        service.rows = [frame("turn.start", {}, session_id="s", cursor=1)]
        original = service.snapshot

        async def racing_snapshot(*args, **kwargs):
            """高水位取 1 后新提交 2。"""
            result = await original(*args, **kwargs)
            service.rows.append(frame("step.start", {}, session_id="s", cursor=2))
            return result

        service.snapshot = racing_snapshot
        socket, _, task = await connect(service)
        await until(lambda: any(f.get("cursor") == 2 for f in socket.sent))
        types = [f["type"] for f in socket.sent]
        assert types.index("turn.start") < types.index("replay.completed") < types.index("step.start")
        assert [f["cursor"] for f in socket.sent if "cursor" in f] == [1, 2]
        await disconnect(socket, task)
    asyncio.run(scenario())


@pytest.mark.parametrize("after,earliest", [(99, 1), (0, 3)])
def test_bad_cursor_produces_bound_snapshot_and_blocks_mutations(after, earliest):
    """无效或过期游标不能自动归零重放，更不能执行输入副作用。"""
    async def scenario():
        """等待重同步帧后检查禁写。"""
        service = FakeService()
        service.rows = [frame("turn.start", {}, session_id="s", cursor=3)]
        service.earliest = earliest
        socket, connection, task = await connect(service, subscribe=False)
        await socket.push(data={"after_cursor": after})
        await until(lambda: any(f["type"] == "resync.required" for f in socket.sent))
        resync = next(f for f in socket.sent if f["type"] == "resync.required")
        assert resync["data"] == {"cursor": 3, "snapshot": {
            "at_cursor": 3,
            "controller": {
                "active": False,
                "owned_by_actor": False,
                "owned_by_connection": False,
            },
        }}
        assert not connection.ready and service.effects == 0
        await socket.push("turn.submit", {"client_message_id": "m", "content": "x"})
        await until(lambda: any(f["type"] == "command.rejected" for f in socket.sent))
        assert service.effects == 0
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_live_gap_cannot_advance_cursor():
    """实时流遇到缺号必须重同步，不能吞掉缺失事件。"""
    async def scenario():
        """故意让持久服务返回不连续序号。"""
        service = FakeService()
        socket, connection, task = await connect(service)
        service.rows.append(frame("step.start", {}, session_id="s", cursor=2))
        await until(lambda: any(f["type"] == "resync.required" for f in socket.sent))
        assert not connection.ready
        assert not any(f.get("cursor") == 2 for f in socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_idempotence_survives_connections_and_old_cancel_is_rejected():
    """服务存储幂等结果跨连接重用，重试不抢控制权，旧取消不能命中新回合。"""
    async def scenario():
        """并行控制者和观察者验证命令与断连边界。"""
        service = FakeService()
        first, owner, first_task = await connect(service)
        payload = {"client_message_id": "m", "content": "run"}
        await first.push("turn.submit", payload, request_id="submit")
        await until(lambda: service.effects == 1)
        second, observer, second_task = await connect(service)
        await second.push("turn.submit", payload, request_id="submit")
        await until(lambda: any(f["type"] == "command.accepted" for f in second.sent))
        assert service.effects == 1 and service.owner == owner.connection_id
        assert service.calls[-1][0] == "server-actor"
        await second.push("turn.submit", {**payload, "content": "changed"}, request_id="submit")
        await second.push("turn.cancel", {"turn_id": "stale"}, request_id="cancel")
        await until(lambda: sum(f["type"] == "command.rejected" for f in second.sent) == 2)
        await disconnect(second, second_task)
        assert observer.connection_id in service.detached and service.cancelled == 0
        # 接收仍可响应 ping，证明 WS 没有等待运行中的整轮。
        await first.push("ping", {}, request_id="ping")
        await until(lambda: any(f["type"] == "pong" for f in first.sent))
        await disconnect(first, first_task)
        assert service.cancelled == 1
    asyncio.run(scenario())


def test_trace_permission_is_independent_and_seq_zero_replays():
    """写权限不自动授予 trace；单独授权后可读 seq=0，撤权即时停止。"""
    async def scenario():
        """trace 和语义队列保持编号及 ACL 独立。"""
        service = FakeService()
        socket, connection, task = await connect(service)
        await socket.push("trace.subscribe", {}, request_id="trace1")
        await until(lambda: any(f["type"] == "command.rejected" for f in socket.sent))
        assert not any(f["type"] == "trace.event" for f in socket.sent)
        service.access = WsAccess(write=True, trace=True)
        await socket.push("trace.subscribe", {}, request_id="trace2")
        await until(lambda: any(f["type"] == "trace.event" for f in socket.sent))
        trace = next(f for f in socket.sent if f["type"] == "trace.event")
        assert trace["data"]["event"]["seq"] == 0 and "cursor" not in trace
        service.access = WsAccess(write=True)
        service.facts.append(fact("user/message", seq=1, content="hidden"))
        await until(lambda: not connection.trace_enabled)
        assert not any(f["type"] == "trace.event" and
                       f["data"]["event"]["seq"] == 1 for f in socket.sent)
        service.visible = False
        await asyncio.wait_for(task, 2)
        assert socket.closed == 4404
    asyncio.run(scenario())


def test_output_acl_is_checked_at_send_time_and_errors_are_sanitized():
    """排队之后撤权限仍安全占位，内部异常不回显数据库内容。"""
    async def scenario():
        """交互与故障均经接收者隔离出口。"""
        service = FakeService()
        socket, connection, task = await connect(service)
        connection.enqueue(frame(
            "approval.requested", {"interaction_id": "i", "nonce": "n"},
            session_id="s", cursor=1,
        ))
        await until(lambda: any(f["type"] == "approval.requested" for f in socket.sent))
        card = next(f for f in socket.sent if f["type"] == "approval.requested")
        assert card["data"] == {"restricted": True} and card["cursor"] == 1
        service.fail_execute = True
        await socket.push("turn.submit", {"client_message_id": "m", "content": "x"})
        await until(lambda: any(f["type"] == "command.rejected" for f in socket.sent))
        assert "private-secret" not in json.dumps(socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_command_rejection_exposes_safe_actionable_reason():
    """并发拒绝应让浏览器可重试，不能退回模糊的权限/输入提示。"""
    async def scenario():
        """先占用回合，再验证第二次提交得到固定安全说明。"""
        service = FakeService()
        socket, _, task = await connect(service)
        await socket.push(
            "turn.submit", {"client_message_id": "first", "content": "x"}, request_id="first"
        )
        await until(lambda: service.effects == 1)
        await socket.push(
            "turn.submit", {"client_message_id": "second", "content": "y"}, request_id="second"
        )
        await until(lambda: any(f["type"] == "command.rejected" for f in socket.sent))
        rejected = next(f for f in socket.sent if f["type"] == "command.rejected")
        assert rejected["data"] == {
            "code": "CONCURRENCY",
            "message": "上一轮仍在收尾或会话正被占用，请稍后重试",
        }
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_interaction_validation_rejection_projects_specific_reason():
    """交互答案校验失败投影具体原因（题号/题 id），不再回落通用模型提示。"""
    async def scenario():
        """真实校验函数抛出的消息直接驱动拒绝出口，白名单外仍回落通用文案。"""
        socket, connection, task = await connect(FakeService())
        questions = [{
            "id": "case_type", "question": "?",
            "options": [{"label": "A"}], "type": "radio", "required": True,
        }]
        cases = []
        for raw in ([{"id": "case_type", "selected": ["非法值"]}], []):
            try:
                validate_answers(questions, raw)
            except AppError as error:
                cases.append(error)
        cases.append(AppError(ErrorCode.VALIDATION, "交互身份不匹配"))
        cases.append(AppError(ErrorCode.VALIDATION, "内部未登记原因"))
        for error in cases:
            connection.reject(error)
        await until(
            lambda: len([f for f in socket.sent if f["type"] == "command.rejected"]) >= len(cases)
        )
        messages = [
            f["data"]["message"] for f in socket.sent if f["type"] == "command.rejected"
        ]
        assert messages == [
            "问题 case_type 的选项不在给定范围内：非法值",
            "answers 不能为空",
            "交互身份不匹配",
            "模型、思考档位或历史状态不兼容；请重新选择或新建会话",
        ]
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_backpressure_drops_transient_then_closes_persistent_overflow():
    """有界队列先丢瞬态；仍超限则断连，让持久事件从数据库回放。"""
    async def scenario():
        """直接验证同步发布不等待网络。"""
        connection = WsV2Connection(FakeSocket(), FakeService(), "server-actor", queue_size=2)
        connection.enqueue(frame("assistant.text.delta", {"text": "a"}, session_id="s"))
        connection.enqueue(frame("assistant.text.delta", {"text": "b"}, session_id="s"))
        connection.enqueue(frame("turn.start", {}, session_id="s", cursor=1))
        assert connection.queue.qsize() == 1 and not connection.slow.is_set()
        connection.enqueue(frame("turn.end", {"reason": "completed"}, session_id="s", cursor=2))
        connection.enqueue(frame("step.end", {}, session_id="s", cursor=3))
        assert connection.slow.is_set() and connection.queue.qsize() == 2
    asyncio.run(scenario())


def test_send_timeout_cancels_controller_and_releases_subscription():
    """慢连接即使阻塞发送也必须触发控制者取消和资源回收。"""
    async def scenario():
        """握手后阻塞真实发送出口。"""
        service = FakeService()
        socket, connection, task = await connect(service, send_timeout=0.02)
        service.owner = connection.connection_id

        async def blocked(_):
            """模拟永不完成的网络发送。"""
            await asyncio.Event().wait()

        socket.send_json = blocked
        connection.control("pong", {})
        await asyncio.wait_for(task, 2)
        assert socket.closed == 4408 and service.cancelled == 1
        assert not service.attachments
    asyncio.run(scenario())


def test_stream_frames_reuse_short_lived_acl_and_revocation_applies_after_ttl():
    """流式增量帧不再逐帧查库授权；撤权在 access_ttl 内对后续帧生效。"""
    async def scenario():
        """短 TTL 内多帧只授权一次；TTL 过后看到撤权结果。"""
        service = FakeService()
        service.access = WsAccess(write=True, reasoning=True)
        calls = []
        original = service.authorize

        async def counting(actor_id, session_id, *, auth_version=None):
            """记录每次真实授权查询的会话。"""
            calls.append(session_id)
            return await original(actor_id, session_id, auth_version=auth_version)

        service.authorize = counting
        socket, connection, task = await connect(service, access_ttl=60)
        calls.clear()
        for index in range(20):
            connection.enqueue(frame(
                "assistant.reasoning.delta", {"text": f"r{index}", "chunk_index": index},
                session_id="s",
            ))
        await until(lambda: sum(f["type"] == "assistant.reasoning.delta" for f in socket.sent) == 20)
        # 20 帧推理增量 + 后台轮询共用缓存：TTL 内不会再逐帧查库。
        assert len(calls) <= 1

        # 撤掉 reasoning 权限：TTL 过期后的下一帧必须按新权限裁剪。
        service.access = WsAccess(write=True)
        connection.access_ttl = 0
        connection.enqueue(frame(
            "assistant.reasoning.delta", {"text": "hidden", "chunk_index": 99},
            session_id="s",
        ))
        connection.enqueue(frame(
            "assistant.text.delta", {"text": "visible", "chunk_index": 100}, session_id="s",
        ))
        await until(lambda: any(f["type"] == "assistant.text.delta" for f in socket.sent))
        assert not any(f["type"] == "assistant.reasoning.delta" and f["data"].get("text") == "hidden"
                       for f in socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_restricted_frames_recheck_acl_even_inside_short_lived_cache():
    """受限交互帧不复用 1 秒发送缓存：撤掉交互权限后立即输出占位而非 nonce。"""
    async def scenario():
        """先让缓存固定为可交互，再追加属主的审批卡帧。"""
        service = FakeService()
        service.access = WsAccess(write=True, interactions=True)
        socket, connection, task = await connect(service, access_ttl=60)
        assert (await connection.access_for_send("s")).interactions is True
        service.access = WsAccess(write=True)
        connection.enqueue(frame(
            "approval.requested",
            {"interaction_id": "i", "nonce": "owner-secret-nonce", "name": "bash"},
            session_id="s", cursor=1,
        ))
        await until(lambda: any(f["type"] == "approval.requested" for f in socket.sent))
        card = next(f for f in socket.sent if f["type"] == "approval.requested")
        assert card["data"] == {"restricted": True} and card["cursor"] == 1
        assert "owner-secret-nonce" not in json.dumps(socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_restricted_frames_recheck_acl_when_cache_is_stale_restricted():
    """缓存仍为受限但权限已恢复时，属主仍能收到完整交互卡字段。"""
    async def scenario():
        """先缓存无交互权限，再授予属主并追加问题卡。"""
        service = FakeService()
        service.access = WsAccess(write=True)
        socket, connection, task = await connect(service, access_ttl=60)
        assert (await connection.access_for_send("s")).interactions is False
        service.access = WsAccess(write=True, interactions=True)
        connection.enqueue(frame(
            "question.requested",
            {
                "interaction_id": "q",
                "nonce": "owner-question-nonce",
                "questions": [{"id": "q1", "question": "继续吗？"}],
                "expires_at": 9999999999,
            },
            session_id="s", cursor=1,
        ))
        await until(lambda: any(f["type"] == "question.requested" for f in socket.sent))
        card = next(f for f in socket.sent if f["type"] == "question.requested")
        assert card["data"]["nonce"] == "owner-question-nonce"
        assert card["data"]["questions"] == [{"id": "q1", "question": "继续吗？"}]
        assert "restricted" not in card["data"]
        await disconnect(socket, task)
    asyncio.run(scenario())


def test_resync_snapshot_rechecks_acl_before_embedding_pending_card():
    """重同步控制帧内嵌待处理卡时同样实时复核授权，不依赖旧的 1 秒缓存。"""
    async def scenario():
        """缓存可交互后撤权，再注入带 nonce 的重同步快照。"""
        service = FakeService()
        service.access = WsAccess(write=True, interactions=True)
        socket, connection, task = await connect(service, access_ttl=60)
        assert (await connection.access_for_send("s")).interactions is True
        service.access = WsAccess(write=True)
        connection.control("resync.required", {
            "cursor": 3,
            "snapshot": {"pending_confirm": {"nonce": "pending-secret", "interaction_id": "i"}},
        })
        await until(lambda: any(f["type"] == "resync.required" for f in socket.sent))
        card = next(f for f in socket.sent if f["type"] == "resync.required")
        assert card["data"]["snapshot"]["pending_confirm"] == {"restricted": True}
        assert "pending-secret" not in json.dumps(socket.sent)
        await disconnect(socket, task)
    asyncio.run(scenario())
