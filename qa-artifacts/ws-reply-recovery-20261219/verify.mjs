import fs from "node:fs/promises";
import crypto from "node:crypto";

const base = "http://47.119.132.83";
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-ws-verify-token.json", "utf8"),
);
const cookie = `aieval_session=${creds.token}`;
const clientId = crypto.randomUUID();
const evidence = {
  started_at: new Date().toISOString(),
  normal_reply: {},
  recovery: {},
  cleanup: {},
};

/** 通过 REST 发送带管理员短时会话 Cookie 的请求。 */
async function request(method, path, body = undefined) {
  const headers = { Cookie: cookie, Accept: "application/json" };
  const init = { method, headers, signal: AbortSignal.timeout(15000) };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await fetch(`${base}${path}`, init);
  const text = await response.text();
  let json = null;
  try {
    json = JSON.parse(text);
  } catch {
    json = null;
  }
  return { status: response.status, json, text };
}

async function ticket() {
  const response = await request("POST", "/api/auth/ws-ticket");
  if (response.status !== 200 || !response.json?.ticket) {
    throw new Error(`领取短票失败 HTTP ${response.status}`);
  }
  return response.json.ticket;
}

/** 仅保留排障需要的事件摘要，不把凭据、提示词内部字段或完整原始帧落盘。 */
function summarize(frame) {
  const data = frame.data && typeof frame.data === "object" ? frame.data : {};
  const summary = {
    type: frame.type,
    durability: frame.durability ?? null,
    cursor: Number.isInteger(frame.cursor) ? frame.cursor : null,
    correlation: frame.correlation ?? null,
  };
  if (frame.type === "user.message") summary.content = data.content ?? null;
  if (frame.type === "assistant.message") {
    summary.content = typeof data.content === "string" ? data.content : null;
    summary.text = typeof data.text === "string" ? data.text : null;
    summary.text_parts = Array.isArray(data.text_parts) ? data.text_parts : null;
    summary.usage = data.usage ?? null;
    summary.latency_ms = data.latency_ms ?? null;
    summary.finish_reason = data.finish_reason ?? null;
    summary.interrupted = data.interrupted ?? null;
  }
  if (frame.type === "assistant.end") {
    summary.outcome = data.outcome ?? null;
    summary.error_code = data.error_code ?? null;
    summary.error_message = data.error_message ?? null;
    summary.latency_ms = data.latency_ms ?? null;
  }
  if (frame.type === "turn.end") summary.reason = data.reason ?? null;
  if (frame.type === "command.rejected") {
    summary.code = data.code ?? null;
    summary.message = data.message ?? null;
  }
  return summary;
}

function frameText(frame) {
  const data = frame.data && typeof frame.data === "object" ? frame.data : {};
  if (typeof data.content === "string" && data.content.trim()) return data.content;
  if (typeof data.text === "string" && data.text.trim()) return data.text;
  if (Array.isArray(data.text_parts)) {
    return data.text_parts.map((part) => String(part?.text ?? "")).join("");
  }
  return "";
}

/**
 * 建立 v2 连接并自动完成 hello/capabilities -> subscribe -> replay.completed。
 * afterCursor 为 0 会回放全部持久事实，用来验证恢复内容与原始回复一致。
 */
async function connectV2(sessionId, afterCursor = 0, expectTurn = false) {
  const wsTicket = await ticket();
  const ws = new WebSocket(
    `ws://47.119.132.83/ws/agent/v2?ticket=${encodeURIComponent(wsTicket)}`,
  );
  const frames = [];
  let replayResolve;
  let replayReject;
  let terminalResolve;
  let rejected = null;
  let terminalTimer = null;
  const replayDone = new Promise((resolve, reject) => {
    replayResolve = resolve;
    replayReject = reject;
  });
  const terminal = new Promise((resolve, reject) => {
    if (!expectTurn) {
      resolve(null);
      return;
    }
    terminalResolve = resolve;
    terminalTimer = setTimeout(() => reject(new Error("等待 turn.end 超时")), 180000);
  });
  const opened = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("WebSocket 打开超时")), 15000);
    ws.addEventListener("open", () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
    ws.addEventListener("error", () => reject(new Error("WebSocket 打开失败")), { once: true });
  });
  ws.addEventListener("message", (event) => {
    let frame;
    try {
      frame = JSON.parse(String(event.data));
    } catch {
      replayReject(new Error("收到非 JSON WebSocket 帧"));
      return;
    }
    frames.push(frame);
    if (frame.type === "capabilities") {
      ws.send(JSON.stringify({
        protocol_version: 2,
        type: "subscribe",
        session_id: sessionId,
        request_id: crypto.randomUUID(),
        data: { after_cursor: afterCursor, client_id: clientId },
      }));
    }
    if (frame.type === "replay.completed") replayResolve(frame);
    if (frame.type === "command.rejected") {
      rejected = frame;
      clearTimeout(terminalTimer);
      replayReject(new Error(`命令被拒绝：${frame.data?.code || "UNKNOWN"}`));
      terminalReject?.(new Error(`命令被拒绝：${frame.data?.code || "UNKNOWN"}`));
    }
    if (frame.type === "turn.end") {
      clearTimeout(terminalTimer);
      terminalResolve?.(frame);
    }
  });
  ws.addEventListener("close", (event) => {
    if (!frames.some((frame) => frame.type === "replay.completed")) {
      replayReject(new Error(`握手后提前关闭 ${event.code}`));
    }
    if (expectTurn && !frames.some((frame) => frame.type === "turn.end")) {
      clearTimeout(terminalTimer);
      terminalReject?.(new Error(`回合未结束连接关闭 ${event.code}`));
    }
  });
  let terminalReject = null;
  await opened;
  await replayDone;
  return { ws, frames, terminal, rejected: () => rejected };
}

