"""AgentLoop v2 WebSocket 抓包、契约断言与在线场景。

本模块只使用公开协议：短票、``/ws/agent/v2``、``subscribe``、
``turn.submit`` 与 ``turn.cancel``。抓包默认脱敏，不保存 Cookie、短票、
完整用户提示词或内部思考正文；公开助手回复保留用于恢复一致性断言。
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse

import httpx
import websockets

from .errors import ProbeError
from .expect import ProbeAssertion
from .redact import redact

TRANSIENT_TYPES = frozenset(
    {"assistant.text.delta", "assistant.reasoning.delta", "trace.chunk", "pong"}
)


@dataclass(slots=True)
class V2TraceFrame:
    """一帧 v2 消息：type 取代 legacy event，cursor 表示持久事件号。"""

    dir: str
    t_ms: int
    type: str
    durability: str
    cursor: int | None
    request_id: str | None
    raw: dict[str, Any]

    @property
    def persistent(self) -> bool:
        """仅持久事实参与游标单调和恢复一致性检查。"""
        return self.durability == "persistent"

    @property
    def data(self) -> dict[str, Any]:
        """安全读取 data，畸形值按空对象处理。"""
        value = self.raw.get("data")
        return value if isinstance(value, dict) else {}


class V2Trace:
    """双向 v2 帧录制器；落盘前统一脱敏。"""

    def __init__(self) -> None:
        """记录相对开始时间，便于比较首 token 与完整回合耗时。"""
        self.started_at = time.monotonic()
        self.frames: list[V2TraceFrame] = []

    def _t_ms(self) -> int:
        """返回相对录制开始的毫秒数。"""
        return int((time.monotonic() - self.started_at) * 1000)

    def record_up(self, message: dict[str, Any]) -> V2TraceFrame:
        """记录客户端上行命令。"""
        event_type = str(message.get("type") or "")
        frame = V2TraceFrame(
            dir="up",
            t_ms=self._t_ms(),
            type=event_type,
            durability="control",
            cursor=None,
            request_id=str(message.get("request_id") or "") or None,
            raw=_redact_v2(message),
        )
        self.frames.append(frame)
        return frame

    def record_down(self, message: dict[str, Any]) -> V2TraceFrame:
        """记录服务端下行帧，保留协议声明的 durability 与 cursor。"""
        event_type = str(message.get("type") or "")
        durability = str(message.get("durability") or "control")
        raw_cursor = message.get("cursor")
        cursor = raw_cursor if isinstance(raw_cursor, int) and not isinstance(raw_cursor, bool) else None
        frame = V2TraceFrame(
            dir="down",
            t_ms=self._t_ms(),
            type=event_type,
            durability=durability,
            cursor=cursor,
            request_id=str(message.get("request_id") or "") or None,
            raw=_redact_v2(message),
        )
        self.frames.append(frame)
        return frame

    def downlink(self) -> list[V2TraceFrame]:
        """返回全部下行帧。"""
        return [frame for frame in self.frames if frame.dir == "down"]

    def write_jsonl(self, path: Path) -> None:
        """把脱敏后的逐帧时间线写入 JSONL 证据文件。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for frame in self.frames:
                handle.write(json.dumps(asdict(frame), ensure_ascii=False) + "\n")


def _redact_v2(message: dict[str, Any]) -> dict[str, Any]:
    """脱敏 v2 帧中的提示词和内部思考，同时保留公开助手回复。"""
    cleaned = redact(dict(message))
    _redact_v2_nested(cleaned)
    return cleaned


def _redact_v2_nested(value: Any) -> None:
    """递归处理重同步快照中的嵌套事件，避免绕过顶层帧类型。"""
    if isinstance(value, list):
        for item in value:
            _redact_v2_nested(item)
        return
    if not isinstance(value, dict):
        return
    event_type = str(value.get("type") or "")
    data = value.get("data")
    if isinstance(data, dict):
        if event_type == "turn.submit" and "content" in data:
            data["content"] = "<redacted>"
        if event_type == "user.message" and "content" in data:
            data["content"] = "<redacted>"
        if event_type == "assistant.reasoning.delta":
            for key in ("delta", "text", "content"):
                if key in data:
                    data[key] = "<redacted>"
    if "reasoning_preview" in value:
        value["reasoning_preview"] = "<redacted>"
    for item in value.values():
        _redact_v2_nested(item)


