import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.goto("http://47.119.132.83/agent");
await page.waitForFunction(() => document.body.innerText.includes("智能体"), undefined, { timeout: 10000 });

/**
 * 通过页面会话领取单次短票；不记录票据值，仅返回是否领取成功。
 */
async function ticket() {
  const response = await page.fetch("/api/auth/ws-ticket", {
    method: "POST",
    headers: { Accept: "application/json" },
    timeout: 10000,
  });
  let value = null;
  try {
    value = JSON.parse(response.body).ticket ?? null;
  } catch {
    value = null;
  }
  return { status: response.status, value };
}

/**
 * 在页面上下文中尝试建立 WS，只记录开放/关闭码，不发送或保存业务消息。
 */
async function openSocket(path, ticketValue) {
  return page.evaluate(({ socketPath, value }) => new Promise((resolve) => {
    let settled = false;
    const outcome = {
      opened: false,
      close_code: null,
      reason: "",
      error: false,
      timed_out: false,
      protocol: "",
    };
    const finish = () => {
      if (settled) return;
      settled = true;
      resolve(outcome);
    };
    let ws;
    try {
      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${scheme}//${location.host}${socketPath}?ticket=${encodeURIComponent(value)}`);
    } catch {
      outcome.error = true;
      finish();
      return;
    }
    const timer = setTimeout(() => {
      outcome.timed_out = true;
      try { ws.close(); } catch {}
      finish();
    }, 6000);
    ws.onopen = () => {
      outcome.opened = true;
      outcome.protocol = ws.protocol || "";
      // 主动关闭仅用于结束握手探测，不代表服务端错误。
      setTimeout(() => {
        try { ws.close(1000, "qa-handshake-complete"); } catch {}
      }, 80);
    };
    ws.onerror = () => {
      outcome.error = true;
    };
    ws.onclose = (event) => {
      outcome.close_code = event.code;
      outcome.reason = String(event.reason || "").slice(0, 120);
      clearTimeout(timer);
      finish();
    };
  }), { socketPath: path, value: ticketValue });
}

const tV2 = await ticket();
const v2First = tV2.value ? await openSocket("/ws/agent/v2", tV2.value) : { skipped: "无短票" };
const v2Reuse = tV2.value ? await openSocket("/ws/agent/v2", tV2.value) : { skipped: "无短票" };
const tOld = await ticket();
const oldFirst = tOld.value ? await openSocket("/ws/agent", tOld.value) : { skipped: "无短票" };
const oldReuse = tOld.value ? await openSocket("/ws/agent", tOld.value) : { skipped: "无短票" };

const evidence = {
  ticket_issue: {
    v2_status: tV2.status,
    v2_has_ticket: Boolean(tV2.value),
    old_status: tOld.status,
    old_has_ticket: Boolean(tOld.value),
  },
  ws_v2_first: v2First,
  ws_v2_reuse_same_ticket: v2Reuse,
  ws_legacy_first: oldFirst,
  ws_legacy_reuse_same_ticket: oldReuse,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/websocket-auth.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
