import { afterEach, describe, expect, it, vi } from "vitest";
import { quickActionToOneShot, verdictToOneShot } from "../choreographer";
import { VideoDriverManager } from "../driver-manager";
import { PuppetVideoDriver } from "../puppet-driver";
import type { PuppetManifest } from "../puppet-types";
import type { VideoAvatarRuntimeConfig, VideoDriverStatusEvent } from "../types";

function makeSampleManifest(archetype: "plush" | "hero" | "robot" = "plush"): PuppetManifest {
  return {
    schema_version: 1,
    character_id: archetype === "hero" ? "tutor-hero" : "tutor-panda",
    name: archetype === "hero" ? "Xingdun" : "Tuantuan",
    archetype,
    canvas: { width: 1080, height: 1920 },
    layers: [
      { id: "body", src: "layers/body.webp", pivot: [540, 1500], z: 0, role: "body" },
      { id: "arm_l", src: "layers/arm_l.webp", pivot: [355, 1160], parent: "body", z: 1, role: "arm" },
      { id: "arm_r", src: "layers/arm_r.webp", pivot: [725, 1160], parent: "body", z: 1, role: "arm" },
      { id: "ear_l", src: "layers/ear_l.webp", pivot: [365, 565], parent: "head", z: 2, role: "ear", channels: ["swing"] },
      { id: "ear_r", src: "layers/ear_r.webp", pivot: [715, 565], parent: "head", z: 2, role: "ear", channels: ["swing"] },
      { id: "head", src: "layers/head.webp", pivot: [540, 980], parent: "body", z: 3, role: "head" },
      { id: "accessory", src: "layers/accessory.webp", pivot: [540, 1080], parent: "body", z: 4, role: "accessory" },
      { id: "eyes_open", src: "layers/eyes_open.webp", pivot: [540, 770], parent: "head", z: 5, role: "eyes_open" },
      { id: "eyes_closed", src: "layers/eyes_closed.webp", pivot: [540, 770], parent: "head", z: 5, visible: false, role: "eyes_closed" },
      { id: "eyes_happy", src: "layers/eyes_happy.webp", pivot: [540, 770], parent: "head", z: 5, visible: false, role: "eyes_mood", moods: ["cheerful", "playful"] },
      { id: "eyes_caring", src: "layers/eyes_caring.webp", pivot: [540, 770], parent: "head", z: 5, visible: false, role: "eyes_mood", moods: ["warm", "concerned"] },
      { id: "mouth_closed", src: "layers/mouth_closed.webp", pivot: [540, 895], parent: "head", z: 5, role: "mouth_closed" },
      { id: "mouth_open", src: "layers/mouth_open.webp", pivot: [540, 910], parent: "head", z: 5, optional: true, role: "mouth_open" },
    ],
    motion: {
      breathe_hz: 0.25,
      breathe_amp: 0.012,
      blink_interval_s: [2.5, 5.0],
      squash_max: 0.06,
      bounce_px: 18,
    },
    actions: {
      celebrate: [],
      comfort: [],
      curious: [],
      ack: [],
      hint: [],
      greet: [],
      farewell: [],
      transform: [],
      sleepy: [],
    },
    stills: {
      cheerful: "stills/cheerful.webp",
      caring: "stills/caring.webp",
      curious: "stills/curious.webp",
      focused: "stills/focused.webp",
      playful: "stills/playful.webp",
      thinking: "stills/thinking.webp",
      praise: "stills/praise.webp",
    },
    moods: {
      cheerful: { showLayers: ["eyes_happy"], hideLayers: ["eyes_open"] },
      playful: { showLayers: ["eyes_happy"], hideLayers: ["eyes_open"] },
      warm: { showLayers: ["eyes_caring"], hideLayers: ["eyes_open"] },
      concerned: { showLayers: ["eyes_caring"], hideLayers: ["eyes_open"] },
    },
  };
}

