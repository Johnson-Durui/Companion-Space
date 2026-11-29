import { expect, test } from "@playwright/test";

test("the classroom plays tutor video in front of the fallback portrait", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/lessons/browser-avatar-media-builtin-lesson");

  const stage = page.getByTestId("lesson-stage");
  const activeVideo = stage.locator('video[data-active="true"]');
  await expect.poll(() => activeVideo.evaluate((video: HTMLVideoElement) => {
    return !video.paused && video.currentTime > 0;
  })).toBe(true);

  const layering = await activeVideo.evaluate((video) => {
    const mediaStage = video.closest<HTMLElement>(".tvb-media-stage")!;
    const portrait = mediaStage.parentElement!.querySelector<HTMLElement>(".tvb-still-layer")!;
    const { left, top, width, height } = portrait.getBoundingClientRect();
    // The visual layers normally ignore the pointer. Include the media stage in the hit test.
    mediaStage.style.pointerEvents = "auto";
    try {
      const layers = document.elementsFromPoint(left + width / 2, top + height / 2);
      return layers.filter((layer) => layer === mediaStage || layer === portrait)
        .map((layer) => layer === mediaStage ? "video" : "portrait");
    } finally {
      mediaStage.style.removeProperty("pointer-events");
    }
  });
  expect(layering).toEqual(["video", "portrait"]);
});
