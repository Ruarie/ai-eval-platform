import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);

// 由服务器端签发短时管理员会话，仅用于本次只读审计，不修改账号口令。
await page.cdp("Network.setCookie", {
  name: "aieval_session",
  value: creds.admin_token,
  url: "http://47.119.132.83/",
  path: "/",
  httpOnly: true,
  sameSite: "Lax",
});
await page.goto("http://47.119.132.83/");
await page.waitForFunction(() => location.pathname !== "/login", undefined, { timeout: 15000 });
const me = await page.fetch("/api/auth/me", { timeout: 8000 });
const state = await page.evaluate(() => ({
  href: location.href,
  title: document.title,
  viewport: { width: innerWidth, height: innerHeight },
  documentWidth: document.documentElement.scrollWidth,
  sidebarText: [...document.querySelectorAll("aside, .sidebar, nav")]
    .map((node) => node.innerText?.trim())
    .filter(Boolean)
    .slice(0, 5),
  bodyText: document.body.innerText.slice(0, 1800),
}));
const snapshot = await page.snapshot({ scope: "full_page" });
const screenshot = await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/04-admin-root.png",
});
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/admin-session.json",
  JSON.stringify({ me_status: me.status, me: me.body, state }, null, 2),
  "utf8",
);
console.log(JSON.stringify({ me_status: me.status, me: me.body, state, screenshot }, null, 2));
console.log(snapshot);
