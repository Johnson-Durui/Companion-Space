// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VideoDriverManager } from "../driver-manager";
import { LivingPortraitDriver } from "../portrait-driver";
import type { AudioLipSyncFrame, VideoAvatarRuntimeConfig, VideoDriverStatusEvent } from "../types";

const PACK = "/static/avatars/packs/tutor-xuechuan";
const landmarks: unknown = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../assets/avatars/packs/tutor-xuechuan/portrait.json"), "utf8"),
);

/** A graphics card that remembers the uniforms and counts the pictures drawn. */
function graphicsCard() {
  const card = { drawn: 0, given: 0, textures: 0, lost: false, returned: false, uniforms: new Map<string, number[]>() };
  const special: Record<string, unknown> = {
    getProgramParameter: () => true,
    isContextLost: () => card.lost,
    createTexture: () => { card.textures += 1; return {}; },
    deleteTexture: () => { card.textures -= 1; },
    NO_ERROR: 0,
    getError: () => 0,
    getUniformLocation: (_program: unknown, name: string) => name,
    getExtension: () => ({ loseContext: () => { card.returned = true; } }),
    texSubImage2D: () => { card.given += 1; },
    drawArraysInstanced: () => { card.drawn += 1; },
    uniform1f: (name: string, value: number) => card.uniforms.set(name, [value]),
    uniform2fv: (name: string, value: Float32Array) => card.uniforms.set(name, [...value]),
    uniform3fv: (name: string, value: Float32Array) => card.uniforms.set(name, [...value]),
    uniform4fv: (name: string, value: Float32Array) => card.uniforms.set(name, [...value]),
    uniform4f: (name: string, ...value: number[]) => card.uniforms.set(name, value),
  };
  const gl = new Proxy({ canvas: { width: 432, height: 768 } } as Record<string, unknown>, {
    get: (target, name: string) => {
      if (name in target) return target[name];
      if (name in special) return special[name];
      return /^[A-Z]/.test(name) ? name : name.startsWith("create") ? () => ({}) : () => undefined;
    },
  });
  return { card, gl };
}

let frames: Map<number, FrameRequestCallback>;
let clock: number;
let hidden: boolean;
let see: ((visible: boolean) => void) | null;
let fetched: string[];
let bitmaps: { close: ReturnType<typeof vi.fn> }[];
let host: HTMLElement;
let card: ReturnType<typeof graphicsCard>["card"];
let alive: LivingPortraitDriver[];

/** Let the page live on: every waiting animation frame is called 60 times a second. */
function play(seconds: number): void {
  for (let i = 0; i < Math.round(seconds * 60); i += 1) {
    clock += 1000 / 60;
    const due = [...frames.values()];
    frames.clear();
    due.forEach((callback) => callback(clock));
  }
}

const settle = async () => { for (let i = 0; i < 12; i += 1) await Promise.resolve(); };
const canvas = () => host.querySelector("canvas");
const pictures = () => [...host.querySelectorAll("img")];
const surface = () => host.querySelector<HTMLElement>(".tvb-surface")!;
const opening = () => { const [rise, drop] = card.uniforms.get("uMouth")!; return rise! + drop!; };
const still = () => card.uniforms.get("uMix")![0]!;

const loudA: AudioLipSyncFrame = {
  rms: 0.3, open: 0.9, spread: 0.3, round: 0.1, sibilant: 0, viseme: "aa", voiced: true, emphasis: 0, audioTimeMs: 0, playing: true,
};

function config(changes: Partial<VideoAvatarRuntimeConfig> = {}): VideoAvatarRuntimeConfig {
  return {
    characterId: "tutor-xuechuan",
    name: "雪川",
    aspectRatio: "9:16",
    preferredTier: "puppet",
    anchorImage: `${PACK}/anchor.webp`,
    loopPack: {
      crossfadeMs: 180,
      clips: {},
      stills: { praise: `${PACK}/stills/praise.webp`, curious: `${PACK}/stills/curious.webp`, thinking: `${PACK}/stills/thinking.webp` },
    },
    puppet: { manifestUrl: `${PACK}/portrait.json` },
    reducedMotion: false,
    random: () => 0.5,
    ...changes,
  };
}

