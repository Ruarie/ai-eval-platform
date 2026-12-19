import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);

// 只移除本平台的 HttpOnly 会话 Cookie，保留浏览器 Profile 中其它站点的登录态。
await page.cdp("Network.deleteCookies", {
  name: "aieval_session",
  domain: "47.119.132.83",
  path: "/",
});

await page.goto("http://47.119.132.83/login?returnTo=/cases");
const isChecked = await page.evaluate(() => Boolean(document.querySelector('input[type="checkbox"]')?.checked));
if (isChecked) {
  await page.click("loc=role:checkbox");
}
await page.fill('input[placeholder="请输入用户名"]', creds.member.username);
await page.fill('input[placeholder="请输入密码"]', creds.member.password);
await page.click('loc=role:button[name="登 录"]');
await page.waitForFunction(() => location.pathname !== "/login", undefined, { timeout: 20000 });
await page.waitForFunction(() => document.body.innerText.trim().length > 80, undefined, { timeout: 12000 });

const afterLogin = await page.evaluate(() => ({
  href: location.href,
  pathname: location.pathname,
  title: document.title,
  documentCookie: document.cookie,
  localStorageKeys: Object.keys(localStorage),
  sidebarText: [...document.querySelectorAll("aside, nav")]
    .map((node) => node.innerText?.trim())
    .filter(Boolean)[0]?.slice(0, 900) ?? "",
}));
const meResponse = await page.fetch("/api/auth/me", { timeout: 10000 });
const me = JSON.parse(meResponse.body);

async function apiGet(path) {
  const response = await page.fetch(path, { headers: { Accept: "application/json" }, timeout: 10000 });
  let code = null;
  let body = null;
  try {
    body = JSON.parse(response.body);
    code = body?.code ?? null;
  } catch {
    code = null;
  }
  return { path, status: response.status, code, body };
}

const rbacPaths = [
  "/api/admin/overview",
  "/api/admin/settings",
  "/api/admin/audit-logs",
  "/api/admin/workspace-guards",
  "/api/mcp/media-config",
  "/api/owner/overview",
  "/api/users/activity-summary",
];
const rbac = [];
for (const path of rbacPaths) {
  const result = await apiGet(path);
  rbac.push({ path, status: result.status, code: result.code });
}

const usersResponse = await apiGet("/api/users?limit=200");
const selfId = creds.member.id;
const usersPrivacy = Array.isArray(usersResponse.body?.items)
  ? {
      total: usersResponse.body.total,
      self_email_matches: usersResponse.body.items.find((item) => item.id === selfId)?.email === null,
      others_with_email: usersResponse.body.items.filter((item) => item.id !== selfId && item.email != null).length,
      others_with_last_login_at: usersResponse.body.items.filter((item) => item.id !== selfId && item.last_login_at != null).length,
      others_with_last_login_ip: usersResponse.body.items.filter((item) => item.id !== selfId && item.last_login_ip != null).length,
    }
  : { error: true, status: usersResponse.status, code: usersResponse.code };

const profilesResponse = await apiGet("/api/profiles");
const profilesSummary = Array.isArray(profilesResponse.body)
  ? {
      count: profilesResponse.body.length,
      keys: [...new Set(profilesResponse.body.flatMap((item) => Object.keys(item)))].sort(),
      secret_like_fields_present: profilesResponse.body.some((item) =>
        Object.keys(item).some((key) => /^(api_key|encrypted_api_key|token|secret)$/i.test(key)),
      ),
    }
  : { count: profilesResponse.body?.items?.length ?? null, keys: Object.keys(profilesResponse.body ?? {}) };

const forbiddenCreate = await page.fetch("/api/users", {
  method: "POST",
  headers: { "content-type": "application/json", Accept: "application/json" },
  body: JSON.stringify({
    username: "qa-full-should-not-exist",
    display_name: "Should Not Exist",
    password: "StrongPass12345",
  }),
  timeout: 10000,
});
let forbiddenCreateCode = null;
try {
  forbiddenCreateCode = JSON.parse(forbiddenCreate.body).code ?? null;
} catch {
  forbiddenCreateCode = null;
}

// 验证 member 根路径落地和敏感入口重定向。
const roleRoutes = [];
for (const path of ["/", "/admin", "/owner", "/owner/members", "/mcp", "/dispatch"]) {
  await page.goto(`http://47.119.132.83${path}`);
  await page.waitForFunction(() => document.body.innerText.trim().length > 40, undefined, { timeout: 10000 }).catch(() => {});
  roleRoutes.push(await page.evaluate((requested) => ({
    requested,
    href: location.href,
    pathname: location.pathname,
    title: document.title,
    body_prefix: document.body.innerText.replace(/\s+/g, " ").slice(0, 260),
  }), path));
}

const evidence = {
  login: afterLogin,
  me: {
    status: meResponse.status,
    id: me.id,
    username: me.username,
    role: me.role,
    disabled: me.disabled,
    role_enforcement_mode: me.role_enforcement_mode,
    capabilities: me.capabilities ?? null,
  },
  rbac,
  forbidden_create: { status: forbiddenCreate.status, code: forbiddenCreateCode },
  users_privacy: usersPrivacy,
  profiles: profilesSummary,
  role_routes: roleRoutes,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/member-login-rbac.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
