// Puts recorded lessons on the public page.
//
//   node scripts/publish-lessons.mjs <folder of recordings>   copy them into docs/lessons, unchanged
//   node scripts/publish-lessons.mjs                          only rebuild what is derived from them
//   node scripts/publish-lessons.mjs --check                  fail when a derived file is out of date
//
// Derived are the formulas (MathML, so that the page needs no formula library) and the drawing code,
// which is the board's own code from packages/board, compiled.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import katex from "katex";
import ts from "typescript";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
export const LESSONS = ["refraction", "conditional-probability", "carving-the-boat"];
const folder = (name) => join(ROOT, "docs/lessons", name);

export function formulasOf(text) {
  const found = new Set();
  for (const [, tex] of text.matchAll(/\$([^$\n]+)\$/g)) found.add(tex);
  return [...found].sort();
}

function stringsIn(value) {
  if (typeof value === "string") {
    // The board sends drawings and slides as JSON inside a string.
    if (value.startsWith("{")) { try { return stringsIn(JSON.parse(value)); } catch { /* plain text */ } }
    return [value];
  }
  return value && typeof value === "object" ? Object.values(value).flatMap(stringsIn) : [];
}

export function mathOf(replay) {
  const shown = stringsIn([replay.events, replay.questions, replay.tomorrow, replay.knew]).join("\n");
  return Object.fromEntries(formulasOf(shown).map((tex) => [
    tex, katex.renderToString(tex, { output: "mathml", throwOnError: true }).replace(/^<span class="katex">|<\/span>$/g, ""),
  ]));
}

export function derivedFiles() {
  const source = readFileSync(join(ROOT, "packages/board/sketch-draw.ts"), "utf8");
  const { outputText } = ts.transpileModule(source, { compilerOptions: { target: "ES2022", module: "ESNext" } });
  const files = [[join(ROOT, "docs/lesson/sketch-draw.js"),
    `// Compiled from packages/board/sketch-draw.ts by scripts/publish-lessons.mjs. Change it there.\n${outputText}`]];
  for (const name of LESSONS) {
    const replay = JSON.parse(readFileSync(join(folder(name), "replay.json"), "utf8"));
    files.push([join(folder(name), "math.json"), `${JSON.stringify(mathOf(replay), null, 1)}\n`]);
  }
  return files;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const [argument] = process.argv.slice(2);
  if (argument && argument !== "--check") {
    for (const name of LESSONS) {
      mkdirSync(folder(name), { recursive: true });
      for (const file of ["replay.json", "reading.json", "page.jpg"]) copyFileSync(join(argument, name, file), join(folder(name), file));
    }
  }
  const stale = [];
  for (const [path, content] of derivedFiles()) {
    const present = existsSync(path) ? readFileSync(path, "utf8").replaceAll("\r\n", "\n") : null;
    if (present === content) continue;
    if (argument === "--check") stale.push(path); else writeFileSync(path, content);
  }
  if (stale.length) {
    console.error(`Out of date, run "node scripts/publish-lessons.mjs":\n${stale.join("\n")}`);
    process.exitCode = 1;
  }
}
