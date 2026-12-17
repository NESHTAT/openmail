import { expect, test, type Request } from "@playwright/test";

test("Сайт и интерактивный пример независимы от кабинета", async ({ page }) => {
  const origin = "http://127.0.0.1:18081";
  const api: string[] = [];
  const cookies: Promise<string | null>[] = [];
  const inspectSite = (r: Request) => {
    cookies.push(r.headerValue("cookie"));
    if (r.url().includes("/api/") || new URL(r.url()).origin !== origin)
      api.push(r.url());
  };
  page.on("request", inspectSite);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(origin);
  await expect(page).toHaveTitle(/OpenMail — Почта без суеты/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "для вашей почты",
  );
  await expect(
    page.locator('a[href="/login"],a[href="/register"],a[href="/app"]'),
  ).toHaveCount(0);
  await expect(page.getByRole("link", { name: "GitHub" })).toHaveAttribute(
    "href",
    "https://github.com/NESHTAT/openmail",
  );
  await page.getByRole("link", { name: "Установить", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Установка" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Ночная тема" }).click();
  await expect(page.locator("body")).toHaveClass("night");
  await page.getByText("Попробовать пример").click();
  await page.getByRole("button", { name: "Счёт", exact: true }).click();
  await page.locator("#done").check();
  await page.locator("#draft").fill("Принято");
  await page.getByRole("button", { name: "Встреча" }).click();
  await expect(page.locator("#done")).not.toBeChecked();
  await page.getByRole("button", { name: "Счёт", exact: true }).click();
  await expect(page.locator("#draft")).toHaveValue("Принято");
  await page.keyboard.press("Escape");
  await page.getByRole("link", { name: "Интерфейс" }).click();
  await page.getByRole("button", { name: "Мобильный" }).click();
  await expect(page.locator("#preview div")).toBeVisible();
  await page.getByRole("button", { name: "Проекты" }).click();
  await expect(page.getByAltText(/Сводка Пикселя/)).toBeVisible();
  await page.getByRole("button", { name: "Закрыть" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Меню сайта" }).click();
  await page.getByRole("link", { name: "Вопросы" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  expect(api).toEqual([]);
  await page.getByRole("link", { name: "OpenMail", exact: true }).click();
  await expect(page).toHaveURL(origin + "/#top");
  page.off("request", inspectSite);
  expect(api).toEqual([]);
  expect((await Promise.all(cookies)).some(Boolean)).toBeFalsy();
  await page.goto("http://127.0.0.1:18080/");
  await expect(page).toHaveURL("http://127.0.0.1:18080/login");
  await expect(
    page.getByRole("heading", { name: "С возвращением" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "OpenMail", exact: true }).click();
  await expect(page).toHaveURL("http://127.0.0.1:18080/login");
});
