import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Сводка, источники и подтверждение обещания с телефона", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:18080";
  const password = randomUUID();
  const post = (path: string, data: object) =>
    page.request.post(`${origin}/api/${path}`, {
      headers: { "X-OpenMail": "1" },
      data,
    });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const auth = await post("auth", {
    action: "register",
    email: randomUUID() + "@example.org",
    password,
  });
  expect(auth.ok()).toBeTruthy();
  try {
    const box = await (await post("accounts", { demo: true })).json();
    expect(
      (await post("folders/" + box, { folder: "SENT", enabled: true })).ok(),
    ).toBeTruthy();
    await page.goto(origin + "/app");
    const rail = page.locator(".rail");
    await rail.getByLabel("Сегодня").click();
    await expect(page.locator(".day-summary")).toContainText("Жду ответа · 1");
    await page
      .locator(".briefing")
      .getByText(/Комментарии пришлю/)
      .click();
    await page
      .locator(".promise-review")
      .getByText("Добавить обязательство")
      .click();
    await expect(page.getByLabel("Запись в память")).toHaveValue(
      "Комментарии пришлю в четверг.",
    );
    await page.getByText("Подтвердить и запомнить").click();
    await expect(page.locator(".promise-review")).toHaveCount(0);
    await rail.getByLabel("Ассистент").click();
    await page
      .getByRole("button", { name: "Письма без ответа дольше 3 дней" })
      .click();
    await expect(page.locator(".chat-answer")).toContainText(
      "Без ответа больше 3 сут.",
    );
    await page.getByRole("button", { name: "Новый чат" }).click();
    await page.getByText("Кто мне не ответил?", { exact: true }).click();
    await expect(page.locator(".chat-source")).toContainText("исходники");
    const input = page.getByLabel("Сообщение Пикселю");
    await input.fill("Сводка за сегодня");
    await input.press("Enter");
    await expect(page.locator(".chat-answer").last()).toContainText(
      "Возможных обещаний — 0",
    );
    await page.locator(".chat-source").first().click();
    await expect(page.locator(".reader .body")).toContainText(
      "Комментарии пришлю",
    );
    await page.emulateMedia({ colorScheme: "dark" });
    await rail.getByLabel("Ассистент").click();
    await input.fill("Разбор месяца: Орбита");
    await input.press("Enter");
    const report = page.locator(".exchange").last();
    await expect(report.locator(".chat-answer")).toContainText("Мы обещали: 1");
    await expect(report.locator(".chat-answer")).toContainText(
      "Ждут вашего ответа: 0",
    );
    await expect(report.locator(".chat-answer")).toContainText(
      "Вы ждёте ответа: 1",
    );
    const reminder = report
      .locator(".review-item")
      .filter({ hasText: "Жду ответа" });
    await reminder.locator("summary").click();
    await reminder.getByText("Открыть в редакторе").click();
    await expect(page.getByLabel("Черновик", { exact: true })).toHaveValue(
      /исходники/,
    );
  } finally {
    await post("security?delete=true", { password });
  }
});
