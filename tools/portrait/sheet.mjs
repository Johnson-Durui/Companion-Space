/**
 * Pictures to judge a tutor's landmarks by:
 *   node tools/portrait/sheet.mjs tutor-xuechuan [more tutors] [--out folder]
 * Writes <tutor>-marks.png (the measured points on the picture) and <tutor>-sheet.png (blink,
 * glances, turns, mouths), and checks that the tutor at rest is the untouched portrait.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { createServer } from "vite";

const root = resolve(fileURLToPath(import.meta.url), "../../..");
const names = process.argv.slice(2);
const at = names.indexOf("--out");
const out = resolve(at < 0 ? resolve(root, "outputs/portrait") : names.splice(at, 2)[1] ?? ".");
if (!names.length) {
  console.error("Name at least one tutor, for example: node tools/portrait/sheet.mjs tutor-xuechuan");
  process.exit(2);
}
mkdirSync(out, { recursive: true });

const server = await createServer({ root, configFile: false, appType: "mpa", logLevel: "error", server: { host: "127.0.0.1", port: 0, hmr: false, watch: null }, optimizeDeps: { noDiscovery: true, include: [] } });
await server.listen();
const browser = await chromium.launch({ channel: "chrome" }).catch(() => chromium.launch());
try {
  const page = await browser.newPage();
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/tools/portrait/page.html`);
  await page.waitForFunction("window.portrait");
  for (const tutor of names) {
    for (const kind of ["marks", "sheet"]) {
      const address = await page.evaluate(([kind, tutor]) => window.portrait[kind](tutor), [kind, tutor]);
      writeFileSync(resolve(out, `${tutor}-${kind}.png`), Buffer.from(address.split(",")[1], "base64"));
    }
    const off = await page.evaluate((tutor) => window.portrait.difference(tutor), tutor);
    console.log(`${tutor}: ${off <= 1 ? "at rest the same as the portrait" : `at rest off by up to ${off} of 255`}, pictures in ${out}`);
    if (off > 1) process.exitCode = 1;
  }
} catch (error) {
  console.error(String(error.message ?? error).split("\n")[0].replace(/^page\.evaluate: (Error: )?/, ""));
  process.exitCode = 1;
} finally {
  await browser.close();
  await server.close();
}
