import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const catalog = JSON.parse(
  await fs.readFile("D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/test-catalog.json", "utf8"),
);
const getRoutes = catalog.routes.filter((item) => item.method === "GET");
const skipSideEffectProbe = new Set(["/api/mcp/health-check"]);

/**
 * 安全的响应结构摘要：不把业务正文、PII 或令牌写入证据文件。
 */
function summarizeBody(body) {
  try {
    const json = JSON.parse(body);
    if (Array.isArray(json)) return { kind: "array", count: json.length };
    if (json && typeof json === "object") {
      return { kind: "object", keys: Object.keys(json).sort().slice(0, 30) };
    }
    return { kind: typeof json };
  } catch {
    return { kind: body.includes("<!DOCTYPE html>") ? "spa_html" : "text", bytes: body.length };
  }
}

async function probe(route) {
  if (skipSideEffectProbe.has(route.path)) {
    return { route: route.path, skipped: "可能触发外部健康探测，未在线上自动执行" };
  }
  const target = route.path.replaceAll(/\{[^}]+\}/g, "__qa_missing__");
  const started = Date.now();
  try {
    const response = await page.fetch(target, {
      method: "GET",
      timeout: 10000,
      headers: { Accept: "application/json,text/csv,*/*" },
    });
    const body = typeof response.body === "string" ? response.body : JSON.stringify(response.body);
    let code = null;
    try {
      code = JSON.parse(body).code ?? null;
    } catch {
      code = null;
    }
    return {
      route: route.path,
      target,
      status: response.status,
      ms: Date.now() - started,
      content_type: response.headers?.["content-type"] ?? null,
      code,
      bytes: body.length,
      body_summary: summarizeBody(body),
      sensitive_leak: /\$2[aby]\$|password_hash|encrypted_api_key|sk-[A-Za-z0-9_-]{12,}/.test(body),
    };
  } catch (error) {
    return {
      route: route.path,
      target,
      status: "ERR",
      ms: Date.now() - started,
      error: String(error).slice(0, 240),
    };
  }
}

const results = [];
for (let i = 0; i < getRoutes.length; i += 5) {
  results.push(...await Promise.all(getRoutes.slice(i, i + 5).map(probe)));
}

// 针对线上三端角色版本可能新增的只读入口做存在性探测。
const extraTargets = [
  "/api/admin/overview",
  "/api/owner/overview",
  "/api/owner/members",
  "/api/owner/audit",
  "/api/pilot/feedback/mine",
  "/api/pilot/feedback/summary",
];
const extras = [];
for (const target of extraTargets) {
  try {
    const response = await page.fetch(target, { timeout: 10000, headers: { Accept: "application/json" } });
    const body = typeof response.body === "string" ? response.body : JSON.stringify(response.body);
    let code = null;
    try {
      code = JSON.parse(body).code ?? null;
    } catch {
      code = null;
    }
    extras.push({ target, status: response.status, code, bytes: body.length });
  } catch (error) {
    extras.push({ target, status: "ERR", error: String(error).slice(0, 240) });
  }
}

const byStatus = Object.entries(Object.groupBy(results, (item) => item.skipped ? "SKIPPED" : String(item.status)))
  .map(([status, rows]) => ({ status, count: rows.length }))
  .sort((a, b) => a.status.localeCompare(b.status));
const summary = {
  total_get_routes: results.length,
  by_status: byStatus,
  unauthorized_after_login: results.filter((item) => item.status === 401),
  forbidden: results.filter((item) => item.status === 403),
  not_found: results.filter((item) => item.status === 404),
  server_errors: results.filter((item) => Number(item.status) >= 500 || item.status === "ERR"),
  sensitive_leaks: results.filter((item) => item.sensitive_leak),
  extras,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/auth-api-audit.json",
  JSON.stringify({ summary, results }, null, 2),
  "utf8",
);
console.log(JSON.stringify(summary, null, 2));
