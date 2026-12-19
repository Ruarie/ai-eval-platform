import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const DATA = path.join(ROOT, "data");
const catalog = JSON.parse(await fs.readFile(path.join(DATA, "test-catalog.json"), "utf8"));

function csv(value) {
  const text = value == null ? "" : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function table(headers, rows) {
  return [
    `| ${headers.join(" | ")} |`,
    `| ${headers.map(() => "---").join(" | ")} |`,
    ...rows.map((row) => `| ${row.map((cell) => String(cell).replaceAll("|", "\\|").replaceAll("\n", "<br>")).join(" | ")} |`),
  ].join("\n");
}

const meta = catalog.meta;
const layerRows = meta.by_layer.map(([name, count]) => [name, count, `${(count / meta.test_definitions * 100).toFixed(1)}%`]);
const moduleRows = meta.by_module.map(([name, count]) => [name, count, `${(count / meta.test_definitions * 100).toFixed(1)}%`]);
const priorityRows = meta.by_priority.map(([name, count]) => [name, count]);
const layerCount = Object.fromEntries(meta.by_layer);

// 输出可直接用 Excel 打开的全量清单副本。
await fs.copyFile(path.join(DATA, "test-catalog.csv"), path.join(ROOT, "full-test-cases.csv"));

const byModule = new Map();
for (const item of catalog.cases) {
  if (!byModule.has(item.module)) byModule.set(item.module, []);
  byModule.get(item.module).push(item);
}
const fullLines = [
  "# AI 测试与评估平台全量测试用例（源码测试点清单）",
  "",
  `- 生成时间：${meta.generated_at}`,
  `- 代码基线：\`${meta.branch_name || "unknown"}\`，HEAD \`${meta.branch_head}\`${meta.working_tree_dirty ? "（含工作树改动）" : "（干净提交）"}`,
  `- 扫描结果：${meta.source_files} 个测试文件，${meta.test_definitions} 个静态测试定义，${meta.api_routes} 条源码路由定义`,
  "- 完整机器可读文件：[full-test-cases.csv](full-test-cases.csv)、[data/test-catalog.json](data/test-catalog.json)",
  "- 说明：静态定义按源码中的 `def test_*`、`test(...)`、`it(...)` 抽取；pytest 参数化会在隔离执行时展开为更多实例。本清单是测试点追踪矩阵，不等同于本次线上浏览器实际执行数。",
  "",
  "## 分层统计",
  "",
  table(["层级", "数量", "占比"], layerRows),
  "",
  "## 业务域统计",
  "",
  table(["业务域", "数量", "占比"], moduleRows),
  "",
  "## 风险优先级",
  "",
  table(["优先级", "数量"], priorityRows),
  "",
  "## 全量逐条测试点",
  "",
];
for (const [module, items] of [...byModule.entries()].sort((a, b) => b[1].length - a[1].length)) {
  fullLines.push(`### ${module}（${items.length}）`, "");
  for (const item of items) {
    fullLines.push(`- **${item.id}** [${item.priority}] \`${item.test_name}\` — ${item.layer}；源码 \`${item.source}\``);
  }
  fullLines.push("");
}
await fs.writeFile(path.join(ROOT, "full-test-cases.md"), `${fullLines.join("\n")}\n`, "utf8");

// 本次线上浏览器实际执行/尝试的功能用例。
const liveCases = [
  {
    id: "LIVE-01", priority: "P0", module: "环境与部署", title: "生产服务健康与就绪",
    precondition: "线上 47.119.132.83 可访问", steps: "GET /api/health、GET /api/ready；SSH 只读查看容器状态",
    expected: "健康与就绪均 200，数据库/Redis 正常，关键容器运行",
    actual: "两项均 200；database=ok、redis=ok；api/worker/runner/media-mcp/lightrag/postgres/redis 健康",
    status: "通过", evidence: "data/unauth-api-audit.json；SSH 只读输出",
  },
  {
    id: "LIVE-02", priority: "P1", module: "登录", title: "登录页、API 状态与表单渲染",
    precondition: "未登录", steps: "打开 /login，等待表单完成入场，检查输入框、按钮与 API 状态",
    expected: "标题正确、API 正常、用户名/密码/记住我/登录按钮可见且无横向溢出",
    actual: "页面正常渲染；form 372.8×337.2；无页面横向溢出",
    status: "通过", evidence: "evidence/01-login-final.png；data/login-validation.json",
  },
  {
    id: "LIVE-03", priority: "P0", module: "登录", title: "空表单字段校验",
    precondition: "登录页未填写用户名与密码", steps: "清空两个输入并点击登录",
    expected: "不跳转，分别提示请输入用户名、请输入密码",
    actual: "停留 /login，快照显示“请输入用户名”“请输入密码”",
    status: "通过", evidence: "data/login-validation.json；ego/round-22-login-final.mjs",
  },
  {
    id: "LIVE-04", priority: "P0", module: "登录", title: "错误凭据被拒绝",
    precondition: "登录页可用", steps: "提交错误的管理员口令",
    expected: "返回通用错误提示，不暴露账号是否存在",
    actual: "停留登录页并显示“用户名或密码错误，请重新输入”",
    status: "通过", evidence: "ego/round-03-login-flow.mjs；后续现场快照",
  },
  {
    id: "LIVE-05", priority: "P0", module: "登录", title: "成功登录、记住用户名与安全 returnTo",
    precondition: "临时成员账号已创建", steps: "从 /login?returnTo=/cases 输入正确账号密码并登录",
    expected: "跳到 /cases；HttpOnly Cookie 不被 JS 读取；localStorage 只记用户名与主题",
    actual: "跳转 /cases；document.cookie 为空；localStorage 仅 ai-eval 相关用户名/主题键",
    status: "通过", evidence: "data/member-login-rbac.json",
  },
  {
    id: "LIVE-06", priority: "P0", module: "认证守卫", title: "未登录访问受保护页面",
    precondition: "已退出登录", steps: "访问 /cases",
    expected: "跳 /login?returnTo=/cases",
    actual: "精确跳转 /login?returnTo=/cases",
    status: "通过", evidence: "data/logout-relogin.json",
  },
  {
    id: "LIVE-07", priority: "P0", module: "登录安全", title: "拒绝外部 returnTo",
    precondition: "未登录", steps: "访问 returnTo=https://evil.example/phish 并完成成员登录",
    expected: "不得跳外部域名，成员回落到 /agent",
    actual: "最终 URL 为 http://47.119.132.83/agent，外部回跳未生效",
    status: "通过", evidence: "data/logout-relogin.json",
  },
  {
    id: "LIVE-08", priority: "P1", module: "认证", title: "退出确认与退出后状态",
    precondition: "成员已登录", steps: "点击退出登录，确认弹窗后点击确认退出",
    expected: "弹出明确确认；确认后清除会话并回到登录页",
    actual: "出现“退出登录？”确认弹窗；确认后到 /login",
    status: "通过", evidence: "data/logout-relogin.json",
  },
  {
    id: "LIVE-09", priority: "P1", module: "三端入口", title: "按角色落地页",
    precondition: "管理员与成员均可登录", steps: "分别访问根路径 /",
    expected: "admin → /admin；member → /agent",
    actual: "两类角色分别进入 /admin 与 /agent",
    status: "通过", evidence: "data/admin-session.json；data/member-login-rbac.json",
  },
  {
    id: "LIVE-10", priority: "P0", module: "权限控制", title: "成员调用管理员/Owner 接口被拒绝",
    precondition: "member 已登录", steps: "GET 7 个 admin/owner 接口，并 POST /api/users",
    expected: "均由服务端返回 403 DENIED",
    actual: "admin overview/settings/audit/workspace-guards、mcp media-config、owner overview、users activity 及创建用户全部 403 DENIED",
    status: "通过", evidence: "data/member-login-rbac.json",
  },
  {
    id: "LIVE-11", priority: "P0", module: "路由权限", title: "成员直访管理路由被拦截",
    precondition: "member 已登录", steps: "直访 /admin、/owner、/owner/members、/mcp、/dispatch",
    expected: "重定向到成员首页，不渲染管理数据",
    actual: "全部回到 /agent；侧栏不含管理/Owner 分组",
    status: "通过", evidence: "data/member-login-rbac.json",
  },
  {
    id: "LIVE-12", priority: "P0", module: "隐私", title: "成员目录字段分级",
    precondition: "member 已登录", steps: "读取 GET /api/users?limit=200",
    expected: "非本人 email、last_login_at、last_login_ip 均为空",
    actual: "18 个账号中，非本人三项有值数量均为 0；本人记录保留",
    status: "通过", evidence: "data/member-login-rbac.json",
  },
  {
    id: "LIVE-13", priority: "P0", module: "凭据安全", title: "协议档不回显密钥",
    precondition: "member 已登录", steps: "读取 /api/profiles 并检查字段",
    expected: "只返回 has_api_key 等布尔状态，不返回 API Key 密文或明文",
    actual: "1 个平台协议档可见；has_api_key=true；未发现 api_key/encrypted_api_key/secret_key/password 原值字段",
    status: "通过", evidence: "data/member-crud-ui.json",
  },
  {
    id: "LIVE-14", priority: "P1", module: "页面巡检", title: "管理员 24 个路由桌面端渲染",
    precondition: "admin 会话", steps: "逐页打开导航与管理页面，检查标题、加载、错误提示和横向溢出",
    expected: "24 页均加载完成，无错误页和页面级横向溢出",
    actual: "24/24 加载完成；无错误提示；0 页横向溢出",
    status: "通过", evidence: "data/route-sweep.json；evidence/route-*.png",
  },
  {
    id: "LIVE-15", priority: "P0", module: "API 契约", title: "管理员登录态 GET 路由巡检",
    precondition: "admin 会话", steps: "对源码 101 个 GET 路由模板发起只读请求；参数占位用不存在 ID",
    expected: "无 401/5xx/敏感泄漏；缺参数为 400 VALIDATION；不存在资源为 404 NOT_FOUND",
    actual: "47×200、9×400 VALIDATION、44×404 NOT_FOUND、1 个 MCP 健康探测主动跳过；0×5xx、0 泄漏",
    status: "通过", evidence: "data/auth-api-audit.json",
  },
  {
    id: "LIVE-16", priority: "P0", module: "账号", title: "弱口令、开户与重复用户名校验",
    precondition: "admin 会话", steps: "提交弱口令、新成员、重复新成员",
    expected: "弱口令 400；开户 201 且角色 member、不强制改密；重复 400；响应不含哈希",
    actual: "弱口令 400；开户 201；must_change_password=false；重复 400；无哈希泄漏",
    status: "通过", evidence: "data/temp-member-create.json",
  },
  {
    id: "LIVE-17", priority: "P1", module: "个人记忆", title: "记忆创建、页面展示、乐观锁冲突与撤回",
    precondition: "member 会话", steps: "创建→列表→/memories 页面→错误版本更新→正确更新→删除→列表复核",
    expected: "创建 201、列表可见；错版本 409 CONCURRENCY；正确更新 200；撤回 204 且不再列出",
    actual: "全部符合预期；页面截图可见临时记忆",
    status: "通过", evidence: "data/member-crud-ui.json；evidence/09-memories.png",
  },
  {
    id: "LIVE-18", priority: "P0", module: "工作区", title: "工作区/文件 CRUD、路径穿越、会话绑定与彻底清理",
    precondition: "member 会话", steps: "建工作区与同名冲突→建目录/文件→读写改名→../ 读取→绑定会话转团队共享→软删+purge",
    expected: "CRUD 正常；同名 400；穿越 400；绑定会话转团队 400；purge 成功且无残留目录",
    actual: "全部符合预期；residual_dir=false；页面可见临时工作区",
    status: "通过", evidence: "data/member-crud-ui.json；evidence/09-workspaces.png",
  },
  {
    id: "LIVE-19", priority: "P1", module: "用例工作台", title: "用例集创建、保存、版本冲突与删除",
    precondition: "member 会话", steps: "创建空集→保存 1 条用例→用旧 revision 再写→读详情→删除",
    expected: "保存 200、旧 revision 返回 409、详情含 1 条用例、删除 204 后 404",
    actual: "全部符合预期；临时用例集已软删除",
    status: "通过", evidence: "data/member-crud-ui.json",
  },
  {
    id: "LIVE-20", priority: "P0", module: "受控试点", title: "内置合成需求解析",
    precondition: "member 已登录", steps: "在 /pilot 选择“成员邀请与权限”并点击解析并继续",
    expected: "解析出编号需求且进入生成阶段",
    actual: "解析出 4 条编号需求、165 字符，页面进入“生成候选用例”",
    status: "通过", evidence: "ego/round-10c-pilot-after-parse.mjs 现场输出",
  },
  {
    id: "LIVE-21", priority: "P0", module: "真实模型", title: "Worker 真实生成 20 条目标候选",
    precondition: "平台协议档可用，目标上限选 20", steps: "点击开始生成并等待真实作业终态",
    expected: "queued→running→succeeded，返回不超过 20 条且保留来源线索",
    actual: "作业 1420cab1… 8.3 秒完成；返回 14 条候选；4 条需求均有关联线索；6 大策略完备",
    status: "通过", evidence: "data/pilot-start.json；data/pilot-save-complete.json；evidence/11-pilot-saved-complete.png",
  },
  {
    id: "LIVE-22", priority: "P0", module: "受控试点", title: "候选保存为待确认草稿",
    precondition: "14 条候选已返回且全部选中", steps: "点击保存为草稿",
    expected: "只创建待确认草稿，不自动入库；返回草稿 ID、14 条、修订号 1",
    actual: "草稿 6c99d0f2… 创建成功；14 条、revision=1、status=generated",
    status: "通过", evidence: "data/pilot-save-complete.json；data/pilot-case-workbench.json",
  },
  {
    id: "LIVE-23", priority: "P1", module: "受控试点", title: "试点页 Excel 下载",
    precondition: "试点草稿已保存", steps: "点击导出 Excel 并等待下载完成",
    expected: "下载合法 xlsx 文件名与内容",
    actual: "下载“成员邀请与权限 · 试点草稿.xlsx”，8234 字节",
    status: "通过", evidence: "data/pilot-export.json；evidence/pilot-export.xlsx",
  },
  {
    id: "LIVE-24", priority: "P1", module: "导出", title: "完整用例工作台 XLSX/XMind 导出",
    precondition: "14 条草稿存在", steps: "调用 fmt=xlsx、fmt=xmind，再试 fmt=csv",
    expected: "前两者 200 且内容类型正确；非法格式 400 VALIDATION",
    actual: "xlsx 8234 字节（工作表 A1:M15）、xmind 1934 字节、csv 400 VALIDATION",
    status: "通过", evidence: "data/pilot-case-workbench.json；evidence/cases-export.xlsx；evidence/cases-export.xmind",
  },
  {
    id: "LIVE-25", priority: "P1", module: "用例工作台", title: "试点草稿进入完整工作台",
    precondition: "试点草稿已保存", steps: "点击在完整工作台打开并核对列表与详情",
    expected: "进入 /cases?set_id=…，显示 14 条业务字段用例与策略统计",
    actual: "14 条用例全部显示；6 大策略计数 4/3/3/2/1/1；页面无横向溢出",
    status: "通过", evidence: "data/pilot-case-workbench.json；data/mobile-cases-recheck.json；evidence/14-pilot-case-workbench.png",
  },
  {
    id: "LIVE-26", priority: "P2", module: "受控试点", title: "试点证据仅保存当前浏览器",
    precondition: "试点流程完成", steps: "填写价值/意愿/耗时/阻力/补充说明并保存记录",
    expected: "写入浏览器本地历史，不发送到不存在的线上反馈 API",
    actual: "新增 ai-eval:pilot-runs-v1；记录含 14/14、草稿 ID 与反馈；清理时已移除",
    status: "通过（说明：与当前本地服务端反馈契约不一致）", evidence: "data/pilot-feedback.json；evidence/13-pilot-feedback.png",
  },
  {
    id: "LIVE-27", priority: "P1", module: "全局搜索", title: "Ctrl+K 正向/无结果搜索",
    precondition: "member 已登录且存在用例集", steps: "Ctrl+K 打开；搜“成员邀请”；再搜不存在随机词",
    expected: "正向返回用例集结果；反向显示明确无结果；Esc 可关闭",
    actual: "返回 2 个同名试点草稿（14/17 条）；无结果查询显示“没有找到…”",
    status: "通过", evidence: "data/search-ui-recheck.json；evidence/17-global-search-positive.png",
  },
  {
    id: "LIVE-28", priority: "P2", module: "通知", title: "通知入口只读打开",
    precondition: "member 已登录", steps: "点击顶栏通知铃铛，不执行已读写入",
    expected: "展示通知弹层；无通知时显示暂无通知",
    actual: "弹层展示“暂无通知”和查看全部通知入口",
    status: "通过", evidence: "evidence/16-notifications.png",
  },
  {
    id: "LIVE-29", priority: "P1", module: "兼容入口", title: "旧 /tasks 深链映射",
    precondition: "member 已登录", steps: "访问 /tasks?task_id=legacy-qa-001",
    expected: "映射到 /cases?view=records&record_task_id=…",
    actual: "URL 精确映射并打开用例页生成记录面板",
    status: "通过", evidence: "data/search-notify-legacy.json",
  },
  {
    id: "LIVE-30", priority: "P0", module: "WebSocket", title: "WS v2 握手与短票单次消费",
    precondition: "member 已登录", steps: "POST /api/auth/ws-ticket；用同票连续建立两次 /ws/agent/v2",
    expected: "首次可打开；同票复用被拒绝",
    actual: "首次 opened=true 并正常关闭 1000；复用同票 opened=false/close 1006",
    status: "通过", evidence: "data/websocket-auth.json",
  },
  {
    id: "LIVE-31", priority: "P1", module: "WebSocket", title: "旧 /ws/agent 兼容握手",
    precondition: "member 已登录且短票签发 200", steps: "使用新短票连接旧 /ws/agent",
    expected: "当前本地契约仍暴露旧路由；应可握手或在停用前给出明确契约",
    actual: "线上旧路由握手失败（opened=false，浏览器 close 1006）",
    status: "失败/兼容风险", evidence: "data/websocket-auth.json",
  },
  {
    id: "LIVE-32", priority: "P2", module: "响应式/主题", title: "成员端 390×844 深色主题 8 页巡检",
    precondition: "member 已登录；设备视口 390×844", steps: "切换深色并访问 pilot/cases/agent/model-compare/case-quality/usage/kb/datasets/catalog",
    expected: "8 页无文档级横向溢出，导航按钮可见，可恢复浅色",
    actual: "8/8 documentWidth=390，无页面级溢出；移动导航按钮均可见；截图留存",
    status: "通过", evidence: "data/mobile-dark.json；evidence/15-mobile-dark-*.png",
  },
  {
    id: "LIVE-33", priority: "P2", module: "响应式/主题", title: "管理员/Owner 端 390×844 深色主题 9 页巡检",
    precondition: "admin 会话；设备视口 390×844", steps: "访问 admin/owner/members/audit/profiles/users/mcp/dispatch 等 9 页",
    expected: "无错误页、无文档级横向溢出，主题可恢复",
    actual: "9/9 无错误、无横向溢出；主题恢复 light",
    status: "通过", evidence: "data/admin-mobile.json；evidence/20-admin-mobile-dark-*.png",
  },
  {
    id: "LIVE-34", priority: "P1", module: "成员管理", title: "Owner 成员目录搜索过滤",
    precondition: "admin 会话，存在临时成员", steps: "在 /owner/members 搜索 qa-full-20261219",
    expected: "仅显示匹配成员，其他成员行隐藏",
    actual: "过滤为 true，页面只保留临时成员命中",
    status: "通过", evidence: "data/admin-mobile.json；evidence/20-owner-members-search.png",
  },
  {
    id: "LIVE-35", priority: "P0", module: "测试清理", title: "临时资产回收与停用账号验证",
    precondition: "测试流程完成", steps: "删除试点草稿；撤回记忆；purge 工作区/会话；停用临时成员再尝试登录",
    expected: "资产不可见/彻底清理；停用账号登录 401；浏览器恢复登录页与浅色主题",
    actual: "草稿 204/后 404；记忆与工作区已清除；账号 disabled=true；登录 401 UNAUTHORIZED；本地反馈键移除、Cookie 清除",
    status: "通过", evidence: "data/cleanup.json；data/member-crud-ui.json",
  },
  {
    id: "LIVE-36", priority: "P0", module: "未登录安全", title: "未登录 GET 路由批量拒绝",
    precondition: "无 Cookie", steps: "对 84 个源码 GET 路由模板发起未登录只读请求",
    expected: "除 health/ready 外均应 401；不得泄漏敏感字段或 5xx",
    actual: "80×401 UNAUTHORIZED、2×200（health/ready）、2 个当前未部署 pilot 接口 404；0 泄漏、0×5xx",
    status: "通过", evidence: "data/unauth-api-audit.json",
  },
];

const headers = ["id", "priority", "module", "title", "precondition", "steps", "expected", "actual", "status", "evidence"];
const liveCsv = [headers.join(","), ...liveCases.map((row) => headers.map((key) => csv(row[key])).join(","))].join("\n");
await fs.writeFile(path.join(ROOT, "live-test-cases.csv"), `\uFEFF${liveCsv}\n`, "utf8");

const passed = liveCases.filter((item) => item.status.startsWith("通过")).length;
const failed = liveCases.filter((item) => item.status.startsWith("失败")).length;
const notExecuted = [
  ["NEX-01", "API 隔离全量", `${layerCount["API 集成/事务"]} 个源码测试点，需临时 SQLite/PostgreSQL 与隔离数据目录；本次未用生产库跑大面积写/并发单测。`],
  ["NEX-02", "Worker / Runner / LightRAG / media MCP", `${layerCount["Worker/后台作业"] + layerCount["Runner/沙箱"] + layerCount["LightRAG 适配"] + layerCount["媒体 MCP"]} 个源码测试点，需隔离任务队列、Linux/bwrap 沙箱、LightRAG 引擎与 MCP 进程。`],
  ["NEX-03", "部署脚本与 CI 契约", `${layerCount["部署/运维"]} 个部署单测需临时 Git/Docker/Compose 环境，无法对生产主机做破坏性演练。`],
  ["NEX-04", "前端单测与原仓库 E2E", `${layerCount["前端单元/组件"]} 个单元/组件测试与 ${layerCount["前端浏览器 E2E"]} 个 Playwright 源码测试点需本地构建和夹具；本次用 ego-browser 执行了线上冒烟子集。`],
  ["NEX-05", "安全边界/并发/迁移", "SSRF、沙箱 userns、限流字典容量、PG 行锁/咨询锁、迁移回退再升级等，必须隔离 Linux/PostgreSQL 环境执行。"],
  ["NEX-06", "上传与大数据边界", "50MB 上传、Excel/CSV 严格解析、DOCX/PDF/Office ZIP 预算、KB 20MiB/10000 行等未向生产大批量投喂。"],
  ["NEX-07", "知识库真实索引/检索/图谱", "KB 页面只读加载通过；未在生产创建大文档、触发真实索引或外部检索计费。"],
  ["NEX-08", "AI 评审/双模型对比/多轮 Agent", "仅执行一条 20 目标真实模型生成以控制成本；未继续触发 AI 评审、双模型对比和长对话工具链。"],
];
const notExecutedLines = notExecuted.map(([id, scope, reason]) => `| ${id} | ${scope} | ${reason} |`);

const reportLines = [
  "# 线上自动化测试执行报告",
  "",
  `- 执行日期：2026-12-19（Asia/Shanghai）`,
  "- 目标环境：http://47.119.132.83/",
  "- 浏览器：ego-browser（ego lite），桌面 1536×740 与移动 390×844，浅色/深色主题",
  "- 测试方式：真实线上页面交互 + 页面上下文请求 + SSH 只读运行状态核对",
  `- 结果汇总：已执行/尝试 **${liveCases.length}** 条；通过 **${passed}**；失败/兼容风险 **${failed}**；另有 8 类高成本或破坏性测试保留在隔离环境执行`,
  "",
  "## 环境基线",
  "",
  table(["项目", "观测值"], [
    ["Web", "http://47.119.132.83/，Nginx，前端页显示构建版本 6aec859b（12/18）"],
    ["API 健康", "commit=df8e228a1b3ce7311e97906e7b5d5fa900c9c0ad，build_time=2026-12-18T03:29:21Z"],
    ["就绪检查", "status=ok，database=ok，redis=ok"],
    ["SSH 只读核对", "服务器源码工作树 HEAD=6aec859b；api/worker/runner/media-mcp/lightrag/postgres/redis 容器健康"],
    ["当前本地代码", "分支 feat/pilot-readiness，HEAD=7e2a0afc，工作树有未提交/未跟踪改动；origin/main 本地引用为 1b58f84e"],
    ["账号与数据策略", "新建专用临时 member 执行权限/CRUD/试点测试，结束后停用；所有可删除测试资产均回收"],
  ]),
  "",
  "## 执行结果",
  "",
  table(
    ["用例", "级别", "模块", "标题", "结果", "证据"],
    liveCases.map((row) => [row.id, row.priority, row.module, row.title, row.status, row.evidence]),
  ),
  "",
  "> 状态为“通过（说明：…）”的用例表示功能本身通过，但暴露了版本或契约差异，详见 [findings.md](findings.md)。",
  "",
  "## 未执行范围",
  "",
  table(["编号", "范围", "未在本次线上执行的原因"], notExecuted.map((row) => row)),
  "",
  "## 产物与证据",
  "",
  "- 全量源码测试点：[full-test-cases.md](full-test-cases.md)、[full-test-cases.csv](full-test-cases.csv)",
  "- 线上功能用例（含步骤/预期/实际）：[live-test-cases.csv](live-test-cases.csv)",
  "- 原始结构化结果：[data/](data/)；页面与导出证据：[evidence/](evidence/)；可复现 ego 脚本：[ego/](ego/)",
  "- 风险与版本差异：[findings.md](findings.md)",
  "",
  "## 清理结果",
  "",
  "- 真实模型试点草稿：删除 204，随后查询 404。",
  "- 临时用例集：删除 204，随后查询 404；临时工作区软删后 purge 成功且 `residual_dir=false`；临时记忆撤回后不再列出；绑定会话删除成功。",
  "- 临时账号 `qa-full-20261219`：已停用（`disabled=true`），停用后登录返回 401 `UNAUTHORIZED`。平台无删除账号 API，故保留停用审计行而不做绕过 Alembic 的物理删库。",
  "- ego-browser：已清除本平台 Cookie，移除本次 `ai-eval:pilot-runs-v1` 本地记录，恢复浅色主题与记住用户名 `admin`，并关闭本轮 TaskSpace。",
  "",
];
await fs.writeFile(path.join(ROOT, "live-execution-report.md"), `${reportLines.join("\n")}\n`, "utf8");

const findings = `# 线上测试发现与风险

## F-01（高）线上前后端版本不一致，且与当前本地代码基线不一致

- 线上前端登录页显示构建版本 \`6aec859b\`，Web 静态文件构建于 2026-12-18。
- 线上 \`/api/health\` 返回 API 提交 \`df8e228a1b3ce7311e97906e7b5d5fa900c9c0ad\`，构建时间 2026-12-18T03:29:21Z。
- SSH 只读核对：\`/opt/ai-eval-platform\` 工作树 HEAD 为 \`6aec859b\`，并存在未跟踪的 \`.deploy-mode\`。
- 本次审计开始时，本地工作树为 \`feat/pilot-readiness\` HEAD \`7e2a0afc\`（已有 63 项未提交/未跟踪变更），\`origin/main\` 本地引用为 \`1b58f84e\`。

**影响**：无法把本次线上通过结果直接等同于“当前本地分支全量通过”；前端/API 也可能存在接口契约错位。建议发布前固定同一提交，核对 GHCR 镜像 tag、Web dist 构建版本、API 健康 commit 与服务器部署标记四者一致。

## F-02（中）受控试点的反馈契约与当前本地代码不一致

- 线上存在 \`/pilot\` 页面，试点反馈保存到浏览器 \`localStorage['ai-eval:pilot-runs-v1']\`，页面明确写“仅保存在当前浏览器”。
- 当前本地代码新增的 \`GET /api/pilot/feedback/mine\` 与 \`GET /api/pilot/feedback/summary\` 在线上均返回 404；\`POST /api/pilot/feedback\` 也没有部署。

**影响**：若当前产品目标是服务端持久化试点反馈、管理员聚合和跨设备复盘，则线上版本尚未具备该能力；当前线上只能算浏览器本地演练版。该项与 F-01 同源，部署一致后应复验。

## F-03（中）旧 \`/ws/agent\` 握手失败，仅 \`/ws/agent/v2\` 可用

- 轮换新短票后，\`/ws/agent/v2\` 首次握手成功，复用同票失败，符合单次短票语义。
- 同一 member 账号用全新短票连接旧 \`/ws/agent\` 时握手失败（浏览器 \`onerror\`，close code 1006）。

**影响**：当前本地代码仍保留旧 WS 路由并约定停用/改密时关闭旧连接；若旧客户端仍需兼容，需要修复或明确下线版本。若线上三端分支已经正式删除旧协议，则应同步当前本地契约与迁移说明。

## 观察项（非缺陷）

- \`GET /api/profiles/reasoning-templates\` 不带 \`provider/protocol/model\` 时返回 400 \`VALIDATION\`，字段提示完整，属于必填查询参数校验。
- 线上成员访问管理/ Owner API 均被服务端以 403 \`DENIED\` 拒绝，直访管理路由回到 \`/agent\`；成员目录隐藏他人 email、最近登录时间与 IP；协议档不返回密钥原文。
- \`/api/admin/overview\`、\`/api/mcp/health-check\` 等 GET 巡检中，MCP 健康探测因可能触发外部检查而主动跳过，不计为通过或失败。
- 真实模型试点运行产生一次外部模型调用（目标 20 条，实际 14 条，8.3 秒完成）；所有测试资产已回收。
`;
await fs.writeFile(path.join(ROOT, "findings.md"), findings, "utf8");

const readme = `# 2026-12-19 全量测试用例与线上 ego-browser 执行包

## 先看什么

1. [live-execution-report.md](live-execution-report.md)：本次线上执行汇总、结果与清理状态。
2. [findings.md](findings.md)：版本漂移、试点契约不一致与 WS 兼容风险。
3. [full-test-cases.md](full-test-cases.md) / [full-test-cases.csv](full-test-cases.csv)：基于当前项目代码抽取的 ${meta.test_definitions} 个全量测试点。
4. [live-test-cases.csv](live-test-cases.csv)：${liveCases.length} 条线上功能用例的前置、步骤、预期、实际与证据。
5. [evidence/](evidence/)：截图、下载的 XLSX/XMind 证据；[data/](data/)：原始 JSON 结果；[ego/](ego/)：本次 ego-browser 自动化脚本。

## 复现

\`\`\`powershell
# 重新生成测试点清单（不访问网络）
node qa-artifacts/live-20261219/build_catalog.mjs

# 重新生成本报告
node qa-artifacts/live-20261219/generate_reports.mjs
\`\`\`

ego 脚本按 \`round-01\` 到 \`round-23\` 顺序记录了本次线上操作。脚本从工作区外的临时凭据文件读取登录信息，仓库内不保存密码、JWT 或 API Key。
`;
await fs.writeFile(path.join(ROOT, "README.md"), readme, "utf8");

console.log(JSON.stringify({
  full_test_cases: catalog.cases.length,
  live_cases: liveCases.length,
  live_passed: passed,
  live_failed: failed,
  not_executed_groups: notExecuted.length,
  files: [
    "README.md",
    "full-test-cases.md",
    "full-test-cases.csv",
    "live-test-cases.csv",
    "live-execution-report.md",
    "findings.md",
  ],
}, null, 2));
