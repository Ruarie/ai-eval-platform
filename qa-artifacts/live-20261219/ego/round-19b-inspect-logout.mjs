const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
console.log(await page.url());
console.log(await page.snapshot());
