import { afterEach, describe, expect, it, vi } from "vitest";
import {
  inferWordTimingViseme,
  mapVisemeToAtlasKey,
  resolveRigRelativeUrl,
  sampleClipTrack,
  type LipSyncRigData,
} from "../lip-sync-compositor";
import { LoopPackVideoDriver } from "../loop-pack-driver";
import { PuppetVideoDriver } from "../puppet-driver";
import type { PuppetManifest } from "../puppet-types";
import type { AudioLipSyncFrame, ClipSlot, VideoAvatarRuntimeConfig } from "../types";

const FULL_27_CLIPS: Partial<Record<ClipSlot, string>> = {
  idle_breathe: "/clips/idle_breathe.webm",
  idle_glance: "/clips/idle_glance.webm",
  idle_fidget: "/clips/idle_fidget.webm",
  listen_nod: "/clips/listen_nod.webm",
  listen_tilt: "/clips/listen_tilt.webm",
  wait_gentle: "/clips/wait_gentle.webm",
  think_gaze: "/clips/think_gaze.webm",
  think_chin: "/clips/think_chin.webm",
  prepare_notes: "/clips/prepare_notes.webm",
  read_answer: "/clips/read_answer.webm",
  speak_calm: "/clips/speak_calm.webm",
  speak_explain_a: "/clips/speak_explain_a.webm",
  speak_explain_b: "/clips/speak_explain_b.webm",
  speak_board: "/clips/speak_board.webm",
  board_point: "/clips/board_point.webm",
  board_glance: "/clips/board_glance.webm",
  greet_wave: "/clips/greet_wave.webm",
  farewell_wave: "/clips/farewell_wave.webm",
  react_praise: "/clips/react_praise.webm",
  react_clap: "/clips/react_clap.webm",
  react_surprise: "/clips/react_surprise.webm",
  react_comfort: "/clips/react_comfort.webm",
  react_encourage: "/clips/react_encourage.webm",
  react_celebrate: "/clips/react_celebrate.webm",
  hint_finger: "/clips/hint_finger.webm",
  nod_yes: "/clips/nod_yes.webm",
  intro_voice: "/clips/intro_voice.webm",
};

function makeTestRig(): LipSyncRigData {
  return {
    schema_version: 1,
    characterId: "tutor-tangling",
    canvas: { width: 576, height: 1024 },
    atlasUrl: "mouth_atlas.webp",
    visemes: ["sil", "ih", "aa", "oh", "ou", "ee"],
    mouth: {
      cx: 280,
      cy: 440,
      width: 100,
      height: 70,
      ringRgb: [245, 202, 188],
    },
    clips: {
      speak_calm: {
        durationMs: 5200,
        activeStartMs: 160,
        activeEndMs: 3600,
        nativeMouthOpen: true,
        tracks: [
          [0, 0, 0, 1, 0, 0],
          [1000, 10, 6, 1.02, 2.5, 0],
          [2000, 20, 12, 1.04, 5.0, 0],
        ],
      },
      react_praise: {
        durationMs: 3200,
        activeStartMs: 120,
        activeEndMs: 3000,
        nativeMouthOpen: false,
        tracks: [
          [0, 0, 0, 1, 0, 0],
          [1000, 8, -4, 1.0, 1.5, 0],
        ],
      },
      think_chin: {
        durationMs: 5000,
        activeStartMs: 160,
        activeEndMs: 4200,
        nativeMouthOpen: false,
        tracks: [
          [0, 0, 0, 1, 0, 0],
          [1000, 2, 4, 1, 0, 0.9],
          [2000, 2, 4, 1, 0, 1.0],
        ],
      },
      nod_yes: {
        durationMs: 3600,
        activeStartMs: 120,
        activeEndMs: 3200,
        nativeMouthOpen: false,
        tracks: [[0, 0, 0, 1, 0, 0]],
      },
    },
  };
}

