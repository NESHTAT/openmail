import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("Разрешение на чат не распространяется на письмо", async ({ page }) => {
  const origin = "http://127.0.0.1:18080";
  const password = randomUUID();
  const post = (path: string, data: object) =>
    page.request.post(`${origin}/api/${path}`, {
      data,
      headers: { "X-OpenMail": "1" },
    });
  await post("auth", {
    action: "register",
    email: randomUUID() + "@example.org",
    password,
  });
  try {
    await post("accounts", { demo: true });
    let local = false;
    await page.route("**/api/me", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.ai = {
        base: local
          ? "http://127.0.0.1:11434/v1"
          : "https://api.groq.com/openai/v1",
        local,
        chatConsent: !local,
        model: "openai/gpt-oss-120b",
        connection: "mock",
      };
      await route.fulfill({ json: data });
    });
    const calls: {
      question: string;
      current?: string;
      ai: { approvedMail?: string; history: { question: string }[] };
    }[] = [];
    await page.route("**/api/agent/*", async (route) => {
      calls.push(route.request().postDataJSON());
      const sources =
        calls.length === 5
          ? [
              { id: calls[2].current, subject: "Макеты", draft: "Спасибо!" },
              {
                id: calls[2].current,
                key: "wait",
                subject: "Макеты",
                draft: "Когда ждать ответ?",
                reminder: true,
              },
            ]
          : [];
      await route.fulfill({
        json: { reply: `Ответ ${calls.length}`, sources },
      });
    });
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    const input = page.getByLabel("Сообщение Пикселю");
    const ask = async (text: string) => {
      await input.fill(text);
      await input.press("Enter");
    };
    await page.goto(origin + "/app");
    await page.locator(".letter").first().waitFor();
    await click("Ассистент");
    await click("Режим ответа Пикселя");
    await expect(page.locator(".mode-options")).toBeVisible();
    await page.keyboard.press("Escape");
    await ask("Привет");
    await expect(page.getByText("Ответ 1", { exact: true })).toBeVisible();
    await ask("Как дела?");
    await expect(page.getByText("Ответ 2", { exact: true })).toBeVisible();
    expect(calls[1].current).toBeUndefined();
    await page.setViewportSize({ width: 390, height: 844 });
    await click("Прикрепить открытое письмо");
    await ask("Письмо");
    await expect(page.getByText("Передать письмо?")).toBeVisible();
    expect(calls).toHaveLength(2);
    await click("Отмена");
    await expect(input).toHaveValue("Письмо");
    await input.press("Enter");
    await click("Отправить один раз");
    await expect(page.getByText("Ответ 3", { exact: true })).toBeVisible();
    expect(calls[2].current).toBeTruthy();
    expect(calls[2].ai.approvedMail).toBe(calls[2].current);
    await ask("Дальше");
    await expect(page.getByText("Ответ 4", { exact: true })).toBeVisible();
    expect(calls[3].current).toBeUndefined();
    expect(calls[3].ai.approvedMail).toBeUndefined();
    expect(calls[3].ai.history.map((t) => t.question)).toEqual([
      "Привет",
      "Как дела?",
    ]);
    await click("Новый чат");
    await ask("Снова");
    await expect(page.getByText("Ответ 5", { exact: true })).toBeVisible();
    await page.getByText("Вариант ответа", { exact: true }).click();
    await click("Подготовить с AI");
    await expect(page.getByText("Передать письмо?")).toBeVisible();
    expect(calls).toHaveLength(5);
    await click("Отправить один раз");
    await expect(page.getByText("Ответ 6", { exact: true })).toBeVisible();
    expect(calls[5].ai.approvedMail).toBe(calls[2].current);
    expect(calls[5].ai.history).toEqual([]);
    await page.getByText("Вариант ответа", { exact: true }).click();
    await page.getByText("Напомнить о письме", { exact: true }).click();
    await click("Подготовить с AI");
    await expect(page.getByText("Передать письмо?")).toBeVisible();
    expect(calls).toHaveLength(6);
    await click("Отправить один раз");
    await expect(page.getByText("Ответ 7", { exact: true })).toBeVisible();
    expect(calls[6].question).toContain("исходящее письмо");
    expect(calls[6].ai.approvedMail).toBe(calls[2].current);
    expect(calls[6].ai.history).toEqual([]);
    local = true;
    await page.reload();
    await page.locator(".letter").first().waitFor();
    await click("Ассистент");
    await click("Прикрепить открытое письмо");
    await ask("Локальная обработка");
    await expect(page.getByText("Ответ 8", { exact: true })).toBeVisible();
    expect(calls[7].current).toBeTruthy();
    expect(calls[7].ai.approvedMail).toBeUndefined();
  } finally {
    await post("security?delete=true", { password });
  }
});
