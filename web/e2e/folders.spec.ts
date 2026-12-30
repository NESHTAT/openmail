import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("Папки, цепочка и общая лента изолируют ящики", async ({ page }) => {
  const origin = "http://127.0.0.1:18080";
  const password = randomUUID(),
    headers = { "X-OpenMail": "1" };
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
    const box = await page.request.post(origin + "/api/accounts", {
      headers,
      data: { demo: true },
    });
    const url = origin + "/api/mail/" + (await box.json());
    const mail = await (await page.request.get(url)).json();
    const compact = { Accept: "application/x-ndjson" };
    const initial = await page.request.get(url, { headers: compact });
    const cursor = initial.headers()["x-mail-cursor"];
    expect(cursor).toMatch(/^\d+$/);
    const refresh = () =>
      page.request.get(url, {
        headers: { ...compact, "X-Mail-Cursor": cursor },
      });
    expect((await refresh()).status()).toBe(204);
    await page.route("**/api/me", async (route) => {
      const data = await (await route.fetch()).json();
      data.accounts.push({
        ...data.accounts[0],
        id: "second",
        login: "second@example.org",
      });
      await route.fulfill({ json: data });
    });
    let subject = "Другой ящик";
    await page.route("**/api/mail/second", (route) =>
      route.fulfill({
        json: [
          {
            ...mail[0],
            account: "second",
            id: "unique",
            subject,
            received: mail[0].received + 100,
          },
        ],
      }),
    );
    await page.goto(origin + "/app");
    const sidebar = page.getByRole("navigation", { name: "Боковая панель" });
    await sidebar.getByLabel("Отправленные").click();
    await page.getByText("Показать пример").click();
    await expect(page.locator(".letter")).toHaveCount(1);
    const delta = (await (await refresh()).text())
      .trim()
      .split("\n")
      .map((line) => JSON.parse(line));
    expect(delta[0].replace).toHaveLength(1);
    expect(delta.at(-1)).toBeNull();
    expect(delta[1]).toHaveLength(2);
    await expect(page.locator(".reader h2")).toContainText("Re:");
    await page.locator(".conversation summary").click();
    await page
      .locator(".conversation button")
      .filter({ hasText: "Анна Мирова" })
      .click();
    await expect(page.locator(".reader .body")).toContainText("Обновила");
    await sidebar.getByLabel("Общая лента").click();
    await expect(page.locator(".letter")).toHaveCount(4);
    await expect(page.locator(".letter").first()).toContainText(
      "second@example.org",
    );
    await expect(page.locator(".reader h2")).toHaveText("Другой ящик");
    await expect(page.locator(".conversation")).toHaveCount(0);
    await page.locator(".letter").nth(1).click();
    await expect(page.locator(".reader h2")).toHaveText(mail[0].subject);
    await page.locator(".letter").first().click();
    await expect(page.locator(".reader h2")).toHaveText("Другой ящик");
    subject = "Обновлённое письмо";
    await sidebar.getByLabel("Отправленные").click();
    await expect(page.locator(".letter")).toHaveCount(1);
    await sidebar.getByLabel("Общая лента").click();
    await expect(page.locator(".reader h2")).toHaveText(subject);
    await expect(page.locator(".letter")).toHaveCount(4);
    await page.setViewportSize({ width: 375, height: 812 });
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Архив").click();
    await page.getByText("Показать пример").click();
    await expect(page.locator(".letter")).toContainText("Итоги встречи");
    await page.getByRole("button", { name: /^Фильтр:/ }).click();
    await page.getByRole("menuitemradio", { name: /Входящие/ }).click();
    await expect(page.locator(".letter")).toHaveCount(3);
    await page.locator(".letter").first().click();
    await page.locator(".conversation summary").click();
    await expect(page.locator(".conversation button")).toHaveCount(2);
    await expect(page.locator(".conversation button").first()).toBeInViewport();
  } finally {
    await page.request.post(origin + "/api/security?delete=true", {
      headers,
      data: { password },
    });
  }
});
