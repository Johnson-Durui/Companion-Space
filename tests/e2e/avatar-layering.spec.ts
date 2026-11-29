import { expect, test } from "@playwright/test";

test("the short classroom crops the mouth overlay and tutor video together", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 585 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/lessons/browser-avatar-media-builtin-lesson");
  const stage = page.getByTestId("lesson-stage");
  await expect.poll(() => stage.evaluate((host) => {
    const video = host.querySelector<HTMLVideoElement>('video[data-active="true"]');
    const mouth = host.querySelector<HTMLCanvasElement>(".tvb-lipsync-canvas");
    if (!video?.videoWidth || !mouth || video.videoWidth !== mouth.width || video.videoHeight !== mouth.height) {
      return null;
    }
    // With object-fit: cover the scaled frame can extend past the viewport.
    const cropTop = (layer: HTMLElement) => {
      const scale = Math.max(layer.clientWidth / video.videoWidth, layer.clientHeight / video.videoHeight);
      const overflow = video.videoHeight * scale - layer.clientHeight;
      const [, y] = getComputedStyle(layer).objectPosition.split(" ");
      return overflow * Number.parseFloat(y) / 100;
    };
    return Math.abs(cropTop(video) - cropTop(mouth));
  })).toBeLessThan(0.5);
});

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
