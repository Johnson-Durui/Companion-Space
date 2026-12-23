import { expect, test, type Page } from "@playwright/test";

// Pages that need no course and no AI service, so that they open in any fresh installation.
const PAGES = [
  "/", "/welcome", "/welcome/course", "/page", "/tutors", "/courses", "/study-room", "/collection", "/parent", "/compete", "/sample-lesson",
  "/settings/me", "/settings/tutor", "/settings/ai", "/settings/voice", "/settings/mobile", "/settings/privacy",
  "/settings/advanced",
];

/** Everything that goes wrong on a page, and everything the browser refuses because the app's own rules forbid it. */
async function watch(page: Page) {
  const problems: string[] = [];
  page.on("response", (response) => {
    if (response.status() >= 500) problems.push(`${response.status()} ${response.url()}`);
  });
  page.on("pageerror", (error) => problems.push(String(error)));
  await page.exposeFunction("reportRefusal", (refusal: string) => problems.push(refusal));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const report = (window as unknown as { reportRefusal(text: string): void }).reportRefusal;
      report(`refused by ${event.effectiveDirective}: ${event.blockedURI} on ${location.href}`);
    });
  });
  return problems;
}

test("every page of a fresh installation opens without an error", { tag: "@container" }, async ({ page }) => {
  test.setTimeout(120_000);
  const problems = await watch(page);
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.locator("h1, h2, [data-testid]").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(problems).toEqual([]);
});

test("the browser runs the app's own code and nothing else", { tag: "@container" }, async ({ page }) => {
  const problems = await watch(page);
  await page.goto("/sample-lesson?track=flagship");
  await page.getByTestId("slide-playable-world-btn").click();
  const world = page.getByTestId("playable-world-iframe").contentFrame();
  await expect(world.locator("button[data-ga-action]").first()).toBeVisible();
  await page.evaluate(async () => {
    const sound = new AudioContext();
    await sound.audioWorklet.addModule("/audio/capture.js");
    await sound.close();
  });
  expect(problems).toEqual([]);

  // A script that study material smuggled into the page.
  await page.evaluate(() => {
    const note = document.createElement("div");
    note.innerHTML = '<img src="/missing.png" onerror="window.smuggled = 1">';
    document.body.append(note, Object.assign(document.createElement("script"), { textContent: "window.smuggled = 1" }));
  });
  await expect.poll(() => problems.filter((problem) => problem.startsWith("refused by script-src")).length).toBe(2);
  expect(await page.evaluate(() => "smuggled" in window)).toBe(false);
});
