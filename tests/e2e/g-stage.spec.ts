import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

const SCREENSHOT_DIR = resolve(process.cwd(), "docs/rebuild/review/G-final");

const G_STAGE_ROUTES = [
  { path: "/welcome", shot: "welcome.png" },
  { path: "/tutors", shot: "tutors.png" },
  { path: "/study-room", shot: "study-room.png" },
  { path: "/collection", shot: "collection.png" },
  { path: "/parent", shot: "parent.png" },
  { path: "/compete", shot: "compete.png" },
  { path: "/courses/browser-today-course/analysis", shot: "analysis.png" },
  { path: "/courses/browser-today-course/specialties", shot: "specialties.png" },
] as const;

test("G-stage desktop sweep: 0 pageerror/console.error, single h1, core invariants, and live screenshots", async ({
  page,
}) => {
  mkdirSync(SCREENSHOT_DIR, { recursive: true });
  const pageErrors: string[] = [];
  const consoleErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // 1. /welcome/course — 7 track cards, zero age/consent/PIN gate
  await page.goto("/welcome/course");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-testid^="track-card-"]')).toHaveCount(7, { timeout: 15_000 });
  const welcomeText = (await page.locator("body").textContent()) ?? "";
  expect(welcomeText).not.toMatch(/监护人同意|家长PIN|未满14|禁止未成年/);
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "welcome.png"), fullPage: true });

  // 2. /tutors — 19 tutors including 4 Apache-2.0 puppet tutors
  await page.goto("/tutors");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-testid^="tutor-tile-"]')).toHaveCount(19, { timeout: 15_000 });
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "tutors.png"), fullPage: true });

  // 3. /study-room — Pomodoro ring & ambient sound
  await page.goto("/study-room");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[role="timer"]')).toBeVisible();
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "study-room.png"), fullPage: true });

  // 4. /collection — deterministic milestones, zero gacha/probability hints (G-I8)
  await page.goto("/collection");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  const collectionBody = (await page.locator("body").textContent()) ?? "";
  expect(collectionBody).not.toMatch(/抽奖|盲盒|概率|保底|SSR|氪金/);
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "collection.png"), fullPage: true });

  // 5. /parent — parent dashboard
  await page.goto("/parent");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-parent-dashboard="true"]')).toBeVisible();
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "parent.png"), fullPage: true });

  // 6. /compete — AI sparring & league with mandatory G-I7 AI partner badge
  await page.goto("/compete?tab=sparring");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-testid="compete-hub-page"]')).toBeVisible();
  const matchBtn = page.locator("button").filter({ hasText: /匹配|对战|开始/ }).first();
  if (await matchBtn.isVisible().catch(() => false)) {
    await matchBtn.click();
  }
  await expect
    .poll(async () => page.locator('[data-ai-partner="true"]').count(), { timeout: 15_000 })
    .toBeGreaterThanOrEqual(1);
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "compete.png"), fullPage: true });

  // 7. /courses/:id/analysis — G2 exam intelligence report
  await page.goto("/courses/browser-today-course/analysis");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-testid="analysis-g2-page"]')).toBeVisible();
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "analysis.png"), fullPage: true });

  // 8. /courses/:id/specialties — G7 dynamic specialty workspace
  await page.goto("/courses/browser-today-course/specialties");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator('[data-testid="specialties-workspace"]')).toBeVisible();
  await page.screenshot({ path: resolve(SCREENSHOT_DIR, "specialties.png"), fullPage: true });

  expect(pageErrors, "G-stage routes must have 0 uncaught pageerror").toEqual([]);
  expect(consoleErrors, "G-stage routes must have 0 console.error").toEqual([]);
});

test("G-stage mobile 390x844 sweep: zero horizontal overflow and single h1", async ({
  browser,
  baseURL,
}) => {
  const mobile = await browser.newPage({
    baseURL,
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  const pageErrors: string[] = [];
  mobile.on("pageerror", (err) => pageErrors.push(err.message));

  try {
    for (const entry of G_STAGE_ROUTES) {
      await mobile.goto(entry.path);
      const h1s = mobile.getByRole("heading", { level: 1 });
      await expect(h1s.first(), `mobile ${entry.path} h1`).toBeVisible({ timeout: 15_000 });
      await expect(h1s, `mobile ${entry.path} single h1`).toHaveCount(1);
      await expect
        .poll(() => mobile.evaluate(() => document.documentElement.scrollWidth), {
          message: `mobile ${entry.path} must not overflow 390px horizontally`,
        })
        .toBeLessThanOrEqual(390);
    }
    expect(pageErrors).toEqual([]);
  } finally {
    await mobile.close();
  }
});
