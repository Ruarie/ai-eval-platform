import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);
const pilotSetId = "6c99d0f2-885f-473c-9942-950873eec753";
const results = [];

async function request(method, path, body = undefined) {
  const init = {
    method,
    headers: { Accept: "application/json" },
    timeout: 15000,
  };
  if (body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await page.fetch(path, init);
  let json = null;
  try {
    json = JSON.parse(response.body);
  } catch {
    json = null;
  }
  return { status: response.status, code: json?.code ?? null, json };
}

// 1. 删除真实模型试点生成并保存的草稿。
const deleteDraft = await request("DELETE", `/api/case-sets/${pilotSetId}`);
results.push({ asset: "pilot_draft_delete", status: deleteDraft.status, code: deleteDraft.code });
const verifyDraft = await request("GET", `/api/case-sets/${pilotSetId}`);
results.push({ asset: "pilot_draft_hidden", status: verifyDraft.status, code: verifyDraft.code });

// 2. 停用临时成员账号，保留审计记录而不做越过 Alembic 的物理删库。
const disable = await request("PUT", `/api/users/${creds.member.id}/status`, { disabled: true });
results.push({
  asset: "temp_member_disable",
  status: disable.status,
  code: disable.code,
  disabled: disable.json?.disabled ?? null,
});

// 3. 停用后再次登录必须失败，且不得把管理员当前会话覆盖为成员。
const disabledLogin = await page.fetch("/api/auth/login", {
  method: "POST",
  headers: { "content-type": "application/json", Accept: "application/json" },
  body: JSON.stringify({
    username: creds.member.username,
    password: creds.member.password,
    remember: false,
  }),
  timeout: 10000,
});
let disabledLoginCode = null;
try {
  disabledLoginCode = JSON.parse(disabledLogin.body).code ?? null;
} catch {
  disabledLoginCode = null;
}
results.push({
  asset: "disabled_member_login_rejected",
  status: disabledLogin.status,
  code: disabledLoginCode,
});
const stillAdmin = await request("GET", "/api/auth/me");
results.push({
  asset: "admin_session_preserved",
  status: stillAdmin.status,
  username: stillAdmin.json?.username ?? null,
  role: stillAdmin.json?.role ?? null,
});

// 4. 清理本次浏览器本地试点记录并恢复测试前的记住用户名，随后移除本平台登录 Cookie。
await page.evaluate(() => {
  localStorage.removeItem("ai-eval:pilot-runs-v1");
  localStorage.setItem("ae_user", "admin");
});
await page.cdp("Network.deleteCookies", {
  name: "aieval_session",
  domain: "47.119.132.83",
  path: "/",
});
await page.goto("http://47.119.132.83/login");
await page.waitForFunction(() => location.pathname === "/login", undefined, { timeout: 10000 });
const browserFinal = await page.evaluate(() => ({
  href: location.href,
  title: document.title,
  localStorageKeys: Object.keys(localStorage),
  pilot_storage_removed: localStorage.getItem("ai-eval:pilot-runs-v1") === null,
  remembered_user: localStorage.getItem("ae_user"),
  theme: localStorage.getItem("data-theme"),
  document_cookie: document.cookie,
}));

const evidence = { results, browser_final: browserFinal };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/cleanup.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
