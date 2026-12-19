import fs from "node:fs/promises";
import path from "node:path";
import crypto from "node:crypto";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(process.env.CATALOG_ROOT || path.resolve(SCRIPT_DIR, "../.."));
const OUT = path.resolve(process.env.CATALOG_OUT || SCRIPT_DIR);
const DATA = path.join(OUT, "data");
const SCAN_DIRS = [
  "backend",
  "deploy/tests",
  "frontend/tests",
  "tools/agent-eval/tests",
];
const TEST_FILE_RE = /(?:test_.*\.py|\.spec\.ts|\.test\.mjs)$/;

function gitValue(args, fallback = "") {
  try {
    return execFileSync("git", ["-C", ROOT, ...args], { encoding: "utf8" }).trim();
  } catch {
    return fallback;
  }
}

function csv(value) {
  const text = value == null ? "" : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function markdownTable(headers, rows) {
  return [
    `| ${headers.join(" | ")} |`,
    `| ${headers.map(() => "---").join(" | ")} |`,
    ...rows.map((row) => `| ${row.map((cell) => String(cell).replaceAll("|", "\\|").replaceAll("\n", "<br>")).join(" | ")} |`),
  ].join("\n");
}

/**
 * 递归收集测试文件，跳过依赖目录和生成产物。
 */
async function walk(dir, predicate = (file) => TEST_FILE_RE.test(file)) {
  const abs = path.join(ROOT, dir);
  let entries = [];
  try {
    entries = await fs.readdir(abs, { withFileTypes: true });
  } catch {
    return [];
  }
  const files = [];
  for (const entry of entries) {
    if (["node_modules", "__pycache__", ".pytest_cache", "dist", "coverage"].includes(entry.name)) {
      continue;
    }
    const rel = path.posix.join(dir.replaceAll("\\", "/"), entry.name);
    if (entry.isDirectory()) {
      files.push(...await walk(rel, predicate));
    } else if (predicate(rel)) {
      files.push(rel);
    }
  }
  return files;
}

/**
 * 按目录和文件名映射测试层级。
 */
function layerOf(file) {
  if (file.startsWith("frontend/tests/e2e/")) return "前端浏览器 E2E";
  if (file.startsWith("frontend/tests/")) return "前端单元/组件";
  if (file.startsWith("backend/api/tests/")) return "API 集成/事务";
  if (file.startsWith("backend/worker/tests/")) return "Worker/后台作业";
  if (file.startsWith("backend/runner/tests/")) return "Runner/沙箱";
  if (file.startsWith("backend/lightrag/")) return "LightRAG 适配";
  if (file.startsWith("backend/media_mcp/")) return "媒体 MCP";
  if (file.startsWith("backend/shared/")) return "共享契约";
  if (file.startsWith("deploy/tests/")) return "部署/运维";
  if (file.startsWith("tools/agent-eval/tests/")) return "离线评测工具";
  return "其他后端";
}

/**
 * 根据路径与测试名归类业务域，规则按优先级从上到下匹配。
 */
function moduleOf(file, name) {
  const key = `${file} ${name}`.toLowerCase();
  const rules = [
    ["部署与上线保护", /deploy|docker|compose|nginx|ci_|workflow|backup|drain|classify_changes|migration_head/],
    ["认证、账号与权限", /auth|login|password|user|admin|rbac|role|workspace_guard|denied|permission|security_header|audit/],
    ["外部试点", /pilot/],
    ["Agent 对话与运行时", /agent|ws_|websocket|session|harness|loop|expert|skill|collaboration|clarify|approval|trace|memory|memories/],
    ["用例生成与质量", /casegen|case_gen|generation|testcase|case_ai|case_preview|case_compare|case_supplement|case_model|case_task_progress|adoption|quality|prompt|batch/],
    ["用例评审与版本", /review|version|rollback|restore|comment|diff/],
    ["用例工作台与资产", /cases|case_set|case_excel|case_io|case_asset|export|import_cases|field|classification|typography|workbench|grid|resource_tree/],
    ["需求基线与影响分析", /requirement|baseline|coverage|impact|auto_link/],
    ["知识库与检索", /\bkb\b|knowledge|lightrag|graph|gold_qa|gold-qa|rag|query/],
    ["数据集与目录导入", /dataset|import_|catalog|release|publish|upload_guard|strict_csv|csv|archive/],
    ["模型接入与用量", /profile|model|provider|reasoning|protocol|embedding|llm|usage|token|budget|cost/],
    ["工作区与沙箱", /workspace|sandbox|runner|bwrap|userns|remote_|ssh_|files\.py|file_upload|symlink|dispatch/],
    ["通知、搜索与历史报告", /notification|search|report|metrics|history|stress_series|retired|readonly/],
    ["MCP 与工具", /mcp|tool|dispatch_|native_result|media_/],
    ["通用前端体验与可访问性", /layout|mobile|theme|dark|light|contrast|font|overflow|keyboard|a11y|navigation|router|typography|visual|entry_shell|shell/],
  ];
  for (const [label, regex] of rules) {
    if (regex.test(key)) return label;
  }
  return layerOf(file).includes("前端") ? "通用前端体验与可访问性" : "平台基础与通用契约";
}

/**
 * 风险优先级仅作为测试执行排序建议，不代替人工评审。
 */
function priorityOf(file, name) {
  const key = `${file} ${name}`.toLowerCase();
  if (/(ssrf|path_traversal|traversal|xss|csrf|injection|secret|password|token|forbidden|denied|unauthorized|admin|rbac|last_admin|atomic|concurr|race|rollback|restore|delete|cancel|confirm|review_block|budget_exceeded|lease|timeout|upload_limit|oversize|strict_csv)/.test(key)) {
    return "P0";
  }
  if (/(layout|mobile|theme|dark|contrast|font|overflow|tooltip|visual|animation|scroll|responsive|copy|label|placeholder)/.test(key)) {
    return "P2";
  }
  return "P1";
}

/**
 * 从 Python/TypeScript/MJS 文件提取静态测试定义。
 * 动态循环产生的参数化实例由测试运行器在真实执行时展开。
 */
function extractTests(file, text) {
  const lines = text.split(/\r?\n/);
  const found = [];
  const pyRe = /^\s*(?:async\s+)?def\s+(test_[^\s(]+)\s*\(/;
  const jsRe = /^\s*(?:test|it)(?:\.(?:only|skip|fixme))?\s*\(\s*(.*)$/;
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    let match = line.match(pyRe);
    if (match) {
      found.push({ line: i + 1, name: match[1] });
      continue;
    }
    match = line.match(jsRe);
    if (match) {
      // 字符串标题直接取文本；循环生成的动态标题保留表达式摘要，避免漏掉测试点。
      const rest = match[1];
      const literal = rest.match(/^(['"`])(.+?)\1\s*,/);
      const name = literal
        ? literal[2]
        : rest.replace(/,\s*(?:async\s*)?\(.*$/, "").replace(/,\s*async\b.*$/, "").trim().slice(0, 160);
      found.push({ line: i + 1, name: name || "(dynamic test title)" });
    }
  }
  return found;
}

/**
 * 提取 FastAPI/Starlette 路由，用于线上只读接口矩阵。
 */
function extractRoutes(file, text) {
  const lines = text.split(/\r?\n/);
  const prefixes = new Map([["app", ""]]);
  const routerRe = /(\w+)\s*=\s*APIRouter\(([\s\S]*?)\)/g;
  let routerMatch;
  while ((routerMatch = routerRe.exec(text))) {
    const prefixMatch = routerMatch[2].match(/prefix\s*=\s*["']([^"']+)["']/);
    if (prefixMatch) prefixes.set(routerMatch[1], prefixMatch[1]);
  }
  const decorators = [];
  const decRe = /@(\w+)\.(get|post|put|patch|delete|websocket)\(\s*["']([^"']*)["']/g;
  let decMatch;
  while ((decMatch = decRe.exec(text))) {
    const before = text.slice(0, decMatch.index);
    const line = before.split(/\r?\n/).length;
    const prefix = prefixes.get(decMatch[1]) ?? "";
    let full = `${prefix}${decMatch[3]}`.replaceAll(/\/+/g, "/");
    if (!full.startsWith("/")) full = `/${full}`;
    decorators.push({
      method: decMatch[2].toUpperCase(),
      path: full,
      file,
      line,
    });
  }
  return decorators;
}

/**
 * 主流程：收集测试、提取路由并输出三类机器可读文件。
 */
async function main() {
  await fs.mkdir(DATA, { recursive: true });
  const files = (await Promise.all(SCAN_DIRS.map((dir) => walk(dir)))).flat().sort();
  const appFiles = (await walk("backend/api/app", (file) => file.endsWith(".py"))).sort();
  const cases = [];
  const routes = [];
  let sequence = 0;
  for (const file of files) {
    const text = await fs.readFile(path.join(ROOT, file), "utf8");
    const hash = crypto.createHash("sha256").update(text).digest("hex").slice(0, 12);
    for (const item of extractTests(file, text)) {
      sequence += 1;
      const id = `TC-${String(sequence).padStart(4, "0")}`;
      cases.push({
        id,
        layer: layerOf(file),
        module: moduleOf(file, item.name),
        priority: priorityOf(file, item.name),
        source: `${file}:${item.line}`,
        test_name: item.name,
        execution_kind: "源码测试点",
        live_status: "未在本次线上浏览器流程执行",
        source_sha256_12: hash,
      });
    }
  }
  for (const file of appFiles) {
    const text = await fs.readFile(path.join(ROOT, file), "utf8");
    routes.push(...extractRoutes(file, text));
  }
  const byLayer = Object.entries(Object.groupBy(cases, (item) => item.layer))
    .map(([k, v]) => [k, v.length])
    .sort((a, b) => b[1] - a[1]);
  const byModule = Object.entries(Object.groupBy(cases, (item) => item.module))
    .map(([k, v]) => [k, v.length])
    .sort((a, b) => b[1] - a[1]);
  const byPriority = Object.entries(Object.groupBy(cases, (item) => item.priority))
    .map(([k, v]) => [k, v.length])
    .sort();
  const branchHead = process.env.CATALOG_BASELINE_HEAD || gitValue(["rev-parse", "HEAD"], "unknown");
  const branchName = process.env.CATALOG_BASELINE_LABEL || gitValue(["rev-parse", "--abbrev-ref", "HEAD"], "working-tree");
  const workingTreeDirty = process.env.CATALOG_WORKING_TREE_DIRTY === "1";
  const meta = {
    generated_at: new Date().toISOString(),
    branch_head: branchHead,
    branch_name: branchName,
    working_tree_dirty: workingTreeDirty,
    source_files: files.length,
    test_definitions: cases.length,
    api_routes: routes.length,
    by_layer: byLayer,
    by_module: byModule,
    by_priority: byPriority,
  };
  await fs.writeFile(path.join(DATA, "test-catalog.json"), JSON.stringify({ meta, cases, routes }, null, 2), "utf8");
  const headers = ["id", "priority", "module", "layer", "source", "test_name", "execution_kind", "live_status", "source_sha256_12"];
  const csvLines = [headers.join(",")];
  for (const item of cases) csvLines.push(headers.map((key) => csv(item[key])).join(","));
  await fs.writeFile(path.join(DATA, "test-catalog.csv"), `\uFEFF${csvLines.join("\n")}\n`, "utf8");
  const routeHeaders = ["method", "path", "file", "line"];
  const routeLines = [routeHeaders.join(",")];
  for (const route of routes) routeLines.push(routeHeaders.map((key) => csv(route[key])).join(","));
  await fs.writeFile(path.join(DATA, "api-route-matrix.csv"), `\uFEFF${routeLines.join("\n")}\n`, "utf8");
  await fs.writeFile(path.join(DATA, "catalog-meta.json"), JSON.stringify(meta, null, 2), "utf8");
  await fs.copyFile(path.join(DATA, "test-catalog.csv"), path.join(OUT, "full-test-cases.csv"));
  const layerRows = byLayer.map(([name, count]) => [name, count, `${(count / cases.length * 100).toFixed(1)}%`]);
  const moduleRows = byModule.map(([name, count]) => [name, count, `${(count / cases.length * 100).toFixed(1)}%`]);
  const groupedByModule = new Map();
  for (const item of cases) {
    if (!groupedByModule.has(item.module)) groupedByModule.set(item.module, []);
    groupedByModule.get(item.module).push(item);
  }
  const fullLines = [
    "# AI 测试与评估平台全量测试用例（源码测试点清单）",
    "",
    `- 生成时间：${meta.generated_at}`,
    `- 代码基线：\`${meta.branch_name}\`，HEAD \`${meta.branch_head}\`${meta.working_tree_dirty ? "（含工作树改动）" : "（干净提交）"}`,
    `- 扫描结果：${meta.source_files} 个测试文件，${meta.test_definitions} 个静态测试定义，${meta.api_routes} 条源码路由定义`,
    "- 完整机器可读文件：[full-test-cases.csv](full-test-cases.csv)、[data/test-catalog.json](data/test-catalog.json)",
    "- 说明：静态定义按源码中的 `def test_*`、`test(...)`、`it(...)` 抽取；pytest 参数化会在隔离执行时展开为更多实例。本清单是测试点追踪矩阵，不等同于本次线上浏览器实际执行数。",
    "",
    "## 分层统计",
    "",
    markdownTable(["层级", "数量", "占比"], layerRows),
    "",
    "## 业务域统计",
    "",
    markdownTable(["业务域", "数量", "占比"], moduleRows),
    "",
    "## 风险优先级",
    "",
    markdownTable(["优先级", "数量"], byPriority),
    "",
    "## 全量逐条测试点",
    "",
  ];
  for (const [module, items] of [...groupedByModule.entries()].sort((a, b) => b[1].length - a[1].length)) {
    fullLines.push(`### ${module}（${items.length}）`, "");
    for (const item of items) {
      fullLines.push(`- **${item.id}** [${item.priority}] \`${item.test_name}\` — ${item.layer}；源码 \`${item.source}\``);
    }
    fullLines.push("");
  }
  await fs.writeFile(path.join(OUT, "full-test-cases.md"), `${fullLines.join("\n").trimEnd()}\n`, "utf8");
  console.log(JSON.stringify(meta, null, 2));
}

await main();
