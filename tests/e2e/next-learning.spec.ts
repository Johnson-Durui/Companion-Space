import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import t from "../../apps/web/src/locales/zh-CN.json";
import listeningPack from "../../content/sample-course/representative/cet4/listening.json";

const evidenceDir = process.env.COMPANION_BROWSER_EVIDENCE;

async function capture(page: Page, name: string) {
  if (!evidenceDir) return;
  mkdirSync(evidenceDir, { recursive: true });
  await page.screenshot({ path: resolve(evidenceDir, name), fullPage: name === "oral-confirmation.png" });
}

test("first course survives a failed enrollment and refresh without creating a duplicate", async ({ page }) => {
  const courseName = "Browser resume course";
  let createdCoursePath = "";
  const enrollment = "**/api/v2/courses/*/enrollment";
  await page.route(enrollment, (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    createdCoursePath = new URL(route.request().url()).pathname;
    return route.fulfill({ status: 503, json: { detail: "Intentional enrollment failure" } });
  });
  await page.goto("/welcome/course");
  await page.getByTestId("track-card-cet4").click();
  await page.getByTestId("welcome-track-continue").click();
  await page.getByRole("button", { name: t.onboarding.useRecommended }).click();
  await page.locator('input[name="name"]').fill(courseName);
  await page.getByTestId("welcome-create-course-btn").click();
  await expect(page.getByRole("button", { name: t.common.retry })).toBeVisible();
  await expect.poll(() => createdCoursePath).toContain("/enrollment");
  await capture(page, "onboarding-retry.png");

  await page.unroute(enrollment);
  await page.reload();
  await expect(page.getByTestId("onboarding-flow")).toHaveAttribute("data-step", "4");
  await expect(page.locator('input[name="name"]')).toHaveValue(courseName);
  await page.getByTestId("welcome-create-course-btn").click();
  const coursePath = createdCoursePath.replace("/api/v2", "").replace("/enrollment", "");
  await expect(page).toHaveURL(new RegExp(`${coursePath}/setup`));
  const names = await page.evaluate(async () => {
    const result = await fetch("/api/v2/courses");
    if (!result.ok) throw new Error(`Could not list courses: ${result.status}`);
    const courses: Array<{ name: string }> = await result.json();
    return courses.map((course) => course.name);
  });
  expect(names.filter((name) => name === courseName)).toHaveLength(1);
});

