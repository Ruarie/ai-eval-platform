import fs from "node:fs/promises";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const base = "http://47.119.132.83";
const created = {
  memory_id: null,
  memory_version: null,
  memory_revoked: false,
  workspace_id: null,
  workspace_soft_deleted: false,
  workspace_purged: false,
  session_id: null,
  session_deleted: false,
  case_set_id: null,
  case_set_deleted: false,
};
const steps = [];
const screenshots = [];

/**
 * 发送请求并归一化响应，业务失败时记录状态而不中断后续收尾。
 */
async function request(method, path, body = undefined) {
  const init = {
    method,
    headers: { Accept: "application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*" },
    timeout: 15000,
  };
  if (body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  try {
    const response = await page.fetch(path, init);
    let json = null;
    try {
      json = JSON.parse(response.body);
    } catch {
      json = null;
    }
    return {
      status: response.status,
      content_type: response.headers?.["content-type"] ?? null,
      code: json?.code ?? null,
      json,
      bytes: typeof response.body === "string" ? response.body.length : 0,
    };
  } catch (error) {
    return {
      status: "ERR",
      content_type: null,
      code: "BROWSER_FETCH_ERROR",
      error: String(error).slice(0, 240),
      json: null,
      bytes: 0,
    };
  }
}

/**
 * 将步骤结果压缩写入证据，避免正文或凭据进入报告。
 */
function record(name, result, extra = {}) {
  steps.push({
    name,
    status: result.status,
    code: result.code,
    content_type: result.content_type ?? null,
    bytes: result.bytes ?? 0,
    ...extra,
  });
  return result;
}

/**
 * 等待当前页面出现指定文本或业务对象名称。
 */
async function waitForText(pattern, timeout = 10000) {
  return page.waitForFunction(
    (source) => new RegExp(source).test(document.body.innerText || ""),
    pattern,
    { timeout },
  ).catch(() => false);
}

async function screenshot(name) {
  const file = `D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/${name}`;
  await page.screenshot({ path: file });
  screenshots.push(file);
}

// 0. 核对成员可见协议档结构，不读取或输出任何密钥原文。
const profiles = await request("GET", "/api/profiles");
const profileItems = Array.isArray(profiles.json) ? profiles.json : profiles.json?.items;
const profileEvidence = {
  status: profiles.status,
  count: Array.isArray(profileItems) ? profileItems.length : null,
  keys: Array.isArray(profileItems)
    ? [...new Set(profileItems.flatMap((item) => Object.keys(item)))].sort()
    : [],
  raw_secret_fields: profiles.bytes > 0
    && /"(api_key|encrypted_api_key|secret_key|password)"\s*:\s*"[^"]+/.test(JSON.stringify(profiles.json)),
  profiles: Array.isArray(profileItems)
    ? profileItems.map((item) => ({
        id: item.id,
        name: item.name,
        protocol: item.protocol,
        visibility: item.visibility,
        is_default: item.is_default,
        enabled: item.enabled,
        usages: item.usages,
        has_api_key: Boolean(item.has_api_key ?? item.api_key_set),
      }))
    : [],
};

// 1. 个人记忆：创建、列表、页面展示、乐观锁冲突、更新、撤回。
const memTitle = "QA 全量测试临时记忆 20261219";
const memCreate = record("memory_create", await request("POST", "/api/agent/memories", {
  title: memTitle,
  content: "仅用于自动验证，执行后立即撤回。",
  category: "fact",
}));
created.memory_id = memCreate.json?.id ?? null;
created.memory_version = memCreate.json?.version ?? null;

let memListFound = false;
let memUpdateStatus = null;
let memStaleStatus = null;
let memListAfterDelete = null;
if (created.memory_id) {
  const memList = await request("GET", "/api/agent/memories?q=QA");
  memListFound = Boolean(memList.json?.items?.some((item) => item.id === created.memory_id));
  record("memory_list", memList, { found: memListFound });
  await page.goto(`${base}/memories`);
  await waitForText(memTitle);
  await screenshot("09-memories.png");

  const stale = await request("PUT", `/api/agent/memories/${created.memory_id}`, {
    title: memTitle,
    content: "错误版本的覆盖尝试",
    category: "fact",
    version: 999999,
  });
  memStaleStatus = record("memory_update_stale_version", stale, { expected: "409 CONCURRENCY" }).status;

  const updated = await request("PUT", `/api/agent/memories/${created.memory_id}`, {
    title: memTitle,
    content: "更新后的自动验证内容。",
    category: "fact",
    version: created.memory_version,
  });
  memUpdateStatus = record("memory_update", updated).status;
  if (updated.status === 200 && updated.json?.version) created.memory_version = updated.json.version;
}

