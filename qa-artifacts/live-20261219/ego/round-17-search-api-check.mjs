const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const tests = ["成员邀请", "成员邀请与权限 · 试点草稿", "手机号", "支付", "admin", "qa-test"];
const results = [];
for (const term of tests) {
  const response = await page.fetch(`/api/search?q=${encodeURIComponent(term)}&limit=10`, {
    timeout: 10000,
    headers: { Accept: "application/json" },
  });
  let body = null;
  try {
    body = JSON.parse(response.body);
  } catch {
    body = null;
  }
  results.push({
    term,
    status: response.status,
    code: body?.code ?? null,
    groups: Array.isArray(body?.groups)
      ? body.groups.map((group) => ({
          type: group.type,
          label: group.label,
          count: group.items?.length ?? 0,
          titles: group.items?.map((item) => item.title).slice(0, 5),
        }))
      : [],
    raw_keys: body && typeof body === "object" ? Object.keys(body) : [],
  });
}
console.log(JSON.stringify(results, null, 2));
