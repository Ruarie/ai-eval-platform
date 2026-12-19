const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const state = await page.evaluate(() => ({
  tail: document.body.innerText.replace(/\s+/g, " ").slice(-1800),
  selects: [...document.querySelectorAll("select")].map((node) => ({
    value: node.value,
    text: node.options[node.selectedIndex]?.textContent?.trim(),
  })),
  api_resources: performance.getEntriesByType("resource")
    .map((entry) => entry.name)
    .filter((name) => name.includes("/api/"))
    .slice(-20),
}));
console.log(JSON.stringify(state, null, 2));
console.log(await page.snapshot({ scope: "full_page" }));