async function closeSocket(ws) {
  if (ws.readyState === WebSocket.CLOSED) return;
  await new Promise((resolve) => {
    const timer = setTimeout(resolve, 5000);
    ws.addEventListener("close", () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
    try {
      ws.close(1000, "verify-complete");
    } catch {
      clearTimeout(timer);
      resolve();
    }
  });
}

let sessionId = null;
try {
  const created = await request("POST", "/api/sessions", {
    title: `QA AI回复与恢复-${new Date().toISOString().slice(0, 19)}`,
    visibility: "private",
  });
  if (created.status !== 201 || !created.json?.id) {
    throw new Error(`创建会话失败 HTTP ${created.status}`);
  }
  sessionId = created.json.id;

  // 1. 正常发送一轮，收集完整流式事件直到 turn.end。
  const live = await connectV2(sessionId, 0, true);
  const prompt = "请只回复这六个字，不要添加标点或解释：正常回复通过";
  const clientMessageId = crypto.randomUUID();
  live.ws.send(JSON.stringify({
    protocol_version: 2,
    type: "turn.submit",
    session_id: sessionId,
    request_id: crypto.randomUUID(),
    data: {
      content: prompt,
      client_message_id: clientMessageId,
      attachment_refs: [],
    },
  }));
  const liveTerminal = await live.terminal;
  const liveSummaries = live.frames.map(summarize);
  const liveAssistantMessages = live.frames.filter((frame) => frame.type === "assistant.message");
  const liveTexts = liveAssistantMessages.map(frameText).filter(Boolean);
  const liveFinalText = liveTexts.at(-1) || "";
  const liveDeltaCount = live.frames.filter((frame) => frame.type === "assistant.text.delta").length;
  const liveReasoningDeltaCount = live.frames.filter((frame) => frame.type === "assistant.reasoning.delta").length;
  const liveMaxCursor = Math.max(
    0,
    ...live.frames.map((frame) => Number.isInteger(frame.cursor) ? frame.cursor : 0),
  );
  await closeSocket(live.ws);

  evidence.normal_reply = {
    prompt,
    command_rejected: live.rejected()?.data ?? null,
    terminal: summarize(liveTerminal),
    frame_types: liveSummaries.map((item) => item.type),
    cursor_max: liveMaxCursor,
    text_delta_count: liveDeltaCount,
    reasoning_delta_count: liveReasoningDeltaCount,
    assistant_message_count: liveAssistantMessages.length,
    final_text: liveFinalText,
    expected_text_matches: liveFinalText.includes("正常回复通过"),
    assistant_end: liveSummaries.filter((item) => item.type === "assistant.end"),
    frames: liveSummaries,
  };

  // 2. 新连接从 0 游标重放；恢复结果必须包含同一条持久 assistant.message。
  const replay = await connectV2(sessionId, 0);
  const replaySummaries = replay.frames.map(summarize);
  const replayAssistant = replay.frames.filter((frame) => frame.type === "assistant.message");
  const replayTexts = replayAssistant.map(frameText).filter(Boolean);
  const replayFinalText = replayTexts.at(-1) || "";
  const replayMaxCursor = Math.max(
    0,
    ...replay.frames.map((frame) => Number.isInteger(frame.cursor) ? frame.cursor : 0),
  );
  await closeSocket(replay.ws);

  const history = await request("GET", `/api/sessions/${sessionId}/messages`);
  const historyContainsReply = history.text.includes("正常回复通过");
  evidence.recovery = {
    replay_after_cursor: 0,
    frame_types: replaySummaries.map((item) => item.type),
    cursor_max: replayMaxCursor,
    includes_transient_delta: replay.frames.some((frame) =>
      ["assistant.text.delta", "assistant.reasoning.delta"].includes(frame.type),
    ),
    assistant_message_count: replayAssistant.length,
    final_text: replayFinalText,
    matches_live_final_text: liveFinalText !== "" && liveFinalText === replayFinalText,
    expected_text_matches: replayFinalText.includes("正常回复通过"),
    cursor_matches_live: replayMaxCursor === liveMaxCursor,
    history_http_status: history.status,
    history_contains_reply: historyContainsReply,
    frames: replaySummaries,
  };
} catch (error) {
  evidence.error = String(error?.stack || error).slice(0, 3000);
} finally {
  if (sessionId) {
    const deleted = await request("DELETE", `/api/sessions/${sessionId}`).catch((error) => ({
      status: "ERR",
      text: String(error),
    }));
    evidence.cleanup = { session_id: sessionId, delete_status: deleted.status };
  }
}

evidence.finished_at = new Date().toISOString();
await fs.writeFile(
  "D:/code/ai-eval-platform-live-qa-fixes/qa-artifacts/ws-reply-recovery-20261219/evidence.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  normal_reply: {
    terminal: evidence.normal_reply.terminal,
    frame_types: evidence.normal_reply.frame_types,
    final_text: evidence.normal_reply.final_text,
    expected_text_matches: evidence.normal_reply.expected_text_matches,
    text_delta_count: evidence.normal_reply.text_delta_count,
  },
  recovery: {
    frame_types: evidence.recovery.frame_types,
    final_text: evidence.recovery.final_text,
    matches_live_final_text: evidence.recovery.matches_live_final_text,
    cursor_matches_live: evidence.recovery.cursor_matches_live,
    includes_transient_delta: evidence.recovery.includes_transient_delta,
    history_http_status: evidence.recovery.history_http_status,
    history_contains_reply: evidence.recovery.history_contains_reply,
  },
  error: evidence.error ?? null,
  cleanup: evidence.cleanup,
}, null, 2));
