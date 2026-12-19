import fs from "node:fs/promises";
import crypto from "node:crypto";

const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const credPath = "C:/Users/Ruarie/AppData/Local/Temp/ai-eval-qa-creds-20261219.json";
const creds = JSON.parse(await fs.readFile(credPath, "utf8"));
const username = "qa-full-20261219";
const password = `Qa${crypto.randomBytes(10).toString("hex")}9`;

/**
 * 通过真实 API 创建专用临时成员，仅用于本轮权限与浏览器登录验证。
 */
async function postJson(path, body) {
  return page.fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    timeout: 12000,
  });
}

const weak = await postJson("/api/users", {
  username: `${username}-weak`,
  display_name: "QA Weak Password",
  password: "12345678",
});
const create = await postJson("/api/users", {
  username,
  display_name: "QA 全量测试临时成员",
  email: null,
  password,
  role: "member",
});
let created = null;
try {
  created = JSON.parse(create.body);
} catch {
  created = null;
}
const duplicate = created
  ? await postJson("/api/users", {
      username,
      display_name: "QA Duplicate",
      password,
      role: "member",
    })
  : null;

if (create.status === 201 && created?.id) {
  creds.member = { id: created.id, username, password };
  await fs.writeFile(credPath, JSON.stringify(creds, null, 2), "utf8");
}

const evidence = {
  weak_password: {
    status: weak.status,
    code: (() => { try { return JSON.parse(weak.body).code; } catch { return null; } })(),
    created: false,
  },
  create: {
    status: create.status,
    code: (() => { try { return JSON.parse(create.body).code; } catch { return null; } })(),
    user: created ? {
      id: created.id,
      username: created.username,
      role: created.role,
      disabled: created.disabled,
      must_change_password: created.must_change_password,
    } : null,
    response_leaks_hash: /password_hash|\$2[aby]\$/.test(create.body || ""),
  },
  duplicate: duplicate ? {
    status: duplicate.status,
    code: (() => { try { return JSON.parse(duplicate.body).code; } catch { return null; } })(),
  } : null,
};
await fs.writeFile(
  "D:/code/ai-eval-platform/qa-artifacts/live-20261219/data/temp-member-create.json",
  JSON.stringify(evidence, null, 2),
  "utf8",
);
console.log(JSON.stringify(evidence, null, 2));
