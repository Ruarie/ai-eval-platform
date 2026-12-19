import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const base = "http://47.119.132.83";
const routes = [
  ["/admin", "平台概览"],
  ["/owner", "团队概览"],
  ["/owner/members", "成员管理"],
  ["/owner/audit", "团队审计"],
  ["/admin/audit", "审计日志"],
  ["/admin/profiles", "模型管理"],
  ["/admin/users", "账号"],
  ["/mcp", "MCP 中心"],
  ["/dispatch", "调度中心"],
  ["/pilot", "受控试点"],
  ["/agent", "智能体"],
  ["/cases", "用例"],
  ["/model-compare", "模型对比"],
  ["/case-quality", "用例质量"],
  ["/usage", "用量中心"],
  ["/case-assets", "用例资产"],
  ["/datasets", "历史数据集"],
  ["/datasets/catalog", "数据集目录"],
  ["/kb", "知识库"],
  ["/reports", "历史报告"],
  ["/workspaces", "我的工作区"],
  ["/memories", "我的记忆"],
  ["/my-models", "我的模型"],
  ["/notifications", "通知中心"],
];

/**
 * 轮询页面状态直到加载提示消失或到达超时，避免固定 sleep。
 */
async function settle() {
  await page.waitForFunction(() => {
    const body = document.body.innerText || "";
    const busy = [...document.querySelectorAll('[aria-busy="true"], .n-spin-container .n-spin-body')]
      .some((node) => {
        const style = getComputedStyle(node);
        return style.display !== "none" && style.visibility !== "hidden";
      });
    return body.trim().length > 80 && !busy && !/加载中|正在加载/.test(body);
  }, undefined, { timeout: 12000 }).catch(() => {});
}

const results = [];
for (const [route, expectedTitle] of routes) {
  const started = Date.now();
  let navigationError = null;
  try {
    await page.goto(`${base}${route}`);
    await settle();
    if (route === "/admin" || route === "/owner") {
      await page.waitForFunction(() => !/统计生成于\s*—/.test(document.body.innerText || ""), undefined, { timeout: 8000 }).catch(() => {});
    }
  } catch (error) {
    navigationError = String(error).slice(0, 300);
  }
  const metrics = await page.evaluate(() => {
    const text = document.body.innerText || "";
    const headings = [...document.querySelectorAll("h1,h2,h3")]
      .map((node) => node.textContent?.trim())
      .filter(Boolean)
      .slice(0, 12);
    const active = [...document.querySelectorAll("a[aria-current], .router-link-active, .nav-link.active")]
      .map((node) => node.textContent?.trim())
      .filter(Boolean)
      .slice(0, 8);
    return {
      href: location.href,
      title: document.title,
      headings,
      active,
      viewport_width: innerWidth,
      document_width: document.documentElement.scrollWidth,
      horizontal_overflow: document.documentElement.scrollWidth > innerWidth + 1,
      visible_loading: /加载中|正在加载/.test(text),
      empty_state_hints: [...new Set((text.match(/暂无[^，。\n]{0,24}|还没有[^，。\n]{0,24}|没有找到[^，。\n]{0,24}/g) || []))].slice(0, 8),
      error_hints: [...new Set((text.match(/加载失败[^，。\n]{0,40}|请求失败[^，。\n]{0,40}|操作失败[^，。\n]{0,40}|接口不存在[^，。\n]{0,40}|Internal Server Error|Network Error|页面不存在[^，。\n]{0,30}/g) || []))].slice(0, 8),
      text_length: text.length,
      text_prefix: text.replace(/\s+/g, " ").slice(0, 180),
    };
  });
  const shotName = `${route.replaceAll("/", "_").replace(/^_/, "") || "root"}.png`;
  const screenshot = await page.screenshot({
    path: `D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/route-${shotName}`,
  });
  const result = {
    route,
    expected_title_fragment: expectedTitle,
    ms: Date.now() - started,
    navigation_error: navigationError,
    metrics,
    screenshot,
  };
  results.push(result);
  console.log(JSON.stringify({
    route,
    ms: result.ms,
    title: metrics.title,
    headings: metrics.headings.slice(0, 4),
    loading: metrics.visible_loading,
    errors: metrics.error_hints,
    overflow: metrics.horizontal_overflow,
  }));
}

const report = {
  generated_at: new Date().toISOString(),
  total: results.length,
  horizontal_overflows: results.filter((item) => item.metrics.horizontal_overflow).map((item) => item.route),
  visible_loading: results.filter((item) => item.metrics.visible_loading).map((item) => item.route),
  error_pages: results.filter((item) => item.metrics.error_hints.length > 0).map((item) => ({
    route: item.route,
    errors: item.metrics.error_hints,
  })),
  results,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/route-sweep.json",
  JSON.stringify(report, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  total: report.total,
  horizontal_overflows: report.horizontal_overflows,
  visible_loading: report.visible_loading,
  error_pages: report.error_pages,
}, null, 2));
