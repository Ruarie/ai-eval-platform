import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.click('loc=role:button[name="保存为草稿"]');
await page.waitForFunction(
  () => ![...document.querySelectorAll("button")].some((node) => node.textContent?.trim() === "保存为草稿"),
  undefined,
  { timeout: 20000 },
);
const state = await page.evaluate(() => {
  const text = document.body.innerText || "";
  return {
    tail: text.replace(/\s+/g, " ").slice(-1300),
    case_links: [...document.querySelectorAll("a[href]")]
      .map((node) => node.href)
      .filter((href) => href.includes("/cases")),
    api_resources: performance.getEntriesByType("resource")
      .map((entry) => entry.name)
      .filter((name) => name.includes("/api/case-sets/from-candidates") || name.includes("/api/case-sets/ai-jobs")),
    localStorage_keys: Object.keys(localStorage),
  };
});
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/11-pilot-saved.png",
});
const evidence = { state, at: new Date().toISOString() };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-save.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
