import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test.use({ timezoneId: "Asia/Tokyo" });

test("Календарь: письмо, срок, перенос и выгрузка месяца", async ({ page }) => {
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
    const [mail] = await (
      await page.request.get(origin + "/api/mail/" + box)
    ).json();
    await post("memory/confirm/" + mail.id, {
      kind: "theirs",
      note: "Получить макеты",
      quote: mail.analysis.task,
      confirmed: true,
      due: "2028-02-29",
    });
    await page.clock.setFixedTime(new Date("2028-02-29T00:15:00+09:00"));
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await page.goto(origin + "/app");
    await click("В календарь");
    await page.getByLabel("Название события").fill("Встреча по дизайну");
    await page.getByLabel("Дата события").fill("2028-02-29");
    await page.getByLabel("Время (местное)").fill("12:30");
    await click("Добавить событие");
    await expect(
      page.getByText("Добавлено в календарь · 29.02.2028"),
    ).toBeVisible();
    await click("Сегодня");
    await expect(page.locator(".briefing")).toContainText("Встреча по дизайну");
    await click("Календарь");
    await click("29.02.2028, записей: 2");
    await expect(page.locator(".calendar")).toContainText("Получить макеты");
    const downloading = page.waitForEvent("download");
    await page.getByRole("link", { name: /Активные за месяц/ }).click();
    expect((await downloading).suggestedFilename()).toBe(
      "OpenMail-2028-02.ics",
    );
    await click("Изменить");
    await page.getByLabel("Дата события").fill("2028-03-01");
    await click("Сохранить событие");
    await expect(page.locator(".event-card")).toContainText("01.03.2028");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    await click("Предыдущий месяц");
    await click("29.02.2028, записей: 1");
    await click("Следующий месяц");
    await click("Завершить");
    await expect(page.locator(".event-card")).toContainText("Завершено");
    await expect(page.locator(".calendar a")).toHaveCount(0);
    expect(
      await page
        .locator(".tool:visible")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await page
      .locator(".event-card")
      .getByRole("button", { name: /Письмо: Макеты/ })
      .click();
    await expect(page.locator(".reader h2")).toContainText("Орбита");
  } finally {
    await post("security?delete=true", { password });
  }
});