// 2. 工作区、目录文件、绑定会话、团队共享保护与彻底清理。
const workspaceName = "qa-临时工作区-20261219";
const wsCreate = record("workspace_create", await request("POST", "/api/workspaces", {
  name: workspaceName,
  kind: "local",
}));
created.workspace_id = wsCreate.json?.id ?? null;
let workspaceFilesOk = false;
let workspaceTraversalStatus = null;
let boundSessionTeamStatus = null;

if (created.workspace_id) {
  const wid = created.workspace_id;
  record("workspace_duplicate_rejected", await request("POST", "/api/workspaces", {
    name: workspaceName,
    kind: "local",
  }));
  record("workspace_folder_create", await request("POST", `/api/workspaces/${wid}/files`, {
    path: "",
    name: "docs",
  }));
  record("workspace_file_create", await request("POST", `/api/workspaces/${wid}/files/file`, {
    path: "docs",
    name: "temp.txt",
    content: "第一版",
  }));
  const read1 = await request("GET", `/api/workspaces/${wid}/files/content?path=docs%2Ftemp.txt`);
  record("workspace_file_read_create", read1, { contains_expected: String(read1.json?.content ?? "").includes("第一版") });
  record("workspace_file_update", await request("PUT", `/api/workspaces/${wid}/files/content`, {
    path: "docs/temp.txt",
    content: "第二版",
  }));
  record("workspace_file_rename", await request("PATCH", `/api/workspaces/${wid}/files/rename`, {
    path: "docs/temp.txt",
    new_name: "renamed.txt",
  }));
  const read2 = await request("GET", `/api/workspaces/${wid}/files/content?path=docs%2Frenamed.txt`);
  workspaceFilesOk = read2.status === 200 && String(read2.json?.content ?? "").includes("第二版");
  record("workspace_file_read_after_rename", read2, { contains_updated: workspaceFilesOk });
  const traversal = await request("GET", `/api/workspaces/${wid}/files/content?path=..%2Fsecret.txt`);
  workspaceTraversalStatus = record("workspace_traversal_rejected", traversal, { expected: "400 VALIDATION" }).status;

  const session = record("bound_session_create", await request("POST", "/api/sessions", {
    title: "QA 临时绑定会话 20261219",
    visibility: "private",
    workspace_id: wid,
    scope_path: "docs",
  }));
  created.session_id = session.json?.id ?? null;
  if (created.session_id) {
    const share = await request("PUT", `/api/sessions/${created.session_id}/sharing`, { visibility: "team" });
    boundSessionTeamStatus = record("bound_session_team_share_rejected", share, { expected: "400 VALIDATION" }).status;
  }

  await page.goto(`${base}/workspaces`);
  await waitForText(workspaceName);
  await screenshot("09-workspaces.png");
}

// 3. 用例集：创建、保存用例、版本冲突、导出、页面展示、删除。
const caseSetName = "QA-临时用例集-20261219";
const caseSetCreate = record("case_set_create", await request("POST", "/api/case-sets", {
  name: caseSetName,
}));
created.case_set_id = caseSetCreate.json?.id ?? null;
let caseSetRevision = caseSetCreate.json?.revision ?? 0;
let caseDetailOk = false;
let caseExportOk = false;
let caseConflictStatus = null;

