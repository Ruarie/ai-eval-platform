const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.click('loc=role:button[name="解析并继续"]');
await page.waitForSelector('loc=role:button[name="解析并继续"]', { state: "hidden", timeout: 10000 });
console.log(await page.url());
console.log(await page.snapshot({ scope: "full_page" }));
