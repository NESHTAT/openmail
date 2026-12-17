import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("Подключение почты и отмена OAuth без обращения к провайдеру", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:18080";
  const headers = { "X-OpenMail": "1" };
  const password = randomUUID();
  const registered = await page.request.post(origin + "/api/auth", {
    headers,
    data: {
      action: "register",
      email: randomUUID() + "@example.org",
      password,
    },
  });
  expect(registered.ok()).toBeTruthy();
  try {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(origin + "/app?connect");
    const form = page.locator(".mail-connect");
    const login = form.getByLabel("Адрес почты или логин");
    await login.fill("reader@gmail.com");
    await form.getByRole("button", { name: "Google", exact: true }).click();
    await expect(form.locator("[name=password]")).toHaveCount(0);
    await expect(
      form.getByRole("button", { name: "Войти через Google" }),
    ).toBeVisible();
    await login.fill("reader@outlook.com");
    await expect(form.locator("[name=client_secret]")).toHaveCount(0);
    await form.getByLabel("Client ID приложения").fill("fixture");
    await page.route("https://login.microsoftonline.com/**", async (route) => {
      const params = new URL(route.request().url()).searchParams;
      const callback = origin + "/oauth/microsoft";
      expect(params.get("redirect_uri")).toBe(callback);
      await route.fulfill({
        status: 302,
        headers: {
          location:
            callback + "?error=access_denied&state=" + params.get("state"),
        },
      });
    });
    await form.getByRole("button", { name: "Войти через Microsoft" }).click();
    await expect(page.getByRole("alert")).toHaveText("Подключение отменено");
    await expect(page).toHaveURL(origin + "/app");
  } finally {
    await page.request.post(origin + "/api/security?delete=true", {
      headers,
      data: { password },
    });
  }
});
