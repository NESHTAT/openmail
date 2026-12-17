import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

const origin = "http://127.0.0.1:18080";
test("Оформление, защита от сброса без SMTP и повторный вход", async ({
  page,
  request,
}) => {
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(origin + "/app");
  await expect(page).toHaveURL(origin + "/login");
  await expect(
    page.getByRole("heading", { name: "С возвращением" }),
  ).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  for (const [width, height, theme, file] of [
    [1440, 840, "Тёмная", "dark"],
    [1440, 840, "Светлая", "light"],
    [390, 844, "Тёмная", "mobile"],
  ] as const) {
    await page.setViewportSize({ width, height });
    await click(theme);
    await expect(
      page.getByRole("button", { name: theme, exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
    await expect(
      page.getByRole("button", { name: "Войти", exact: true }),
    ).toBeInViewport();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: `../docs/access-${file}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await click("Показать пароль");
  await expect(page.locator("#access-password")).toHaveAttribute(
    "type",
    "text",
  );
  await click("Скрыть пароль");
  const email = `access-${randomUUID()}@example.org`;
  const password = randomUUID();
  const headers = { "X-OpenMail": "1" };
  await expect(page.getByText("Забыли пароль?")).toHaveCount(0);
  await click("Создать аккаунт");
  await page.locator("#access-mail").fill(email);
  await page.locator("#access-password").fill(password);
  await click("Создать аккаунт");
  await expect(page.getByText("Подключите почту")).toBeVisible();
  const reset = { email, action: "reset", password: randomUUID() };
  for (const endpoint of ["code", "auth"]) {
    expect(
      (
        await request.post(origin + "/api/" + endpoint, {
          headers,
          data: reset,
        })
      ).status(),
    ).toBe(403);
  }
  expect(
    (
      await request.post(origin + "/api/auth", {
        headers,
        data: { ...reset, action: "register" },
      })
    ).status(),
  ).toBe(409);
  expect((await request.get(origin + "/api/me")).status()).toBe(401);
  await click("Настройки");
  await click("Светлая");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await click("Безопасность");
  await expect(page.getByText("Текущий сеанс")).toBeVisible();
  await click("Общие");
  await click("Выйти");
  await page.locator("#access-mail").fill(email);
  await page.locator("#access-password").fill(password);
  await click("Войти");
  await expect(page.getByText("Подключите почту")).toBeVisible();
  await click("Настройки");
  await click("Изменить логин");
  const updated = `changed-${randomUUID()}@example.org`;
  await page.getByLabel("Новый адрес").fill(updated);
  await page.getByLabel("Текущий пароль").fill(password);
  await click("Сохранить логин");
  await page.locator("#access-mail").fill(updated);
  await page.locator("#access-password").fill(password);
  await click("Войти");
  await click("Настройки");
  await click("Безопасность");
  const next = randomUUID();
  await page.getByLabel("Текущий пароль").fill(password);
  await page.getByLabel("Новый пароль").fill(next);
  await page.getByLabel("Повторите пароль").fill(next);
  await click("Сменить пароль");
  await page.locator("#access-mail").fill(updated);
  await page.locator("#access-password").fill(next);
  await click("Войти");
  await expect(page.getByText("Подключите почту")).toBeVisible();
  expect(
    (
      await page.request.post(origin + "/api/security?delete=true", {
        headers,
        data: { password: next },
      })
    ).ok(),
  ).toBe(true);
});
