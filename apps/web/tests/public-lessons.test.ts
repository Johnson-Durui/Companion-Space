import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
// @ts-expect-error plain module of the public page
import { momentsOf } from "../../../docs/lesson/lesson.js";
// @ts-expect-error plain module
import { derivedFiles, formulasOf, LESSONS } from "../../../scripts/publish-lessons.mjs";

const docs = resolve(__dirname, "../../../docs");
const read = (path: string) => readFileSync(resolve(docs, path), "utf8").replaceAll("\r\n", "\n");

type Moment = {
  who: "tutor" | "student"; text: string; thinks?: string; shown: string; pointed: string; belief: string; mood: string;
  blocks: { id: string; type: string; content?: string; verdict?: string }[];
};
type Event = { type: string; data: Record<string, string> };

describe("the recorded lessons on the public page", () => {
  it("draws and sets formulas with files that match their sources", () => {
    for (const [path, content] of derivedFiles() as [string, string][]) {
      expect(readFileSync(path, "utf8").replaceAll("\r\n", "\n") === content, `${path}: run node scripts/publish-lessons.mjs`).toBe(true);
    }
  });

  it.each(LESSONS as string[])("%s: shows every word that was said, in order", (name) => {
    const replay = JSON.parse(read(`lessons/${name}/replay.json`));
    const moments = momentsOf(replay) as Moment[];
    const spoken = (replay.events as Event[]).filter(({ type }) => type === "say" || type === "student");
    expect(moments.map(({ text }) => text)).toEqual(spoken.map(({ data }) => data.text));
    expect(moments.at(-1)!.belief).toBe("gone");
    for (const moment of moments) {
      expect(moment.blocks.some(({ id }) => id === moment.shown), `${name}: ${moment.text} looks at ${moment.shown}`).toBe(true);
      const picture = `lesson/tutors/${replay.tutor.replace("tutor-", "")}-${moment.mood}.webp`;
      expect(existsSync(resolve(docs, picture)), picture).toBe(true);
    }
    expect(moments.at(-1)!.blocks.filter(({ type }) => type === "question").map(({ verdict }) => verdict)).toEqual(["correct", "correct"]);
  });

  it.each(LESSONS as string[])("%s: has the page, the second reader's report and every formula", (name) => {
    const replay = JSON.parse(read(`lessons/${name}/replay.json`));
    const reading = JSON.parse(read(`lessons/${name}/reading.json`));
    expect(existsSync(resolve(docs, `lessons/${name}/page.jpg`))).toBe(true);
    expect(reading.facts.checked).toBeGreaterThan(30);
    const math = JSON.parse(read(`lessons/${name}/math.json`));
    for (const block of (momentsOf(replay) as Moment[]).at(-1)!.blocks) {
      for (const tex of formulasOf(block.content ?? "")) expect(Object.keys(math)).toContain(tex);
    }
  });

  it("tells the numbers of the second reader's report as they are", () => {
    const page = read("index.html");
    for (const name of LESSONS as string[]) {
      const replay = JSON.parse(read(`lessons/${name}/replay.json`));
      expect(page).toContain(`<strong>${replay.title}</strong>`);
      expect(page).toContain(replay.model);
      expect([replay.recorded_at, "2026 年 12 月 23 日"]).toEqual(["2026-12-23", expect.stringMatching(/12 月 23 日/)]);
    }
    expect(page).toContain("2026 年 12 月 23 日录");
  });
});
