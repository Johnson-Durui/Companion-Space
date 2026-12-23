import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { compilePortrait, parsePortrait } from "../portrait-landmarks";
import { PortraitMotion } from "../portrait-motion";
import { restPose, type PortraitPose } from "../portrait-renderer";
import type { AudioLipSyncFrame } from "../types";

const pack = resolve(dirname(fileURLToPath(import.meta.url)), "../../../../assets/avatars/packs/tutor-xuechuan");
const geometry = compilePortrait(parsePortrait(JSON.parse(readFileSync(resolve(pack, "portrait.json"), "utf8"))));
const FRAME = 1 / 60;

/** A small generator with a fixed start, so that a failure can be repeated. */
function dice(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 16807) % 2147483647;
    return state / 2147483647;
  };
}

function voice(change: Partial<AudioLipSyncFrame> = {}): AudioLipSyncFrame {
  return { rms: 0.2, open: 0.8, spread: 0.2, round: 0.2, sibilant: 0, viseme: "aa", voiced: true, emphasis: 0, audioTimeMs: 0, playing: true, ...change };
}

function record<T>(motion: PortraitMotion, seconds: number, take: (pose: PortraitPose) => T, each?: () => void): T[] {
  return Array.from({ length: Math.round(seconds / FRAME) }, () => {
    each?.();
    return take(motion.advance(FRAME));
  });
}

/** Lengths in frames of the runs in which `test` holds. */
function runs(values: number[], test: (value: number, index: number) => boolean): { start: number; length: number }[] {
  const found: { start: number; length: number }[] = [];
  values.forEach((value, i) => {
    if (!test(value, i)) return;
    const last = found[found.length - 1];
    if (last && last.start + last.length === i) last.length += 1;
    else found.push({ start: i, length: 1 });
  });
  return found;
}

