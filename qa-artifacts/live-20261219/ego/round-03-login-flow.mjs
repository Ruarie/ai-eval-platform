import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const creds = JSON.parse(
  await fs.readFile("C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json", "utf8"),
);

await page.goto("http://47.119.132.83/login?returnTo=/pilot");
const username = 'input[placeholder="请输入用户名"]';
const password = 'input[placeholder="请输入密码"]';
const loginButton = 'loc=role:button[name="登 录"]';

// 先验证空表单字段提示，不发送登录请求。
await page.fill(username, "");
await page.fill(password, "");
await page.click(loginButton);
const emptySnapshot = await page.snapshot();
const emptyErrors = await page.evaluate(() =>
  [...document.querySelectorAll(".n-form-item-feedback, [role=alert], .error, .form-error")]
    .map((node) => node.textContent?.trim())
    .filter(Boolean),
);

// 使用部署环境中的管理员凭据登录；密码只从工作区外的临时文件读取。
await page.fill(username, creds.admin.username);
await page.fill(password, creds.admin.password);
await page.click(loginButton);
await page.waitForFunction(() => location.pathname !== "/login", undefined, { timeout: 20000 });
await page.waitForFunction(() => document.body.innerText.trim().length > 30, undefined, { timeout: 15000 });

const state = await page.evaluate(() => ({
  href: location.href,
  title: document.title,
  bodyText: document.body.innerText.slice(0, 1200),
  viewport: { width: innerWidth, height: innerHeight },
  documentWidth: document.documentElement.scrollWidth,
  cookieVisibleToJs: document.cookie,
  localStorageKeys: Object.keys(localStorage),
}));
const snapshot = await page.snapshot({ scope: "full_page" });
const shot = await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/03-post-login.png",
});
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/login-flow.json",
  JSON.stringify({
    empty_validation_errors: emptyErrors,
    empty_snapshot_contains_required_message: /请输入|必填|不能为空/.test(emptySnapshot),
    post_login: state,
  }, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  empty_validation_errors: emptyErrors,
  empty_snapshot_contains_required_message: /请输入|必填|不能为空/.test(emptySnapshot),
  post_login: state,
  screenshot: shot,
}, null, 2));
console.log(snapshot);
