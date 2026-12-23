import { expect, test } from "@playwright/test";

// Pages that need no course and no AI service, so that they open in any fresh installation.
const PAGES = [
  "/", "/welcome", "/tutors", "/courses", "/study-room", "/collection", "/parent", "/compete", "/sample-lesson",
  "/settings/me", "/settings/tutor", "/settings/ai", "/settings/voice", "/settings/mobile", "/settings/privacy", "/settings/advanced",
];

test("every page of a fresh installation opens without an error", { tag: "@container" }, async ({ page }) => {
  test.setTimeout(120_000);
  const problems: string[] = [];
  page.on("response", (response) => {
    if (response.status() >= 500) problems.push(`${response.status()} ${response.url()}`);
  });
  page.on("pageerror", (error) => problems.push(String(error)));
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) problems.push(message.text());
  });
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.locator("h1, h2, [data-testid]").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(problems).toEqual([]);
});
