import { chromium, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";

const [port, pid, minutes] = process.argv.slice(2).map(Number);
const origin = `http://127.0.0.1:${port}`;
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const auth = await page.request.post(origin + "/api/auth", {
    headers: { "X-OpenMail": "1" },
    data: {
      action: "login",
      email: "bench@example.org",
      password: "benchmark-only",
    },
  });
  expect(auth.ok()).toBeTruthy();
  const cdp = await page.context().newCDPSession(page);
  await page.goto(origin + "/app");
  const search = page.getByLabel("Поиск по почте", { exact: true });
  const draft = page.getByLabel("Черновик", { exact: true });
  const rows = page.locator(".letters .letter");
  await expect(rows).toHaveCount(100);
  const start = performance.now();
  for (let i = 0; i <= minutes; i++) {
    await delay(Math.max(0, start + i * 60000 - performance.now()));
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: false,
        configurable: true,
      });
      window.dispatchEvent(new Event("offline"));
    });
    await expect(page.locator(".network-status")).toContainText("Без сети");
    await search.fill("Сирень");
    await expect(rows).toHaveCount(10);
    await expect(page.locator(".reader .body")).toContainText("Сирень");
    if (i) await expect(draft).toHaveValue(`Ответ ${i - 1}`);
    await draft.fill(`Ответ ${i}`);
    await expect(page.locator(".compose .primary").last()).toHaveText(
      "Сохранено",
    );
    await search.clear();
    await expect(rows).toHaveCount(100);
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: true,
        configurable: true,
      });
      window.dispatchEvent(new Event("online"));
    });
    await expect(page.locator(".network-status")).toHaveCount(0);
    expect(errors).toEqual([]);
    await cdp.send("HeapProfiler.collectGarbage");
    const heap = await cdp.send("Runtime.getHeapUsage");
    const dom = await cdp.send("Memory.getDOMCounters");
    const rss = Number(execFileSync("ps", ["-o", "rss=", "-p", String(pid)]));
    console.log(
      JSON.stringify({
        cycle: i,
        seconds: Math.round((performance.now() - start) / 1000),
        engineMiB: +(rss / 1024).toFixed(1),
        jsMiB: +(heap.usedSize / 2 ** 20).toFixed(1),
        nodes: dom.nodes,
        listeners: dom.jsEventListeners,
      }),
    );
  }
  await page.reload();
  await search.fill("Сирень");
  await expect(rows).toHaveCount(10);
  await expect(draft).toHaveValue(`Ответ ${minutes}`);
  console.log("Soak: draft after reload OK");
} finally {
  await browser.close();
}