async function mounted(changes?: Partial<VideoAvatarRuntimeConfig>) {
  const driver = new LivingPortraitDriver();
  alive.push(driver);
  const events: VideoDriverStatusEvent[] = [];
  driver.onStatusChange((event) => events.push(event));
  await driver.mount(host, config(changes));
  return { driver, events };
}

function withoutWebGL(): void {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
}

beforeEach(() => {
  frames = new Map();
  clock = performance.now();
  hidden = false;
  see = null;
  fetched = [];
  bitmaps = [];
  alive = [];
  let request = 0;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { frames.set(++request, callback); return request; });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    fetched.push(url);
    return { ok: true, status: 200, json: async () => landmarks, blob: async () => ({}) };
  }));
  vi.stubGlobal("createImageBitmap", async () => { const bitmap = { close: vi.fn() }; bitmaps.push(bitmap); return bitmap; });
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: (entries: { isIntersecting: boolean }[]) => void) { see = (visible) => callback([{ isIntersecting: visible }]); }
    observe() {}
    disconnect() { see = null; }
  });
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  const graphics = graphicsCard();
  card = graphics.card;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(graphics.gl as never);
  host = document.createElement("div");
  document.body.append(host);
});

afterEach(async () => {
  for (const driver of alive) await driver.unmount();
  // No surface may wait for the next test.
  card.lost = true;
  host.remove();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("LivingPortraitDriver", () => {
  it("shows the picture before anything has loaded and leaves it under the canvas", async () => {
    const driver = new LivingPortraitDriver();
    alive.push(driver);
    const done = driver.mount(host, config());
    await Promise.resolve();
    expect(canvas()).toBeNull();
    expect(pictures()[0]!.getAttribute("src")).toBe(`${PACK}/anchor.webp`);
    expect(pictures()[0]!.style.opacity).toBe("1");
    await done;
    expect(canvas()!.style.opacity).toBe("1");
    expect(pictures()[0]!.style.opacity).toBe("1");
    play(0.5);
    expect(card.drawn).toBeGreaterThan(10);
  });

  it("keeps the picture and says so when the browser has no WebGL", async () => {
    withoutWebGL();
    const { events } = await mounted();
    expect(events.at(-1)).toMatchObject({ state: "degraded", code: "portrait_unavailable", fallbackTier: "static" });
    expect(canvas()).toBeNull();
    expect(pictures()[0]!.style.opacity).toBe("1");
    expect(frames.size).toBe(0);
  });

  it("keeps the picture when the landmarks cannot be read, and names the reason", async () => {
    vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, json: async () => ({ schema_version: 1 }), blob: async () => ({}) }));
    const { events } = await mounted();
    expect(events.at(-1)).toMatchObject({ state: "degraded", code: "portrait_unavailable" });
    expect(events.at(-1)!.reason).toMatch(/canvas|eyes|mouth/);
    expect(pictures()[0]!.style.opacity).toBe("1");
  });

  it("only cross-fades plain pictures when reduced motion is asked for", async () => {
    vi.useFakeTimers();
    const { driver, events } = await mounted({ reducedMotion: true });
    expect(events.at(-1)?.state).toBe("ready");
    expect(canvas()).toBeNull();
    expect(fetched).toEqual([]);
    const seen = () => pictures().find((picture) => picture.style.opacity === "1")!.getAttribute("src");
    expect(seen()).toBe(`${PACK}/anchor.webp`);
    driver.setSituation("wait", 0, 1);
    expect(seen()).toBe(`${PACK}/stills/curious.webp`);
    driver.triggerOneShot("praise", 1);
    expect(seen()).toBe(`${PACK}/stills/praise.webp`);
    vi.advanceTimersByTime(3000);
    expect(seen()).toBe(`${PACK}/stills/curious.webp`);
    expect(frames.size).toBe(0);
  });

  it("does nothing while nobody can see it", async () => {
    const { driver } = await mounted();
    const idle = () => { const before = card.drawn; play(0.5); return frames.size === 0 && card.drawn === before; };
    expect(idle()).toBe(false);

    hidden = true;
    document.dispatchEvent(new Event("visibilitychange"));
    expect(idle()).toBe(true);
    hidden = false;
    document.dispatchEvent(new Event("visibilitychange"));
    expect(idle()).toBe(false);

    see!(false);
    expect(idle()).toBe(true);
    see!(true);
    expect(idle()).toBe(false);

    await driver.suspend("test");
    expect(idle()).toBe(true);
    await driver.resume();
    expect(idle()).toBe(false);

    driver.setSituation("frozen", 0, 1);
    expect(idle()).toBe(true);
    expect(canvas()!.style.opacity).toBe("0");
    driver.setSituation("idle", 0, 2);
    expect(idle()).toBe(false);
    expect(canvas()!.style.opacity).toBe("1");
  });

  it("shows the picture while the WebGL context is lost and goes on when it comes back", async () => {
    await mounted();
    play(0.2);
    const loss = new Event("webglcontextlost", { cancelable: true });
    canvas()!.dispatchEvent(loss);
    expect(loss.defaultPrevented).toBe(true);
    expect(canvas()!.style.opacity).toBe("0");
    expect(frames.size).toBe(0);
    canvas()!.dispatchEvent(new Event("webglcontextrestored"));
    await settle();
    expect(canvas()!.style.opacity).toBe("1");
    const before = card.drawn;
    play(0.2);
    expect(card.drawn).toBeGreaterThan(before);
  });

  it("gives up on a context that does not come back", async () => {
    vi.useFakeTimers();
    const { events } = await mounted();
    canvas()!.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
    vi.advanceTimersByTime(20_000);
    expect(events.at(-1)).toMatchObject({ state: "degraded", code: "portrait_unavailable" });
    expect(canvas()).toBeNull();
    expect(pictures()[0]!.style.opacity).toBe("1");
  });

  it("shows an expression for a moment, but not while the tutor speaks", async () => {
    const { driver } = await mounted();
    driver.setSituation("idle", 0, 1);
    driver.triggerOneShot("praise", 1);
    await settle();
    play(1);
    expect(still()).toBe(1);
    expect(surface().dataset.still).toBe("praise");
    play(3);
    expect(still()).toBe(0);
    expect(surface().dataset.still).toBe("anchor");

    driver.triggerOneShot("praise", 1);
    await settle();
    play(0.6);
    driver.setSituation("speaking", 0, 2);
    play(0.3);
    expect(still()).toBe(0);
    driver.triggerOneShot("praise", 2);
    await settle();
    play(1);
    expect(still()).toBe(0);
  });

  it("holds an expression that was asked for until it is let go", async () => {
    const { driver } = await mounted();
    driver.showStill("thinking");
    await settle();
    play(8);
    expect(still()).toBe(1);
    driver.showStill("anchor");
    play(0.5);
    expect(still()).toBe(0);
  });

  it("moves the lips with the voice and closes them when it is cut off", async () => {
    const { driver } = await mounted();
    driver.setSituation("speaking", 0, 3);
    const speak = (seconds: number) => {
      for (let i = 0; i < seconds * 60; i += 1) { driver.pushAudioTelemetry({ ...loudA, gen: 3 }); play(1 / 60); }
    };
    speak(0.6);
    expect(opening()).toBeGreaterThan(8);
    driver.interrupt(4);
    play(0.4);
    expect(opening()).toBeLessThan(0.5);
    // Late sound of the sentence that was cut off.
    speak(0.4);
    expect(opening()).toBeLessThan(0.5);
  });

  it("frees the graphics card and forgets the page when it leaves", async () => {
    const { driver } = await mounted();
    expect(bitmaps).toHaveLength(1);
    expect(bitmaps[0]!.close).toHaveBeenCalled();
    const old = canvas()!;
    expect(card.textures).toBeGreaterThan(0);
    await driver.unmount();
    expect(card.textures).toBe(0);
    expect(host.childElementCount).toBe(0);
    expect(frames.size).toBe(0);
    old.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
    document.dispatchEvent(new Event("visibilitychange"));
    expect(frames.size).toBe(0);
  });

  it("hands its surface to the next portrait and gives back what nobody needs", async () => {
    const first = await mounted();
    const surfaceOfFirst = canvas()!;
    await first.driver.unmount();
    const second = await mounted();
    expect(canvas()).toBe(surfaceOfFirst);
    expect(card.returned).toBe(false);
    const otherHost = document.createElement("div");
    const third = new LivingPortraitDriver();
    await third.mount(otherHost, config());
    expect(otherHost.querySelector("canvas")).not.toBe(surfaceOfFirst);
    await second.driver.unmount();
    await third.unmount();
    expect(card.returned).toBe(true);
    expect(card.textures).toBe(0);
  });

  it("does not come alive when it was taken away while loading", async () => {
    const driver = new LivingPortraitDriver();
    const done = driver.mount(host, config());
    await Promise.resolve();
    await driver.unmount();
    await done;
    expect(host.childElementCount).toBe(0);
    expect(frames.size).toBe(0);
    // Nothing may have been handed to the graphics card, because nobody would take it back.
    expect(card.given).toBe(0);
  });
});

