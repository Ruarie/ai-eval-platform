import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);
await page.goto("http://47.119.132.83/cases");
await page.waitForFunction(() => document.body.innerText.includes("用例库"), undefined, { timeout: 10000 });

await page.click('loc=css:button[aria-label="退出登录"]');
await page.waitForFunction(() => location.pathname === "/login", undefined, { timeout: 10000 });
const afterLogout = await page.evaluate(() => ({
  href: location.href,
  pathname: location.pathname,
  title: document.title,
}));

// 退出后访问受保护路由，应带安全 returnTo 回到登录页。
await page.goto("http://47.119.132.83/cases");
await page.waitForFunction(() => location.pathname === "/login", undefined, { timeout: 10000 });
const protectedRedirect = await page.evaluate(() => ({ href: location.href, pathname: location.pathname, search: location.search }));

// 外部 returnTo 不得生效，成功登录后 member 必须落到自己的首页 /agent。
await page.goto("http://47.119.132.83/login?returnTo=https%3A%2F%2Fevil.example%2Fphish");
const checkedBefore = await page.evaluate(() => Boolean(document.querySelector('input[type="checkbox"]')?.checked));
if (!checkedBefore) await page.click("loc=role:checkbox");
await page.fill('input[placeholder="请输入用户名"]', creds.member.username);
await page.fill('input[placeholder="请输入密码"]', creds.member.password);
await page.click('loc=role:button[name="登 录"]');
await page.waitForFunction(() => location.pathname !== "/login", undefined, { timeout: 20000 });
await page.waitForFunction(() => document.body.innerText.trim().length > 80, undefined, { timeout: 10000 });
const afterRelogin = await page.evaluate(() => ({
  href: location.href,
  pathname: location.pathname,
  origin: location.origin,
  title: document.title,
  remembered_user: localStorage.getItem("ae_user"),
  document_cookie: document.cookie,
}));

const evidence = {
  after_logout: afterLogout,
  protected_redirect: protectedRedirect,
  external_return_to_rejected: afterRelogin.origin === "http://47.119.132.83" && afterRelogin.pathname === "/agent",
  remember_checkbox_was_checked_before: checkedBefore,
  after_relogin: afterRelogin,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/logout-relogin.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
