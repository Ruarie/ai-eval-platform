const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
console.log(JSON.stringify(await page.evaluate(() =>
  [...document.querySelectorAll("button,a")]
    .filter((node) => /导出|工作台/.test(node.textContent || ""))
    .map((node) => ({
      tag: node.tagName,
      text: node.textContent?.trim(),
      href: node.href ?? null,
      aria: node.getAttribute("aria-label"),
      disabled: node.disabled ?? false,
    })), null, 2)));
