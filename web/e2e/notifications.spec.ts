import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test.use({ timezoneId: "Asia/Tokyo" });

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
          static permission = "granted";
          static async requestPermission() {
            return (this.permission = "granted");
          }
          constructor(title: string, opts: NotificationOptions) {
            (window as any).captureNotice(JSON.stringify([title, opts]));
            (window as any).notice = this;
          }
          close() {}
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
      next_due: "2027-01-03",
      next_event: "2027-01-02",
    }));
    await page.route("**/api/me", (route) =>
      route.fulfill({ json: { ...data, desktop: true, accounts: boxes } }),
    );
    await page.route("**/api/mail/*", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/memory/*", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/calendar/*", (route) =>
      route.fulfill({ json: [] }),
    );
    await page.clock.setFixedTime(new Date("2027-01-01T08:55:00+09:00"));
    await page.goto(origin + "/app");
    let reconnects = 0;
    await page.route("**/api/reconnect", (route) => {
      reconnects++;
      return route.fulfill({ json: { queued: 2 } });
    });
    await expect(page.locator(".shell")).toBeVisible();
    await page.evaluate(() => {
      window.dispatchEvent(new Event("openmail-resume"));
      window.dispatchEvent(new Event("openmail-resume"));
    });
    await expect(page.locator(".network-status")).toContainText("в очереди");
    expect(reconnects).toBe(1);
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: false,
        configurable: true,
      });
      window.dispatchEvent(new Event("offline"));
      window.dispatchEvent(new Event("openmail-resume"));
    });
    await expect(page.locator(".network-status")).toContainText("Без сети");
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: true,
        configurable: true,
      });
      window.dispatchEvent(new Event("online"));
      window.dispatchEvent(new Event("online"));
    });
    await expect(page.locator(".network-status")).toContainText("в очереди");
    expect(reconnects).toBe(2);
    await page.getByRole("button", { name: "Настройки", exact: true }).click();
    await page.getByRole("button", { name: "Почта", exact: true }).click();
    const toggle = page.getByRole("button", {
      name: "Новая почта: one@example.org",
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
    await page
      .getByRole("button", { name: "Утренняя сводка: one@example.org" })
      .click();
    await page
      .getByRole("button", { name: "Сроки и просрочки: one@example.org" })
      .click();
    await expect.poll(() => notices.length).toBe(4);
    await page.clock.setFixedTime(new Date("2027-01-01T09:00:00+09:00"));
    await refresh();
    await expect.poll(() => notices.length).toBe(5);
    expect(JSON.parse(notices[4])[1].body).toBe(
      "Утренняя сводка готова. Откройте раздел «Сегодня».",
    );
    await page.evaluate(() => (window as any).notice.onclick());
    await expect(page.locator(".day-summary")).toBeVisible();
    await page.reload();
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Настройки").click();
    await page.getByRole("button", { name: "Почта", exact: true }).click();
    await refresh();
    expect(notices).toHaveLength(5);
    await page.clock.setFixedTime(new Date("2027-01-02T09:05:00+09:00"));
    await refresh();
    await expect.poll(() => notices.length).toBe(6);
    expect(JSON.parse(notices[5])[1].body).toBe(
      "Утренняя сводка готова. Есть сроки на сегодня или просрочки.",
    );
    boxes[0].next_event = "";
    await page.clock.setFixedTime(new Date("2027-01-04T15:00:00+09:00"));
    await refresh();
    await expect.poll(() => notices.length).toBe(7);
    expect(JSON.parse(notices[6])[1].body).toContain("Проверьте сроки");
  } finally {
    await page.request.post(origin + "/api/security?delete=true", {
      headers,
      data: { password },
    });
  }
});