function makeCanvasHarness(defaultDuration = 5.2) {
  const videos: Array<{
    src: string;
    loop: boolean;
    duration: number;
    readyState: number;
    currentTime: number;
    dataset: Record<string, string>;
    style: Record<string, unknown>;
    onended: (() => void) | null;
    onerror: (() => void) | null;
  }> = [];
  const drawCalls: Array<{ sx: number; dx: number; dy: number; alpha: number }> = [];
  const surfaceRef: {
    current: { dataset: Record<string, string>; style: Record<string, unknown> } | null;
  } = { current: null };

  const makeElement = (tag: string) => {
    const attrs = new Map<string, string>();
    const listeners = new Map<string, Set<() => void>>();
    const style: Record<string, unknown> = {
      setProperty(k: string, v: string) {
        style[k] = v;
      },
    };
    const ctx2d = {
      globalAlpha: 1,
      globalCompositeOperation: "source-over",
      filter: "none",
      save: vi.fn(),
      restore: vi.fn(),
      clearRect: vi.fn(),
      translate: vi.fn(),
      rotate: vi.fn(),
      scale: vi.fn(),
      drawImage: vi.fn((...args: unknown[]) => {
        if (args.length >= 9) {
          drawCalls.push({
            sx: Number(args[1]),
            dx: Number(args[5]),
            dy: Number(args[6]),
            alpha: ctx2d.globalAlpha,
          });
        }
      }),
    };
    const el = {
      tagName: tag.toUpperCase(),
      className: "",
      dataset: {} as Record<string, string>,
      style,
      children: [] as unknown[],
      src: "",
      loop: false,
      muted: false,
      playsInline: false,
      preload: "",
      readyState: 4,
      duration: defaultDuration,
      currentTime: 0,
      width: 0,
      height: 0,
      onended: null as (() => void) | null,
      onerror: null as (() => void) | null,
      getContext: (kind: string) => (kind === "2d" ? ctx2d : null),
      append(...items: unknown[]) {
        this.children.push(...items);
      },
      replaceChildren(...items: unknown[]) {
        this.children = [...items];
        surfaceRef.current =
          (items[0] as { dataset: Record<string, string>; style: Record<string, unknown> }) ?? null;
      },
      remove() {},
      getAttribute(name: string) {
        return name === "src" ? (this.src || null) : (attrs.get(name) ?? null);
      },
      setAttribute(name: string, value: string) {
        attrs.set(name, value);
      },
      removeAttribute(name: string) {
        if (name === "src") this.src = "";
        attrs.delete(name);
      },
      addEventListener(name: string, cb: () => void) {
        const set = listeners.get(name) ?? new Set();
        set.add(cb);
        listeners.set(name, set);
      },
      removeEventListener(name: string, cb: () => void) {
        listeners.get(name)?.delete(cb);
      },
      load: vi.fn(),
      play: vi.fn(() => Promise.resolve()),
      pause: vi.fn(),
    };
    if (tag === "video") videos.push(el);
    return el;
  };

  vi.stubGlobal("document", { createElement: makeElement, hidden: false });
  vi.stubGlobal("window", {
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
  });

  return {
    container: makeElement("div") as unknown as HTMLElement,
    videos,
    drawCalls,
    getSurface: () => surfaceRef.current,
  };
}

function makeFrame(overrides: Partial<AudioLipSyncFrame> = {}): AudioLipSyncFrame {
  return {
    rms: 0.45,
    open: 0.65,
    spread: 0.25,
    round: 0.2,
    sibilant: 0.05,
    viseme: "aa",
    voiced: true,
    emphasis: 0.4,
    audioTimeMs: 120,
    ...overrides,
  };
}

