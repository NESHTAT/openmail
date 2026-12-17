import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Контакты: поиск, общая карточка, сводка и переходы", async ({ page }) => {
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
    const box = await (await post("accounts", { demo: true })).json();
    await post("folders/" + box, { folder: "JUNK", enabled: true });
    await post("folders/" + box, { folder: "SENT", enabled: true });
    await post("projects/" + box, { name: "Дизайн", terms: ["Орбита"] });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(origin + "/app");
    await click("Контакты");
    const results = page.locator(".project-results button");
    await expect(results).toHaveCount(3);
    await page.getByLabel("Поиск контактов").fill("МИРОВА");
    await expect(results).toHaveCount(1);
    await results.first().click();
    await click("Письма · 2");
    await click("Добавить к просмотру");
    await results.filter({ hasText: "Левин" }).click();
    await click("Письма · 3");
    await click("Сводка Пикселя");
    await expect(page.locator(".chat-answer")).toContainText(
      "Загруженных писем в выборке: 3.",
    );
    await click("Закрыть чат");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await click("Убрать из просмотра: илья левин");
    await click("Вложения · 2");
    expect(
      await page
        .locator(".tool:visible")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await results.first().click();
    await expect(page.locator(".reader h2")).toContainText("Орбита");
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Контакты").click();
    await click("Дизайн");
    await expect(
      page.getByRole("button", { name: "Изменить правила" }),
    ).toBeVisible();
  } finally {
    await post("security?delete=true", { password });
  }
});
