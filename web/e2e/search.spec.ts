import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Умный поиск: фильтры, переход к файлу и запрос в чате", async ({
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
    await post("projects/" + box, { name: "Дизайн", terms: ["Орбита"] });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(origin + "/app");
    await click("Умный поиск");
    const form = page.locator(".search-filters");
    await form.getByLabel("Проект").selectOption({ label: "Дизайн" });
    await form.getByLabel("Что искать").selectOption("file");
    await form.getByLabel("Отправитель").fill("мирова");
    await form.getByLabel("Слово или фраза").fill("ПЛАН");
    await click("Найти");
    await expect(page.locator(".chat-source")).toHaveCount(1);
    await page.locator(".chat-source").click();
    await expect(page.locator(".reader h2")).toContainText("Орбита");
    if (await page.getByRole("button", { name: "Закрыть чат" }).isVisible())
      await click("Закрыть чат");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Умный поиск").click();
    expect(
      await page
        .locator(".tool:visible")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await click("Ассистент");
    await page
      .getByLabel("Сообщение Пикселю")
      .fill("Найди счета за последний месяц");
    await click("Спросить");
    await expect(page.locator(".chat-source").last()).toContainText(
      "Счёт за печать",
    );
  } finally {
    await post("security?delete=true", { password });
  }
});