def frame_type(frame: V2TraceFrame) -> str:
    """读取帧类型，统一断言代码中的取值。"""
    return frame.type


def assistant_text(frame: V2TraceFrame) -> str:
    """从 assistant.message 的 content/text/text_parts 提取公开正文。"""
    data = frame.data
    content = data.get("content")
    if isinstance(content, str) and content.strip():
        return content
    text = data.get("text")
    if isinstance(text, str) and text.strip():
        return text
    parts = data.get("text_parts")
    if isinstance(parts, list):
        return "".join(str(item.get("text") or "") for item in parts if isinstance(item, dict))
    return ""


def final_assistant_text(frames: list[V2TraceFrame]) -> str:
    """返回最后一个非空 assistant.message 正文。"""
    texts = [
        assistant_text(frame)
        for frame in frames
        if frame.type == "assistant.message"
    ]
    texts = [text for text in texts if text]
    return texts[-1] if texts else ""


def _persistent(frames: list[V2TraceFrame]) -> list[V2TraceFrame]:
    """只返回持久事件，用于顺序与游标检查。"""
    return [frame for frame in frames if frame.persistent]


def assert_handshake(frames: list[V2TraceFrame]) -> None:
    """验证 hello → capabilities → subscribed → replay.completed 握手顺序。"""
    types = [frame.type for frame in frames]
    required = ("hello", "capabilities", "subscribed", "replay.completed")
    positions = [types.index(name) if name in types else -1 for name in required]
    if any(position < 0 for position in positions):
        raise ProbeAssertion(f"v2 握手缺少帧：{dict(zip(required, positions))}")
    if positions != sorted(positions):
        raise ProbeAssertion(f"v2 握手顺序错误：{types}")


def assert_cursor_monotonic(frames: list[V2TraceFrame]) -> None:
    """持久帧 cursor 必须从 1 开始严格递增；瞬态和控制帧不占号。"""
    last = 0
    for frame in _persistent(frames):
        if frame.cursor is None:
            raise ProbeAssertion(f"持久帧缺少 cursor：{frame.type}")
        if frame.cursor <= last:
            raise ProbeAssertion(f"cursor 未严格递增：{frame.cursor} <= {last}")
        last = frame.cursor


def assert_turn_contract(
    frames: list[V2TraceFrame],
    *,
    expected_text: str | None = None,
    terminal_reason: str = "completed",
) -> None:
    """断言回合持久终态与单调游标；完成回合还须有真实助手正文。"""
    turn = [frame for frame in frames if frame.persistent]
    types = [frame.type for frame in turn]
    required_types = ["turn.start", "user.message", "turn.end"]
    if terminal_reason == "completed":
        required_types.extend(("assistant.start", "assistant.message", "assistant.end"))
    for required in required_types:
        if required not in types:
            raise ProbeAssertion(f"回合缺少事件 {required}，实际 {types}")
    if terminal_reason == "completed":
        text = final_assistant_text(turn)
        if not text:
            raise ProbeAssertion("回合没有可恢复的持久 assistant.message 正文")
    else:
        text = final_assistant_text(turn)
    terminal = next(frame for frame in reversed(turn) if frame.type == "turn.end")
    reason = terminal.data.get("reason")
    if reason != terminal_reason:
        raise ProbeAssertion(f"turn.end.reason 期望 {terminal_reason}，实际 {reason!r}")
    if expected_text and expected_text not in text:
        raise ProbeAssertion(f"最终回复未包含期望文本「{expected_text}」：{text[:120]}")
    assert_cursor_monotonic(turn)


