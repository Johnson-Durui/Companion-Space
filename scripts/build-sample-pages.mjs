// Print the sample pages in content/pages to PDF. Needs Chrome, `npm ci` and Noto Serif SC (OFL 1.1).
// Chrome stores a variable font glyph by glyph, which triples the file, so point SAMPLE_PAGE_FONTS at a folder
// with the static files NotoSerifSC-Regular.ttf and NotoSerifSC-Bold.ttf.
// Usage: node scripts/build-sample-pages.mjs
import { readdir } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from '@playwright/test';

const folder = resolve(dirname(fileURLToPath(import.meta.url)), '../content/pages');
const fonts = process.env.SAMPLE_PAGE_FONTS && pathToFileURL(resolve(process.env.SAMPLE_PAGE_FONTS)).href;
const faces = fonts ? [['Regular', 400], ['Bold', 700]].map(([name, weight]) => (
  `@font-face{font-family:"Noto Serif SC";font-weight:${weight};src:url("${fonts}/NotoSerifSC-${name}.ttf")}`
)).join('') : '';
const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL ?? 'chrome' });
try {
  const page = await browser.newPage();
  for (const name of (await readdir(folder)).filter((file) => file.endsWith('.html')).sort()) {
    await page.goto(pathToFileURL(join(folder, name)).href);
    if (faces) await page.addStyleTag({ content: faces });
    await page.evaluate(() => Promise.all([document.fonts.load('400 12px "Noto Serif SC"', '光'), document.fonts.load('700 12px "Noto Serif SC"', '光'), document.fonts.ready]));
    const spare = await page.evaluate(() => {
      const foot = document.querySelector('footer').getBoundingClientRect().top;
      const last = document.querySelector('footer').previousElementSibling.getBoundingClientRect().bottom;
      return Math.round(foot - last);
    });
    if (spare < 8) throw new Error(`${name}: the text runs into the footer (${spare}px left)`);
    await page.pdf({ path: join(folder, name.replace(/\.html$/, '.pdf')), preferCSSPageSize: true, printBackground: true });
    console.log(`${name.replace('.html', '.pdf')} (${spare}px to spare)`);
  }
} finally {
  await browser.close();
}
