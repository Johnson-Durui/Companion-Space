import { expect, test } from "@playwright/test";
import t from "../../apps/web/src/locales/zh-CN.json";

test("sample track links survive switching, reloading, and browser navigation", async ({ page }) => {
  await page.goto("/sample-lesson?track=probability&from=welcome");
  const track = page.getByTestId("sample-track-select");
  await expect(track).toHaveValue("probability");
  await expect(page.getByTestId("slide-thumbnail-strip")).toHaveCount(0);
  await track.selectOption("flagship");
  await expect(page.getByTestId("slide-thumbnail-strip")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("track")).toBe("flagship");
  expect(new URL(page.url()).searchParams.get("from")).toBe("welcome");
  await page.goBack();
  await expect(track).toHaveValue("probability");
  await page.reload();
  await expect(track).toHaveValue("probability");
  await page.goto("/sample-lesson?track=unknown");
  await expect(track).toHaveValue("flagship");
});

test("sample recap records only the learner's attempts and can reopen a skipped activity", { tag: "@container" }, async ({ page }) => {
  const writes: string[] = [];
  page.on("request", (r) => {
    if (!["GET", "HEAD"].includes(r.method()) && !r.url().endsWith("/session/bootstrap")
        && !r.url().endsWith("/voice/speak") && !r.url().endsWith("/tts/preview")) writes.push(r.url());
  });
  page.on("websocket", (socket) => writes.push(socket.url()));
  await page.goto("/sample-lesson");
  const report = page.getByTestId("sample-open-recap");
  await report.click();
  const rows = page.getByTestId("sample-practice-row");
  await expect(rows).toHaveCount(3);
  await expect(page.locator('[data-result="unattempted"]')).toHaveCount(3);
  await rows.nth(1).getByRole("button").click();
  const match = page.getByTestId("minigame-block-concept_match");
  await expect(match).toBeVisible();
  await match.getByTestId("minigame-hint-btn").click();
  await expect(match.getByTestId("minigame-hint-banner")).toBeVisible();
  for (const [left, right] of [[1, 2], [2, 1], [3, 3], [4, 4]]) {
    await match.getByTestId(`match-left-l${left}`).click();
    await match.getByTestId(`match-right-r${right}`).click();
  }
  await match.getByTestId("minigame-submit-btn").click();
  await expect(match.getByTestId("minigame-feedback-banner")).toHaveAttribute("data-verdict", "partial");
  await report.click();
  await expect(rows.nth(1)).toHaveAttribute("data-result", "partial");
  await expect(rows.nth(1)).toHaveAttribute("data-attempts", "1");
  await rows.nth(1).getByRole("button").click();
  for (const id of [1, 2, 3, 4]) {
    await match.getByTestId(`match-left-l${id}`).click();
    await match.getByTestId(`match-right-r${id}`).click();
  }
  await match.getByTestId("minigame-submit-btn").click();
  await expect(match.getByTestId("minigame-feedback-banner")).toHaveAttribute("data-verdict", "correct");
  await page.getByTestId("sample-chapter-check").click();
  await page.getByRole("radio", { name: /^A / }).click();
  await report.click();
  await expect(rows.nth(0)).toHaveAttribute("data-result", "unattempted");
  await expect(rows.nth(1)).toHaveAttribute("data-result", "correct");
  await expect(rows.nth(1)).toHaveAttribute("data-attempts", "2");
  await expect(rows.nth(2)).toHaveAttribute("data-result", "incorrect");
  await rows.nth(2).getByRole("button").click();
  await page.getByRole("radio", { name: /^B / }).click();
  await report.click();
  await expect(rows.nth(2)).toHaveAttribute("data-result", "correct");
  await expect(rows.nth(2)).toHaveAttribute("data-attempts", "2");
  await page.getByRole("button", { name: t.sample.restart }).click();
  await report.click();
  await expect(page.locator('[data-result="unattempted"]')).toHaveCount(3);
  expect(writes).toEqual([]);
});