def assert_no_replayed_transient(frames: list[V2TraceFrame]) -> None:
    """恢复历史不得把 delta、trace.chunk 或 pong 当持久事实重放。"""
    bad = [frame.type for frame in frames if frame.type in TRANSIENT_TYPES]
    if bad:
        raise ProbeAssertion(f"恢复回放包含瞬态帧：{bad}")


def _recovery_signature(frames: list[V2TraceFrame]) -> list[tuple[int | None, str, str, str]]:
    """生成完整持久事件签名，覆盖游标、类型、关联身份与公开载荷。"""
    return [
        (
            frame.cursor,
            frame.type,
            json.dumps(
                frame.raw.get("correlation") or {},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            json.dumps(
                frame.data,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        )
        for frame in frames
    ]


def assert_recovery_matches(
    live_frames: list[V2TraceFrame],
    replay_frames: list[V2TraceFrame],
    *,
    terminal_reason: str = "completed",
) -> None:
    """恢复结果必须与实时结果拥有相同正文、完整持久事件序列和终态。"""
    live = _persistent(live_frames)
    replay = _persistent(replay_frames)
    assert_no_replayed_transient(replay_frames)
    assert_cursor_monotonic(live)
    assert_cursor_monotonic(replay)
    live_text = final_assistant_text(live)
    replay_text = final_assistant_text(replay)
    if terminal_reason == "completed" and not live_text:
        raise ProbeAssertion("恢复检查缺少实时 assistant.message 正文")
    if live_text != replay_text:
        raise ProbeAssertion("恢复后的 assistant.message 正文与实时回复不一致")
    live_cursor = max((frame.cursor or 0 for frame in live), default=0)
    replay_cursor = max((frame.cursor or 0 for frame in replay), default=0)
    if live_cursor != replay_cursor:
        raise ProbeAssertion(f"恢复游标不一致：live={live_cursor} replay={replay_cursor}")
    live_terminal = next((frame for frame in reversed(live) if frame.type == "turn.end"), None)
    replay_terminal = next((frame for frame in reversed(replay) if frame.type == "turn.end"), None)
    if live_terminal is None or replay_terminal is None:
        raise ProbeAssertion("实时或恢复记录缺少 turn.end")
    if live_terminal.data.get("reason") != terminal_reason or replay_terminal.data.get("reason") != terminal_reason:
        raise ProbeAssertion(
            f"终态不一致 live={live_terminal.data.get('reason')!r} "
            f"replay={replay_terminal.data.get('reason')!r}"
        )
    live_signature = _recovery_signature(live)
    replay_signature = _recovery_signature(replay)
    if live_signature != replay_signature:
        for index, (left, right) in enumerate(zip(live_signature, replay_signature), start=1):
            if left != right:
                raise ProbeAssertion(
                    "恢复持久事件序列不一致："
                    f"第 {index} 项 live={left[1]}#{left[0]} replay={right[1]}#{right[0]}"
                )
        raise ProbeAssertion(
            f"恢复持久事件数量不一致：live={len(live_signature)} replay={len(replay_signature)}"
        )


def assert_cancelled_recovery(
    live_frames: list[V2TraceFrame],
    replay_frames: list[V2TraceFrame],
) -> None:
    """显式取消的原连接与恢复连接都必须以 cancelled 收尾。"""
    assert_recovery_matches(live_frames, replay_frames, terminal_reason="cancelled")


def _frame(
    kind: str,
    *,
    cursor: int | None = None,
    durability: str = "persistent",
    data: dict[str, Any] | None = None,
    correlation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造最小协议帧，供 scripted 模式与单测复用。"""
    return {
        "protocol_version": 2,
        "type": kind,
        "durability": durability,
        **({"cursor": cursor} if cursor is not None else {}),
        "session_id": "s-scripted",
        "ts": "2026-12-19T00:00:00Z",
        "correlation": correlation or {},
        "data": data or {},
    }


def _scripted_turn(
    *,
    turn_id: str,
    content: str,
    reply: str,
    start_cursor: int,
    reason: str = "completed",
) -> list[dict[str, Any]]:
    """生成一段正常或取消回合的持久事实序列。"""
    correlation = {"turn": 1, "turn_id": turn_id, "step": 1, "attempt_id": "a"}
    frames = [
        _frame("turn.start", cursor=start_cursor, data={}, correlation=correlation),
        _frame(
            "user.message",
            cursor=start_cursor + 1,
            data={"content": content, "client_message_id": f"m-{start_cursor}"},
            correlation=correlation,
        ),
        _frame("assistant.start", cursor=start_cursor + 2, data={}, correlation=correlation),
        _frame(
            "assistant.message",
            cursor=start_cursor + 3,
            data={"content": reply, "finish_reason": reason},
            correlation=correlation,
        ),
        _frame(
            "assistant.end",
            cursor=start_cursor + 4,
            data={"outcome": "interrupted" if reason != "completed" else "committed"},
            correlation=correlation,
        ),
        _frame(
            "turn.end",
            cursor=start_cursor + 5,
            data={"reason": reason},
            correlation={"turn": 1, "turn_id": turn_id},
        ),
    ]
    return frames


def run_scripted_v2() -> dict[str, Any]:
    """不访问网络地验证心跳握手之外的正常、恢复、多轮与取消断言。"""
    trace = V2Trace()
    for item in (
        _frame("hello", durability="control"),
        _frame("capabilities", durability="control", data={"stream_schema_version": "agent-loop-stream.v2.3"}),
        _frame("subscribed", durability="control", data={"cursor": 0}),
    ):
        trace.record_down(item)
    live_raw = _scripted_turn(
        turn_id="s:1",
        content="请记住暗号蓝鲸七号",
        reply="记住了",
        start_cursor=1,
    )
    for item in live_raw:
        trace.record_down(item)
    trace.record_down(_frame("replay.completed", durability="control", data={"cursor": trace.frames[-1].cursor}))
    assert_handshake(trace.frames)
    assert_turn_contract(trace.downlink())
    replay = V2Trace()
    for item in (
        _frame("hello", durability="control"),
        _frame("capabilities", durability="control"),
        _frame("subscribed", durability="control"),
    ):
        replay.record_down(item)
    for item in live_raw:
        replay.record_down(item)
    replay.record_down(_frame("replay.completed", durability="control", data={"cursor": 6}))
    assert_recovery_matches(trace.downlink(), replay.downlink())

    second = _scripted_turn(
        turn_id="s:2",
        content="刚才的暗号是什么",
        reply="蓝鲸七号",
        start_cursor=7,
    )
    second_trace = V2Trace()
    for item in second:
        second_trace.record_down(item)
    assert_turn_contract(second_trace.downlink(), expected_text="蓝鲸七号")

    cancelled_live = V2Trace()
    for item in _scripted_turn(
        turn_id="s:3",
        content="长回答",
        reply="已取消前的部分正文",
        start_cursor=1,
        reason="cancelled",
    ):
        cancelled_live.record_down(item)
    cancelled_replay = V2Trace()
    for item in cancelled_live.downlink():
        cancelled_replay.record_down(item.raw)
    assert_cancelled_recovery(cancelled_live.downlink(), cancelled_replay.downlink())
    return {"handshake": "PASS", "normal": "PASS", "recovery": "PASS", "multi_turn": "PASS", "cancel": "PASS"}


def _ws_base(http_base: str) -> str:
    """把 HTTP(S) 基址转换为 WS(S) 基址。"""
    parsed = urlparse(http_base)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    return urlunparse((scheme, parsed.netloc, "", "", "", "")).rstrip("/")


class V2ProbeClient:
    """AgentLoop v2 在线抓包客户端；支持账号密码或已有短时访问令牌。"""

    def __init__(
        self,
        base_url: str,
        *,
        username: str = "admin",
        password: str = "admin123",
        token: str = "",
        insecure: bool = False,
    ) -> None:
        """仅保存内存凭据，不把 Cookie 或短票写入 trace。"""
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.token = token
        self.insecure = insecure
        self.trace = V2Trace()
        self._http: httpx.AsyncClient | None = None
        self._ws: Any = None
        self._client_id = uuid.uuid4().hex
        self.session_id: str | None = None
        self.frames: list[V2TraceFrame] = []

    def _ssl_context(self) -> ssl.SSLContext | bool:
        """自签 HTTPS live 环境按参数关闭证书校验。"""
        if not self.insecure:
            return True
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context

    async def login(self) -> None:
        """登录或装载调用方短期令牌，并创建 HTTP 会话。"""
        headers = {"Cookie": f"aieval_session={self.token}"} if self.token else {}
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            headers=headers,
            timeout=30,
            verify=self._ssl_context(),
        )
        if self.token:
            return
        response = await self._http.post(
            "/api/auth/login",
            json={"username": self.username, "password": self.password},
        )
        if response.status_code >= 400:
            raise ProbeError(f"登录失败 HTTP {response.status_code}")

    async def create_session(self, title: str = "agentloop-v2-probe") -> str:
        """创建隔离会话；调用方负责 finally 删除。"""
        if self._http is None:
            await self.login()
        assert self._http is not None
        response = await self._http.post(
            "/api/sessions",
            json={"title": title, "visibility": "private"},
        )
        if response.status_code >= 400 or not response.json().get("id"):
            raise ProbeError(f"创建会话失败 HTTP {response.status_code}")
        self.session_id = str(response.json()["id"])
        return self.session_id

    async def delete_session(self, session_id: str | None = None) -> int:
        """清理本次探针会话并返回 HTTP 状态。"""
        if self._http is None:
            return 0
        target = session_id or self.session_id
        if not target:
            return 0
        response = await self._http.delete(f"/api/sessions/{target}")
        if target == self.session_id:
            self.session_id = None
        return response.status_code

    async def _ticket(self) -> str:
        """领取单次 WebSocket 短票。"""
        if self._http is None:
            await self.login()
        assert self._http is not None
        response = await self._http.post("/api/auth/ws-ticket")
        if response.status_code >= 400 or not response.json().get("ticket"):
            raise ProbeError(f"领取短票失败 HTTP {response.status_code}")
        return str(response.json()["ticket"])

    def _record_down(self, raw: dict[str, Any]) -> V2TraceFrame:
        """同时写入会话局部帧列表与全局 trace。"""
        frame = self.trace.record_down(raw)
        self.frames.append(frame)
        return frame

    async def _recv_until(self, kind: str, *, start: int = 0, timeout: float = 180) -> V2TraceFrame:
        """读取到指定下行类型；超时与提前关闭都作为协议失败。"""
        deadline = time.monotonic() + timeout
        while True:
            for frame in self.frames[start:]:
                if frame.type == kind:
                    return frame
            if self._ws is None:
                raise ProbeError(f"WebSocket 未连接，无法等待 {kind}")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProbeError(f"等待 {kind} 超时")
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=remaining)
            except TimeoutError as exc:
                raise ProbeError(f"等待 {kind} 超时") from exc
            message = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
            self._record_down(message)

    async def _send(self, message: dict[str, Any]) -> None:
        """记录并发送一条 v2 上行命令。"""
        if self._ws is None:
            raise ProbeError("WebSocket 未连接")
        self.trace.record_up(message)
        await self._ws.send(json.dumps(message, ensure_ascii=False))

    async def disconnect(self) -> None:
        """只断开当前 socket，保留 HTTP 登录态供恢复重连。"""
        websocket = self._ws
        self._ws = None
        if websocket is not None:
            try:
                await websocket.close()
                wait_closed = getattr(websocket, "wait_closed", None)
                if callable(wait_closed):
                    await asyncio.wait_for(wait_closed(), timeout=5)
            except Exception:
                pass

    async def connect(self, session_id: str, *, after_cursor: int = 0) -> list[V2TraceFrame]:
        """建立 v2 连接并完成 capabilities → subscribe → replay.completed。"""
        await self.disconnect()
        if self._http is None:
            await self.login()
        ws_ticket = await self._ticket()
        query = urlencode({"ticket": ws_ticket})
        url = f"{_ws_base(self.base_url)}/ws/agent/v2?{query}"
        self._ws = await websockets.connect(
            url,
            ssl=self._ssl_context() if url.startswith("wss") else None,
            open_timeout=15,
            close_timeout=5,
        )
        start = len(self.frames)
        await self._recv_until("capabilities", start=start, timeout=30)
        await self._send(
            {
                "protocol_version": 2,
                "type": "subscribe",
                "session_id": session_id,
                "request_id": str(uuid.uuid4()),
                "data": {"after_cursor": after_cursor, "client_id": self._client_id},
            }
        )
        await self._recv_until("replay.completed", start=start, timeout=30)
        return self.frames[start:]

    async def start_turn(self, content: str) -> int:
        """发送 turn.submit 并返回本轮起始帧索引。"""
        if not self.session_id:
            raise ProbeError("未创建会话")
        start = len(self.frames)
        await self._send(
            {
                "protocol_version": 2,
                "type": "turn.submit",
                "session_id": self.session_id,
                "request_id": str(uuid.uuid4()),
                "data": {
                    "content": content,
                    "client_message_id": str(uuid.uuid4()),
                    "attachment_refs": [],
                },
            }
        )
        return start

    async def wait_turn_end(self, start: int, timeout: float = 180) -> list[V2TraceFrame]:
        """等待本轮 turn.end 并返回本轮全部帧。"""
        terminal = await self._recv_until("turn.end", start=start, timeout=timeout)
        return self.frames[start : self.frames.index(terminal) + 1]

    async def complete_turn(self, content: str, timeout: float = 180) -> list[V2TraceFrame]:
        """提交一轮并等待终态。"""
        start = await self.start_turn(content)
        return await self.wait_turn_end(start, timeout)

    async def wait_for_type(
        self, kind: str, *, start: int = 0, timeout: float = 120
    ) -> V2TraceFrame:
        """等待任意下行类型，供断线/取消场景定位时机。"""
        return await self._recv_until(kind, start=start, timeout=timeout)

    async def cancel_turn(self, turn_id: str) -> None:
        """发送当前控制者持有的 turn.cancel。"""
        if not self.session_id:
            raise ProbeError("未创建会话")
        await self._send(
            {
                "protocol_version": 2,
                "type": "turn.cancel",
                "session_id": self.session_id,
                "request_id": str(uuid.uuid4()),
                "data": {"turn_id": turn_id},
            }
        )

    async def close(self) -> None:
        """关闭 socket 与 HTTP 客户端。"""
        await self.disconnect()
        if self._http is not None:
            await self._http.aclose()
            self._http = None


async def _with_session(client: V2ProbeClient, title: str, scenario: Any) -> dict[str, Any]:
    """为 live 场景创建隔离会话，并在 finally 中删除。"""
    await client.create_session(title)
    try:
        return await scenario()
    finally:
        if client.session_id:
            try:
                await client.delete_session()
            except Exception:
                pass


async def run_live_smoke(client: V2ProbeClient, prompt: str) -> dict[str, Any]:
    """正常短答 + 完整持久回放一致性。"""
    async def scenario() -> dict[str, Any]:
        """执行单轮并断开重放。"""
        assert client.session_id is not None
        await client.connect(client.session_id, after_cursor=0)
        live = await client.complete_turn(prompt)
        assert_turn_contract(live, expected_text="正常回复通过")
        live_text = final_assistant_text(live)
        await client.disconnect()
        replay = await client.connect(client.session_id, after_cursor=0)
        assert_recovery_matches(live, replay)
        return {"live_text": live_text, "replay_frames": [frame.type for frame in replay]}

    return await _with_session(client, "v2-probe-smoke", scenario)


async def run_live_multi_turn(client: V2ProbeClient) -> dict[str, Any]:
    """同会话两轮上下文，第二轮必须能回忆第一轮暗号。"""
    async def scenario() -> dict[str, Any]:
        """提交两条消息并比较恢复后的两轮终态。"""
        assert client.session_id is not None
        await client.connect(client.session_id, after_cursor=0)
        first = await client.complete_turn("请记住暗号“蓝鲸七号”。只回复：记住了。")
        assert_turn_contract(first)
        second = await client.complete_turn("刚才的暗号是什么？只回复暗号本身，不要解释。")
        assert_turn_contract(second, expected_text="蓝鲸七号")
        await client.disconnect()
        replay = await client.connect(client.session_id, after_cursor=0)
        reasons = [
            frame.data.get("reason")
            for frame in replay
            if frame.type == "turn.end"
        ]
        if reasons != ["completed", "completed"]:
            raise ProbeAssertion(f"多轮恢复终态异常：{reasons}")
        return {"second_reply": final_assistant_text(second), "replay_reasons": reasons}

    return await _with_session(client, "v2-probe-multi-turn", scenario)


async def run_live_interrupt_recovery(client: V2ProbeClient) -> dict[str, Any]:
    """收到首个正文增量后断线，重连后恢复完整或稳定中断终态。"""
    async def scenario() -> dict[str, Any]:
        """模拟客户端断线并等待恢复回放结束。"""
        assert client.session_id is not None
        await client.connect(client.session_id, after_cursor=0)
        start = await client.start_turn(
            "请用大约二百字说明软件测试的基本流程，分成三点，每点都要有标题。"
        )
        await client._recv_until("assistant.text.delta", start=start, timeout=60)
        await client.disconnect()
        await asyncio.sleep(0.8)
        replay = await client.connect(client.session_id, after_cursor=0)
        assert_no_replayed_transient(replay)
        if not any(frame.type == "turn.end" for frame in replay):
            await client.wait_for_type("turn.end", start=0, timeout=30)
        all_frames = list(client.frames)
        terminal = next(frame for frame in reversed(all_frames) if frame.type == "turn.end")
        if terminal.data.get("reason") not in {"completed", "cancelled", "error"}:
            raise ProbeAssertion(f"断线恢复终态非法：{terminal.data}")
        return {
            "reason": terminal.data.get("reason"),
            "final_text_length": len(final_assistant_text(all_frames)),
        }

    return await _with_session(client, "v2-probe-interrupt", scenario)


async def run_live_cancel_recovery(client: V2ProbeClient) -> dict[str, Any]:
    """流式期间取消，原连接与恢复连接的 cancelled 终态必须一致。"""
    async def scenario() -> dict[str, Any]:
        """启动长回答并在 turn.start 后立即取消。"""
        assert client.session_id is not None
        await client.connect(client.session_id, after_cursor=0)
        start = await client.start_turn(
            "请详细说明分布式系统中一致性、可用性和分区容错之间的关系，至少写三百字。"
        )
        turn_start = await client.wait_for_type("turn.start", start=start, timeout=30)
        turn_id = str(turn_start.raw.get("correlation", {}).get("turn_id") or "")
        if not turn_id:
            raise ProbeAssertion("turn.start 缺少 turn_id")
        await client.cancel_turn(turn_id)
        live = await client.wait_turn_end(start, timeout=60)
        assert_turn_contract(live, terminal_reason="cancelled")
        await client.disconnect()
        replay = await client.connect(client.session_id, after_cursor=0)
        assert_cancelled_recovery(live, replay)
        return {"terminal": "cancelled", "turn_id": turn_id}

    return await _with_session(client, "v2-probe-cancel", scenario)


async def run_live_v2_scenarios(
    client: V2ProbeClient,
    scenario: str = "all",
    *,
    prompt: str = "请只回复这六个字，不要添加标点或解释：正常回复通过",
) -> dict[str, Any]:
    """按 CLI 选择运行 v2 在线场景并返回汇总。"""
    runners = {
        "smoke": lambda: run_live_smoke(client, prompt),
        "multi-turn": lambda: run_live_multi_turn(client),
        "interrupt": lambda: run_live_interrupt_recovery(client),
        "cancel": lambda: run_live_cancel_recovery(client),
    }
    selected = list(runners) if scenario == "all" else [scenario]
    results: dict[str, Any] = {}
    for name in selected:
        results[name] = await runners[name]()
    return results