describe("portrait motion", () => {
  it("starts from the untouched picture", () => {
    const pose = new PortraitMotion(geometry, dice(1)).advance(0);
    const rest = restPose();
    expect({ ...pose, mouth: { ...pose.mouth, teeth: 0 }, strands: [...pose.strands].map(Math.abs) }).toEqual({ ...rest, strands: [...rest.strands] });
  });

  it("blinks irregularly and lets the lids fall faster than they rise", () => {
    const closed = record(new PortraitMotion(geometry, dice(5)), 180, (pose) => pose.eyes[0].closed);
    const blinks = runs(closed, (value) => value > 0.05);
    expect(blinks.length).toBeGreaterThan(20);
    expect(blinks.length).toBeLessThan(90);
    const pauses = blinks.slice(1).map((blink, i) => blink.start - blinks[i]!.start);
    expect(Math.max(...pauses)).toBeGreaterThan(2 * Math.min(...pauses));
    for (const { start, length } of blinks.slice(0, -1)) {
      const course = closed.slice(start, start + length);
      const shut = course.indexOf(Math.max(...course));
      expect(Math.max(...course)).toBeGreaterThan(0.95);
      expect(shut).toBeLessThan(length - shut);
      expect(length * FRAME).toBeLessThan(0.4);
    }
  });

  it("rests its gaze and jumps, instead of gliding", () => {
    const gaze = record(new PortraitMotion(geometry, dice(9)), 120, (pose) => pose.eyes[1].lookX);
    const steps = gaze.slice(1).map((x, i) => Math.abs(x - gaze[i]!));
    const jumps = runs(steps, (step) => step > 0.4);
    expect(jumps.length).toBeGreaterThan(10);
    for (const jump of jumps) expect(jump.length * FRAME).toBeLessThan(0.08);
    expect(jumps.reduce((sum, jump) => sum + jump.length, 0)).toBeLessThan(0.03 * steps.length);
  });

  it("stays quiet: small movements of the head and hardly any tilt", () => {
    const motion = new PortraitMotion(geometry, dice(3));
    const heads = record(motion, 240, ({ yaw, pitch, roll }) => ({ yaw, pitch, roll }));
    expect(Math.max(...heads.map((head) => Math.abs(head.roll)))).toBeLessThan((0.5 * Math.PI) / 180);
    expect(Math.max(...heads.map((head) => Math.abs(head.yaw)))).toBeLessThan(14 * geometry.scale);
    const fastest = Math.max(...heads.slice(1).map((head, i) => Math.hypot(head.yaw - heads[i]!.yaw, head.pitch - heads[i]!.pitch)));
    expect(fastest).toBeLessThan(1);
    // Alive all the same.
    expect(Math.max(...heads.map((head) => head.yaw)) - Math.min(...heads.map((head) => head.yaw))).toBeGreaterThan(5);
  });

  it("opens the mouth with the voice and closes it in a pause", () => {
    const motion = new PortraitMotion(geometry, dice(2));
    expect(Math.max(...record(motion, 3, (pose) => pose.mouth.drop))).toBe(0);
    const loud = record(motion, 0.4, (pose) => pose.mouth.drop, () => motion.hear(voice()));
    expect(loud[loud.length - 1]).toBeGreaterThan(10);
    const quiet = record(motion, 0.4, (pose) => pose.mouth.drop, () => motion.hear(voice({ rms: 0.05, open: 0.3 })));
    expect(quiet[quiet.length - 1]).toBeLessThan(0.6 * loud[loud.length - 1]!);
    record(motion, 0.3, () => 0, () => motion.hear(voice({ rms: 0, open: 0, viseme: "sil", voiced: false })));
    expect(motion.pose.mouth.drop).toBeLessThan(0.3);
  });

  it("closes the mouth when the voice stops without a word", () => {
    const motion = new PortraitMotion(geometry, dice(2));
    record(motion, 0.3, () => 0, () => motion.hear(voice()));
    record(motion, 0.8, () => 0);
    expect(motion.pose.mouth.drop).toBe(0);
    record(motion, 0.3, () => 0, () => motion.hear(voice()));
    motion.hush();
    record(motion, 0.2, () => 0);
    expect(motion.pose.mouth.drop).toBeLessThan(1.5);
  });

  it("rounds the lips for an o and not for an a", () => {
    const motion = new PortraitMotion(geometry, dice(2));
    record(motion, 0.5, () => 0, () => motion.hear(voice({ viseme: "oh" })));
    const { width, round } = motion.pose.mouth;
    record(motion, 0.5, () => 0, () => motion.hear(voice({ viseme: "aa" })));
    expect(width).toBeLessThan(0.8 * motion.pose.mouth.width);
    expect(round).toBeGreaterThan(2 * motion.pose.mouth.round);
  });

  it("presses the lips together for b, p and m when the words are known", () => {
    const drops = (text: string) => {
      const motion = new PortraitMotion(geometry, dice(2));
      motion.expectWords([{ text, offsetMs: 300, durationMs: 400 }], 0);
      return record(motion, 0.6, (pose) => pose.mouth.drop, () => motion.hear(voice()));
    };
    const [closing, open] = [drops("大把"), drops("大家")];
    const around = (values: number[]) => Math.min(...values.slice(28, 36));
    expect(around(closing)).toBeLessThan(0.6 * around(open));
  });

  it("looks at the board with the eyes first, then with the head", () => {
    const motion = new PortraitMotion(geometry, dice(4));
    record(motion, 2, () => 0);
    motion.setBoard({ x: 1, y: 0 });
    const course = record(motion, 1.2, (pose) => ({ eye: pose.eyes[0].lookX, head: pose.yaw }));
    expect(course[4]!.eye).toBeGreaterThan(3);
    expect(course[4]!.head).toBeLessThan(0.3 * course[course.length - 1]!.head);
    expect(course[course.length - 1]!.head).toBeGreaterThan(6 * geometry.scale);
  });

  it("starts to move the head before the first word", () => {
    const motion = new PortraitMotion(geometry, dice(4));
    record(motion, 1, () => 0);
    const before = motion.pose.pitch;
    motion.setActivity("speak");
    const lift = record(motion, 0.5, (pose) => pose.pitch);
    expect(Math.min(...lift)).toBeLessThan(before - 0.8);
  });

  it("lets the hair follow late", () => {
    const motion = new PortraitMotion(geometry, dice(4));
    record(motion, 2, () => 0);
    motion.setBoard({ x: 1, y: 0 });
    const tip = record(motion, 3, (pose) => pose.strands[0]!);
    expect(Math.min(...tip.slice(0, 40))).toBeLessThan(-0.7);
    expect(Math.abs(tip[tip.length - 1]!)).toBeLessThan(0.6);
  });
});