test("today resumes an active lesson and restores the exact three specialty practice sources", async ({ page, request, browser }) => {
  const response = await request.post("/__test__/seed-specialty-followups");
  expect(response.ok()).toBe(true);
  const links: Record<"translation" | "speaking" | "listening", string> = await response.json();
  await page.goto("/");
  const primary = page.getByTestId("today-primary-card");
  await expect(primary.getByRole("link", { name: t.courseHub.stageCtas.continue })).toHaveAttribute(
    "href", /^\/lessons\/browser-.+-lesson$/,
  );
  await expect(primary).toContainText(t.today.nextResumePoint.split("{index}")[0]);
  await primary.locator("summary").filter({ hasText: t.today.nextOtherPractice }).click();
  for (const href of Object.values(links)) {
    await expect(primary.locator(`a[href="${href}"]`)).toBeVisible();
  }
  await capture(page, "today-desktop.png");

  const mobile = await browser.newPage({
    baseURL: new URL(page.url()).origin,
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  try {
    await mobile.goto("/");
    await expect(mobile.getByTestId("today-primary-card")).toBeVisible();
    expect(await mobile.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    const mobileCta = mobile.getByTestId("today-primary-card").getByRole("link", { name: t.courseHub.stageCtas.continue });
    const mobileBounds = await mobileCta.boundingBox();
    expect(mobileBounds).not.toBeNull();
    expect(mobileBounds!.x + mobileBounds!.width).toBeLessThanOrEqual(390);
    await capture(mobile, "today-mobile.png");
  } finally {
    await mobile.close();
  }

  await primary.locator(`a[href="${links.translation}"]`).click();
  await expect(page.getByTestId("specialty-followup")).toContainText("Retain the concrete source detail.");
  await expect(page.getByTestId("rubric-grading-panel")).toBeVisible();
  await captureAfterReload(page, "translation-followup.png", "The garden is useful.");

  await page.goto(links.speaking);
  await expect(page.getByTestId("specialty-followup")).toContainText("Describe a repair workshop you visited.");
  await page.getByRole("button", { name: t.specialties.oralExam.startRepeat }).click();
  await expect(page.getByTestId("oral-exam-panel")).toContainText("Describe a repair workshop you visited.");
  await expect(page.getByRole("button", { name: t.specialties.oralExam.recordBtn })).toBeVisible();
  await capture(page, "speaking-followup.png");

  await page.goto(links.listening);
  await expect(page.getByTestId("specialty-followup")).toContainText("Please meet at the east gate.");
  const sentence = listeningPack.sentences[1];
  await expect(page.getByTestId("listening-drill-panel").getByRole("button", { name: "#2" })).toBeDisabled();
  await page.getByRole("button", { name: t.specialties.listeningDrill.playOriginal }).click();
  await expect.poll(async () => page.locator("audio").evaluate((audio: HTMLAudioElement) => audio.currentTime))
    .toBeGreaterThanOrEqual(sentence.start_ms / 1000);
  await page.getByRole("textbox", { name: t.specialties.listeningDrill.dictationPlaceholder }).fill(sentence.text);
  await page.getByRole("button", { name: t.specialties.listeningDrill.checkSentenceBtn }).click();
  await expect(page.getByTestId("specialty-followup")).toContainText(sentence.text);
  await captureAfterReload(page, "listening-comparison.png", sentence.text);
});

async function captureAfterReload(page: Page, filename: string, answer: string) {
  await page.reload();
  await expect(page.getByTestId("specialty-followup")).toContainText(answer);
  await capture(page, filename);
}

test("sample playback prepares exactly one next utterance and cancels it on pause", async ({ page }) => {
  const speech = "**/api/v2/voice/speak";
  const texts: string[] = [];
  let failed = 0;
  let releasePrefetch: () => void = () => undefined;
  const prefetchHeld = new Promise<void>((settle) => { releasePrefetch = settle; });
  page.on("requestfailed", (request) => {
    if (request.url().endsWith("/voice/speak")) failed += 1;
  });
  await page.route(speech, async (route) => {
    const { text } = route.request().postDataJSON() as { text: string };
    texts.push(text);
    if (texts.length === 2) {
      await prefetchHeld;
      await route.abort().catch(() => undefined);
      return;
    }
    await route.fulfill({ json: {
      kind: "audio", text, engine: "local_neural", format: "pcm_s16le", sample_rate_hz: 24000,
      audio_b64: Buffer.alloc(24000 * 2 * 5).toString("base64"),
    } });
  });
  try {
    await page.goto("/sample-lesson");
    await page.getByRole("button", { name: t.history.play, exact: true }).waitFor();
    const track = page.getByRole("combobox", { name: t.sample.audioTrack });
    if (await track.isVisible()) await track.selectOption("custom");
    await page.getByRole("button", { name: t.history.play, exact: true }).click();
    await expect.poll(() => texts.length).toBe(2);
    expect(texts[0]).not.toBe(texts[1]);
    await page.getByRole("button", { name: t.history.pause, exact: true }).click();
    await expect.poll(() => failed).toBe(1);
    expect(texts).toHaveLength(2);
    await capture(page, "sample-paused.png");
  } finally {
    releasePrefetch();
  }
});

test("oral exam reads the microphone frames and waits for transcript confirmation", async ({ browser, request, baseURL }) => {
  const response = await request.post("/__test__/seed-specialty-followups");
  expect(response.ok()).toBe(true);
  const { speaking } = await response.json() as { speaking: string };
  const isolatedBrowser = await browser.browserType().launch({
    channel: process.env.PLAYWRIGHT_CHANNEL,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  });
  const page = await isolatedBrowser.newPage({ baseURL, permissions: ["microphone"] });
  let capturedByteCount = 0;
  let submissions = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/turn") && request.method() === "POST") submissions += 1;
  });
  await page.route("**/specialties/oral-exam/transcribe", async (route) => {
    const { pcm16_b64: pcm } = route.request().postDataJSON() as { pcm16_b64: string };
    capturedByteCount = Buffer.from(pcm, "base64").length;
    await route.fulfill({ json: { transcript_text: "Draft from the local transcription boundary." } });
  });
  try {
    await page.goto(speaking);
    await page.getByRole("button", { name: t.specialties.oralExam.startRepeat }).click();
    await page.getByRole("button", { name: t.specialties.oralExam.recordBtn }).click();
    await expect(page.getByText(t.specialties.oralExam.recording)).toBeVisible();
    // Allow the real AudioWorklet to emit frames from Chromium's synthetic microphone.
    await page.waitForTimeout(600);
    await page.getByRole("button", { name: t.specialties.oralExam.stopPartBtn }).click();
    await expect(page.getByRole("textbox", { name: t.specialties.oralExam.transcriptLabel }))
      .toHaveValue("Draft from the local transcription boundary.");
    expect(capturedByteCount).toBeGreaterThan(0);
    expect(capturedByteCount % 2).toBe(0);
    expect(submissions).toBe(0);
    await capture(page, "oral-confirmation.png");
    await page.getByRole("textbox", { name: t.specialties.oralExam.transcriptLabel }).fill("The corrected recording transcript.");
    const saved = page.waitForResponse((response) => response.url().endsWith("/turn") && response.ok());
    await page.getByTestId("oral-exam-panel").getByRole("button", { name: t.specialties.common.submit }).click();
    const oral = await (await saved).json();
    expect(oral.transcripts.at(-1).transcript_text).toBe("The corrected recording transcript.");
  } finally {
    await isolatedBrowser.close();
  }
});
