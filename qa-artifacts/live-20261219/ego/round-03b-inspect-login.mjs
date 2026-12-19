const spaces = await listTaskSpaces();
console.log(JSON.stringify(spaces, null, 2));
const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
console.log(await page.url());
console.log(await page.snapshot({ scope: "full_page" }));
