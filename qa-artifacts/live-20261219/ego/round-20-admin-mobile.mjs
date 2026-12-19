import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const base = "http://47.119.132.83";
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);

// 恢复管理员短时会话，仅用于三端管理页的只读响应式巡检。
await page.cdp("Network.setCookie", {
  name: "aieval_session",
  value: creds.admin_token,
  url: `${base}/`,
  path: "/",
  httpOnly: true,
  sameSite: "Lax",
});
await page.goto(`${base}/admin`);
await page.waitForFunction(() => document.body.innerText.includes("平台概览"), undefined, { timeout: 12000 });
const meResponse = await page.fetch("/api/auth/me", { timeout: 8000 });
const me = JSON.parse(meResponse.body);

const routes = [
  "/admin",
  "/owner",
  "/owner/members",
  "/owner/audit",
  "/admin/audit",
  "/admin/profiles",
  "/admin/users",
  "/mcp",
  "/dispatch",
];
await page.cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });

async function settle() {
  await page.waitForFunction(() => {
    const text = document.body.innerText || "";
    return text.trim().length > 100 && !/加载中|正在加载/.test(text);
  }, undefined, { timeout: 12000 }).catch(() => {});
}

const themeBefore = await page.evaluate(() => localStorage.getItem("data-theme"));
if (await page.evaluate(() => Boolean(document.querySelector('button[aria-label="切换深色模式"]')))) {
  await page.click('loc=css:button[aria-label="切换深色模式"]');
  await page.waitForFunction(() => localStorage.getItem("data-theme") === "dark", undefined, { timeout: 5000 });
}

const mobileResults = [];
for (const route of routes) {
  await page.goto(`${base}${route}`);
  await settle();
  const state = await page.evaluate(() => ({
    href: location.href,
    title: document.title,
    theme: localStorage.getItem("data-theme"),
    viewport_width: innerWidth,
    document_width: document.documentElement.scrollWidth,
    overflow: document.documentElement.scrollWidth > innerWidth + 1,
    headings: [...document.querySelectorAll("h1,h2,h3")].map((node) => node.textContent?.trim()).filter(Boolean).slice(0, 8),
    text_length: (document.body.innerText || "").length,
    error_hints: [...new Set(((document.body.innerText || "").match(/加载失败[^，。\n]{0,40}|请求失败[^，。\n]{0,40}|操作失败[^，。\n]{0,40}/g) || []))].slice(0, 5),
  }));
  const safeName = route.replaceAll("/", "_").replace(/^_/, "") || "root";
  const screenshot = `D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/20-admin-mobile-dark-${safeName}.png`;
  await page.screenshot({ path: screenshot });
  mobileResults.push({ route, ...state, screenshot });
  console.log(JSON.stringify({ route, title: state.title, overflow: state.overflow, errors: state.error_hints }));
}

// 恢复浅色与桌面视口，再验证成员目录搜索能精确定位临时账号。
if (await page.evaluate(() => Boolean(document.querySelector('button[aria-label="切换浅色模式"]')))) {
  await page.click('loc=css:button[aria-label="切换浅色模式"]');
  await page.waitForFunction(() => localStorage.getItem("data-theme") === "light", undefined, { timeout: 5000 }).catch(() => {});
}
await page.cdp("Emulation.clearDeviceMetricsOverride");
await page.goto(`${base}/owner/members`);
await settle();
const searchPlaceholder = await page.evaluate(() =>
  [...document.querySelectorAll("input")].map((node) => node.placeholder).find((text) => /搜索用户名/.test(text || "")) || null,
);
let memberSearch = { placeholder: searchPlaceholder, filtered: false };
if (searchPlaceholder) {
  await page.fill(`input[placeholder="${searchPlaceholder}"]`, "qa-full-20261219");
  memberSearch.filtered = await page.waitForFunction(
    () => {
      const text = document.body.innerText || "";
      return text.includes("qa-full-20261219") && !text.includes("pilot-tester05");
    },
    undefined,
    { timeout: 8000 },
  ).then(() => true).catch(() => false);
  memberSearch.visible_text_has_temp_member = await page.evaluate(() => document.body.innerText.includes("qa-full-20261219"));
  await page.screenshot({
    path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/20-owner-members-search.png",
  });
}

const report = {
  admin_me: {
    status: meResponse.status,
    username: me.username,
    role: me.role,
    role_enforcement_mode: me.role_enforcement_mode,
  },
  theme_before: themeBefore,
  theme_after: await page.evaluate(() => localStorage.getItem("data-theme")),
  overflow_routes: mobileResults.filter((item) => item.overflow).map((item) => item.route),
  error_routes: mobileResults.filter((item) => item.error_hints.length).map((item) => item.route),
  mobile_results: mobileResults,
  members_search: memberSearch,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/admin-mobile.json",
  JSON.stringify(report, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  admin_me: report.admin_me,
  theme_before: report.theme_before,
  theme_after: report.theme_after,
  overflow_routes: report.overflow_routes,
  error_routes: report.error_routes,
  members_search: report.members_search,
}, null, 2));
