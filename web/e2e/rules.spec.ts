import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Сортировка: проверка, приоритет, ручная категория и отключение", async ({
  page,
}) => {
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
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(origin + "/app");
    await click("Сортировка");
    const rules = page.locator(".sort-rule");
    for (const [phrase, category] of [
      ["Орбита", "Клиенты"],
      ["Макеты", "Срочное"],
    ]) {
      await click("Добавить правило");
      await rules.last().getByLabel("Содержит").fill(phrase);
      await rules.last().getByLabel("Категория").selectOption(category);
    }
    await click("Проверить");
    await expect(rules.first()).toContainText("Совпадений: 1");
    await expect(rules.last()).toContainText("Совпадений: 0");
    expect(
      (await (await page.request.get(origin + "/api/rules/" + box)).json())
        .rules,
    ).toHaveLength(0);
    await rules.last().getByLabel("Поднять правило").click();
    await click("Сохранить правила");
    await click("Срочное · 1");
    await page.locator(".project-results button").click();
    await click("Категория: Срочное");
    await page.getByRole("menuitemradio", { name: "Личное" }).click();
    await click("Категория: Личное");
    await page
      .getByRole("menuitem", { name: "Вернуть автосортировку" })
      .click();
    await expect(
      page.getByRole("button", { name: "Категория: Срочное" }),
    ).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.reload();
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Сортировка").click();
    await rules.first().getByText("Включено", { exact: true }).click();
    await click("Сохранить правила");
    await expect(
      page.getByRole("button", { name: "Клиенты · 1" }),
    ).toBeVisible();
    expect(
      await page
        .locator(".tool:visible")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
  } finally {
    await post("security?delete=true", { password });
  }
});
