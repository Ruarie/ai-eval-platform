import fs from "node:fs/promises";
import crypto from "node:crypto";

const base = "http://47.119.132.83";
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-ws-extended-token.json", "utf8"),
);
const cookie = `aieval_session=${creds.token}`;
const evidence = {
  started_at: new Date().toISOString(),
  multi_turn: {},
  interrupt_recovery: {},
  cancel_recovery: {},
  sessions: [],
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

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

async function createSession(label) {
  const response = await request("POST", "/api/sessions", {
    title: `QA ${label}-${new Date().toISOString().slice(11, 19)}`,
    visibility: "private",
  });
  if (response.status !== 201 || !response.json?.id) {
    throw new Error(`创建会话失败 HTTP ${response.status}`);
  }
  evidence.sessions.push(response.json.id);
  return response.json.id;
}

async function waitUntil(predicate, timeout = 60000, label = "条件") {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = predicate();
    if (value) return value;
    await sleep(50);
  }
  throw new Error(`等待${label}超时`);
}

function textFromFrame(frame) {
  const data = frame.data && typeof frame.data === "object" ? frame.data : {};
  if (typeof data.content === "string" && data.content.trim()) return data.content;
  if (typeof data.text === "string" && data.text.trim()) return data.text;
  if (Array.isArray(data.text_parts)) {
    return data.text_parts.map((part) => String(part?.text ?? "")).join("");
  }
  return "";
}

function summarize(frame) {
  const data = frame.data && typeof frame.data === "object" ? frame.data : {};
  const out = {
    type: frame.type,
    durability: frame.durability ?? null,
    cursor: Number.isInteger(frame.cursor) ? frame.cursor : null,
    correlation: frame.correlation ?? null,
  };
  if (frame.type === "user.message") out.content = data.content ?? null;
  if (frame.type === "assistant.message") {
    out.content = typeof data.content === "string" ? data.content : null;
    out.text = typeof data.text === "string" ? data.text : null;
    out.usage = data.usage ?? null;
    out.latency_ms = data.latency_ms ?? null;
    out.finish_reason = data.finish_reason ?? null;
    out.interrupted = data.interrupted ?? null;
  }
  if (frame.type === "assistant.end") {
    out.outcome = data.outcome ?? null;
    out.error_code = data.error_code ?? null;
    out.error_message = data.error_message ?? null;
    out.latency_ms = data.latency_ms ?? null;
  }
  if (frame.type === "turn.end") out.reason = data.reason ?? null;
  if (frame.type === "command.rejected") {
    out.code = data.code ?? null;
    out.message = data.message ?? null;
  }
  return out;
}

async function closeSocket(conn, code = 1000, reason = "verify-complete") {
  if (!conn.ws || conn.ws.readyState === WebSocket.CLOSED) return;
  await new Promise((resolve) => {
    const timer = setTimeout(resolve, 4000);
    conn.ws.addEventListener("close", () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
    try {
      conn.ws.close(code, reason);
    } catch {
      clearTimeout(timer);
      resolve();
    }
  });
}

async function openV2(sessionId, afterCursor = 0, clientId = crypto.randomUUID()) {
  const wsTicket = await ticket();
  const ws = new WebSocket(
    `ws://47.119.132.83/ws/agent/v2?ticket=${encodeURIComponent(wsTicket)}`,
  );
  const frames = [];
  const entry = { ws, frames, clientId, closed: false };
  const opened = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("WebSocket 打开超时")), 15000);
    ws.addEventListener("open", () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
    ws.addEventListener("error", () => {
      clearTimeout(timer);
      reject(new Error("WebSocket 打开失败"));
    }, { once: true });
  });
  ws.addEventListener("message", (event) => {
    let frame;
    try {
      frame = JSON.parse(String(event.data));
    } catch {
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
  });
  ws.addEventListener("close", () => {
    entry.closed = true;
  });
  await opened;
  await waitUntil(
    () => frames.find((frame) => frame.type === "replay.completed"),
    30000,
    "replay.completed",
  );
  return entry;
}

function sendTurn(conn, sessionId, content) {
  const startIndex = conn.frames.length;
  conn.ws.send(JSON.stringify({
    protocol_version: 2,
    type: "turn.submit",
    session_id: sessionId,
    request_id: crypto.randomUUID(),
    data: {
      content,
      client_message_id: crypto.randomUUID(),
      attachment_refs: [],
    },
  }));
  return startIndex;
}

