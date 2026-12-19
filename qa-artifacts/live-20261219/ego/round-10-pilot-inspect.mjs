const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.goto("http://47.119.132.83/pilot");
await page.waitForFunction(() => document.body.innerText.includes("受控试点"), undefined, { timeout: 12000 });
console.log(await page.snapshot({ scope: "full_page" }));
