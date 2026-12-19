import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.goto("http://47.119.132.83/cases");
await page.waitForFunction(() => document.body.innerText.includes("用例库"), undefined, { timeout: 10000 });
await page.keyboard.press("Control+k");
const search = 'input[placeholder="搜索用例集、会话等…"]';
await page.waitForSelector(search, { timeout: 5000 });
await page.fill(search, "成员邀请");
await page.waitForFunction(
  () => {
    const dialog = document.querySelector('[role="dialog"]');
    const text = dialog?.innerText || "";
    return /成员邀请与权限/.test(text) && /条用例/.test(text) && !/没有找到/.test(text);
  },
  undefined,
  { timeout: 12000 },
);
const positive = await page.evaluate(() => {
  const dialog = document.querySelector('[role="dialog"]');
  return (dialog?.innerText || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean).slice(0, 30);
});
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/17-global-search-positive.png",
});
await page.fill(search, "zzzz-no-such-entity-20261219");
await page.waitForFunction(
  () => {
    const text = document.querySelector('[role="dialog"]')?.innerText || "";
    return text.includes("zzzz-no-such-entity-20261219") && text.includes("没有找到");
  },
  undefined,
  { timeout: 12000 },
);
const negative = await page.evaluate(() =>
  (document.querySelector('[role="dialog"]')?.innerText || "")
    .split(/\r?\n/).map((line) => line.trim()).filter(Boolean).slice(0, 12));
await page.keyboard.press("Escape");
const evidence = { positive, negative };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/search-ui-recheck.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
