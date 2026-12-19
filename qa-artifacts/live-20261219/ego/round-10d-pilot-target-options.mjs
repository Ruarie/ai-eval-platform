const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
await page.click("loc=role:combobox");
console.log(await page.snapshot({ scope: "full_page" }));
