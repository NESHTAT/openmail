import { chromium, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

const phase = process.argv[2];
if (!["before", "after", "restart", "rollback", "restored"].includes(phase))
  throw Error("Unknown upgrade phase");
const before = phase === "before";
const password = readFileSync(0, "utf8");
const origin = "http://127.0.0.1:18188";
const original = "Проверю макеты до пятницы.\nСпасибо за материалы!";
const updated = original + "\nВстреча в 15:00.";
const recovered = original + "\nПосле восстановления.";
const expected = {
  before: "",
  after: original,
  restart: updated,
  rollback: original,
  restored: recovered,
};
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  page.setDefaultTimeout(10000);
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto(origin + (before ? "/register" : "/login"));
  await page.locator("input[type=email]").fill("upgrade@example.org");
  await page.locator("input[type=password]").fill(password);
  await click(before ? "Создать аккаунт" : "Войти");
  if (before) await click("Открыть демонстрацию");
  await expect(page.locator(".reader h2")).toContainText("Орбита");
  const draft = page.getByLabel("Черновик", { exact: true });
  await expect(draft).toHaveValue(expected[phase]);
  const text = { before: original, after: updated, rollback: recovered }[phase];
  if (text) {
    await draft.fill(text);
    await expect(page.locator(".compose .primary").last()).toHaveText(
      "Сохранено",
    );
  }
  await page.reload();
  await expect(draft).toHaveValue(text ?? expected[phase]);
  console.log(`Upgrade: ${phase}, draft after reload OK`);
  const reminder = "Здравствуйте!\nКогда можно будет получить исходники?";
  if (phase !== "after" && phase !== "restart") {
    await page
      .getByRole("navigation", { name: "Боковая панель" })
      .getByLabel("Отправленные")
      .click();
    if (before) await page.getByText("Показать пример").click();
    await expect(page.locator(".reader .body")).toContainText("исходники");
    if (before) {
      await draft.fill(reminder);
      await expect(page.locator(".compose .primary").last()).toHaveText(
        "Сохранено",
      );
    } else {
      await expect(draft).toHaveValue(reminder);
    }
  } else {
    await click("Ассистент");
    await click("Кто мне не ответил?");
    const preview = page.locator(".exchange details");
    await preview.getByText("Сохранённый черновик").click();
    await expect(preview.locator("p")).toHaveText(reminder);
    await preview.getByText("Открыть в редакторе").click();
    await expect(draft).toHaveValue(reminder);
    console.log("Upgrade: Pixel retained the saved reminder");
  }
} finally {
  await browser.close();
}
