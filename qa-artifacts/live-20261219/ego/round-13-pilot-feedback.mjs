import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.click('text="是，节省了"');
await page.selectOption("loc=css:select >> nth=1", { label: "愿意" });
await page.selectOption("loc=css:select >> nth=2", { label: "生成等待时间" });
await page.fill('input[placeholder="不知道可以不填"]', "3");
await page.fill(
  'textarea[placeholder*="最耗时的是"]',
  "自动化验证：生成与核对流程可完成，记录仅用于本次测试。",
);
const before = await page.evaluate(() => Object.keys(localStorage));
await page.click('loc=role:button[name="保存本次试点记录"]');
await page.waitForFunction(
  (oldCount) => {
    const text = document.body.innerText || "";
    return Object.keys(localStorage).length > oldCount || /已保存|保存成功|保存失败/.test(text);
  },
  before.length,
  { timeout: 10000 },
);
const after = await page.evaluate(() => ({
  keys: Object.keys(localStorage),
  tail: document.body.innerText.replace(/\s+/g, " ").slice(-650),
  pilot_storage: Object.fromEntries(
    Object.keys(localStorage)
      .filter((key) => /pilot/i.test(key))
      .map((key) => [key, localStorage.getItem(key)?.slice(0, 500)]),
  ),
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/13-pilot-feedback.png",
});
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-feedback.json",
  JSON.stringify({ before, after }, null, 2),
  "utf8",
);
console.log(JSON.stringify({ before, after }, null, 2));
