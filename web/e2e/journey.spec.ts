import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { organize } from "./organize";

test("Exchange: свой сервер, формат адреса и проверка до сохранения", async ({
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
    await page.route("**/api/me", async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: {
          ...(await response.json()),
          custom_imap: true,
          ews_enabled: true,
          hosts: ["outlook.office365.com"],
        },
      });
    });
    let ews = false;
    await page.route("**/api/accounts", async (route) => {
      expect(route.request().postDataJSON()).toEqual({
        ...(ews ? { protocol: "ews" } : {}),
        login: "CORP\\demo",
        password: "fixture",
        host: "mail.example.org",
        days: 7,
        exchange: true,
      });
      await route.fulfill({
        status: 400,
        json: { detail: "Exchange отклонил вход." },
      });
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(origin + "/app");
    await page.getByLabel("Адрес почты или логин").fill("CORP\\demo");
    await page.getByRole("button", { name: /Выберите сервер IMAP/ }).click();
    await page
      .getByRole("menuitemradio", { name: "Exchange — свой сервер" })
      .click();
    const host = page.getByLabel("Сервер Exchange");
    await host.fill("https://mail.example.org/owa");
    await expect(page.getByRole("alert")).toContainText("без порта и пути");
    await expect(page.getByLabel("Пароль Exchange")).toHaveCount(0);
    await host.fill("Mail.Example.org");
    await page.getByLabel("Пароль Exchange").fill("fixture");
    await page.getByRole("button", { name: "Проверить и подключить" }).click();
    await expect(page.getByRole("alert")).toHaveText("Exchange отклонил вход.");
    await host.fill("other.example.org");
    await expect(page.getByLabel("Пароль Exchange")).toHaveValue("");
    ews = true;
    await page.getByRole("button", { name: "EWS · HTTPS" }).click();
    await host.fill("http://mail.example.org/EWS/Exchange.asmx");
    await expect(page.getByLabel("Пароль Exchange")).toHaveCount(0);
    await host.fill("https://mail.example.org/EWS/Exchange.asmx");
    await page.getByLabel("Пароль Exchange").fill("fixture");
    await page.getByRole("button", { name: "Проверить и подключить" }).click();
    await expect(page.getByRole("alert")).toHaveText("Exchange отклонил вход.");
  } finally {
    await post("security?delete=true", { password });
  }
});

test("Настройки SMTP: отдельный пароль и адрес отправителя", async ({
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
    let saved = false;
    await page.route("**/api/me", async (route) => {
      const response = await route.fetch();
      const me = await response.json();
      Object.assign(
        me.accounts[0],
        { host: "mail.example.org", protocol: "ews", login: "CORP\\demo" },
        saved
          ? {
              smtp_host: "smtp.example.org",
              smtp_port: 465,
              smtp_sender: "demo@example.org",
            }
          : {},
      );
      await route.fulfill({ response, json: { ...me, smtp_enabled: true } });
    });
    await page.route("**/api/smtp/" + box, async (route) => {
      expect(route.request().postDataJSON()).toEqual({
        host: "smtp.example.org",
        port: 465,
        sender: "demo@example.org",
        login: "CORP\\demo",
        password: "fixture",
      });
      saved = true;
      await route.fulfill({ json: null });
    });
    await page.goto(origin + "/app");
    await page.getByRole("button", { name: "Настройки", exact: true }).click();
    await page.getByRole("button", { name: "Почта", exact: true }).click();
    await page.getByText("Свой SMTP", { exact: true }).click();
    await page.getByLabel("Сервер SMTP").fill("smtp.example.org");
    await page.getByLabel("Защита соединения").selectOption("465");
    await page.getByLabel("Адрес отправителя").fill("demo@example.org");
    await page.getByLabel("Пароль SMTP").fill("fixture");
    await page.getByText("Проверить и сохранить SMTP").click();
    await expect(page.locator(".smtp-settings summary")).toContainText(
      "smtp.example.org:465",
    );
    await expect(page.getByLabel("Пароль SMTP")).toHaveValue("");
    await page.unrouteAll({ behavior: "wait" });
    await test.step("Локальная папка, массовый перенос и отмена", () =>
      organize(page, origin));
  } finally {
    await post("security?delete=true", { password });
  }
});

