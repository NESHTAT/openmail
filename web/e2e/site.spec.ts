import { expect, test, type Request } from "@playwright/test";

test("Переключение языка сайта, новости и английское демо", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:18081";
  await page.setViewportSize({ width: 320, height: 568 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(origin + "/#news");
  await page.getByRole("link", { name: "English" }).click();
  await expect(page).toHaveURL(origin + "/en.html#news");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.locator("#news")).toContainText("A faster unified inbox");
  await expect(page.locator("body")).not.toContainText(/[А-Яа-яЁё]/);
  await page.getByText("Try the demo").click();
  await page.getByRole("button", { name: "Invoice" }).click();
  await expect(page.locator("#draft")).toHaveValue(/billing details/);
  await page.getByRole("button", { name: "Meeting" }).click();
  await expect(page.locator("#task")).toHaveText(
    "Confirm attendance by Wednesday",
  );
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("link", { name: "Русский" }).click();
  await expect(page).toHaveURL(origin + "/#news");
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
});

test("Скачивание: система, архитектура, ручной выбор и мобильное демо", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:18081";
  const builds = [
    ["macOS", "Apple Silicon · DMG", "macOS-arm64.dmg"],
    ["Windows", "x64 · ZIP", "Windows-x86_64.zip"],
    ["Linux", "Ubuntu 24.04 · x64 · DEB", "Linux-x86_64.deb"],
  ];
  await page.route(origin + "/?*", async (route) => {
    const response = await route.fetch();
    const links = builds
      .map(
        ([system, format, file]) =>
          `<a data-system="${system}" href="/OpenMail-${file}"><b>${system}</b><span>${format}</span></a>`,
      )
      .join("");
    await route.fulfill({
      response,
      body: (await response.text()).replace(
        '<strong id="release">Приложение готовится к выпуску</strong>',
        `<div class="release-version">OpenMail 0.1.0-alpha.39</div><div class="downloads">${links}</div><a href="/releases">Все версии на GitHub</a>`,
      ),
    });
  });
  await page.addInitScript(() => {
    const params = new URLSearchParams(location.search);
    Object.defineProperties(navigator, {
      userAgent: { value: params.get("ua") },
      maxTouchPoints: { value: Number(params.get("touch")) },
      userAgentData: {
        value: params.has("cpu")
          ? {
              platform: params.get("platform"),
              getHighEntropyValues: async () => ({
                architecture: params.get("cpu"),
                bitness: "64",
              }),
            }
          : undefined,
      },
    });
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const primary = page.locator(".actions .cta");
  for (const [index, ua] of [
    "Macintosh; Intel Mac OS X",
    "Windows NT 10.0; Win64; x64",
    "X11; Linux x86_64",
  ].entries()) {
    const [system, format, file] = builds[index];
    await page.goto(`${origin}/?ua=${encodeURIComponent(ua)}`);
    await expect(primary).toHaveText("Скачать для " + system);
    await expect(primary).toHaveAttribute("href", origin + "/OpenMail-" + file);
    await expect(page.locator("#build-format")).toHaveText(format);
    await page.getByText("Другие системы").click();
    await expect(page.locator("#install .downloads a")).toHaveCount(3);
    await page.keyboard.press("Escape");
  }
  for (const params of [
    "ua=Macintosh&platform=macOS&cpu=x86",
    "ua=Linux+aarch64",
    "ua=CrOS",
    "ua=Unknown",
  ]) {
    await page.goto(`${origin}/?${params}`);
    await expect(primary).toHaveAttribute("href", "#install");
    await primary.click();
    await expect(page.locator("#install")).toBeVisible();
  }
  await page.setViewportSize({ width: 320, height: 568 });
  for (const ua of ["iPhone", "Linux; Android", "Macintosh; Intel Mac OS X"]) {
    await page.goto(`${origin}/?ua=${encodeURIComponent(ua)}&touch=5`);
    await expect(primary).toHaveAttribute("href", "#example");
    await primary.click();
    await expect(page.locator("#example")).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByText("Для компьютера", { exact: true }).click();
    await expect(page.locator("#install")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page
        .locator("#install")
        .evaluate((el) => el.scrollHeight - el.clientHeight),
    ).toBe(0);
  }
});

test("Интерфейс: быстрая смена экранов без скачков окна", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("http://127.0.0.1:18081/#tour");
  const tour = page.locator("#tour");
  const active = page.locator("#preview > :not([aria-hidden])");
  await page.evaluate(() => document.fonts.ready);
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const height = await tour.evaluate((el) => el.offsetHeight);
    await page.locator("#screens button").evaluateAll((buttons) => {
      for (const i of [1, 3, 4, 0, 2])
        (buttons[i] as HTMLButtonElement).click();
    });
    await expect(active.locator("img")).toHaveCount(2);
    await page.getByRole("button", { name: "Мобильный" }).focus();
    await page.keyboard.press("ArrowLeft");
    await expect(active).toHaveAttribute("alt", "Тёмная тема");
    await page.getByRole("button", { name: "Редактор" }).click();
    await expect(active).toHaveAttribute("alt", /Редактор/);
    await expect(active).toHaveCSS("opacity", "1");
    expect(await tour.evaluate((el) => el.offsetHeight)).toBe(height);
    expect(
      await tour.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
  }
  await page.keyboard.press("Escape");
  await expect(tour).toBeHidden();
});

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
  const news = page.locator("#news");
  await expect(news).toContainText("Общая лента стала быстрее");
  await expect(news.getByRole("link")).toHaveAttribute(
    "href",
    "https://github.com/NESHTAT/openmail/releases/tag/v0.1.0-alpha.39",
  );
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "для вашей почты",
  );
  await expect(
    page.locator('a[href="/login"],a[href="/register"],a[href="/app"]'),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "GitHub", exact: true }),
  ).toHaveAttribute("href", "https://github.com/NESHTAT/openmail");
  await page.getByRole("link", { name: "Скачать", exact: true }).click();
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
