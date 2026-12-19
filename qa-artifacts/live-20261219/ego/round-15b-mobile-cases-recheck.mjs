import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const setId = "6c99d0f2-885f-473c-9942-950873eec753";
await page.cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
await page.goto(`http://47.119.132.83/cases?set_id=${setId}`);
const direct = await page.fetch(`/api/case-sets/${setId}`, { timeout: 10000 });
const detail = JSON.parse(direct.body);
let appeared = true;
try {
  await page.waitForFunction(
    () => document.body.innerText.includes("管理员输入已注册邮箱发起邀请，生成待确认记录"),
    undefined,
    { timeout: 15000 },
  );
} catch {
  appeared = false;
}
const state = await page.evaluate(() => ({
  text_tail: document.body.innerText.replace(/\s+/g, " ").slice(-900),
  row_like_count: document.querySelectorAll(".n-data-table-tr, tbody tr, [role=row]").length,
  overflow: document.documentElement.scrollWidth > innerWidth + 1,
  width: document.documentElement.scrollWidth,
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/15b-mobile-cases-recheck.png",
});
await page.cdp("Emulation.clearDeviceMetricsOverride");
const evidence = { direct_status: direct.status, detail_cases: detail.cases?.length, appeared, state };
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/mobile-cases-recheck.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
