import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const downloadPromise = page.waitForEvent("download", { timeout: 30000 });
await page.click('loc=role:button[name="导出 Excel"]');
const download = await downloadPromise;
const filename = download.suggestedFilename();
const target = "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/pilot-export.xlsx";
await download.saveAs(target);
const stat = await fs.stat(target);
const evidence = {
  url: download.url(),
  suggested_filename: filename,
  saved_to: target,
  bytes: stat.size,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-export.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
