import fs from "node:fs/promises";

const task = await createTaskSpace("fix-verify-20261219");
const page = task.page("p1");
const base = "http://47.119.132.83";
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-fix-verify-token.json", "utf8"),
);

await page.goto(`${base}/login`);
const unauthMine = await page.fetch("/api/pilot/feedback/mine", { timeout: 8000 });
const unauthSummary = await page.fetch("/api/pilot/feedback/summary", { timeout: 8000 });

await page.cdp("Network.setCookie", {
  name: "aieval_session",
  value: creds.token,
  url: `${base}/`,
  path: "/",
  httpOnly: true,
  sameSite: "Lax",
});
await page.goto(`${base}/pilot`);
await page.waitForFunction(() => document.body.innerText.includes("受控试点"), undefined, { timeout: 12000 });

const mine = await page.fetch("/api/pilot/feedback/mine", { timeout: 8000 });
const summary = await page.fetch("/api/pilot/feedback/summary", { timeout: 8000 });
let summaryBody = null;
try {
  summaryBody = JSON.parse(summary.body);
} catch {
  summaryBody = null;
}

async function wsTicket() {
  const response = await page.fetch("/api/auth/ws-ticket", {
    method: "POST",
    headers: { Accept: "application/json" },
    timeout: 8000,
  });
  return JSON.parse(response.body).ticket;
}

async function probe(path, ticket) {
  return page.evaluate(({ socketPath, value }) => new Promise((resolve) => {
    let settled = false;
    const out = { opened: false, close_code: null, reason: "", error: false };
    const finish = () => {
      if (settled) return;
      settled = true;
      resolve(out);
    };
    const ws = new WebSocket(`ws://47.119.132.83${socketPath}?ticket=${encodeURIComponent(value)}`);
    const timer = setTimeout(() => {
      out.error = true;
      try { ws.close(); } catch {}
      finish();
    }, 6000);
    ws.onopen = () => {
      out.opened = true;
      if (socketPath.endsWith("/v2")) {
        setTimeout(() => { try { ws.close(1000, "verify-complete"); } catch {} }, 80);
      }
    };
    ws.onerror = () => {
      out.error = true;
    };
    ws.onclose = (event) => {
      out.close_code = event.code;
      out.reason = String(event.reason || "").slice(0, 120);
      clearTimeout(timer);
      finish();
    };
  }), { socketPath: path, value: ticket });
}

const legacyTicket = await wsTicket();
const legacyResult = await probe("/ws/agent", legacyTicket);
const v2Ticket = await wsTicket();
const v2Result = await probe("/ws/agent/v2", v2Ticket);

await page.evaluate(() => {
  localStorage.removeItem("ae_user");
});
await page.cdp("Network.deleteCookies", {
  name: "aieval_session",
  domain: "47.119.132.83",
  path: "/",
});
const screenshot = await page.screenshot({
  path: "D:/code/ai-eval-platform-live-qa-fixes/qa-artifacts/fix-verify-20261219/pilot.png",
});

const evidence = {
  unauth: {
    mine_status: unauthMine.status,
    summary_status: unauthSummary.status,
  },
  admin: {
    mine_status: mine.status,
    mine_body: (() => { try { return JSON.parse(mine.body); } catch { return null; } })(),
    summary_status: summary.status,
    summary_keys: summaryBody && typeof summaryBody === "object" ? Object.keys(summaryBody).sort() : [],
    summary_total: summaryBody?.total ?? null,
  },
  ws_legacy: legacyResult,
  ws_v2: v2Result,
  screenshot,
};
await fs.writeFile(
  "D:/code/ai-eval-platform-live-qa-fixes/qa-artifacts/fix-verify-20261219/evidence.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