describe("LipSyncCompositor, non-freezing lecture variety & Puppet telemetry", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("resolves rig URLs, interpolates tracked head/mouth poses, and maps visemes cleanly", () => {
    expect(resolveRigRelativeUrl("/static/avatars/packs/tutor-tangling/lipsync.json", "mouth_atlas.webp")).toBe(
      "/static/avatars/packs/tutor-tangling/mouth_atlas.webp",
    );
    expect(resolveRigRelativeUrl("/api/v2/characters/c1/assets/lipsync.json?v=2", "mouth_atlas.webp")).toBe(
      "/api/v2/characters/c1/assets/mouth_atlas.webp?v=2",
    );

    const rig = makeTestRig();
    const midPose = sampleClipTrack(rig.clips.speak_calm, 500);
    expect(midPose.dx).toBeCloseTo(5, 3);
    expect(midPose.dy).toBeCloseTo(3, 3);
    expect(midPose.scale).toBeCloseTo(1.01, 4);
    expect(midPose.rotDeg).toBeCloseTo(1.25, 3);
    expect(midPose.occluded).toBe(0);

    expect(mapVisemeToAtlasKey("fv")).toEqual({ key: "ih", stretchX: 1.04, stretchY: 0.78 });
    expect(mapVisemeToAtlasKey("ou").key).toBe("ou");
    expect(inferWordTimingViseme("大", 0.5)).toBe("aa");
    expect(inferWordTimingViseme("不", 0.5)).toBe("ou");
  });

  it("closes native speaking mouths on silence, leaves closed clips untouched when silent, opens immediately during reaction settle, and suppresses on occlusion", async () => {
    vi.useFakeTimers();
    const { container, videos } = makeCanvasHarness(5.2);
    const driver = new LoopPackVideoDriver();
    const rig = makeTestRig();

    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: {
        crossfadeMs: 180,
        clips: FULL_27_CLIPS,
        clipMeta: { react_praise: { settleMs: 1200, durationMs: 3200 } },
      },
      random: () => 0,
    });

    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(rig, atlasStub);
    expect(driver.getCapabilities().lipSyncQuality).toBe("mouth_overlay");

    const compositor = driver.getLipSyncCompositor()!;

    // 1. Silence on nativeMouthOpen clip (speak_calm): locks to 'sil' at full opacity to close unsynced video lips
    driver.setSituation("speaking", 1, 1);
    expect(driver.getActiveClipSlot()).toBe("speak_calm");
    vi.advanceTimersByTime(240);
    const activeSpeak = videos.find((v) => v.src.includes("speak_calm"))!;
    activeSpeak.currentTime = 1.0;

    driver.pushAudioTelemetry(
      makeFrame({ rms: 0.005, open: 0, voiced: false, viseme: "sil", emphasis: 0 }),
    );
    let diag = compositor.stepAndRender(30, Date.now());
    for (let i = 0; i < 6; i += 1) diag = compositor.stepAndRender(30, Date.now());
    expect(diag.activeViseme).toBe("sil");
    expect(diag.overlayOpacity).toBeGreaterThan(0.9);
    // Tracked pose at t=1.0s is dx=+10, dy=+6 -> drawX=290, drawY=446
    expect(diag.drawX).toBeCloseTo(290, 1);
    expect(diag.drawY).toBeCloseTo(446, 1);

    // 2. Reaction one-shot (react_praise, nativeMouthOpen=false):
    //    - When silent -> overlayOpacity drops to ~0 (untouched video)
    //    - When speech audio arrives at t=0 during settle -> body stays on react_praise (I19b)
    //      WHILE mouth opens IMMEDIATELY on the canvas!
    driver.triggerOneShot("praise", 2);
    expect(driver.getActiveClipSlot()).toBe("react_praise");
    vi.advanceTimersByTime(240);
    driver.pushAudioTelemetry(makeFrame({ rms: 0, open: 0, voiced: false, viseme: "sil" }));
    for (let i = 0; i < 12; i += 1) diag = compositor.stepAndRender(40, Date.now());
    expect(diag.overlayOpacity).toBeLessThan(0.05);

    vi.advanceTimersByTime(300);
    driver.setSituation("speaking", 2, 3);
    // I19b: body clip is still settling on react_praise!
    expect(driver.getActiveClipSlot()).toBe("react_praise");
    // Audible vowel arrives at t=0 -> mouth opens IMMEDIATELY even during reaction settle!
    driver.pushAudioTelemetry(makeFrame({ rms: 0.62, open: 0.78, viseme: "aa", voiced: true }));
    for (let i = 0; i < 4; i += 1) diag = compositor.stepAndRender(30, Date.now());
    expect(diag.activeViseme).toBe("aa");
    expect(diag.overlayOpacity).toBeGreaterThan(0.8);

    // 3. Occluded clip (think_chin at t=2.0s where occluded=1.0) suppresses mouth overlay completely
    driver.playClip("think_chin", 4);
    vi.advanceTimersByTime(240);
    const chinVideo = videos.find((v) => v.src.includes("think_chin"))!;
    chinVideo.currentTime = 2.0;
    driver.pushAudioTelemetry(makeFrame({ rms: 0.55, open: 0.7, viseme: "oh", voiced: true }));
    for (let i = 0; i < 12; i += 1) diag = compositor.stepAndRender(40, Date.now());
    expect(diag.occluded).toBe(1);
    expect(diag.overlayOpacity).toBeLessThan(0.05);

    await driver.unmount();
  });

  it("never freezes during a 90-second continuous lecture, expands to >= 8 distinct clips, and stays <= 2 per 60s rolling window", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-28T02:00:00Z"));
    const { container, videos } = makeCanvasHarness(4.2);

    let seed = 20261128;
    const rng = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    const driver = new LoopPackVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: {
        crossfadeMs: 180,
        clips: FULL_27_CLIPS,
      },
      random: rng,
    });
    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(makeTestRig(), atlasStub);

    const events: Array<{ timeMs: number; slot: ClipSlot }> = [];
    let lastObserved: ClipSlot | null = null;
    let elapsedMs = 0;

    // 90 seconds of nonstop continuous lecturing (18 sentences, 5s each)
    for (let s = 1; s <= 18; s += 1) {
      driver.setMood(s % 3 === 0 ? "focused" : s % 3 === 1 ? "warm" : "curious", 1, s);
      driver.setSituation(s % 5 === 0 ? "speaking_board" : "speaking", s, s);
      const cur = driver.getActiveClipSlot();
      if (cur && cur !== lastObserved) {
        events.push({ timeMs: elapsedMs, slot: cur });
        lastObserved = cur;
      }

      for (let step = 0; step < 10; step += 1) {
        vi.advanceTimersByTime(500);
        elapsedMs += 500;
        const isPause = step === 8;
        driver.pushAudioTelemetry(
          makeFrame({
            rms: isPause ? 0.01 : 0.45,
            open: isPause ? 0 : 0.55,
            voiced: !isPause,
            viseme: isPause ? "sil" : step % 2 === 0 ? "aa" : "oh",
          }),
        );
        if (step === 7) {
          const activeSlot = driver.getActiveClipSlot();
          const activeVid = videos.find((v) => activeSlot && v.src.includes(activeSlot) && v.onended);
          activeVid?.onended?.();
        }
        const nowSlot = driver.getActiveClipSlot();
        if (nowSlot && nowSlot !== lastObserved) {
          events.push({ timeMs: elapsedMs, slot: nowSlot });
          lastObserved = nowSlot;
        }
      }
    }

    const distinctClips = new Set(events.map((e) => e.slot));
    expect(distinctClips.size).toBeGreaterThanOrEqual(8);

    // Verify no freeze gap > 14 seconds anywhere in the 90s lecture
    for (let i = 1; i < events.length; i += 1) {
      expect(events[i]!.timeMs - events[i - 1]!.timeMs).toBeLessThanOrEqual(14_000);
    }

    // Verify <= 2 starts of any single clip within any 60-second rolling window
    let maxIn60s = 0;
    for (let i = 0; i < events.length; i += 1) {
      const counts = new Map<ClipSlot, number>();
      for (let j = i; j < events.length && events[j]!.timeMs < events[i]!.timeMs + 60_000; j += 1) {
        const next = (counts.get(events[j]!.slot) ?? 0) + 1;
        counts.set(events[j]!.slot, next);
        if (next > maxIn60s) maxIn60s = next;
      }
    }
    expect(maxIn60s).toBeLessThanOrEqual(2);

    await driver.unmount();
  });

  it("trims dead hub tails early when activeEndMs is available on speaking clips", async () => {
    vi.useFakeTimers();
    const { container } = makeCanvasHarness(5.2);
    const driver = new LoopPackVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: {
        crossfadeMs: 180,
        clips: FULL_27_CLIPS,
      },
      random: () => 0.35,
    });
    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(makeTestRig(), atlasStub);

    driver.setSituation("speaking", 1, 1);
    expect(driver.getActiveClipSlot()).toBe("speak_calm");

    // speak_calm has activeEndMs=3600 -> trim timer fires around 3420ms (well before 5200ms end!)
    vi.advanceTimersByTime(3600);
    expect(driver.getActiveClipSlot()).not.toBe("speak_calm");

    await driver.unmount();
  });

  it("enforces silence gate and viseme width shaping in PuppetVideoDriver.pushAudioTelemetry", async () => {
    const { container } = makeCanvasHarness(5.0);
    const manifest: PuppetManifest = {
      schema_version: 1,
      character_id: "tutor-panda",
      name: "Tuantuan",
      archetype: "plush",
      canvas: { width: 1080, height: 1920 },
      layers: [
        { id: "body", src: "layers/body.webp", pivot: [540, 1500], z: 0, role: "body" },
        { id: "head", src: "layers/head.webp", pivot: [540, 980], parent: "body", z: 1, role: "head" },
        { id: "mouth_closed", src: "layers/mouth_closed.webp", pivot: [540, 895], parent: "head", z: 2, role: "mouth_closed" },
        { id: "mouth_open", src: "layers/mouth_open.webp", pivot: [540, 910], parent: "head", z: 2, role: "mouth_open" },
      ],
      motion: { breathe_hz: 0.25, breathe_amp: 0.012, blink_interval_s: [2.5, 5.0], squash_max: 0.06, bounce_px: 18 },
      actions: {
        celebrate: [], comfort: [], curious: [], ack: [], hint: [], greet: [], farewell: [], transform: [], sleepy: [],
      },
      stills: {},
    };
    const driver = new PuppetVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-panda",
      name: "Tuantuan",
      aspectRatio: "9:16",
      preferredTier: "puppet",
      anchorImage: "/anchor.webp",
      loopPack: { crossfadeMs: 180, clips: {} },
      puppet: { manifest, baseUrl: "/static/avatars/packs/tutor-panda" },
    });

    driver.setSituation("speaking", 1, 1);

    // Silence telemetry closes mouth completely (zero synthetic oscillation!)
    driver.pushAudioTelemetry(makeFrame({ rms: 0, open: 0, voiced: false, viseme: "sil" }));
    const silentSnap = driver.advanceFrame(0.08);
    expect(silentSnap.mouthOpenRatio).toBe(0);
    expect(silentSnap.layers.mouth_open.visible).toBe(false);
    expect(silentSnap.layers.mouth_closed.visible).toBe(true);

    // Spread 'ee' vs rounded 'ou' visibly modulates mouth_open scaleX
    driver.pushAudioTelemetry(makeFrame({ rms: 0.55, open: 0.6, spread: 0.9, round: 0.05, viseme: "ee", voiced: true }));
    let eeSnap = driver.advanceFrame(0.08);
    for (let i = 0; i < 4; i += 1) eeSnap = driver.advanceFrame(0.05);

    driver.pushAudioTelemetry(makeFrame({ rms: 0.55, open: 0.6, spread: 0.05, round: 0.95, viseme: "ou", voiced: true }));
    let ouSnap = driver.advanceFrame(0.08);
    for (let i = 0; i < 6; i += 1) ouSnap = driver.advanceFrame(0.05);

    expect(eeSnap.layers.mouth_open.visible).toBe(true);
    expect(ouSnap.layers.mouth_open.visible).toBe(true);
    expect(eeSnap.layers.mouth_open.scaleX).toBeGreaterThan(ouSnap.layers.mouth_open.scaleX + 0.15);

    await driver.unmount();
  });

  it("normalizes both Date.now() and performance.now() word-timing startAtMs for 55ms anticipation and fallback", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-28T05:00:00Z"));
    vi.stubGlobal("performance", { now: () => 42_000 });
    const { container } = makeCanvasHarness(5.0);
    const driver = new LoopPackVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: { crossfadeMs: 180, clips: FULL_27_CLIPS },
    });
    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(makeTestRig(), atlasStub);
    const compositor = driver.getLipSyncCompositor()!;

    // Pass monotonic performance.now() (42_000) while Date.now() is epoch ~1.79e12:
    // word starts at offsetMs=300, durationMs=400
    driver.pushWordTimings([{ offsetMs: 300, durationMs: 400, text: "大" }], 42_000);

    // At t = +265ms (35ms before word start, within 55ms anticipation window) with fresh silent telemetry:
    vi.advanceTimersByTime(265);
    driver.pushAudioTelemetry(makeFrame({ rms: 0, open: 0, voiced: false, viseme: "sil" }));
    let diag = compositor.stepAndRender(30, Date.now());
    for (let i = 0; i < 4; i += 1) diag = compositor.stepAndRender(20, Date.now());
    expect(diag.activeViseme).toBe("ih");
    expect(diag.mouthOpen).toBeGreaterThan(0.05);

    // At t = +480ms (mid-word) with stale telemetry -> word-timing fallback drives "aa" for "大"
    vi.advanceTimersByTime(215);
    for (let i = 0; i < 5; i += 1) diag = compositor.stepAndRender(20, Date.now());
    expect(diag.activeViseme).toBe("aa");
    expect(diag.mouthOpen).toBeGreaterThan(0.3);

    await driver.unmount();
  });

  it("keeps lip-sync pose locked to currently rendered video until reveal() and cancels trim timer when off-screen", async () => {
    vi.useFakeTimers();
    let ioCallback: ((entries: Array<{ isIntersecting: boolean }>) => void) | null = null;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void) {
          ioCallback = cb;
        }
        observe() {}
        disconnect() {}
      },
    );

    const { container, videos } = makeCanvasHarness(5.2);
    const driver = new LoopPackVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: { crossfadeMs: 180, clips: FULL_27_CLIPS },
      random: () => 0.2,
    });
    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(makeTestRig(), atlasStub);
    const compositor = driver.getLipSyncCompositor()!;

    // Start speak_calm and settle crossfade; active video is at t=1.0s (dx=+10, dy=+6)
    driver.setSituation("speaking", 1, 1);
    vi.advanceTimersByTime(240);
    const speakVid = videos.find((v) => v.src.includes("speak_calm"))!;
    speakVid.currentTime = 1.0;

    // Make the standby video decode slowly (readyState = 0) before triggering switch to think_chin
    const standbyVid = videos.find((v) => v !== speakVid)!;
    standbyVid.readyState = 0;
    driver.playClip("think_chin", 2);
    expect(driver.getActiveClipSlot()).toBe("think_chin");

    // Pre-reveal: standby video is NOT yet visible -> compositor MUST stay locked to rendered speak_calm (290, 446)!
    driver.pushAudioTelemetry(makeFrame({ rms: 0.5, open: 0.6, viseme: "aa", voiced: true }));
    const preReveal = compositor.stepAndRender(30, Date.now());
    expect(preReveal.drawX).toBeCloseTo(290, 1);
    expect(preReveal.drawY).toBeCloseTo(446, 1);
    expect(preReveal.occluded).toBe(0);

    // Off-screen visibility clears activeClipTrimTimer so hidden tabs/cards do not trigger clip switches
    standbyVid.readyState = 4;
    driver.setSituation("speaking", 2, 3);
    vi.advanceTimersByTime(240);
    const slotBeforeHide = driver.getActiveClipSlot();
    ioCallback?.([{ isIntersecting: false }]);
    vi.advanceTimersByTime(4_000);
    expect(driver.getActiveClipSlot()).toBe(slotBeforeHide);

    await driver.unmount();
  });

  it("respects OS prefers-reduced-motion media query in LoopPackVideoDriver when reducedMotion prop is omitted", async () => {
    const { container, getSurface } = makeCanvasHarness(5.0);
    vi.stubGlobal("window", {
      setTimeout,
      clearTimeout,
      setInterval,
      clearInterval,
      matchMedia: vi.fn(() => ({ matches: true })),
    });
    const driver = new LoopPackVideoDriver();
    await driver.mount(container, {
      characterId: "tutor-tangling",
      name: "Tangling",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: { crossfadeMs: 180, clips: FULL_27_CLIPS },
    });

    expect(getSurface()?.dataset.reducedMotion).toBe("true");
    driver.pushAudioTelemetry(makeFrame({ rms: 0.8, open: 0.9, viseme: "aa", voiced: true }));
    expect(getSurface()?.style["--speech-presence"]).toBe("0");
    await driver.unmount();
  });

  it("foreshortens horizontal mouth scale and attenuates extreme 3/4 profile turns on closed-base clips", async () => {
    vi.useFakeTimers();
    const { container, videos } = makeCanvasHarness(5.0);
    const driver = new LoopPackVideoDriver();
    const rig = makeTestRig();
    rig.canvas = { width: 720, height: 1280 };
    rig.clips.speak_board = {
      durationMs: 5000,
      activeStartMs: 100,
      activeEndMs: 4600,
      nativeMouthOpen: false,
      tracks: [
        [0, 0, 0, 1, 0, 0],
        [1000, 68, -20, 1, 0, 0],
        [2000, 110, -20, 1, 0, 0],
      ],
    };

    await driver.mount(container, {
      characterId: "tutor-chutang",
      name: "Chutang",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.webp",
      loopPack: { crossfadeMs: 180, clips: FULL_27_CLIPS },
      random: () => 0,
    });

    const atlasStub = { complete: true, naturalWidth: 600, naturalHeight: 70 } as unknown as HTMLImageElement;
    driver.attachLipSyncRig(rig, atlasStub);
    const compositor = driver.getLipSyncCompositor()!;

    driver.playClip("speak_board", 1);
    vi.advanceTimersByTime(240);
    const vid = videos.find((v) => v.src.includes("speak_board"))!;
    driver.pushAudioTelemetry(makeFrame({ rms: 0.6, open: 0.75, viseme: "aa", voiced: true }));

    // Moderate 3/4 turn (dx=68 / 720 = 0.094): visible and horizontally foreshortened
    vid.currentTime = 1.0;
    let diag = compositor.stepAndRender(40, Date.now());
    for (let i = 0; i < 8; i += 1) diag = compositor.stepAndRender(40, Date.now());
    expect(diag.overlayOpacity).toBeGreaterThan(0.8);

    // Extreme side turn (dx=110 / 720 = 0.153): cleanly attenuated so patch cannot bleed off-cheek
    vid.currentTime = 2.0;
    for (let i = 0; i < 16; i += 1) diag = compositor.stepAndRender(40, Date.now());
    expect(diag.overlayOpacity).toBeLessThan(0.08);

    await driver.unmount();
  });
});