function setupPuppetDom(opts: { osReducedMotion?: boolean } = {}) {
  const rafQueue: Array<FrameRequestCallback> = [];
  let rafIdCounter = 1;
  const canvases: Array<{ width: number; height: number; style: Record<string, unknown>; drawCalls: number }> = [];
  const surfaceRef: {
    current: { dataset: Record<string, string>; style: Record<string, unknown>; children: unknown[] } | null;
  } = { current: null };

  const makeElement = (tag: string) => {
    const attrs = new Map<string, string>();
    const style: Record<string, unknown> = {
      setProperty(k: string, v: string) {
        style[k] = v;
      },
    };
    const drawCounter = { count: 0 };
    const fakeCtx = {
      save: vi.fn(),
      restore: vi.fn(),
      clearRect: vi.fn(),
      translate: vi.fn(),
      rotate: vi.fn(),
      scale: vi.fn(),
      drawImage: vi.fn(() => {
        drawCounter.count += 1;
      }),
      beginPath: vi.fn(),
      arc: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      closePath: vi.fn(),
      fill: vi.fn(),
      stroke: vi.fn(),
      fillRect: vi.fn(),
      fillText: vi.fn(),
      filter: "none",
      globalAlpha: 1,
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      font: "",
    };

    const el = {
      tagName: tag.toUpperCase(),
      className: "",
      dataset: {} as Record<string, string>,
      style,
      children: [] as unknown[],
      src: "",
      alt: "",
      decoding: "",
      width: 0,
      height: 0,
      get drawCalls() {
        return drawCounter.count;
      },
      getContext: (kind: string) => (kind === "2d" ? fakeCtx : null),
      append(...items: unknown[]) {
        this.children.push(...items);
      },
      replaceChildren(...items: unknown[]) {
        this.children = [...items];
        surfaceRef.current =
          (items[0] as { dataset: Record<string, string>; style: Record<string, unknown>; children: unknown[] }) ?? null;
      },
      remove() {},
      getAttribute(name: string) {
        return name === "src" ? (this.src || null) : (attrs.get(name) ?? null);
      },
      setAttribute(name: string, value: string) {
        attrs.set(name, value);
      },
    };
    if (tag === "canvas") canvases.push(el);
    return el;
  };

  vi.stubGlobal("document", { createElement: makeElement, hidden: false });
  vi.stubGlobal("window", {
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    requestAnimationFrame: vi.fn((cb: FrameRequestCallback) => {
      rafQueue.push(cb);
      return rafIdCounter++;
    }),
    cancelAnimationFrame: vi.fn(),
    matchMedia: vi.fn(() => ({
      matches: Boolean(opts.osReducedMotion),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  });

  return {
    container: makeElement("div") as unknown as HTMLElement,
    canvases,
    rafQueue,
    getSurface: () => surfaceRef.current,
  };
}

function makePuppetConfig(overrides: Partial<VideoAvatarRuntimeConfig> = {}): VideoAvatarRuntimeConfig {
  return {
    characterId: "tutor-panda",
    name: "Tuantuan",
    aspectRatio: "9:16",
    preferredTier: "puppet",
    anchorImage: "/static/avatars/portraits/panda.webp",
    loopPack: { crossfadeMs: 180, clips: {} },
    puppet: {
      baseUrl: "/static/avatars/packs/tutor-panda",
      manifest: makeSampleManifest("plush"),
    },
    random: () => 0.4,
    ...overrides,
  };
}

describe("PuppetVideoDriver (G5 Canvas 2D procedural rig & G-I12 reduced motion)", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("implements complete ITutorVideoDriver interface and mounts canvas via VideoDriverManager", async () => {
    const { container, canvases, getSurface } = setupPuppetDom();
    const events: VideoDriverStatusEvent[] = [];
    const manager = new VideoDriverManager({ onStatusChange: (evt) => events.push(evt) });

    await manager.mount(container, makePuppetConfig());

    expect(manager.currentTier).toBe("puppet");
    expect(canvases).toHaveLength(1);
    expect(canvases[0]!.width).toBe(1080);
    expect(canvases[0]!.height).toBe(1920);
    expect(canvases[0]!.style.opacity).toBe("1");
    expect(getSurface()?.dataset.tier).toBe("puppet");
    expect(events.some((e) => e.state === "ready" && e.tier === "puppet")).toBe(true);

    // Exercise every ITutorVideoDriver command cleanly without throwing
    manager.setMood("cheerful", 1, 2);
    manager.setSituation("speaking", 1, 2);
    manager.pushSpeechLevel(0.75);
    manager.triggerOneShot("praise", 3);
    manager.triggerInstantAction("empathy_nod", 4);
    manager.triggerPuppetAction("transform", 5);
    manager.applySemanticCue({ emotion: "curious", look: "board", seq: 1 }, 6);
    manager.playClip("think_chin", 7);
    manager.showStill("focused");
    manager.interrupt(8);

    expect(getSurface()?.dataset.situation).toBe("listening");
    await manager.unmount();
  });

  it("draws only as many pixels as the screen shows and follows a change of size", async () => {
    const { container, canvases } = setupPuppetDom();
    let resized = () => {};
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resized = callback; }
      observe() {}
      disconnect() {}
    });
    (window as unknown as { devicePixelRatio: number }).devicePixelRatio = 1.5;
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makePuppetConfig());
    const canvas = canvases[0]! as unknown as { width: number; height: number; clientWidth: number; clientHeight: number };
    expect([canvas.width, canvas.height]).toEqual([1080, 1920]);

    // 240 x 427 CSS pixels at density 1.5 need a third of the painted size.
    Object.assign(canvas, { clientWidth: 240, clientHeight: 427 });
    resized();
    driver.advanceFrame(0.02);
    expect([canvas.width, canvas.height]).toEqual([405, 720]);

    // Never more than the painted size.
    Object.assign(canvas, { clientWidth: 1200, clientHeight: 2134 });
    resized();
    driver.advanceFrame(0.02);
    expect([canvas.width, canvas.height]).toEqual([1080, 1920]);
    await driver.unmount();
  });

  it("drives squash-and-stretch speech bounce, mouth opening, blink, mood eyes, and procedural reactions for correct/wrong/confused/transform/sleepy", async () => {
    const { container } = setupPuppetDom();
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makePuppetConfig({ puppet: { manifest: makeSampleManifest("hero") } }));

    expect(driver.getCapabilities().tier).toBe("puppet");
    expect(driver.getCapabilities().lipSyncQuality).toBe("mouth_overlay");

    // 1. Speech level squash-and-stretch + mouth open
    driver.setSituation("speaking", 1, 1);
    driver.pushSpeechLevel(0.85);
    const speakingSnap = driver.advanceFrame(0.08);
    expect(speakingSnap.mouthOpenRatio).toBeGreaterThan(0.5);
    expect(speakingSnap.layers.mouth_open.visible).toBe(true);
    expect(speakingSnap.layers.body.dy).toBeLessThan(0); // bounces upward
    expect(speakingSnap.layers.body.scaleY).toBeGreaterThan(1.0); // vertical stretch

    // 2. Correct verdict -> celebrate (jump + confetti)
    const correctOneShot = verdictToOneShot("correct", 1)!;
    driver.triggerOneShot(correctOneShot, 2);
    expect(driver.getActiveAction()).toBe("celebrate");
    const celebrateSnap = driver.advanceFrame(0.08);
    expect(celebrateSnap.activeParticle).toBe("confetti");
    expect(celebrateSnap.layers.arm_r.rotDeg).toBeLessThan(0);

    // 3. Wrong verdict -> comfort (lean closer + warm hearts)
    const wrongOneShot = verdictToOneShot("incorrect", 0)!;
    driver.triggerOneShot(wrongOneShot, 3);
    expect(driver.getActiveAction()).toBe("comfort");
    const comfortSnap = driver.advanceFrame(0.08);
    expect(comfortSnap.activeParticle).toBe("hearts");
    expect(comfortSnap.layers.body.scaleX).toBeGreaterThan(1.0);

    // 4. Confused quick action -> comfort reaction
    const confusedOneShot = quickActionToOneShot("confused")!;
    driver.triggerOneShot(confusedOneShot, 4);
    expect(driver.getActiveAction()).toBe("comfort");

    // 5. Companion transform action -> hexagonal energy shield pulse + upward surge
    driver.triggerPuppetAction("transform", 5);
    expect(driver.getActiveAction()).toBe("transform");
    // Advance into surge phase (~0.8s into 2.3s action)
    let transformSnap = driver.advanceFrame(0.05);
    for (let i = 0; i < 16; i += 1) transformSnap = driver.advanceFrame(0.05);
    expect(transformSnap.activeParticle).toBe("hex_pulse");
    expect(transformSnap.layers.body.dy).toBeLessThan(-10);

    // 6. Companion sleepy action (after 22:00) -> heavy closed eyelids + zzz particles
    driver.triggerPuppetAction("sleepy", 6);
    expect(driver.getActiveAction()).toBe("sleepy");
    let sleepySnap = driver.advanceFrame(0.05);
    for (let i = 0; i < 16; i += 1) sleepySnap = driver.advanceFrame(0.05);
    expect(sleepySnap.activeParticle).toBe("zzz");
    expect(sleepySnap.blinkClosed).toBe(true);
    expect(sleepySnap.layers.eyes_closed.visible).toBe(true);
    expect(sleepySnap.layers.eyes_open.visible).toBe(false);

    // 7. Mood variant eyes switch when awake
    driver.interrupt(7);
    driver.setMood("cheerful", 1, 7);
    const happySnap = driver.advanceFrame(0.02);
    expect(happySnap.layers.eyes_happy.visible).toBe(true);
    expect(happySnap.layers.eyes_open.visible).toBe(false);

    await driver.unmount();
  });

  it("enforces G-I12 prefers-reduced-motion: halts RAF animation and switches to static expression stills", async () => {
    vi.useFakeTimers();
    const { container, canvases, getSurface } = setupPuppetDom({ osReducedMotion: true });
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makePuppetConfig({ reducedMotion: undefined }));

    expect(getSurface()?.dataset.reducedMotion).toBe("true");
    expect(canvases[0]!.style.opacity).toBe("0");
    expect(window.requestAnimationFrame).not.toHaveBeenCalled();

    // Speech level does not bounce under reduced motion
    driver.pushSpeechLevel(0.95);
    const snap = driver.advanceFrame(0.05);
    expect(snap.reducedMotion).toBe(true);
    expect(snap.speechLevel).toBe(0);

    // Reactions swap expression stills cleanly instead of running procedural motion
    driver.triggerOneShot("praise", 2);
    expect(driver.getActiveStill()).toBe("praise");
    expect(getSurface()?.dataset.still).toBe("praise");

    driver.triggerOneShot("comfort", 3);
    expect(driver.getActiveStill()).toBe("caring");
    expect(getSurface()?.dataset.still).toBe("caring");

    driver.triggerPuppetAction("transform", 4);
    expect(driver.getActiveStill()).toBe("focused");

    driver.triggerPuppetAction("sleepy", 5);
    expect(driver.getActiveStill()).toBe("caring");

    await driver.unmount();
  });

  it("gracefully degrades from puppet to static tier when puppet.json cannot be fetched", async () => {
    const { container } = setupPuppetDom();
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve({ ok: false, status: 404 } as Response)),
    );

    const events: VideoDriverStatusEvent[] = [];
    const manager = new VideoDriverManager({ onStatusChange: (e) => events.push(e) });
    await manager.mount(
      container,
      makePuppetConfig({
        puppet: { manifestUrl: "/static/avatars/packs/missing/puppet.json" },
      }),
    );

    expect(
      events.some(
        (e) => e.state === "degraded" && e.code === "puppet_manifest_unavailable" && e.fallbackTier === "static",
      ),
    ).toBe(true);
    expect(manager.currentTier).toBe("static");
    await manager.unmount();
  });
});
