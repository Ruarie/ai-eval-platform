const task = await useTaskSpace("qa-live-20261219");
const page = task.page("p1");
const current = await page.evaluate(() =>
  [...document.querySelectorAll("*")]
    .filter((node) => node.children.length === 0 && /快速核对|默认|复杂需求|上限/.test(node.textContent || ""))
    .map((node) => ({
      tag: node.tagName,
      role: node.getAttribute("role"),
      text: node.textContent?.trim(),
      rect: (({ x, y, width, height }) => ({ x, y, width, height }))(node.getBoundingClientRect()),
      display: getComputedStyle(node).display,
    })),
);
console.log(JSON.stringify(current, null, 2));
