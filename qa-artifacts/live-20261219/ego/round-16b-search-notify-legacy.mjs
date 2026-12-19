import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const search = 'input[placeholder="搜索用例集、会话等…"]';

await page.fill(search, "成员邀请");
await page.waitForFunction(
  () => {
    const dialog = document.querySelector('[role="dialog"]');
    if (!dialog) return false;
    const text = dialog.innerText || "";
    return !/搜索中|正在搜索/.test(text) && (/成员邀请/.test(text) || /没有|无结果|未找到/.test(text));
  },
  undefined,
  { timeout: 12000 },
);
const positive = await page.evaluate(() => {
  const dialog = document.querySelector('[role="dialog"]');
  const lines = (dialog?.innerText || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  return { lines: lines.slice(0, 40), has_saved_draft: /成员邀请与权限/.test(dialog?.innerText || "") };
});
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/16-global-search-positive.png",
});

await page.fill(search, "zzzz-no-such-entity-20261219");
await page.waitForFunction(
  () => {
    const dialog = document.querySelector('[role="dialog"]');
    if (!dialog) return false;
    const text = dialog.innerText || "";
    return !/搜索中|正在搜索/.test(text) && /没有|无结果|未找到|匹配/.test(text);
  },
  undefined,
  { timeout: 12000 },
);
const negative = await page.evaluate(() => {
  const dialog = document.querySelector('[role="dialog"]');
  return { lines: (dialog?.innerText || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean).slice(0, 20) };
});
await page.keyboard.press("Escape");
await page.waitForSelector('[role="dialog"]', { state: "hidden", timeout: 5000 }).catch(() => {});

// 通知入口只读打开，不批量标记已读。
await page.click('loc=css:button[aria-label="通知"]');
await page.waitForFunction(
  () => /暂无通知|未读|通知/.test(document.body.innerText || ""),
  undefined,
  { timeout: 8000 },
);
const notificationState = await page.evaluate(() => ({
  has_popover: Boolean(document.querySelector(".n-popover, [role='tooltip'], .notification-panel")),
  body_tail: document.body.innerText.replace(/\s+/g, " ").slice(-700),
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/16-notifications.png",
});
await page.keyboard.press("Escape");

// 旧 /tasks 入口应兼容跳转到用例页生成记录，而不是 404。
await page.goto("http://47.119.132.83/tasks?task_id=legacy-qa-001");
await page.waitForFunction(() => document.body.innerText.trim().length > 80, undefined, { timeout: 10000 }).catch(() => {});
const legacy = await page.evaluate(() => ({
  href: location.href,
  pathname: location.pathname,
  search: location.search,
  hash: location.hash,
  title: document.title,
  text_prefix: document.body.innerText.replace(/\s+/g, " ").slice(0, 420),
}));

const evidence = { positive, negative, notification_state: notificationState, legacy_tasks_redirect: legacy };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/search-notify-legacy.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
