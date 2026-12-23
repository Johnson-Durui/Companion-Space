import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import t from "../../apps/web/src/locales/zh-CN.json";

const copy = t.onepage;
const slides = readFileSync(resolve("docs/demo/assets/lesson.pptx"));
const sheet = (page: Page) => page.getByTestId("page-sheet");

/** Counts what the learner does; everything else is the program's work. */
function clicker(page: Page) {
  let clicks = 0;
  return { click: async (target: ReturnType<Page["getByTestId"]>) => { clicks += 1; await target.click(); }, count: () => clicks, page };
}

test.afterAll(async ({ request }) => { await request.post("/__test__/models/on"); });

test("without a model the page opens all the same, and the start button leads to the connection", async ({ page }) => {
  await page.request.post("/__test__/models/off");
  await page.goto("/page");
  await page.getByTestId("sample-refraction").click();
  await expect(sheet(page).getByRole("img")).toBeVisible();
  await expect(page.getByText(copy.connectFirst)).toBeVisible();
  await page.getByTestId("start-page-lesson").click();
  await expect(page.getByRole("dialog", { name: t.connectWizard.title })).toBeVisible();
});

test("from the first screen to a lesson on the page in three clicks", async ({ page }) => {
  await page.request.post("/__test__/models/on");
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const hand = clicker(page);
  await page.goto("/welcome");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(copy.heading);
  await hand.click(page.getByTestId("sample-refraction"));

  await expect(sheet(page).getByRole("img")).toBeVisible();
  await hand.click(page.getByTestId("passage-10"));
  await expect(page.getByTestId("passage-10")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("page-marks").getByRole("listitem")).toHaveCount(1);
  await page.getByTestId("page-question").fill("铅笔明明是直的，怎么就像断了？");
  await expect(page.getByTestId("start-page-lesson")).toBeInViewport();

  const wish = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/lesson"));
  await hand.click(page.getByTestId("start-page-lesson"));
  expect((await wish).postDataJSON()).toMatchObject({ question: "铅笔明明是直的，怎么就像断了？", passages: [10], region: null });
  await page.waitForURL(/\/lessons\//);
  await expect(page.getByTestId("classroom-slide-deck-stage")).toBeVisible();
  expect(hand.count()).toBe(3);
  expect(errors).toEqual([]);

  // The page waits on the start page, too.
  await page.goto("/");
  await expect(page.getByTestId("page-desk").getByRole("listitem")).toHaveCount(1);
});

test("a file with several pages asks which one, and a frame marks a part of it", async ({ page }) => {
  await page.goto("/page");
  await page.getByTestId("page-file").setInputFiles({
    name: "lesson.pptx", mimeType: "application/vnd.openxmlformats-officedocument.presentationml.presentation", buffer: slides,
  });
  const picker = page.getByTestId("page-picker");
  await expect(picker.getByRole("heading", { level: 1 })).toHaveText(copy.pickTitle);
  expect(await picker.getByRole("listitem").count()).toBeGreaterThan(2);
  await page.getByTestId("page-number").fill("3");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/page\/[^/]+\/3$/);
  await expect(sheet(page)).toBeVisible();
});

test("pasted words become a page whose sentences can be marked", async ({ page }) => {
  await page.goto("/page");
  await expect(page.getByTestId("page-drop")).toBeVisible();
  await page.evaluate(() => {
    const data = new DataTransfer();
    data.setData("text/plain", "光从水中斜射入空气时，折射角大于入射角。\n\n所以水里的东西看起来比实际的浅。");
    window.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true }));
  });
  await expect(page.getByTestId("page-text")).toHaveValue(/折射角大于入射角/);
  await page.getByRole("button", { name: copy.textDone }).click();
  await expect(sheet(page).getByRole("button")).toHaveCount(2);
  await sheet(page).getByRole("button").last().click();
  await expect(page.getByTestId("page-marks")).toContainText("看起来比实际的浅");
});

test("a frame can be drawn with the mouse and taken away again", async ({ page }) => {
  await page.goto("/page");
  await page.getByTestId("sample-conditional-probability").click();
  await expect(sheet(page).getByRole("img")).toBeVisible();
  const box = (await sheet(page).boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height * 0.2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.4, { steps: 6 });
  await page.mouse.up();
  await expect(page.getByTestId("page-marks")).toContainText(copy.framed);
  await page.getByRole("button", { name: copy.frameClear }).click();
  await expect(page.getByTestId("page-marks")).toHaveCount(0);
});

test("a file that cannot be read says what to do instead", async ({ page }) => {
  await page.goto("/page");
  const file = page.getByTestId("page-file");
  await file.setInputFiles({ name: "photo.heic", mimeType: "image/heic", buffer: Buffer.from("....ftypheic....") });
  await expect(page.getByRole("alert")).toContainText(t.errors.page_photo_heic);
  await page.getByRole("button", { name: copy.pasteInstead }).click();
  await page.getByTestId("page-text").fill("光");
  await page.getByRole("button", { name: copy.textDone }).click();
  await expect(page.getByRole("alert")).toContainText(t.errors.page_text_too_short);
  await expect(page).toHaveURL(/\/page$/);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test("the camera comes first and the start button stays in reach", async ({ page }) => {
    await page.goto("/page");
    await expect(page.getByRole("button", { name: copy.takePhoto })).toBeVisible();
    await page.getByTestId("sample-carving-the-boat").tap();
    await expect(sheet(page).getByRole("img")).toBeVisible();
    await expect(page.getByTestId("start-page-lesson")).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
});
