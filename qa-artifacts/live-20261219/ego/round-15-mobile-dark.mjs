import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const base = "http://47.119.132.83";
const setId = "6c99d0f2-885f-473c-9942-950873eec753";
const routes = [
  "/pilot",
  `/cases?set_id=${setId}`,
  "/agent",
  "/model-compare",
  "/case-quality",
  "/usage",
  "/kb",
  "/datasets/catalog",
];

await page.cdp("Emulation.setDeviceMetricsOverride", {
  width: 390,
  height: 844,
  deviceScaleFactor: 1,
  mobile: true,
});

async function settle() {
  await page.waitForFunction(() => {
    const text = document.body.innerText || "";
    return text.trim().length > 80 && !/加载中|正在加载/.test(text);
  }, undefined, { timeout: 12000 }).catch(() => {});
}

const results = [];
let themeBefore = null;
let themeAfterRestore = null;
for (let index = 0; index < routes.length; index += 1) {
  const route = routes[index];
  await page.goto(`${base}${route}`);
  await settle();
  if (index === 0) {
    themeBefore = await page.evaluate(() => localStorage.getItem("data-theme"));
    const darkButton = await page.evaluate(() => Boolean(document.querySelector('button[aria-label="切换深色模式"]')));
    if (darkButton) {
      await page.click('loc=css:button[aria-label="切换深色模式"]');
      await page.waitForFunction(() => (localStorage.getItem("data-theme") || "") === "dark", undefined, { timeout: 5000 });
    }
  }
  const metrics = await page.evaluate(() => {
    const visible = [...document.querySelectorAll("body *")].filter((node) => {
      const style = getComputedStyle(node);
      const rect = node.getBoundingClientRect();
      return style.display !== "none" && style.visibility !== "hidden" && rect.width > 1 && rect.height > 1;
    });
    const offenders = visible
      .filter((node) => node.getBoundingClientRect().right > innerWidth + 2)
      .slice(0, 8)
      .map((node) => ({
        tag: node.tagName,
        cls: String(node.className).slice(0, 80),
        right: Math.round(node.getBoundingClientRect().right),
        width: Math.round(node.getBoundingClientRect().width),
      }));
    return {
      href: location.href,
      title: document.title,
      theme: localStorage.getItem("data-theme"),
      viewport: { width: innerWidth, height: innerHeight },
      document_width: document.documentElement.scrollWidth,
      body_width: document.body.scrollWidth,
      horizontal_overflow: document.documentElement.scrollWidth > innerWidth + 1,
      offenders,
      nav_button_visible: [...document.querySelectorAll("button")].some((node) => {
        const style = getComputedStyle(node);
        const rect = node.getBoundingClientRect();
        return style.display !== "none" && rect.width > 0 && /导航|菜单/.test(node.getAttribute("aria-label") || node.textContent || "");
      }),
      headings: [...document.querySelectorAll("h1,h2,h3")].map((node) => node.textContent?.trim()).filter(Boolean).slice(0, 6),
    };
  });
  const safeName = route.replaceAll(/[^a-z0-9]+/gi, "_").replace(/^_+|_+$/g, "") || "root";
  const file = `D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/15-mobile-dark-${safeName}.png`;
  await page.screenshot({ path: file });
  results.push({ route, ...metrics, screenshot: file });
  console.log(JSON.stringify({
    route,
    title: metrics.title,
    theme: metrics.theme,
    overflow: metrics.horizontal_overflow,
    document_width: metrics.document_width,
    offenders: metrics.offenders.length,
    nav_button_visible: metrics.nav_button_visible,
  }));
}

// 用 UI 切回浅色并恢复正常桌面视口，避免污染共享浏览器 Profile 的偏好设置。
const lightButtonPresent = await page.evaluate(() => Boolean(document.querySelector('button[aria-label="切换浅色模式"]')));
if (lightButtonPresent) {
  await page.click('loc=css:button[aria-label="切换浅色模式"]');
  await page.waitForFunction(() => (localStorage.getItem("data-theme") || "") !== "dark", undefined, { timeout: 5000 }).catch(() => {});
}
themeAfterRestore = await page.evaluate(() => localStorage.getItem("data-theme"));
await page.cdp("Emulation.clearDeviceMetricsOverride");

const report = {
  generated_at: new Date().toISOString(),
  theme_before: themeBefore,
  theme_after_restore: themeAfterRestore,
  total: results.length,
  overflow_routes: results.filter((item) => item.horizontal_overflow).map((item) => item.route),
  results,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/mobile-dark.json",
  JSON.stringify(report, null, 2),
  "utf8",
);
console.log(JSON.stringify({
  theme_before: themeBefore,
  theme_after_restore: themeAfterRestore,
  overflow_routes: report.overflow_routes,
}, null, 2));