describe("choosing how a tutor moves", () => {
  const clips = { idle_breathe: "/idle.webm", speak_calm: "/speak.webm" };
  let manager: VideoDriverManager;
  let events: VideoDriverStatusEvent[];
  const start = async (changes: Partial<VideoAvatarRuntimeConfig>) => {
    events = [];
    manager = new VideoDriverManager({ onStatusChange: (event) => events.push(event) });
    await manager.mount(host, config(changes));
    await settle();
  };
  afterEach(() => manager.unmount());

  it("takes the living portrait where the clips are missing", async () => {
    await start({});
    expect(manager.activeDriver?.id).toBe("living-portrait");
    await start({ preferredTier: "loop_pack" });
    expect(manager.activeDriver?.id).toBe("living-portrait");
  });

  it("takes installed clips first", async () => {
    await start({ preferredTier: "loop_pack", loopPack: { crossfadeMs: 180, clips } });
    expect(manager.currentTier).toBe("loop_pack");
  });

  it("leaves the still picture alone when that is what the learner chose", async () => {
    await start({ preferredTier: "static" });
    expect(manager.currentTier).toBe("static");
  });

  it("falls back to the still picture without WebGL and passes the reason on", async () => {
    withoutWebGL();
    await start({});
    expect(manager.currentTier).toBe("static");
    expect(events.some((event) => event.code === "portrait_unavailable")).toBe(true);
    expect(pictures().some((picture) => picture.getAttribute("src") === `${PACK}/anchor.webp`)).toBe(true);
  });

  it("does not hand over between failing clips and a failing portrait for ever", async () => {
    withoutWebGL();
    await start({ preferredTier: "loop_pack", loopPack: { crossfadeMs: 180, clips } });
    const failing = manager.activeDriver as unknown as { emitStatus(event: VideoDriverStatusEvent): void };
    failing.emitStatus({ state: "degraded", tier: "loop_pack", code: "loop_pack_playback_failed" });
    await settle();
    await settle();
    expect(manager.currentTier).toBe("static");
    expect(events.filter((event) => event.state === "degraded")).toHaveLength(2);
  });
});
