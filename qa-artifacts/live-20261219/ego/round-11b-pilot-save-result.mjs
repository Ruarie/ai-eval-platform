import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.waitForFunction(
  () => {
    const text = document.body.innerText || "";
    return !text.includes("正在保存…")
      && (/草稿已保存|保存失败|已保存为草稿|查看草稿|继续核对|导出/.test(text)
        || [...document.querySelectorAll("a[href]")].some((node) => node.href.includes("set_id=")));
  },
  undefined,
  { timeout: 20000 },
);
const state = await page.evaluate(() => ({
  tail: document.body.innerText.replace(/\s+/g, " ").slice(-1100),
  links: [...document.querySelectorAll("a[href]")].map((node) => node.href).filter((href) => href.includes("/cases")),
  api_resources: performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => name.includes("/api/case-sets/")),
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/11-pilot-saved-complete.png",
});
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-save-complete.json",
  JSON.stringify(state, null, 2),
  "utf8",
);
console.log(JSON.stringify(state, null, 2));
