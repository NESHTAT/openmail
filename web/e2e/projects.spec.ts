import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Проект собирает письма и материалы одного ящика по правилам", async ({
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
    const mail = await (
      await page.request.get(origin + "/api/mail/" + box)
    ).json();
    expect(
      (
        await post("memory/confirm/" + mail[0].id, {
          kind: "mine",
          note: "Сверить дизайн",
          quote: mail[0].analysis.task,
          confirmed: true,
          due: "2020-01-01",
        })
      ).ok(),
    ).toBeTruthy();
    await post("folders/" + box, { folder: "JUNK", enabled: true });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(origin + "/app");
    await click("Проекты");
    await page.getByLabel("Название проекта").fill("Дизайн");
    await page
      .getByLabel("Слова или адреса через запятую")
      .fill("ОРБИТА, Рассылка");
    await click("Создать проект");
    await click("Сводка Пикселя");
    await expect(page.locator(".chat-answer")).toContainText("Проект «Дизайн»");
    await expect(page.locator(".chat-answer")).toContainText("Вложений: 2");
    await expect(page.locator(".chat-source").first()).toContainText(
      "Сверить дизайн",
    );
    await click("Закрыть чат");
    await click("Вложения · 2");
    await expect(page.locator(".project-results button")).toHaveCount(2);
    await click("Задачи · 1");
    await expect(page.locator(".project-results")).toContainText(
      mail[0].analysis.task,
    );
    await click("Договорённости · 1");
    await expect(page.locator(".project-results")).toContainText("Просрочено");
    await page.getByRole("button", { name: /^Сверить дизайн/ }).click();
    await expect(page.locator(".reader h2")).toContainText("Орбита");
    await post("folders/" + box, { folder: "SENT", enabled: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.reload();
    await page.getByLabel("Открыть меню").click();
    await page.locator(".drawer").getByLabel("Проекты").click();
    await click("Письма · 2");
    await expect(page.locator(".project-results button")).toHaveCount(2);
    expect(
      await page
        .locator(".tool:visible")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await click("Изменить правила");
    await page.getByLabel("Слова или адреса через запятую").fill("Левин");
    await click("Сохранить правила");
    await expect(page.locator(".project-results")).toContainText(
      "Счёт за печать",
    );
    page.once("dialog", (d) => d.accept());
    await click("Удалить проект");
    await expect(page.getByLabel("Название проекта")).toBeVisible();
    expect(
      await (await page.request.get(origin + "/api/memory/" + box)).json(),
    ).toHaveLength(1);
  } finally {
    await post("security?delete=true", { password });
  }
});