if (created.case_set_id) {
  const sid = created.case_set_id;
  const payload = {
    cases: [{
      strategy: "positive",
      priority: "P1",
      module: "QA",
      submodule: "自动验证",
      feature_point: "临时冒烟点",
      name: "QA临时冒烟用例-执行后删除",
      precondition: "已进入 QA 临时用例集",
      steps: "1. 打开临时页面。\n2. 提交合法数据。",
      expected: "页面提示保存成功。",
      test_type: "功能",
    }],
    expected_revision: caseSetRevision,
  };
  const save = await request("PUT", `/api/case-sets/${sid}/cases`, payload);
  record("case_set_save_cases", save, { saved_count: save.json?.total ?? null });
  if (save.status === 200) caseSetRevision = save.json.revision ?? caseSetRevision + 1;

  const conflict = await request("PUT", `/api/case-sets/${sid}/cases`, {
    ...payload,
    expected_revision: 0,
  });
  caseConflictStatus = record("case_set_stale_revision_rejected", conflict, { expected: "409 CONCURRENCY" }).status;

  const detail = await request("GET", `/api/case-sets/${sid}`);
  caseDetailOk = detail.status === 200
    && detail.json?.cases?.length === 1
    && detail.json.cases[0].name === "QA临时冒烟用例-执行后删除";
  record("case_set_detail", detail, { contains_saved_case: caseDetailOk });

  const exported = await request("GET", `/api/case-sets/${sid}/export`);
  caseExportOk = exported.status === 200
    && String(exported.content_type ?? "").includes("spreadsheetml")
    && exported.bytes > 1000;
  record("case_set_export", exported, { spreadsheet_binary: caseExportOk });

  await page.goto(`${base}/cases?set_id=${encodeURIComponent(sid)}`);
  await waitForText(caseSetName);
  await waitForText("QA临时冒烟用例-执行后删除");
  await screenshot("09-cases-temp.png");
}

// 4. 优先清理测试资产；即使前面的写入失败，也按已取得的 ID 尽力回收。
const cleanup = [];
if (created.memory_id && !created.memory_revoked) {
  const version = created.memory_version ?? 1;
  const deleted = await request("DELETE", `/api/agent/memories/${created.memory_id}?version=${version}`);
  created.memory_revoked = deleted.status === 204;
  cleanup.push({ asset: "memory", status: deleted.status, code: deleted.code ?? null });
  const listAfter = await request("GET", "/api/agent/memories?q=QA");
  memListAfterDelete = !listAfter.json?.items?.some((item) => item.id === created.memory_id);
  cleanup.push({ asset: "memory_hidden_after_delete", hidden: memListAfterDelete });
}
if (created.session_id && !created.session_deleted) {
  const deleted = await request("DELETE", `/api/sessions/${created.session_id}`);
  created.session_deleted = [200, 204].includes(deleted.status);
  cleanup.push({ asset: "session", status: deleted.status, code: deleted.code ?? null });
}
if (created.workspace_id && !created.workspace_purged) {
  if (!created.workspace_soft_deleted) {
    const soft = await request("DELETE", `/api/workspaces/${created.workspace_id}`);
    created.workspace_soft_deleted = soft.status === 200;
    cleanup.push({ asset: "workspace_soft_delete", status: soft.status, code: soft.code ?? null });
  }
  const purge = await request("DELETE", `/api/workspaces/${created.workspace_id}?purge=true`);
  created.workspace_purged = purge.status === 200 && Boolean(purge.json?.purged);
  cleanup.push({
    asset: "workspace_purge",
    status: purge.status,
    purged: created.workspace_purged,
    residual_dir: purge.json?.residual_dir ?? null,
  });
}
if (created.case_set_id && !created.case_set_deleted) {
  const deleted = await request("DELETE", `/api/case-sets/${created.case_set_id}`);
  created.case_set_deleted = deleted.status === 204;
  cleanup.push({ asset: "case_set_delete", status: deleted.status, code: deleted.code ?? null });
  const check = await request("GET", `/api/case-sets/${created.case_set_id}`);
  cleanup.push({ asset: "case_set_hidden_after_delete", status: check.status, code: check.code ?? null });
}

const evidence = {
  generated_at: new Date().toISOString(),
  profile_evidence: profileEvidence,
  memory: {
    id: created.memory_id,
    list_found: memListFound,
    stale_update_status: memStaleStatus,
    update_status: memUpdateStatus,
    revoked: created.memory_revoked,
    hidden_after_delete: memListAfterDelete,
  },
  workspace: {
    id: created.workspace_id,
    files_roundtrip_ok: workspaceFilesOk,
    traversal_status: workspaceTraversalStatus,
    bound_session_team_share_status: boundSessionTeamStatus,
    soft_deleted: created.workspace_soft_deleted,
    purged: created.workspace_purged,
  },
  case_set: {
    id: created.case_set_id,
    detail_ok: caseDetailOk,
    export_ok: caseExportOk,
    stale_revision_status: caseConflictStatus,
    deleted: created.case_set_deleted,
  },
  steps,
  cleanup,
  screenshots,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/member-crud-ui.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
