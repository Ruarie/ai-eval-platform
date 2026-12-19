const task = await createTaskSpace("qa-live-20261219");
const page = task.page("p1");

await page.goto("http://47.119.132.83/login");
console.log(JSON.stringify({
  url: await page.url(),
  title: await page.title(),
  info: await page.info(),
}, null, 2));
console.log(await page.snapshot({ scope: "full_page" }));
console.log(await page.screenshot({
  path: "D:/code/ai-eval-platform/qa-artifacts/live-20261219/evidence/01-login.png",
}));
