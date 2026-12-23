import { readFileSync, readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { compilePortrait, parsePortrait, type PortraitLandmarks } from "../portrait-landmarks";

const packs = resolve(dirname(fileURLToPath(import.meta.url)), "../../../../assets/avatars/packs");
const measured = readdirSync(packs, { recursive: true, encoding: "utf8" }).filter((path) => /[\\/]portrait\.json$/.test(path));
const read = (path: string) => JSON.parse(readFileSync(resolve(packs, path), "utf8")) as PortraitLandmarks;

function broken(change: (copy: Record<string, any>) => void) {
  const copy = structuredClone(read(measured[0]!)) as unknown as Record<string, any>;
  change(copy);
  return () => parsePortrait(copy);
}

describe("portrait landmarks", () => {
  it("finds measured portraits to check", () => {
    expect(measured.length).toBeGreaterThan(0);
  });

  it.each(measured)("%s is a face that can be animated", (path) => {
    const { eyes, mouth, scale } = compilePortrait(parsePortrait(read(path)));
    expect(scale).toBeGreaterThan(0.4);
    for (const eye of eyes) {
      const [left, right] = eye.box;
      const [x, , radius, reach] = eye.iris;
      expect(x - radius - reach).toBeGreaterThan(left);
      expect(x + radius + reach).toBeLessThan(right);
      for (let i = 0; i < eye.travel.length; i += 4) {
        const [drop, fold, lift] = eye.travel.subarray(i, i + 3);
        const [, , upper, lower] = eye.curves.subarray(i, i + 4);
        // The lids meet when the eye is closed, and the fold never overtakes the lashes.
        expect(upper! + drop!).toBeGreaterThanOrEqual(lower! - lift! - 0.01);
        expect(fold!).toBeLessThanOrEqual(drop! + (eye.curves[i + 2]! - eye.curves[i + 1]!) + 0.01);
      }
    }
    expect(mouth!.span[1] - mouth!.span[0]).toBeGreaterThan(30 * scale);
  });

  it("names the place of a mistake", () => {
    expect(broken((p) => (p.schema_version = 2))).toThrow(/schema_version/);
    expect(broken((p) => p.eyes.reverse())).toThrow(/eyes must name the left eye/);
    expect(broken((p) => (p.eyes[0].iris[0] = p.eyes[0].upper[0][0] - 5))).toThrow(/eyes\[0\]\.iris/);
    expect(broken((p) => ([p.eyes[1].upper, p.eyes[1].lower] = [p.eyes[1].lower, p.eyes[1].upper]))).toThrow(/eyes\[1\]/);
    expect(broken((p) => p.mouth.line.reverse())).toThrow(/mouth\.line\[1\]/);
    expect(broken((p) => (p.mouth.colors.tongue = "red"))).toThrow(/mouth\.colors\.tongue/);
    expect(broken((p) => (p.chin = [p.chin[0], p.canvas.height + 1]))).toThrow(/chin.*outside/);
    expect(broken((p) => delete p.shoulders)).toThrow(/shoulders/);
  });
});
