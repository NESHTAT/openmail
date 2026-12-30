import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("Быстрый поиск: команды, контакты, файлы и клавиатура", async ({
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
    expect((await post("accounts", { demo: true })).ok()).toBeTruthy();
    await test.step("Страницы списка и поиск за пределами первой сотни", async () => {
      await page.route("**/api/mail/*", async (route) => {
        const [row] = await (
          await route.fetch({
            headers: {
              ...route.request().headers(),
              accept: "application/json",
            },
          })
        ).json();
        await route.fulfill({
          json: Array.from({ length: 205 }, (_, i) => ({
            ...row,
            id: `mail-${i}`,
            thread: `thread-${i}`,
            subject: `Запись ${i + 1}`,
          })),
        });
      });
      await page.goto(origin + "/app");
      const rows = page.locator(".letters .letter");
      const next = page.getByRole("button", {
        name: "Следующая страница писем",
      });
      await expect(rows).toHaveCount(100);
      await next.click();
      await expect(rows.first()).toContainText("Запись 101");
      await next.click();
      await expect(rows).toHaveCount(5);
      await expect(next).toBeDisabled();
      const jump = page.getByLabel("Страница писем", { exact: true });
      await jump.fill("1");
      await jump.press("Enter");
      await expect(rows.first()).toContainText("Запись 1");
      const search = page.getByLabel("Поиск по почте", { exact: true });
      await search.fill("Запись 203");
      await expect(rows).toHaveCount(1);
      await expect(page.locator(".reader h2").first()).toHaveText("Запись 203");
      await search.clear();
      await expect(rows).toHaveCount(100);
      await expect(jump).toHaveValue("1");
      await page.unroute("**/api/mail/*");
    });
    await page.goto(origin + "/app");
    await test.step("Оформление: пример, сохранение и сброс", async () => {
      const click = (name: string) =>
        page.getByRole("button", { name, exact: true }).click();
      const body = page.locator(".reader .body");
      const first = page.locator(".letters .letter").first();
      await expect(body).toHaveCSS("font-size", "15px");
      await click("Настройки");
      await click("Тёмная");
      const appearance = page.getByRole("region", { name: "Вид почты" });
      for (const width of [1440, 1024, 768, 375, 320]) {
        await page.setViewportSize({ width, height: 800 });
        const failures = await appearance.evaluate((section) => {
          const errors: string[] = [];
          const bounds = section.getBoundingClientRect();
          for (const button of section.querySelectorAll("button")) {
            const box = button.getBoundingClientRect();
            const dot = button.querySelector("i")?.getBoundingClientRect();
            const text = Array.from(button.childNodes).find(
              (node) => node.nodeType === Node.TEXT_NODE,
            );
            const range = document.createRange();
            if (text) range.selectNodeContents(text);
            if (
              box.bottom > bounds.bottom + 1 ||
              box.right > bounds.right + 1 ||
              box.left < bounds.left - 1 ||
              button.scrollWidth > button.clientWidth + 1 ||
              button.scrollHeight > button.clientHeight + 1 ||
              (dot && (dot.width !== dot.height || dot.width < 20)) ||
              (text && range.getClientRects().length > 1)
            )
              errors.push(button.title || button.innerText);
          }
          return errors;
        });
        expect(failures, `Вид почты: ${width}px`).toEqual([]);
        const panel = page.locator(".preferences");
        expect(
          await panel.evaluate((el) => el.scrollWidth <= el.clientWidth),
        ).toBeTruthy();
        const logout = await panel.getByText("Выход из аккаунта").boundingBox();
        const reset = await appearance
          .getByRole("button", { name: "Сбросить оформление" })
          .boundingBox();
        expect(reset!.y + reset!.height).toBeLessThanOrEqual(logout!.y);
      }
      await page.setViewportSize({ width: 1280, height: 840 });
      await click("Зелёный");
      await click("Плотно");
      await click("Без текста");
      await click("22");
      await expect(page.locator(".look-body")).toHaveCSS("font-size", "22px");
      await expect(page.locator(".look-row")).toHaveCSS(
        "background-color",
        "rgb(32, 61, 55)",
      );
      await expect(page.locator(".look-row .mail-snippet")).toBeHidden();
      await page.setViewportSize({ width: 375, height: 720 });
      expect(
        await page
          .locator(".preferences")
          .evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBeTruthy();
      await page.setViewportSize({ width: 1280, height: 840 });
      await click("Назад");
      await page.reload();
      await expect(body).toHaveCSS("font-size", "22px");
      await expect(first).toHaveCSS("padding-top", "8px");
      await expect(first.locator(".mail-snippet")).toBeHidden();
      await expect(page.locator(".selected-letter")).toHaveCSS(
        "background-color",
        "rgb(32, 61, 55)",
      );
      await click("Настройки");
      await click("Сбросить оформление");
      await expect(page.locator("html")).toHaveAttribute(
        "data-theme",
        "system",
      );
      await click("Назад");
      await expect(body).toHaveCSS("font-size", "15px");
      await expect(first.locator(".mail-snippet")).toBeVisible();
    });
    const filter = page.getByPlaceholder("Поиск по почте");
    await filter.fill("нет такого письма");
    const quick = page.getByRole("dialog", { name: "Быстрый поиск" });
    const field = quick.getByRole("combobox");
    await page.keyboard.press("Control+k");
    await expect(field).toBeFocused();
    await field.fill("такой фразы точно нет");
    await expect(quick.getByRole("status")).toContainText("Ничего не найдено");
    await field.press("Escape");
    await expect(quick).toBeHidden();
    await expect(filter).toHaveValue("нет такого письма");
    await page.keyboard.press("Meta+k");
    await field.fill("СЧЕТ");
    await field.press("Enter");
    await expect(page.locator(".reader h2")).toContainText("Счёт за печать");
    await expect(filter).toHaveValue("");
    await page.keyboard.press("Control+k");
    await field.fill("мирова");
    await expect(quick.getByRole("option")).toHaveCount(2);
    await field.press("ArrowDown");
    await expect(quick.getByRole("option", { selected: true })).toContainText(
      "Орбита",
    );
    await field.press("ArrowUp");
    await field.press("Enter");
    await expect(
      page
        .locator(".project-options strong")
        .filter({ hasText: /анна мирова/i }),
    ).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    const trigger = page.getByRole("button", {
      name: "Быстрый поиск",
      exact: true,
    });
    await trigger.click();
    await field.fill("экраНОВ.csv");
    expect(
      await quick.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await quick.getByRole("option", { name: /План экранов/ }).click();
    await expect(page.locator("#part-0")).toBeInViewport();
    await page
      .getByRole("button", { name: "Предпросмотр: План экранов.csv" })
      .click();
    const preview = page.locator("dialog.file-preview[open]");
    await expect(preview.getByRole("cell", { name: "Каталог" })).toBeVisible();
    await expect(
      preview.getByRole("cell", { name: "03", exact: true }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(preview).toHaveCount(0);
    await page
      .getByRole("button", { name: "Предпросмотр: Скан заказа.jpg" })
      .click();
    const image = preview.getByRole("img");
    await expect
      .poll(() => image.evaluate((el: HTMLImageElement) => el.naturalWidth))
      .toBeGreaterThan(0);
    await preview.getByRole("button", { name: "Увеличить" }).click();
    await expect(preview).toContainText("150%");
    expect(
      await preview.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await preview.getByRole("button", { name: "Закрыть предпросмотр" }).click();
    await expect(page.locator(".file-preview img")).toHaveCount(0);
    await trigger.click();
    await field.fill("Написать");
    await field.press("Enter");
    await expect(
      page.getByRole("dialog", { name: "Новое письмо" }),
    ).toBeVisible();
    await page.keyboard.press("Control+k");
    await expect(quick).toBeHidden();
  } finally {
    await post("security?delete=true", { password });
  }
});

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
    await form.getByLabel("Сравнение").selectOption("range");
    await form.getByLabel("Сумма от").fill("100");
    await form.getByLabel("Сумма до").fill("99");
    await click("Найти");
    await expect(form.locator("input:invalid")).toHaveCount(1);
    await form.getByLabel("Сумма до").fill("120.25");
    await click("Найти");
    await expect(page.getByText(/от 100 до 120\.25 RUB/)).toBeVisible();
    if (await page.getByRole("button", { name: "Закрыть чат" }).isVisible())
      await click("Закрыть чат");
    await click("Сбросить");
    await expect(form.getByLabel("Сумма до")).toHaveCount(0);
    await expect(form.getByLabel("Сумма и валюта")).toHaveValue("");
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
