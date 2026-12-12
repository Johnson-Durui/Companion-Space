// Run with node tests/demo/classroom.mjs. No API server, accounts or saved lessons needed.
import assert from "node:assert/strict";
import { createReadStream, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const root = fileURLToPath(new URL("../../docs/", import.meta.url));
const mime = {
  ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
  ".vtt": "text/vtt; charset=utf-8", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
  ".html": "text/html; charset=utf-8", ".woff2": "font/woff2",
};
const server = createServer((req, res) => {
  const url = new URL(req.url, "http://localhost/");
  const filename = resolve(root, "." + decodeURIComponent(url.pathname), url.pathname.endsWith("/") ? "index.html" : "");
  const stat = filename.startsWith(resolve(root) + sep) && statSync(filename, {throwIfNoEntry: false});
  if (!stat?.isFile()) {
    res.writeHead(404).end();
    return;
  }
  const { size } = stat;
  const range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || "");
  const start = range ? Number(range[1]) : 0;
  const end = range?.[2] ? Math.min(size - 1, Number(range[2])) : size - 1;
  if (range && start > end) {
    res.writeHead(416, {"Content-Range": `bytes */${size}`}).end();
    return;
  }
  const headers = {
    "Content-Type": mime[extname(filename)] ?? "application/octet-stream",
    "Content-Length": end - start + 1, "Accept-Ranges": "bytes",
  };
  if (range) headers["Content-Range"] = `bytes ${start}-${end}/${size}`;
  res.writeHead(range ? 206 : 200, headers);
  const stream = createReadStream(filename, range ? {start, end} : {});
  res.on("close", () => stream.destroy());
  stream.pipe(res);
});
await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
let browser;
try {
  browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL || undefined, args: ["--mute-audio"]});
  const origin = `http://127.0.0.1:${server.address().port}`;
  for (const [width, height] of [[844, 390], [1366, 768], [1024, 768], [390, 844], [320, 640]]) {
    const page = await browser.newPage({viewport:{width, height}, reducedMotion:"reduce"});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", res => { if (res.status() >= 400) errors.push(res.url()); });
    const button = selector => page.locator(selector).first();
    const click = selector => button(selector).click({timeout: 5000});
    const station = i => page.locator("#chapterDots button").nth(i).click();
    const checkFit = async () => {
      const widths = await page.evaluate(() =>
        [document.documentElement, document.getElementById("lessonStage")].map(el => el.scrollWidth - el.clientWidth));
      assert.ok(widths.every(n => n <= 2), `${width} overflow: ${widths}`);
    };
    await page.goto(origin + "/demo/");
    await page.waitForSelector("#teachThisSlideBtn");
    await click("#muteBtn");
    const reachable = await page.locator("#teachThisSlideBtn").evaluate(el => {
      const r = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
    });
    assert.ok(reachable, `${width}: primary lesson action must be reachable without scrolling`);
    const dockVisible = await button("#chapterDots button").evaluate(el => {
      const box = el.getBoundingClientRect();
      return box.bottom <= innerHeight && box.top >= 0;
    });
    assert.ok(dockVisible, `${width}: lesson stations should stay reachable`);
    const light = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
    assert.ok(light.includes("light") && !light.includes("dark"), "the classroom must stay light");
    await checkFit();
    await click("#playPauseBtn");
    assert.equal(await button("#playPauseBtn").getAttribute("aria-pressed"), "true");
    await click("#teachThisSlideBtn");
    assert.equal(await button("#playPauseBtn").getAttribute("aria-pressed"), "false");
    assert.equal(await button("#teachThisSlideBtn").getAttribute("aria-pressed"), "true");
    await click("#teachThisSlideBtn");
    assert.equal(await page.locator(".fs-spotlight-box").count(), 0);
    await click("[data-slide-idx='2']");
    await click("[data-ppt-layout='split']");
    await click("[data-ppt-render='card']");
    await click("[data-bullet-idx='1']");
    await checkFit();
    await click("#syncTeacherSlideBtn");
    assert.equal(await page.locator("[data-slide-idx][aria-pressed=true]").getAttribute("data-slide-idx"),"0");
    await click("#jumpBoardFromPpt");
    await click("[data-board-preset='underdamped']");
    const old = await page.locator("#lambdaSlider").inputValue();
    await page.locator("#lambdaSlider").press("ArrowRight");
    assert.notEqual(await page.locator("#lambdaSlider").inputValue(), old);
    await checkFit();
    await click("[data-board-preset='critical']");
    const priorCaption = await button("#subtitleText").innerText();
    await button("#lambdaSlider").press("ArrowRight");
    assert.notEqual(await button("#subtitleText").innerText(), priorCaption, "the explanation must follow the slider");
    await click("#boardToWorldBtn");
    await checkFit();
    for (const el of await page.locator("[data-style-id]").all()) {
      await el.click();
      assert.equal(await el.getAttribute("aria-checked"), "true");
    }
    await click("[data-world-idx='1']");
    await click("[data-beat-idx='2']");
    await click("#gwResetBtn");
    await checkFit();
    await station(3);
    await click("[data-match-left='c1']");
    await click("[data-match-right='r1']");
    assert.ok(await button("[data-match-left='c1']").isDisabled());
    await click("[data-mini-tab='spotError']");
    await click("[data-spot-id='s2']");
    const prior = await button(".fs-combo-readout").innerText();
    await page.keyboard.press("2");
    assert.equal(await button(".fs-combo-readout").innerText(), prior, "repeated clicks must not count twice");
    await click("[data-spot-id='s4']");
    await checkFit();
    await station(4);
    assert.equal(await page.locator("[data-roster-tutor]").count(),19);
    await click("[data-roster-tutor='xuechuan']");
    await page.waitForFunction(() => window.__demoApi.getState().tutor === "xuechuan");
    await click("[data-rfilter='puppet']");
    await click("[data-roster-tutor='panda']");
    assert.equal(await page.evaluate(() => window.__demoApi.getState().tutor), "xuechuan");
    await checkFit();
    if (width <= 420) await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await station(5);
    const top = await button(".fs-summary-hero").evaluate(el => el.getBoundingClientRect().top);
    assert.ok(top >= 0 && top < height, `${width}: switching chapters should show the start of the new lesson`);
    await click("#switchToRoboticsCta");
    await click("#modeQuickBtn");
    await click("#scriptDrawerBtn");
    await page.keyboard.press("Escape");
    await click("#expFlagshipBtn");
    await station(0);
    await checkFit();
    assert.deepEqual(errors, []);
    if (width === 390 || width === 1366) {
      if (width === 390) await page.route(/(?:hero-demo|cover-en)\.webp/, route => route.abort());
      // A broken poster must leave a playable, localized title in its place.
      if (width === 390) await page.route(/light-(?:zh|en)\.webp/, route => route.abort());
      await page.goto(origin + "/film/");
      await page.waitForSelector(width === 390 ? "#fallback" : "#poster");
      assert.equal(await button("#quality").inputValue(), width === 390 ? "720" : "1080");
      await click("#lang");
      assert.equal(await page.locator("html").getAttribute("lang"), "en");
      if (width === 390) assert.match(await button("#fallback").innerText(), /The Other End of Light/);
      await click("#play");
      const feature = page.locator("#film");
      await page.waitForFunction(() => document.querySelector("video").currentTime > 0);
      const info = await feature.evaluate(v => ({width:v.videoWidth, duration:v.duration, source:v.currentSrc}));
      assert.equal(info.width, width === 390 ? 1280 : 1920);
      assert.equal(info.duration, 86);
      assert.equal(info.source, await button("#download").evaluate(a => a.href));
      await click(".chapters button:last-child");
      await page.waitForFunction(() => {
        const v = document.querySelector("video");
        return !v.seeking && v.currentTime >= 79 && v.readyState >= 2;
      });
      const at = await feature.evaluate(v => { v.pause(); return v.currentTime; });
      await click("#lang");
      await page.waitForFunction(old => {
        const v = document.querySelector("video");
        return v.currentSrc !== old && v.readyState >= 2 && !v.seeking;
      }, info.source);
      assert.ok(await feature.evaluate((v, pos) => v.paused && Math.abs(v.currentTime - pos) < .1, at));
      assert.equal(await button(".chapters button:last-child").getAttribute("aria-current"), "true");
      const before = await button("#incidence").textContent();
      await button("#angle").press("ArrowRight");
      assert.notEqual(await button("#incidence").textContent(), before);
      await click('[data-lab="stars"]');
      await click('[data-gas="H"]');
      assert.equal(await button('[data-gas="H"]').getAttribute("aria-pressed"), "true");
      await click("#previous");
      assert.match(await button("#poster").innerText(), /一杯水里的物理课/);
      await click("#language");
      assert.match(await button("#poster").innerText(), /A Physics Lesson in a Cup of Tea/);
      await click("#poster");
      await page.waitForFunction(() => {
        const film = document.querySelector("video");
        return film.currentTime > 0 && film.textTracks[0].activeCues?.length > 0;
      }, null, { timeout: 8000 });
      const movie = page.locator("#film");
      const status = await movie.evaluate(video => {
        video.pause();
        return { mode: video.textTracks[0].mode, text: video.textTracks[0].activeCues[0].text };
      });
      if (width === 390) {
        assert.equal(status.mode, "hidden");
        const line = page.locator(".captions");
        await line.waitFor({ state: "visible" });
        assert.equal(await line.textContent(), status.text);
        const picture = await movie.boundingBox();
        assert.ok((await line.boundingBox()).y >= picture.y + picture.height - 1, "captions must clear the plot");
      } else {
        assert.equal(status.mode, "showing");
      }
      await click("#language");
      assert.equal(await movie.evaluate(video => video.textTracks[0].mode), "disabled");
      await click(".cta");
      await page.waitForSelector("#teachThisSlideBtn");
      assert.deepEqual(errors, []);
    }
    await page.close();
    console.log(`Passed: ${width} × ${height}`);
  }
} finally {
  await browser?.close();
  server.close();
}
