import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Локальная папка, массовый перенос и отмена", async ({ page }) => {
  const origin = "http://127.0.0.1:18080";
  const password = randomUUID();
  const post = (path: string, data: object) =>
    page.request.post(`${origin}/api/${path}`, {
      data,
      headers: { "X-OpenMail": "1" },
    });
  expect(
    (
      await post("auth", {
        action: "register",
        email: randomUUID() + "@example.org",
        password,
      })
    ).ok(),
  ).toBeTruthy();
  try {
    expect((await post("accounts", { demo: true })).ok()).toBeTruthy();
    await page.goto(origin + "/app");
    const bar = page.locator(".organize");
    const click = (name: string) =>
      bar.getByRole("button", { name, exact: true }).click();
    await click("Мои папки");
    await bar.getByLabel("Имя папки").fill("Дела");
    await click("Создать");
    await expect(bar.getByText("Дела", { exact: true })).toBeVisible();
    await click("Выбрать");
    await click("Выбрать все");
    await bar.getByRole("combobox").selectOption({ label: "В папку: Дела" });
    await expect(page.locator(".letters .letter")).toHaveCount(0);
    await page.reload();
    await page.setViewportSize({ width: 375, height: 720 });
    await click("Мои папки");
    await click("Дела");
    const letters = page.locator(".letters .letter");
    await expect(letters.first()).toBeVisible();
    await click("Выбрать");
    await letters.first().click();
    await letters.nth(1).click();
    await bar.getByRole("combobox").selectOption("TRASH");
    await expect(bar).toContainText("Изменено: 2");
    await click("Отменить");
    await expect(bar.getByRole("status")).toHaveCount(0);
    await expect(letters.nth(1)).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(375);
  } finally {
    await post("security?delete=true", { password });
  }
});
