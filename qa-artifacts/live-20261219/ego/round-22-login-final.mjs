import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.goto("http://47.119.132.83/login");
await page.waitForFunction(() => {
  const form = document.querySelector("form");
  if (!form) return false;
  const rect = form.getBoundingClientRect();
  const style = getComputedStyle(form);
  return rect.width > 100 && rect.height > 100 && Number(style.opacity) > 0.95;
}, undefined, { timeout: 10000 });
const username = 'input[placeholder="请输入用户名"]';
const password = 'input[placeholder="请输入密码"]';
const loginButton = 'loc=role:button[name="登 录"]';
await page.fill(username, "");
await page.fill(password, "");
await page.click(loginButton);
await page.waitForFunction(
  () => /请输入|不能为空|必填/.test(document.body.innerText || ""),
  undefined,
  { timeout: 5000 },
);
const state = await page.evaluate(() => ({
  title: document.title,
  href: location.href,
  validation_text: [...document.querySelectorAll(".n-form-item-feedback, [role=alert], .form-error, .error")]
    .map((node) => node.textContent?.trim())
    .filter(Boolean),
  form_rect: (() => {
    const rect = document.querySelector("form")?.getBoundingClientRect();
    return rect ? { width: rect.width, height: rect.height, top: rect.top } : null;
  })(),
  overflow: document.documentElement.scrollWidth > innerWidth + 1,
}));
const screenshot = await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/01-login-final.png",
});
const evidence = { state, screenshot };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/login-validation.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