async function waitTurnEnd(conn, startIndex, timeout = 120000) {
  return waitUntil(
    () => conn.frames.slice(startIndex).find((frame) => frame.type === "turn.end"),
    timeout,
    "turn.end",
  );
}

function assistantText(frames) {
  return frames
    .filter((frame) => frame.type === "assistant.message")
    .map(textFromFrame)
    .filter(Boolean)
    .at(-1) || "";
}

function deltaText(frames) {
  return frames
    .filter((frame) => frame.type === "assistant.text.delta")
    .map((frame) => String(frame.data?.delta ?? frame.data?.text ?? ""))
    .join("");
}

function compactFrames(frames) {
  return frames
    .filter((frame) => !["assistant.reasoning.delta", "assistant.text.delta"].includes(frame.type)
      || frame.type === "assistant.text.delta")
    .map(summarize);
}

try {
  // 场景一：同会话两轮，第二轮必须引用第一轮暗号。
  const multiId = await createSession("多轮上下文");
  const multiClient = crypto.randomUUID();
  const multi = await openV2(multiId, 0, multiClient);
  const firstStart = sendTurn(multi, multiId, "请记住暗号“蓝鲸七号”。只回复：记住了。");
  const firstEnd = await waitTurnEnd(multi, firstStart, 90000);
  const secondStart = sendTurn(multi, multiId, "刚才的暗号是什么？只回复暗号本身，不要解释。");
  const secondEnd = await waitTurnEnd(multi, secondStart, 90000);
  await closeSocket(multi);
  const multiFrames = multi.frames;
  const multiRecovery = await openV2(multiId, 0, multiClient);
  await closeSocket(multiRecovery);
  evidence.multi_turn = {
    session_id: multiId,
    first_terminal: summarize(firstEnd),
    second_terminal: summarize(secondEnd),
    first_reply: assistantText(multiFrames.slice(firstStart, multiFrames.indexOf(firstEnd) + 1)),
    second_reply: assistantText(multiFrames.slice(secondStart)),
    contains_first_turn_code: assistantText(multiFrames.slice(secondStart)).includes("蓝鲸七号"),
    replay_terminal_reasons: multiRecovery.frames
      .filter((frame) => frame.type === "turn.end")
      .map((frame) => frame.data?.reason ?? null),
    replay_assistant_replies: multiRecovery.frames
      .filter((frame) => frame.type === "assistant.message")
      .map(textFromFrame)
      .filter(Boolean),
    frame_types: compactFrames(multiFrames).map((item) => item.type),
  };

  // 场景二：模型开始输出正文后断开连接，重连恢复必须得到稳定终态且不挂起。
  const interruptId = await createSession("断线恢复");
  const interruptClient = crypto.randomUUID();
  const interrupt = await openV2(interruptId, 0, interruptClient);
  const interruptStart = sendTurn(
    interrupt,
    interruptId,
    "请用大约二百字说明软件测试的基本流程，分成三点，每点都要有标题。",
  );
  await waitUntil(
    () => interrupt.frames.slice(interruptStart).find((frame) => frame.type === "assistant.text.delta"),
    60000,
    "首个 assistant.text.delta",
  );
  const beforeCloseFrames = interrupt.frames.slice(interruptStart);
  const partialBeforeClose = deltaText(beforeCloseFrames);
  await closeSocket(interrupt, 1000, "simulate-disconnect");
  await sleep(800);
  const interruptReplay = await openV2(interruptId, 0, interruptClient);
  const interruptTerminal = await waitUntil(
    () => interruptReplay.frames.find((frame) => frame.type === "turn.end"),
    30000,
    "恢复后的 turn.end",
  );
  await closeSocket(interruptReplay);
  const interruptHistory = await request("GET", `/api/sessions/${interruptId}/messages`);
  const recoveredAssistant = assistantText(interruptReplay.frames);
  evidence.interrupt_recovery = {
    session_id: interruptId,
    partial_text_before_close_length: partialBeforeClose.length,
    partial_text_before_close_prefix: partialBeforeClose.slice(0, 160),
    terminal: summarize(interruptTerminal),
    assistant_end_events: interruptReplay.frames
      .filter((frame) => frame.type === "assistant.end")
      .map(summarize),
    recovered_final_text_length: recoveredAssistant.length,
    recovered_final_text_prefix: recoveredAssistant.slice(0, 240),
    recovered_contains_preclose_text: partialBeforeClose.length > 0
      && recoveredAssistant.includes(partialBeforeClose.slice(0, Math.min(40, partialBeforeClose.length))),
    includes_transient_delta_on_replay: interruptReplay.frames.some((frame) =>
      ["assistant.text.delta", "assistant.reasoning.delta"].includes(frame.type),
    ),
    history_status: interruptHistory.status,
    history_contains_terminal: /interrupted|cancelled|completed|error/.test(interruptHistory.text),
    frame_types: interruptReplay.frames.map((frame) => frame.type),
  };

  // 场景三：显式 turn.cancel，原连接和恢复回放都应看到同一取消终态。
  const cancelId = await createSession("取消与恢复");
  const cancelClient = crypto.randomUUID();
  const cancel = await openV2(cancelId, 0, cancelClient);
  const cancelStart = sendTurn(
    cancel,
    cancelId,
    "请详细说明分布式系统中一致性、可用性和分区容错之间的关系，至少写三百字。",
  );
  const turnStart = await waitUntil(
    () => cancel.frames.slice(cancelStart).find((frame) => frame.type === "turn.start"),
    30000,
    "turn.start",
  );
  const turnId = turnStart.correlation?.turn_id;
  cancel.ws.send(JSON.stringify({
    protocol_version: 2,
    type: "turn.cancel",
    session_id: cancelId,
    request_id: crypto.randomUUID(),
    data: { turn_id: turnId },
  }));
  const cancelTerminal = await waitTurnEnd(cancel, cancelStart, 60000);
  await closeSocket(cancel);
  const cancelReplay = await openV2(cancelId, 0, cancelClient);
  await closeSocket(cancelReplay);
  const cancelReplayTerminal = cancelReplay.frames.find((frame) => frame.type === "turn.end");
  evidence.cancel_recovery = {
    session_id: cancelId,
    turn_id: turnId,
    original_terminal: summarize(cancelTerminal),
    original_assistant_end: cancel.frames
      .filter((frame) => frame.type === "assistant.end")
      .map(summarize),
    replayed_terminal: cancelReplayTerminal ? summarize(cancelReplayTerminal) : null,
    replay_terminal_matches: cancelReplayTerminal !== undefined
      && (cancelReplayTerminal.data?.reason ?? null) === (cancelTerminal.data?.reason ?? null),
    replay_command_rejections: cancelReplay.frames
      .filter((frame) => frame.type === "command.rejected")
      .map(summarize),
    frame_types: cancelReplay.frames.map((frame) => frame.type),
  };
} catch (error) {
  evidence.error = String(error?.stack || error).slice(0, 4000);
} finally {
  evidence.cleanup = [];
  for (const sessionId of evidence.sessions) {
    const deleted = await request("DELETE", `/api/sessions/${sessionId}`).catch((error) => ({
      status: "ERR",
      text: String(error),
    }));
    evidence.cleanup.push({ session_id: sessionId, delete_status: deleted.status });
  }
}

evidence.finished_at = new Date().toISOString();
await fs.writeFile(
  "D:/code/ai-eval-platform-live-qa-fixes/qa-artifacts/ws-reply-recovery-20261219/extended-evidence.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  multi_turn: {
    contains_first_turn_code: evidence.multi_turn.contains_first_turn_code,
    second_reply: evidence.multi_turn.second_reply,
    replay_terminal_reasons: evidence.multi_turn.replay_terminal_reasons,
  },
  interrupt_recovery: {
    terminal: evidence.interrupt_recovery.terminal,
    assistant_end_events: evidence.interrupt_recovery.assistant_end_events,
    recovered_final_text_prefix: evidence.interrupt_recovery.recovered_final_text_prefix,
    includes_transient_delta_on_replay: evidence.interrupt_recovery.includes_transient_delta_on_replay,
    history_status: evidence.interrupt_recovery.history_status,
  },
  cancel_recovery: {
    original_terminal: evidence.cancel_recovery.original_terminal,
    replayed_terminal: evidence.cancel_recovery.replayed_terminal,
    replay_terminal_matches: evidence.cancel_recovery.replay_terminal_matches,
  },
  error: evidence.error ?? null,
  cleanup: evidence.cleanup,
}, null, 2));
