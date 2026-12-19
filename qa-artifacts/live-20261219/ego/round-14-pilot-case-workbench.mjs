import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const setId = "6c99d0f2-885f-473c-9942-950873eec753";

await page.click('loc=role:link[name="在完整工作台打开"]');
await page.waitForFunction(
  (expected) => location.pathname === "/cases" && new URLSearchParams(location.search).get("set_id") === expected,
  setId,
  { timeout: 15000 },
);
await page.waitForFunction(
  () => document.body.innerText.includes("成员邀请与权限 · 试点草稿") || document.body.innerText.includes("QA"),
  undefined,
  { timeout: 12000 },
).catch(() => {});

const detailResponse = await page.fetch(`/api/case-sets/${setId}`, { timeout: 10000 });
const detail = JSON.parse(detailResponse.body);
const exportXlsx = "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/cases-export.xlsx";
const exportXmind = "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/cases-export.xmind";
const xlsx = await page.fetch(`/api/case-sets/${setId}/export?fmt=xlsx`, {
  saveAs: exportXlsx,
  timeout: 20000,
});
const xmind = await page.fetch(`/api/case-sets/${setId}/export?fmt=xmind`, {
  saveAs: exportXmind,
  timeout: 20000,
});
const invalid = await page.fetch(`/api/case-sets/${setId}/export?fmt=csv`, {
  timeout: 10000,
  headers: { Accept: "application/json" },
});
let invalidCode = null;
try {
  invalidCode = JSON.parse(invalid.body).code ?? null;
} catch {
  invalidCode = null;
}

const pageState = await page.evaluate(() => ({
  href: location.href,
  title: document.title,
  headings: [...document.querySelectorAll("h1,h2,h3")].map((node) => node.textContent?.trim()).filter(Boolean).slice(0, 8),
  body_has_saved_name: document.body.innerText.includes("成员邀请与权限 · 试点草稿"),
  body_has_case_name: document.body.innerText.includes("管理员输入已注册邮箱发起邀请，生成待确认记录"),
  horizontal_overflow: document.documentElement.scrollWidth > innerWidth + 1,
  text_prefix: document.body.innerText.replace(/\s+/g, " ").slice(0, 600),
}));
await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/14-pilot-case-workbench.png",
});

const stat = async (file) => {
  try {
    return (await fs.stat(file)).size;
  } catch {
    return null;
  }
};
const evidence = {
  set_id: setId,
  detail_status: detailResponse.status,
  detail_summary: {
    name: detail.name,
    status: detail.status,
    generated_count: detail.generated_count,
    cases_length: detail.cases?.length,
    revision: detail.revision,
    created_by: detail.created_by,
  },
  exports: {
    xlsx_status: xlsx.status,
    xlsx_content_type: xlsx.headers?.["content-type"] ?? null,
    xlsx_bytes: await stat(exportXlsx),
    xmind_status: xmind.status,
    xmind_content_type: xmind.headers?.["content-type"] ?? null,
    xmind_bytes: await stat(exportXmind),
    invalid_fmt_status: invalid.status,
    invalid_fmt_code: invalidCode,
  },
  page: pageState,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/pilot-case-workbench.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
