const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.waitForFunction(
  () => /2\.|生成候选|未配置|失败|错误/.test(document.body.innerText || ""),
  undefined,
  { timeout: 15000 },
);
console.log(await page.url());
console.log(await page.snapshot({ scope: "full_page" }));