test("Регистрация без SMTP → onboarding → task → draft → reload → removal", async ({
  page,
}) => {
  const email = `test-${randomUUID()}@example.org`;
  const password = randomUUID();
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto("http://127.0.0.1:18080/register");
  await expect(page).toHaveURL(/\/register$/);
  await page.locator("input[type=email]").fill(email);
  await expect(page.locator("input[name=code]")).toHaveCount(0);
  await page.locator("input[type=password]").fill(password);
  await click("Создать аккаунт");
  await expect(page).toHaveURL(/\/app$/);
  await expect(page).toHaveTitle("OpenMail");
  const login = page.getByLabel("Адрес почты или логин");
  await login.fill("demo@ya.ru");
  await expect(page.locator(".center form")).toContainText("imap.yandex.ru");
  await login.fill("demo@bk.ru");
  await expect(page.locator(".center form")).toContainText("imap.mail.ru");
  await login.clear();
  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    "**/api/mail/*",
    async (route) => {
      await pending;
      await route.continue();
    },
    { times: 1 },
  );
  await click("Открыть демонстрацию");
  await page.mouse.move(0, 0);
  try {
    await expect(page.locator(".inbox .bones")).toBeVisible();
    await expect(page.locator(".scroll-reader .courier.flying")).toBeVisible();
    const active = page.locator(".desk > .sidebar [aria-current]");
    await expect
      .poll(() =>
        active.evaluate((button) =>
          Math.abs(
            button.getBoundingClientRect().top -
              button.querySelector("i")!.getBoundingClientRect().top,
          ),
        ),
      )
      .toBeLessThan(2);
    await page.screenshot({
      path: "../docs/loading.png",
      animations: "disabled",
    });
  } finally {
    release();
  }
  await expect(page.locator("article")).toContainText("Макеты");
  await expect(page.locator(".topbar .chat-launch")).toBeVisible();
  await expect(page.locator(".sidebar .courier, .sync .courier")).toHaveCount(
    0,
  );
  const mobileAssistant = page.locator(".rail .pixel-ai .courier");
  await expect(mobileAssistant).toBeHidden();
  const logo = page.locator(".desk > .sidebar .mail-brand");
  await expect(logo).toHaveAccessibleName("OpenMail");
  await expect(logo).toBeVisible();
  await logo.screenshot({ path: "../docs/brand.png" });
  await page.screenshot({
    path: "../docs/workspace.png",
    animations: "disabled",
  });
  await click("Разбор письма");
  await expect(page.locator(".insights")).toBeHidden();
  await click("Разбор письма");
  await expect(page.locator(".insights")).toBeVisible();
  const category = page.getByRole("button", { name: /^Категория:/ });
  await category.click();
  await expect(
    page.getByRole("menuitemradio", { checked: true }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu", { name: "Категория" })).toBeHidden();
  await category.click();
  await page.getByRole("menuitemradio", { name: "Финансы" }).click();
  await expect(category).toHaveText("Финансы");
  await click("Распознать текст");
  await expect(page.locator(".attachment pre")).toContainText("48321", {
    timeout: 15000,
  });
  await click("Удалить извлечённый текст");
  await expect(page.locator(".attachment pre")).toHaveCount(0);
  await click("Прочитать локально");
  await expect(page.locator(".attachment pre")).toContainText("Каталог");
  await page.screenshot({
    path: "../docs/attachment.png",
    animations: "disabled",
  });
  await click("Свернуть");
  await click("Ассистент");
  await expect(page.locator(".agent-title")).toContainText("Пиксель");
  const chat = page.getByRole("dialog", { name: "Чат с Пикселем" });
  const message = page.getByLabel("Сообщение Пикселю");
  await message.fill("Во вложениях: каталог");
  await click("Спросить");
  await page
    .locator(".chat-source")
    .filter({ hasText: "План экранов.csv" })
    .click();
  await expect(page.locator(".attachment pre")).toContainText("На проверке");
  if (await chat.isVisible()) await click("Закрыть чат");
  await click("Запомнить из вложения");
  await page.getByLabel("Запись в память").fill("Каталог на проверке");
  await click("Подтвердить и запомнить");
  await expect(page.locator(".memory h2")).toContainText("Память · 1");
  await click("Удалить извлечённый текст");
  await expect(page.locator(".memory h2")).toContainText("Память · 0");
  await expect(page.locator(".attachment pre")).toHaveCount(0);
  await click("Ассистент");
  await click("Открытые поручения");
  await expect(chat.locator(".chat-source")).toHaveCount(2);
  await message.fill("Кто написал второе?");
  await message.press("Enter");
  await expect(chat.locator(".chat-answer").last()).toContainText("Илья Левин");
  await page.keyboard.press("Escape");
  await expect(chat).toBeHidden();
  await click("Ассистент");
  await expect(chat.locator(".exchange")).toHaveCount(2);
  await click("Новый чат");
  await expect(chat.locator(".exchange")).toHaveCount(0);
  await click("Закрыть чат");
  await click("Принять");
  await expect(page.locator("article")).toContainText("принято");
  await click("Запомнить из письма");
  await page.getByLabel("Тип записи").selectOption("mine");
  await page.getByLabel("Запись в память").fill("Сверить экраны");
  await page.locator("input[type=date]").fill("2020-01-01");
  await click("Подтвердить и запомнить");
  await expect(page.locator(".memory h2")).toContainText("Просрочено: 1");
  await click("Сегодня");
  await expect(page.locator(".briefing")).toContainText(
    "Просрочено · 2020-01-01",
  );
  await page
    .locator(".briefing button")
    .filter({ hasText: "Сверить экраны" })
    .click();
  await expect(page.locator("article h2")).toContainText("Орбита");
  const draft = page.getByLabel("Черновик", { exact: true });
  await page.route("**/api/message/*", (route) => route.abort(), { times: 1 });
  await draft.fill("Проверю макеты");
  await expect(page.getByText(/Не сохранено\./)).toBeVisible();
  await expect(draft).toHaveValue("Проверю макеты");
  await click("Повторить сохранение");
  await expect(page.getByText("Сохранено")).toBeVisible();
  await draft.fill("Спасибо за макеты!");
  await expect(page.getByText("Сохранено")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Черновик", { exact: true })).toHaveValue(
    "Спасибо за макеты!",
  );
  await click("Память");
  await expect(page.locator(".entry h3")).toHaveText("Сверить экраны");
  await click("Изменить");
  await page.getByLabel("Статус", { exact: true }).selectOption("done");
  await click("Сохранить изменения");
  await expect(page.locator(".entry small")).toContainText("Выполнено");
  await click("Сегодня");
  await expect(page.locator(".briefing")).toContainText("Нет просроченных");
  await click("Память");
  await click("Забыть");
  await expect(page.locator(".memory h2")).toContainText("Память · 0");
  await click("Входящие");
  await click("Добавить обязательство");
  await expect(page.getByLabel("Запись в память")).toHaveValue(
    "Пришлите комментарии к навигации.",
  );
  await click("Подтвердить и запомнить");
  await click("Память");
  await expect(page.locator(".entry h3")).toHaveText(
    "Пришлите комментарии к навигации.",
  );
  await click("Забыть");
  await click("Входящие");
  await click("Свернуть меню");
  await expect(page.locator(".compact-logo")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Развернуть меню" }),
  ).toBeVisible();
  await click("Развернуть меню");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(mobileAssistant).toBeInViewport();
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(
    page.getByRole("link", { name: "OpenMail", exact: true }),
  ).toBeInViewport({ ratio: 1 });
  await page.screenshot({ path: "../docs/mobile.png", animations: "disabled" });
  await click("Ассистент");
  await expect(chat).toBeInViewport();
  await message.fill("Найди Орбита");
  await message.press("Enter");
  await chat.locator(".chat-source").click();
  await expect(chat).toBeHidden();
  await expect(page.locator("article h2")).toContainText("Орбита");
  await click("К списку");
  await click("Открыть меню");
  const drawer = page.getByRole("dialog");
  await expect(drawer).toBeVisible();
  await page.screenshot({
    path: "../docs/mobile-menu.png",
    animations: "disabled",
  });
  await drawer.getByRole("button", { name: "Вложения" }).click();
  await expect(page.locator(".letter")).toHaveCount(1);
  await page.locator(".letter").first().click();
  await expect(page.locator("article h2")).toBeInViewport();
  await page.screenshot({
    path: "../docs/mobile-reader.png",
    animations: "disabled",
  });
  await click("К списку");
  await click("Открыть меню");
  await click("Черновики");
  await expect(page.locator(".letter")).toHaveCount(1);
  await page.getByPlaceholder("Поиск по почте").fill("нет такого письма");
  await expect(page.getByText("Ничего не найдено")).toBeVisible();
  await click("Сбросить фильтры");
  expect(
    await page.evaluate(() => document.body.scrollWidth <= innerWidth),
  ).toBeTruthy();
  const deleted = await page.request.post(
    "http://127.0.0.1:18080/api/security?delete=true",
    { headers: { "X-OpenMail": "1" }, data: { password } },
  );
  expect(deleted.ok()).toBeTruthy();
});
