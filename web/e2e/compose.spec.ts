import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

async function checkQuit(page: Page) {
  const draft = page.getByLabel("Черновик", { exact: true });
  const flush = () => page.evaluate(() => window.openMailFlushDrafts());
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/message/*", async (route) => {
    if (route.request().method() === "POST") await hold;
    await route.continue();
  });
  const started = page.waitForRequest(
    (request) =>
      request.method() === "POST" && request.url().includes("/api/message/"),
  );
  await draft.fill("Первая правка");
  const request = await started;
  await draft.fill("Последняя правка");
  const saving = flush();
  release();
  expect(await saving).toBe(true);
  await page.reload();
  await expect(draft).toHaveValue("Последняя правка");
  expect(
    (
      await page.request.post(request.url(), {
        headers: { "X-OpenMail": "1" },
        data: {
          draft: "Из другой вкладки",
          previous_draft: "Последняя правка",
        },
      })
    ).ok(),
  ).toBe(true);
  await draft.fill("Не терять");
  expect(await flush()).toBe(false);
  await expect(draft).toHaveValue("Не терять");
  await expect(
    page.getByText(/Черновик изменён в другой вкладке/),
  ).toBeVisible();
}

test("Ответ из alpha.36: переход к переписке только после сохранения", async ({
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
    const [mail] = await (
      await page.request.get(`${origin}/api/mail/${box}`)
    ).json();
    const content = {
      subject: `Восстановленный ответ: Re: ${mail.subject}`,
      html: "Ответ",
    };
    const { id } = await (
      await post(`letters/${box}/new`, { revision: 0, content })
    ).json();
    const path = `letters/${box}/${id}`;
    await page.goto(origin + "/app");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await click("Черновики");
    await page.getByText(content.subject, { exact: true }).click();
    const dialog = page.locator("dialog.composer");
    await expect(dialog.getByLabel("Кому")).toHaveValue("");
    await click("Найти переписку по теме");
    const match = dialog
      .getByRole("region", { name: "Поиск переписки" })
      .getByText(mail.subject, { exact: true });
    await match.click();
    await expect(page.locator("article h2")).toContainText(mail.subject);
    await click("Черновики");
    await page.getByText(content.subject, { exact: true }).click();
    await click("Найти переписку по теме");
    expect(
      (
        await post(path, {
          revision: 1,
          content: { ...content, html: "Из другой вкладки" },
        })
      ).ok(),
    ).toBeTruthy();
    await dialog.getByLabel("Текст письма").fill("Не терять");
    await match.click();
    await expect(dialog.getByRole("status")).toHaveText("Не сохранено");
    await expect(dialog.getByLabel("Текст письма")).toHaveText("Не терять");
  } finally {
    await post("security?delete=true", { password });
  }
});

test("Новое письмо: форматирование, вложение, конфликт правок и EML", async ({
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
    await click("Ответить всем");
    const reply = page.getByRole("dialog", { name: "Ответить всем" });
    await expect(reply.getByLabel("Кому")).toHaveValue("anna@example.org");
    await expect(reply.getByLabel("Тема")).toHaveValue(/^Re: Макеты/);
    await expect(reply.locator("blockquote")).toContainText("первый экран");
    await expect(reply.locator(".letter-file")).toHaveCount(0);
    await click("Сохранить и закрыть");
    await click("Переслать");
    const forward = page.getByRole("dialog", { name: "Переслать" });
    await expect(forward.getByLabel("Кому")).toHaveValue("");
    await expect(forward.locator(".letter-file")).toHaveCount(2);
    await click("Убрать Скан заказа.jpg");
    await click("Сохранить и закрыть");
    await click("Черновики");
    await page
      .locator(".letters")
      .getByText(/^Fwd: Макеты/)
      .click();
    await expect(page.locator(".letter-file")).toHaveCount(1);
    await expect(page.locator(".letter-file")).toContainText(
      "План экранов.csv",
    );
    await click("Сохранить и закрыть");
    await click("Входящие");
    await click("Написать");
    const dialog = page.getByRole("dialog", { name: "Новое письмо" });
    await dialog.getByLabel("Кому").fill("anna@example.org");
    await dialog.getByLabel("Тема").fill("План обсуждения");
    const body = dialog.getByLabel("Текст письма");
    await body.fill("Прилагаю документ");
    await body.selectText();
    await click("Ссылка");
    const link = page.getByRole("dialog", { name: "Вставить ссылку" });
    await link.getByLabel("Адрес ссылки").fill("https://example.org/plan");
    await click("Вставить");
    await expect(body.locator("a")).toHaveText("Прилагаю документ");
    await expect(body.locator("a")).toHaveAttribute(
      "href",
      "https://example.org/plan",
    );
    await body.fill("Прилагаю документ");
    await body.selectText();
    await click("Полужирный");
    await expect(body.locator("b,strong")).toHaveText("Прилагаю документ");
    await click("Проверить с Пикселем");
    await expect(dialog).toContainText("Вы упомянули вложение");
    const files = await page.evaluateHandle(() => {
      const data = new DataTransfer();
      data.items.add(new File(["123"], "План.txt", { type: "text/plain" }));
      return data;
    });
    await body.dispatchEvent("drop", { dataTransfer: files });
    await expect(dialog).toContainText("План.txt");
    await expect(dialog.getByRole("status")).toHaveText("Сохранено");
    await click("Сохранить и закрыть");
    await click("Черновики");
    await page.locator(".letters").getByText("План обсуждения").click();
    await expect(body.locator("b,strong")).toHaveText("Прилагаю документ");
    await expect(dialog).toContainText("План.txt");
    const download = page.waitForEvent("download");
    await click("Скачать EML");
    expect((await download).suggestedFilename()).toBe("OpenMail.eml");
    const rows = await (
      await page.request.get(origin + "/api/letters/" + box)
    ).json();
    const row = rows.find(
      (item: { subject: string }) => item.subject === "План обсуждения",
    );
    expect(
      (
        await post(`letters/${box}/${row.id}`, {
          revision: row.revision,
          content: { subject: "Другой текст", html: "Правки" },
        })
      ).ok(),
    ).toBeTruthy();
    await dialog.getByLabel("Тема").fill("Новая версия");
    await click("Сохранить и закрыть");
    await expect(dialog.getByRole("alert")).toContainText("изменён");
    await click("Сохранить как копию");
    await expect(dialog.getByRole("status")).toHaveText("Сохранено");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: "dark" });
    expect(
      await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    await click("Сохранить и закрыть");
    await expect(page.locator(".letters")).toContainText("Другой текст");
    await expect(page.locator(".letters")).toContainText("Новая версия");
    await page.setViewportSize({ width: 1280, height: 840 });
    await page.locator(".letters").getByText("Новая версия").click();
    await dialog.getByLabel("Скрытая копия").fill("private@example.org");
    await click("Проверить отправку");
    const confirmation = page.getByRole("dialog", {
      name: "Подтверждение отправки",
    });
    await expect(confirmation).toContainText("private@example.org");
    await expect(confirmation).toContainText("План.txt");
    await click("Отмена");
    await expect(dialog.getByLabel("Кому")).toHaveValue("anna@example.org");
    await click("Проверить отправку");
    await confirmation.getByLabel("Когда отправить").selectOption("later");
    await expect(
      confirmation.getByText("Запланировать проверку"),
    ).toBeDisabled();
    const tomorrow = new Date(Date.now() + 86400000);
    await confirmation
      .getByLabel("Дата и время")
      .fill(
        new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60000)
          .toISOString()
          .slice(0, 16),
      );
    await click("Запланировать проверку");
    await expect(dialog.getByRole("status")).toContainText("Запланировано");
    await click("Закрыть");
    await click("Исходящие");
    await page.locator(".letters").getByText("Новая версия").click();
    await click("Отменить отправку");
    await click("Черновики");
    await page.locator(".letters").getByText("Новая версия").click();
    await expect(dialog.getByLabel("Скрытая копия")).toHaveValue(
      "private@example.org",
    );
    await expect(dialog).toContainText("План.txt");
    await click("Проверить отправку");
    await click("Проверить без отправки");
    await expect(dialog.getByRole("status")).toContainText(
      "Демо · без отправки",
    );
    await click("Закрыть");
    await click("Исходящие");
    await page.locator(".letters").getByText("Новая версия").click();
    const receipt = page.getByRole("dialog", { name: "Исходящие" });
    await expect(receipt).toContainText("План.txt");
    await expect(receipt.getByRole("textbox")).toHaveCount(0);
    await test.step("Выход во время сохранения и конфликт правок", async () => {
      await page.goto(origin + "/app");
      await checkQuit(page);
    });
  } finally {
    await post("security?delete=true", { password });
  }
});
