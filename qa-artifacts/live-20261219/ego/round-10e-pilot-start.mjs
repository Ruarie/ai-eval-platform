import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.selectOption('loc=css:select', { label: "20 · 快速核对" });
const selected = await page.evaluate(() =>
  [...document.querySelectorAll('[role="combobox"]')].map((node) => node.textContent?.trim()),
);
await page.click('loc=role:button[name="开始生成"]');
await page.waitForFunction(
  () => /生成中|排队|等待|候选已生成|生成失败|错误/.test(document.body.innerText || ""),
  undefined,
  { timeout: 15000 },
);
const state = await page.evaluate(() => ({
  body: document.body.innerText.replace(/\s+/g, " ").slice(-900),
  loading_visible: /生成中|排队|等待/.test(document.body.innerText || ""),
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/10-pilot-generating.png",
});
const evidence = { selected, state, at: new Date().toISOString() };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-start.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
