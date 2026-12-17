import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("Уведомления: выбор ящика, приватность и отключение", async ({ page }) => {
  const origin = "http://127.0.0.1:18080";
  const headers = { "X-OpenMail": "1" };
  const password = randomUUID();
  const auth = await page.request.post(origin + "/api/auth", {
    headers,
    data: {
      action: "register",
      email: randomUUID() + "@example.org",
      password,
    },
  });
  expect(auth.ok()).toBeTruthy();
  try {
    const notices: string[] = [];
    await page.exposeFunction("captureNotice", (s: string) => notices.push(s));
    await page.addInitScript(() => {
      Object.defineProperty(window, "Notification", {
        value: class {
          static permission = "default";
          static async requestPermission() {
            return (this.permission = "granted");
          }
          constructor(title: string, opts: NotificationOptions) {
            (window as any).captureNotice(JSON.stringify([title, opts]));
          }
        },
      });
    });
    const data = await (await page.request.get(origin + "/api/me")).json();
    const boxes = ["one", "two"].map((id) => ({
      id,
      login: id + "@example.org",
      host: "imap.example.org",
      state: "Готово",
      unread: 2,
      arrival: 5,
      days: 7,
    }));
    await page.route("**/api/me", (route) =>
      route.fulfill({ json: { ...data, accounts: boxes } }),
    );
    await page.route("**/api/mail/*", (route) => route.fulfill({ json: [] }));
    await page.goto(origin + "/app");
    await page.getByRole("button", { name: "Настройки", exact: true }).click();
    await page.getByRole("button", { name: "Почта", exact: true }).click();
    const toggle = page.getByRole("button", {
      name: "Уведомления: one@example.org",
    });
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(notices).toHaveLength(0);
    await toggle.click();
    await expect.poll(() => notices.length).toBe(1);
    async function refresh() {
      boxes[0].state += "!";
      const done = page.waitForResponse(origin + "/api/me");
      await page.evaluate(() =>
        window.dispatchEvent(new Event("visibilitychange")),
      );
      await done;
      await expect(page.locator(".preferences")).toContainText(boxes[0].state);
    }
    boxes[1].arrival++;
    await refresh();
    expect(notices).toHaveLength(1);
    boxes[0].arrival++;
    await refresh();
    await expect.poll(() => notices.length).toBe(2);
    expect(JSON.parse(notices[1])).toEqual([
      "OpenMail",
      { body: "Во входящих есть новая почта", tag: "openmail-inbox" },
    ]);
    await refresh();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => {
      document.documentElement.dataset.theme = "dark";
    });
    await expect(toggle).toBeVisible();
    expect(
      await page.evaluate(() => document.body.scrollWidth),
    ).toBeLessThanOrEqual(390);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    boxes[0].arrival++;
    await refresh();
    expect(notices).toHaveLength(2);
  } finally {
    await page.request.post(origin + "/api/security?delete=true", {
      headers,
      data: { password },
    });
  }
});