test("slide lecture leads to a playable world that can be completed and reviewed on mobile", async ({ page }) => {
  await page.goto("/sample-lesson?track=flagship");
  const deck = page.getByTestId("classroom-slide-deck-stage");
  await page.getByTestId("slide-thumb-2").click();
  await expect(deck).toHaveAttribute("data-following-teacher", "false");
  await page.getByTestId("explain-this-slide-btn").click();
  await expect(deck).toHaveAttribute("data-following-teacher", "true");
  await expect(deck).toHaveAttribute("data-active-slide", "2");
  await page.getByTestId("slide-playable-world-btn").click();
  const world = page.getByTestId("minigame-block-playable_world");
  await expect(world).toBeVisible();
  const controls = world.getByTestId("playable-world-iframe").contentFrame();
  for (const lever of ["trim", "trim", "vent", "hold", "hold", "core", "couple", "core", "couple"]) {
    await controls.locator(`button[data-ga-action="lv_${lever}"]`).click({ timeout: 5000 });
  }
  await expect(world.getByTestId("minigame-feedback-banner")).toHaveAttribute("data-verdict", "correct");
  await page.getByTestId("sample-chapter-minigame").click();
  await expect(page.getByTestId("minigame-block-concept_match")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  const shell = page.getByTestId("classroom-stage-shell");
  await expect(shell).toHaveAttribute("data-mobile-view", "board");
  await expect(page.getByTestId("sample-mobile-recording")).toBeVisible();
  await expect(page.getByTestId("sample-chapter-minigame")).toBeInViewport({ ratio: 0.95 });
  await page.getByTestId("replay-mobile-view").click();
  await expect(page.getByTestId("lesson-stage")).toBeVisible();
  await page.getByTestId("replay-mobile-view").click();
  await expect(shell).toHaveAttribute("data-mobile-view", "board");
  await page.getByTestId("sample-open-recap").click();
  await expect(page.getByTestId("sample-practice-row").first()).toHaveAttribute("data-result", "correct");
  await expect(page.getByTestId("sample-practice-row").first()).toHaveAttribute("data-attempts", "1");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByTestId("sample-practice-row").last().getByRole("button").click();
  await expect(page.getByRole("radio", { name: /^B / })).toBeVisible();
  await expect(page.getByTestId("sample-chapter-check")).toBeInViewport({ ratio: 0.95 });
});

test("the prerecorded sample renders the teacher stage, accepts a choice, and reaches recap under I11 constraints", async ({ page }) => {
  const sockets: string[] = [];
  const writes: string[] = [];
  page.on("websocket", (socket) => sockets.push(socket.url()));
  page.on("request", (request) => {
    const url = request.url();
    if (
      request.method() !== "GET" &&
      request.method() !== "HEAD" &&
      !url.endsWith("/api/v2/session/bootstrap") &&
      !url.endsWith("/api/v2/tts/preview") &&
      !url.endsWith("/api/v2/voice/speak")
    ) {
      writes.push(`${request.method()} ${url}`);
    }
  });
  await page.clock.install();
  await page.goto("/welcome");
  await page.getByRole("link", { name: t.onboarding.trySampleNoConfig }).click();
  await expect(page.getByTestId("tutor-video-box")).toBeVisible();
  await expect(page.getByTestId("sample-prerecorded-badge")).toContainText(t.classroom.sampleBadge);
  await page.getByRole("button", { name: t.history.play, exact: true }).click();
  const option = page.getByRole("radio", { name: /^B / });
  const advance = page.getByRole("button", { name: t.sample.continue });
  let pausedActivities = 0;
  for (let step = 0; step < 60 && !await option.isVisible(); step += 1) {
    if (await advance.isVisible()) {
      pausedActivities++;
      await advance.click();
    }
    await page.clock.runFor(8_000);
  }
  expect(pausedActivities).toBe(2);
  await expect(option).toBeVisible();
  await option.click();
  await expect(page.getByTestId("sample-feedback").locator("p").first()).not.toBeEmpty();
  const recap = page.getByRole("heading", { name: t.classroom.recap });
  for (let step = 0; step < 120 && !await recap.isVisible(); step += 1) {
    if (await advance.isVisible()) await advance.click();
    await page.clock.runFor(8_000);
  }
  await expect(recap).toBeVisible();
  await expect(page.locator('[data-result="unattempted"]')).toHaveCount(2);
  await expect(page.locator('[data-result="correct"]')).toHaveCount(1);
  expect(sockets).toEqual([]);
  expect(writes).toEqual([]);
});

test("the plot chapter opens with the chart in view on desktop and phone", async ({ page }) => {
  for (const viewport of [{ width: 1366, height: 768 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    await page.goto("/sample-lesson?track=flagship");
    await page.getByTestId("sample-chapter-plot").click();
    const plot = page.locator('[data-kind="plot"] svg').first();
    await expect(plot).toBeInViewport({ ratio: 0.95 });
    await expect(page.getByTestId("plot-controls")).toBeInViewport({ ratio: 0.8 });
    await page.getByTestId("slide-surface-deck").click();
    await expect(plot).toHaveCount(0);
    await page.getByTestId("sample-chapter-plot").click();
    await expect(plot).toBeInViewport({ ratio: 0.95 });
    await expect(page.locator('[data-block-id="slide_main"]')).toHaveCount(0);
    const range = page.getByTestId("plot-controls").getByRole("slider").first();
    const before = await range.inputValue();
    await range.press("ArrowRight");
    await expect(range).not.toHaveValue(before);
  }
});

test("world keyboard controls retain focus and report current measurements across styles", async ({ page }) => {
  await page.goto("/sample-lesson?track=flagship");
  await page.getByTestId("slide-playable-world-btn").click();
  const world = page.getByTestId("minigame-block-playable_world");
  const controls = world.getByTestId("playable-world-iframe").contentFrame();
  const canvas = controls.locator("#ga-canvas");
  const trim = controls.locator('button[data-ga-action="lv_trim"]');
  const damp = controls.locator('button[data-ga-action="lv_damp"]');
  const preview = controls.locator("#ga-preview");

  await trim.focus();
  await trim.press("ArrowRight");
  await expect(damp).toBeFocused();
  await expect(preview).toHaveAttribute("data-ga-preview", "lv_damp");
  await damp.press("ArrowLeft");
  await expect(trim).toBeFocused();
  const initialDescription = await canvas.getAttribute("aria-label");

  await page.keyboard.press("Enter");
  await expect(canvas).not.toHaveAttribute("aria-label", initialDescription!);
  await expect(trim).toBeFocused();
  const updatedDescription = await canvas.getAttribute("aria-label");
  const feedback = controls.locator("#ga-cause");
  await expect(feedback).toBeVisible();
  expect(await feedback.evaluate((el) => {
    const plot = el.ownerDocument.querySelector("canvas")!.getBoundingClientRect();
    return el.getBoundingClientRect().top >= plot.bottom - 1;
  })).toBe(true);
  await expect(feedback).toBeHidden();

  const nextStyle = world.getByTestId("world-style-ink-and-paper");
  await nextStyle.click();
  await expect(nextStyle).toHaveAttribute("aria-pressed", "true");
  await expect(controls.locator("#ga-root")).toHaveAttribute("data-style-pack", "ink-and-paper");
  await expect(canvas).toHaveAttribute("aria-label", updatedDescription!);

  await page.setViewportSize({ width: 320, height: 844 });
  await trim.scrollIntoViewIfNeeded();
  const trimY = await trim.evaluate((button) => button.getBoundingClientRect().top);
  await trim.hover();
  await expect(preview).toHaveAttribute("data-ga-preview", "lv_trim");
  expect(await trim.evaluate((button) => button.getBoundingClientRect().top)).toBeCloseTo(trimY, 0);
  await trim.click();
  await expect(canvas).not.toHaveAttribute("aria-label", updatedDescription!);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
