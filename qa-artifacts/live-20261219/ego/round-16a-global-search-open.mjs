const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.goto("http://47.119.132.83/cases");
await page.waitForFunction(() => document.body.innerText.includes("用例库"), undefined, { timeout: 10000 });
await page.keyboard.press("Control+k");
await page.waitForFunction(() => [...document.querySelectorAll("input")].some((node) => /搜索/.test(node.placeholder || node.getAttribute("aria-label") || "")), undefined, { timeout: 5000 });
console.log(await page.snapshot({ scope: "full_page" }));
