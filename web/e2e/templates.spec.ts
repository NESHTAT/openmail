import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Быстрые ответы: персонализация, подпись и сохранность черновика", async ({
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
    const draft = page.getByLabel("Черновик", { exact: true });
    await page.route("**/api/me", async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), desktop: true },
      });
    });
    await page.goto(origin + "/app");
    await click("Шаблоны и подпись");
    await page.getByLabel("Стиль ответа").selectOption("Дружелюбный");
    await expect(page.locator(".reply-preview")).toContainText("Привет, Анна!");
    await click("Запомнить для контакта");
    await expect(page.locator(".reply-library")).toContainText(
      "Анна Мирова: Дружелюбный",
    );
    await page.reload();
    await click("Шаблоны и подпись");
    await expect(page.locator(".reply-preview")).toContainText("Привет, Анна!");
    await click("Настройки");
    await click("Ассистент");
    await page
      .getByLabel("Стиль ящика", { exact: true })
      .selectOption("Кратко");
    await expect(page.getByLabel("Стиль ящика", { exact: true })).toHaveValue(
      "Кратко",
    );
    await click("Обращаться по имени");
    await expect(
      page.getByRole("button", { name: "Обращаться по имени" }),
    ).toHaveAttribute("aria-pressed", "false");
    await click("Назад");
    await click("Шаблоны и подпись");
    await expect(page.locator(".reply-preview")).toContainText("Привет!");
    await click("Забыть стиль контакта");
    await expect(page.locator(".reply-preview")).toHaveText(
      "Какие детали важно учесть?",
    );
    await click("Настройки");
    await click("Ассистент");
    page.once("dialog", (dialog) => dialog.accept());
    await click("Сбросить стили");
    await expect(page.getByLabel("Стиль ящика", { exact: true })).toHaveValue(
      "Деловой",
    );
    await click("Назад");
    await click("Шаблоны и подпись");
    await page.getByLabel("Стиль ответа").selectOption("Дружелюбный");
    await click("Подпись ящика");
    await page.getByLabel("Подпись ящика").fill("С уважением, команда");
    await click("Сохранить подпись");
    await click("Новый шаблон");
    await page.getByLabel("Название шаблона").fill("Принято");
    await page.getByLabel("Текст шаблона").fill("{имя}, спасибо! Тема: {тема}");
    await click("Сохранить шаблон");
    await expect(page.locator(".reply-preview")).toContainText(
      "Анна, спасибо! Тема: Макеты",
    );
    await expect(draft).toHaveValue("");
    await click("Вставить в черновик");
    const first = await draft.inputValue();
    await page
      .getByLabel("Шаблон ответа")
      .selectOption({ label: "Поблагодарить" });
    page.once("dialog", (dialog) => dialog.dismiss());
    await click("Заменить черновик");
    await expect(draft).toHaveValue(first);
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: false,
        configurable: true,
      });
      window.dispatchEvent(new Event("offline"));
    });
    await expect(page.locator(".network-status")).toContainText("Без сети");
    const saved = page.waitForResponse(
      (r) =>
        r.url().includes("/api/message/") &&
        r.request().postData()?.includes("Спасибо за письмо") === true &&
        r.ok(),
    );
    await click("Добавить в конец");
    await saved;
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "onLine", {
        value: false,
        configurable: true,
      });
      window.addEventListener("DOMContentLoaded", () =>
        window.dispatchEvent(new Event("offline")),
      );
    });
    await page.reload();
    await expect(page.locator(".network-status")).toContainText("Без сети");
    await expect(draft).toHaveValue(
      /^Анна, спасибо![\s\S]*Спасибо за письмо[\s\S]*С уважением, команда$/,
    );
    expect((await draft.inputValue()).match(/С уважением/g)).toHaveLength(1);
    await page.keyboard.press("Control+k");
    const quick = page.getByRole("dialog", { name: "Быстрый поиск" });
    await quick.getByRole("combobox").fill("Орбита");
    await expect(quick.getByRole("option").first()).toContainText("Орбита");
    await page.keyboard.press("Escape");
    await page.evaluate(() => {
      Object.defineProperty(navigator, "onLine", {
        value: true,
        configurable: true,
      });
      window.dispatchEvent(new Event("online"));
    });
    await expect(page.locator(".network-status")).toHaveCount(0);
    await click("Шаблоны и подпись");
    await page.getByLabel("Шаблон ответа").selectOption({ label: "Принято" });
    await click("Изменить шаблон");
    expect(
      (
        await post("replies/" + box, {
          revision: 2,
          templates: [],
          signature: "Другая подпись",
        })
      ).ok(),
    ).toBeTruthy();
    await click("Сохранить шаблон");
    await expect(page.locator(".reply-library")).toContainText(
      "другой вкладке",
    );
    await expect(page.getByLabel("Текст шаблона")).toHaveValue(
      "{имя}, спасибо! Тема: {тема}",
    );
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    expect(
      await page
        .locator(".reply-library")
        .evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
  } finally {
    await post("security?delete=true", { password });
  }
});
