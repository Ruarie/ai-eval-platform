import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const catalog = JSON.parse(
  await fs.readFile("D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/test-catalog.json", "utf8"),
);
const getRoutes = catalog.routes.filter((item) => item.method === "GET");

/**
 * 未登录只读探测：参数路径使用不存在的占位 ID，验证拒绝优先于数据访问。
 */
async function probe(route) {
  const target = route.path.replaceAll(/\{[^}]+\}/g, "__qa_missing__");
  const started = Date.now();
  try {
    const response = await page.fetch(target, {
      method: "GET",
      timeout: 8000,
      headers: { Accept: "application/json" },
    });
    const body = typeof response.body === "string" ? response.body : JSON.stringify(response.body);
    return {
      method: "GET",
      route: route.path,
      target,
      status: response.status,
      ms: Date.now() - started,
      content_type: response.headers?.["content-type"] ?? null,
      code: (() => {
        try {
          return JSON.parse(body).code ?? null;
        } catch {
          return null;
        }
      })(),
      bytes: body.length,
      sensitive_leak: /\$2[aby]\$|password_hash|encrypted_api_key|sk-[A-Za-z0-9_-]{12,}/.test(body),
    };
  } catch (error) {
    return {
      method: "GET",
      route: route.path,
      target,
      status: "ERR",
      ms: Date.now() - started,
      error: String(error).slice(0, 240),
    };
  }
}

const results = [];
for (let i = 0; i < getRoutes.length; i += 6) {
  results.push(...await Promise.all(getRoutes.slice(i, i + 6).map(probe)));
}

const extra = [];
for (const target of ["/docs", "/redoc", "/openapi.json", "/robots.txt", "/favicon.ico", "/.well-known/security.txt"]) {
  try {
    const response = await page.fetch(target, { timeout: 8000 });
    const body = typeof response.body === "string" ? response.body : "";
    extra.push({
      target,
      status: response.status,
      content_type: response.headers?.["content-type"] ?? null,
      bytes: body.length,
      is_spa_html: /<!doctype html>|<div id="app"/i.test(body),
      body_prefix: body.replace(/\s+/g, " ").slice(0, 120),
    });
  } catch (error) {
    extra.push({ target, status: "ERR", error: String(error).slice(0, 200) });
  }
}

const summary = {
  total_get_routes: results.length,
  by_status: Object.entries(Object.groupBy(results, (item) => String(item.status)))
    .map(([status, rows]) => ({ status, count: rows.length })),
  unexpected_2xx: results.filter((item) => Number(item.status) >= 200 && Number(item.status) < 300),
  unexpected_5xx: results.filter((item) => Number(item.status) >= 500 || item.status === "ERR"),
  sensitive_leaks: results.filter((item) => item.sensitive_leak),
  extra,
};

await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/unauth-api-audit.json",
  JSON.stringify({ summary, results }, null, 2),
  "utf8",
);
console.log(JSON.stringify(summary, null, 2));
