import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoDriverManager } from "../driver-manager";
import {
  deformContourCagePoint,
  deformFacePoint,
  deformNeckVertex,
  evaluateThinPlateSpline,
  evaluateTorsoCollarPoint,
  fitThinPlateSpline,
  solveAffineTriangle,
} from "../mesh-warp";
import { PuppetVideoDriver } from "../puppet-driver";
import type { PuppetManifestV2, Rig25DLandmarks, Rig25DLayerSpec } from "../puppet-types";
import { Rig25DEngine } from "../rig-25d-engine";
import type {
  AudioLipSyncFrame,
  ClassroomAvatarAction,
  VideoAvatarRuntimeConfig,
  VideoDriverStatusEvent,
} from "../types";

function makeFrontLandmarks(): Rig25DLandmarks {
  return {
    head_pivot: [540, 960],
    neck_base: [540, 1080],
    shoulder_l: [310, 1180],
    shoulder_r: [770, 1180],
    eye_l: [420, 745],
    eye_r: [660, 745],
    eye_box_l: [116, 68],
    eye_box_r: [116, 68],
    nose: [540, 845],
    mouth: [540, 915],
    chin: [540, 1010],
    ear_l: [330, 815],
    ear_r: [750, 815],
  };
}

function makeViewLayers(prefix: string): Record<string, Rig25DLayerSpec> {
  return {
    background: { src: `${prefix}/background.webp`, z: -10, optional: true },
    back_hair: { src: `${prefix}/back_hair.webp`, pivot: [540, 760], parent: "head", z: 10, depth: -0.38, mesh: [4, 4] },
    body: { src: `${prefix}/body.webp`, pivot: [540, 1520], parent: "root", z: 20, depth: -0.1, mesh: [4, 4] },
    arm_upper_l: { src: `${prefix}/arm_upper_l.webp`, pivot: [280, 1220], parent: "body", z: 22, depth: -0.05 },
    arm_forearm_l: { src: `${prefix}/arm_forearm_l.webp`, pivot: [220, 1520], parent: "arm_upper_l", z: 24, depth: 0.05 },
    hand_l: {
      src: `${prefix}/hand_l_relaxed.webp`,
      variants: {
        relaxed: `${prefix}/hand_l_relaxed.webp`,
        point: `${prefix}/hand_l_point.webp`,
        open: `${prefix}/hand_l_open.webp`,
      },
      pivot: [210, 1740],
      parent: "arm_forearm_l",
      z: 26,
      depth: 0.12,
    },
    arm_upper_r: { src: `${prefix}/arm_upper_r.webp`, pivot: [800, 1220], parent: "body", z: 22, depth: -0.05 },
    arm_forearm_r: { src: `${prefix}/arm_forearm_r.webp`, pivot: [860, 1520], parent: "arm_upper_r", z: 24, depth: 0.05 },
    hand_r: {
      src: `${prefix}/hand_r_relaxed.webp`,
      variants: {
        relaxed: `${prefix}/hand_r_relaxed.webp`,
        point: `${prefix}/hand_r_point.webp`,
        open: `${prefix}/hand_r_open.webp`,
      },
      pivot: [870, 1740],
      parent: "arm_forearm_r",
      z: 26,
      depth: 0.12,
    },
    neck: { src: `${prefix}/neck.webp`, pivot: [540, 1080], parent: "body", z: 28, depth: -0.08, mesh: [3, 4] },
    collar: { src: `${prefix}/collar.webp`, pivot: [540, 1180], parent: "body", z: 32, depth: 0.06, mesh: [4, 3] },
    brooch: { src: `${prefix}/brooch.webp`, pivot: [820, 1265], parent: "collar", z: 35, depth: 0.1, optional: true },
    ear_l: { src: `${prefix}/ear_l.webp`, pivot: [330, 815], parent: "head", z: 38, depth: -0.18 },
    ear_r: { src: `${prefix}/ear_r.webp`, pivot: [750, 815], parent: "head", z: 38, depth: -0.18 },
    face_base: { src: `${prefix}/face_base.webp`, pivot: [540, 860], parent: "head", z: 40, depth: 0.0, mesh: [6, 6] },
    eye_sclera_l: { src: `${prefix}/eye_sclera_l.webp`, bounds: [360, 710, 120, 72], pivot: [420, 745], parent: "face_base", z: 44, depth: 0.12 },
    pupil_l: { src: `${prefix}/pupil_l.webp`, bounds: [392, 720, 56, 52], pivot: [420, 745], parent: "eye_sclera_l", z: 45, depth: 0.14, clipTo: "eye_sclera_l" },
    eyelid_l: {
      src: `${prefix}/eyelid_l_open.webp`,
      bounds: [360, 705, 124, 78],
      variants: {
        open: `${prefix}/eyelid_l_open.webp`,
        half: `${prefix}/eyelid_l_half.webp`,
        closed: `${prefix}/eyelid_l_closed.webp`,
        happy: `${prefix}/eyelid_l_happy.webp`,
        caring: `${prefix}/eyelid_l_caring.webp`,
      },
      pivot: [420, 745],
      parent: "face_base",
      z: 46,
      depth: 0.16,
    },
    eye_sclera_r: { src: `${prefix}/eye_sclera_r.webp`, bounds: [600, 710, 120, 72], pivot: [660, 745], parent: "face_base", z: 44, depth: 0.12 },
    pupil_r: { src: `${prefix}/pupil_r.webp`, bounds: [632, 720, 56, 52], pivot: [660, 745], parent: "eye_sclera_r", z: 45, depth: 0.14, clipTo: "eye_sclera_r" },
    eyelid_r: {
      src: `${prefix}/eyelid_r_open.webp`,
      bounds: [596, 705, 124, 78],
      variants: {
        open: `${prefix}/eyelid_r_open.webp`,
        half: `${prefix}/eyelid_r_half.webp`,
        closed: `${prefix}/eyelid_r_closed.webp`,
        happy: `${prefix}/eyelid_r_happy.webp`,
        caring: `${prefix}/eyelid_r_caring.webp`,
      },
      pivot: [660, 745],
      parent: "face_base",
      z: 46,
      depth: 0.16,
    },
    nose: { src: `${prefix}/nose.webp`, bounds: [518, 815, 44, 58], pivot: [540, 845], parent: "face_base", z: 48, depth: 0.24 },
    mouth: {
      src: `${prefix}/mouth_closed.webp`,
      bounds: [480, 888, 120, 66],
      variants: {
        closed: `${prefix}/mouth_closed.webp`,
        aa: `${prefix}/mouth_aa.webp`,
        ii: `${prefix}/mouth_ii.webp`,
        uu: `${prefix}/mouth_uu.webp`,
        ee: `${prefix}/mouth_ee.webp`,
        oo: `${prefix}/mouth_oo.webp`,
      },
      pivot: [540, 915],
      parent: "face_base",
      z: 50,
      depth: 0.2,
    },
    brow_l: { src: `${prefix}/brow_l.webp`, bounds: [365, 665, 112, 34], pivot: [420, 685], parent: "face_base", z: 52, depth: 0.18 },
    brow_r: { src: `${prefix}/brow_r.webp`, bounds: [603, 665, 112, 34], pivot: [660, 685], parent: "face_base", z: 52, depth: 0.18 },
    front_hair_l: { src: `${prefix}/front_hair_l.webp`, pivot: [365, 520], parent: "head", z: 60, depth: 0.28, mesh: [3, 4] },
    front_hair_r: { src: `${prefix}/front_hair_r.webp`, pivot: [715, 520], parent: "head", z: 60, depth: 0.28, mesh: [3, 4] },
    front_hair_c: { src: `${prefix}/front_hair_c.webp`, pivot: [540, 480], parent: "head", z: 64, depth: 0.34, mesh: [4, 4] },
  };
}

function makeRig25DManifest(): PuppetManifestV2 {
  const front = makeFrontLandmarks();
  const shiftLandmarks = (dx: number): Rig25DLandmarks => ({
    head_pivot: [front.head_pivot[0], front.head_pivot[1]],
    neck_base: [front.neck_base[0] + dx * 0.15, front.neck_base[1]],
    shoulder_l: [front.shoulder_l[0] + dx * 0.2, front.shoulder_l[1]],
    shoulder_r: [front.shoulder_r[0] + dx * 0.2, front.shoulder_r[1]],
    eye_l: [front.eye_l[0] + dx * 0.8, front.eye_l[1]],
    eye_r: [front.eye_r[0] + dx * 0.65, front.eye_r[1]],
    eye_box_l: [116 * (dx > 0 ? 1.02 : 0.72), 68],
    eye_box_r: [116 * (dx > 0 ? 0.72 : 1.02), 68],
    nose: [front.nose[0] + dx * 1.15, front.nose[1]],
    mouth: [front.mouth[0] + dx * 0.95, front.mouth[1]],
    chin: [front.chin[0] + dx * 0.72, front.chin[1]],
    ear_l: [front.ear_l[0] - dx * 0.4, front.ear_l[1]],
    ear_r: [front.ear_r[0] - dx * 0.4, front.ear_r[1]],
  });

  return {
    schema_version: 2,
    character_id: "tutor-xuechuan",
    name: "Xuechuan",
    archetype: "anime_25d",
    canvas: { width: 1080, height: 1920 },
    rig_25d: {
      viewpoints: {
        front: { yaw_deg: 0, landmarks: front, layers: makeViewLayers("front") },
        left: { yaw_deg: -30, landmarks: shiftLandmarks(-42), layers: makeViewLayers("left") },
        right: { yaw_deg: 30, landmarks: shiftLandmarks(42), layers: makeViewLayers("right") },
      },
      physics: {
        gaze_lead_ms: 110,
        head_follow_hz: 6.0,
        shoulder_yaw_ratio: 0.28,
        max_yaw_deg: 34,
        max_pitch_deg: 16,
        max_roll_deg: 12,
        far_eye_foreshorten: 0.72,
        parallax_px_per_30deg: 42,
        view_blend_range_deg: [12, 24],
        pupil_max_offset_px: [14, 9],
        arm_reach_x: [0.15, 1.0],
        arm_reach_y: [-0.55, 0.55],
      },
    },
    stills: {
      caring: "../stills/caring.webp",
      cheerful: "../stills/cheerful.webp",
      curious: "../stills/curious.webp",
      focused: "../stills/focused.webp",
      playful: "../stills/playful.webp",
      praise: "../stills/praise.webp",
      thinking: "../stills/thinking.webp",
    },
  };
}

function setupRig25DDom(opts: { failImageMatch?: string; autoLoadImages?: boolean } = {}) {
  const surfaceRef: {
    current: { dataset: Record<string, string>; style: Record<string, unknown>; children: unknown[] } | null;
  } = { current: null };
  const canvases: Array<{ width: number; height: number; style: Record<string, unknown> }> = [];

  const makeElement = (tag: string) => {
    const attrs = new Map<string, string>();
    const style: Record<string, unknown> = {
      setProperty(k: string, v: string) {
        style[k] = v;
      },
    };
    const stubCtx = {
      save: vi.fn(),
      restore: vi.fn(),
      clearRect: vi.fn(),
      translate: vi.fn(),
      rotate: vi.fn(),
      scale: vi.fn(),
      transform: vi.fn(),
      clip: vi.fn(),
      drawImage: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      closePath: vi.fn(),
      filter: "none",
      globalAlpha: 1,
      globalCompositeOperation: "source-over",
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
      loop: false,
      muted: false,
      playsInline: false,
      preload: "",
      readyState: 4,
      duration: 5.0,
      currentTime: 0,
      onended: null as (() => void) | null,
      onerror: null as (() => void) | null,
      getContext: (kind: string) => (kind === "2d" ? stubCtx : null),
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
      removeAttribute(name: string) {
        if (name === "src") this.src = "";
        attrs.delete(name);
      },
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      load: vi.fn(),
      play: vi.fn(() => Promise.resolve()),
      pause: vi.fn(),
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
    requestAnimationFrame: vi.fn(() => 1),
    cancelAnimationFrame: vi.fn(),
    matchMedia: vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  });

  if (opts.autoLoadImages || opts.failImageMatch) {
    class SimulatedImage {
      decoding = "";
      complete = false;
      naturalWidth = 0;
      naturalHeight = 0;
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      private _src = "";

      get src() {
        return this._src;
      }

      set src(value: string) {
        this._src = value;
        queueMicrotask(() => {
          if (opts.failImageMatch && value.includes(opts.failImageMatch)) {
            this.onerror?.();
          } else {
            this.complete = true;
            this.naturalWidth = 1080;
            this.naturalHeight = 1920;
            this.onload?.();
          }
        });
      }
    }
    vi.stubGlobal("Image", SimulatedImage);
  }

  return {
    container: makeElement("div") as unknown as HTMLElement,
    canvases,
    getSurface: () => surfaceRef.current,
  };
}

function makeRig25DConfig(overrides: Partial<VideoAvatarRuntimeConfig> = {}): VideoAvatarRuntimeConfig {
  return {
    characterId: "tutor-xuechuan",
    name: "Xuechuan",
    aspectRatio: "9:16",
    preferredTier: "puppet",
    anchorImage: "/static/avatars/packs/tutor-xuechuan/anchor.webp",
    loopPack: {
      crossfadeMs: 180,
      clips: {
        idle_breathe: "/static/avatars/packs/tutor-xuechuan/clips/idle_breathe.webm",
        speak_explain_a: "/static/avatars/packs/tutor-xuechuan/clips/speak_explain_a.webm",
      },
      stills: {
        focused: "/static/avatars/packs/tutor-xuechuan/stills/focused.webp",
      },
    },
    puppet: {
      baseUrl: "/static/avatars/packs/tutor-xuechuan/rig25d",
      manifest: makeRig25DManifest(),
    },
    random: () => 0.45,
    ...overrides,
  };
}

function stepSeconds(driver: PuppetVideoDriver, totalSec: number, stepSec = 0.02) {
  let snap = driver.getRigSnapshot()!;
  const steps = Math.max(1, Math.round(totalSec / stepSec));
  for (let i = 0; i < steps; i += 1) {
    snap = driver.advanceFrame(stepSec);
  }
  return snap;
}

describe("2.5D Layered Canvas Avatar Engine (Schema v2)", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("solves exact piecewise-affine triangles and applies non-linear 2.5D cylindrical face & pinned neck warps", () => {
    // 1. Affine triangle solver exactness
    const mat = solveAffineTriangle(
      { x: 0, y: 0 },
      { x: 100, y: 0 },
      { x: 0, y: 100 },
      { x: 20, y: 10 },
      { x: 140, y: 25 },
      { x: 15, y: 120 },
    );
    expect(mat).not.toBeNull();
    const [a, b, c, d, e, f] = mat!;
    expect(a * 100 + c * 0 + e).toBeCloseTo(140, 4);
    expect(b * 100 + d * 0 + f).toBeCloseTo(25, 4);
    expect(a * 0 + c * 100 + e).toBeCloseTo(15, 4);
    expect(b * 0 + d * 100 + f).toBeCloseTo(120, 4);

    // 2. Non-linear cylindrical face deformation (NOT uniform flat scaleX!)
    const params = {
      pivotX: 540,
      pivotY: 960,
      centerX: 540,
      centerY: 830,
      radiusX: 220,
      radiusZ: 160,
      deltaYawRad: (30 * Math.PI) / 180,
      deltaPitchRad: 0,
      rollRad: 0,
      translateX: 0,
      translateY: 0,
    };
    const leftCheek = deformFacePoint(360, 830, params);
    const noseMid = deformFacePoint(540, 830, params);
    const rightCheek = deformFacePoint(720, 830, params);
    // Midline shifts right along the 3D surface; far-side cheek compresses MORE than near-side cheek
    expect(noseMid.x).toBeGreaterThan(540 + 40);
    const nearSpan = noseMid.x - leftCheek.x;
    const farSpan = rightCheek.x - noseMid.x;
    expect(farSpan).toBeLessThan(nearSpan);

    // 3. Neck bottom vertex (v=1) remains 100% locked to collar/body anchor regardless of head shift
    const collarPoint = evaluateTorsoCollarPoint(540, 1080, 0.35, {
      pivotX: 540,
      pivotY: 1600,
      radiusX: 300,
      radiusZ: 120,
      shoulderYawRad: 0.14,
      breatheLiftY: -4,
      breatheScaleX: 1,
      breatheScaleY: 1,
      translateX: 0,
      translateY: 0,
    });
    const neckBottom = deformNeckVertex(
      { u: 0.5, v: 1, x: 540, y: 1080 },
      {
        topOffsetX: 35,
        topOffsetY: -12,
        bottomOffsetX: collarPoint.x - 540,
        bottomOffsetY: collarPoint.y - 1080,
        topYawShiftX: 18,
        bottomYawShiftX: 0,
        rollRad: 0.12,
        pivotX: 540,
        pivotY: 1080,
      },
    );
    expect(neckBottom.x).toBeCloseTo(collarPoint.x, 4);
    expect(neckBottom.y).toBeCloseTo(collarPoint.y, 4);
  });

  it("enforces gaze-leads-head anticipation (~80-150ms), multi-view yaw/pitch interpolation, far-eye foreshortening, and dynamic ear occlusion", async () => {
    const { container, getSurface } = setupRig25DDom();
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makeRig25DConfig());

    expect(getSurface()?.dataset.rigVersion).toBe("2");

    // 1. Target whiteboard on viewer's right (line 2) -> eyes dart FIRST before head turns!
    driver.setBoardTarget({ active: true, x: 0.88, y: -0.15, mode: "point", targetId: "b1.2", layout: "split" }, 2);

    // At +60ms (< 110ms gaze_lead_ms): eyes have already moved right while head is still near front
    const leadSnap = stepSeconds(driver, 0.06, 0.02);
    expect(leadSnap.rig25d!.gazeX).toBeGreaterThan(0.5);
    expect(Math.abs(leadSnap.rig25d!.headYawDeg)).toBeLessThan(2.0);

    // By +650ms: head & shoulders smoothly follow into right ~30° view!
    const turnedRight = stepSeconds(driver, 0.65, 0.02);
    const r = turnedRight.rig25d!;
    expect(r.headYawDeg).toBeGreaterThan(22);
    expect(r.shoulderYawDeg).toBeGreaterThan(5);
    expect(r.activeView).toBe("right");
    expect(r.sideBlendWeight).toBeGreaterThan(0.7);
    // Far-side eye (viewer right) foreshortens smoothly while near eye stays open
    expect(r.eyeForeshortenR).toBeLessThan(0.82);
    expect(r.eyeForeshortenL).toBeGreaterThanOrEqual(0.99);
    // Far ear drops behind face_base & becomes occluded; near ear stays visible
    expect(r.earOccludedR).toBe(true);
    expect(r.earZR).toBeLessThan(r.faceBaseZ);
    expect(r.earOccludedL).toBe(false);
    // Collar/neck and brooch anchor invariants hold at zero detachment gap
    expect(r.neckAnchorGapPx).toBe(0);
    expect(r.broochAnchorGapPx).toBe(0);
    // In-reach whiteboard target activates hierarchical right-arm pointing
    expect(r.pointingSide).toBe("right");
    expect(r.armReachFallback).toBe(false);
    expect(r.handVariantR).toBe("point");

    // 2. Mirror turn to viewer's left (-30° view)
    driver.setBoardTarget({ active: true, x: -0.88, y: 0.1, mode: "point", targetId: "b1.3", layout: "board-first" }, 3);
    const turnedLeft = stepSeconds(driver, 0.85, 0.02);
    const l = turnedLeft.rig25d!;
    expect(l.headYawDeg).toBeLessThan(-22);
    expect(l.activeView).toBe("left");
    expect(l.eyeForeshortenL).toBeLessThan(0.82);
    expect(l.eyeForeshortenR).toBeGreaterThanOrEqual(0.99);
    expect(l.earOccludedL).toBe(true);
    expect(l.earZL).toBeLessThan(l.faceBaseZ);
    expect(l.earOccludedR).toBe(false);
    expect(l.pointingSide).toBe("left");
    expect(l.handVariantL).toBe("point");

    await driver.unmount();
  });

  it("clamps out-of-reach targets (e.g. mobile vertical layout) to a natural open-hand fallback gesture while gaze tracks target", async () => {
    const { container } = setupRig25DDom();
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makeRig25DConfig());

    // Mobile vertical stack: board line is directly below avatar (x ≈ 0.06, y = +0.78 -> outside arm_reach_x & arm_reach_y)
    driver.setBoardTarget({ active: true, x: 0.06, y: 0.78, mode: "point", targetId: "b1.2", layout: "mobile" }, 2);
    const snap = stepSeconds(driver, 0.5, 0.02);
    const r = snap.rig25d!;

    expect(r.armReachFallback).toBe(true);
    expect(r.handVariantR).toBe("open");
    expect(r.gazeY).toBeGreaterThan(0.5);
    expect(r.headPitchDeg).toBeGreaterThan(6);

    await driver.unmount();
  });

  it("drives live AudioLipSyncFrame visemes (closed/aa/ii/uu/ee/oo) on both front and turned views and closes cleanly on pauses", async () => {
    const { container } = setupRig25DDom();
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makeRig25DConfig());

    const makeFrame = (
      visemeKey: "aa" | "ii" | "uu" | "ee" | "oo" | "closed",
      voiced: boolean,
      gen = 1,
    ): AudioLipSyncFrame => ({
      rms: voiced ? 0.42 : 0,
      open: voiced ? 0.65 : 0,
      spread: visemeKey === "ee" || visemeKey === "ii" ? 0.7 : 0.1,
      round: visemeKey === "oo" || visemeKey === "uu" ? 0.75 : 0.1,
      sibilant: 0,
      viseme: visemeKey === "closed" ? "sil" : visemeKey === "ii" ? "ih" : visemeKey === "oo" ? "oh" : visemeKey === "uu" ? "ou" : visemeKey,
      voiced,
      emphasis: voiced ? 0.4 : 0,
      audioTimeMs: 120,
      playing: voiced,
      gen,
      visemeWeights: {
        closed: visemeKey === "closed" ? 1 : 0.05,
        aa: visemeKey === "aa" ? 0.95 : 0,
        ii: visemeKey === "ii" ? 0.95 : 0,
        uu: visemeKey === "uu" ? 0.95 : 0,
        ee: visemeKey === "ee" ? 0.95 : 0,
        oo: visemeKey === "oo" ? 0.95 : 0,
      },
    });

    // Verify all 5 vowels on front view
    for (const v of ["aa", "ii", "uu", "ee", "oo"] as const) {
      driver.pushAudioTelemetry(makeFrame(v, true, 1));
      const snap = stepSeconds(driver, 0.12, 0.02);
      expect(snap.rig25d!.activeView).toBe("front");
      expect(snap.rig25d!.activeViseme).toBe(v);
      expect(snap.mouthOpenRatio).toBeGreaterThan(0.35);
    }

    // Pause / silence cleanly closes mouth to "closed"
    driver.pushAudioTelemetry(makeFrame("closed", false, 1));
    const pausedSnap = stepSeconds(driver, 0.14, 0.02);
    expect(pausedSnap.rig25d!.activeViseme).toBe("closed");
    expect(pausedSnap.mouthOpenRatio).toBeLessThan(0.05);

    // Turn ~30° toward board and verify live visemes still articulate on turned view!
    driver.setBoardTarget({ active: true, x: 0.9, y: 0, mode: "point", targetId: "b1.2" }, 1);
    stepSeconds(driver, 0.75, 0.02);
    driver.pushAudioTelemetry(makeFrame("oo", true, 1));
    const turnedSpeak = stepSeconds(driver, 0.12, 0.02);
    expect(turnedSpeak.rig25d!.activeView).toBe("right");
    expect(turnedSpeak.rig25d!.activeViseme).toBe("oo");
    expect(turnedSpeak.mouthOpenRatio).toBeGreaterThan(0.35);

    await driver.unmount();
  });

  it("supports all 8 core classroom actions and resets mouth/gaze/head within <=150ms on interrupt (with double-interrupt stale rejection)", async () => {
    const { container } = setupRig25DDom();
    const driver = new PuppetVideoDriver();
    await driver.mount(container, makeRig25DConfig());

    const actions: ClassroomAvatarAction[] = [
      "listening",
      "thinking",
      "explaining",
      "hinting",
      "board_glance",
      "board_point",
      "react_praise",
      "react_comfort",
    ];
    let gen = 1;
    for (const action of actions) {
      gen += 1;
      driver.triggerClassroomAction(action, gen);
      const snap = stepSeconds(driver, 0.08, 0.02);
      expect(snap.rig25d!.classroomAction).toBe(action);
      if (action === "react_praise") expect(snap.rig25d!.eyelidVariantL).toBe("happy");
      if (action === "react_comfort") expect(snap.rig25d!.eyelidVariantL).toBe("caring");
    }

    // Turn toward board and stream live speaking audio telemetry at gen=10
    driver.setBoardTarget({ active: true, x: 0.92, y: -0.1, mode: "point", targetId: "b1.2" }, 10);
    const liveSpeakFrame: AudioLipSyncFrame = {
      rms: 0.5,
      open: 0.75,
      spread: 0.2,
      round: 0.2,
      sibilant: 0,
      viseme: "aa",
      voiced: true,
      emphasis: 0.6,
      audioTimeMs: 500,
      playing: true,
      gen: 10,
      visemeWeights: { closed: 0, aa: 1, ii: 0, uu: 0, ee: 0, oo: 0 },
    };
    let beforeInterrupt = driver.getRigSnapshot()!;
    for (let i = 0; i < 38; i += 1) {
      driver.pushAudioTelemetry({ ...liveSpeakFrame, audioTimeMs: 500 + i * 20 });
      beforeInterrupt = driver.advanceFrame(0.02);
    }
    expect(beforeInterrupt.rig25d!.headYawDeg).toBeGreaterThan(22);
    expect(beforeInterrupt.mouthOpenRatio).toBeGreaterThan(0.4);

    // Immediate interrupt at gen=10
    driver.interrupt(10);
    const t0 = driver.getRigSnapshot()!;
    expect(t0.mouthOpenRatio).toBe(0);
    expect(t0.rig25d!.activeViseme).toBe("closed");
    expect(t0.rig25d!.boardTargetActive).toBe(false);
    expect(t0.rig25d!.classroomAction).toBe("listening");

    // Double consecutive interrupt + stale voiced frame from gen=10 must NEVER reopen mouth!
    driver.interrupt(10);
    driver.pushAudioTelemetry({
      rms: 0.6,
      open: 0.8,
      spread: 0.2,
      round: 0.2,
      sibilant: 0,
      viseme: "aa",
      voiced: true,
      emphasis: 0.5,
      audioTimeMs: 540,
      playing: true,
      gen: 10,
      visemeWeights: { closed: 0, aa: 1, ii: 0, uu: 0, ee: 0, oo: 0 },
    });

    // Within 150ms visual response: eyes returned first, head returned nearly straight to student, mouth remains closed
    const after150ms = stepSeconds(driver, 0.15, 0.015);
    expect(Math.abs(after150ms.rig25d!.gazeX)).toBeLessThan(0.05);
    expect(Math.abs(after150ms.rig25d!.headYawDeg)).toBeLessThan(2.5);
    expect(after150ms.mouthOpenRatio).toBe(0);
    expect(after150ms.rig25d!.activeViseme).toBe("closed");

    await driver.unmount();
  });

  it("keeps loop_pack un-hijacked, auto-discovers rig25d/puppet.json only when preferredTier is puppet, and falls back cleanly on required asset failure", async () => {
    const manifestV2 = makeRig25DManifest();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.endsWith("/rig25d/puppet.json")) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: () => Promise.resolve(manifestV2),
          } as Response);
        }
        return Promise.resolve({ ok: false, status: 404 } as Response);
      }),
    );

    // 1. loop_pack stays on loop_pack and is NOT silently hijacked into 2.5D puppet
    const domLoop = setupRig25DDom({ autoLoadImages: true });
    const managerLoop = new VideoDriverManager();
    await managerLoop.mount(
      domLoop.container,
      makeRig25DConfig({
        preferredTier: "loop_pack",
        puppet: undefined,
      }),
    );
    await new Promise((r) => setTimeout(r, 10));
    expect(managerLoop.currentTier).toBe("loop_pack");
    await managerLoop.unmount();

    // 2. Explicit opt-in preferredTier="puppet" auto-discovers rig25d/puppet.json
    const domOk = setupRig25DDom({ autoLoadImages: true });
    const eventsOk: VideoDriverStatusEvent[] = [];
    const managerOk = new VideoDriverManager({ onStatusChange: (e) => eventsOk.push(e) });
    await managerOk.mount(
      domOk.container,
      makeRig25DConfig({
        preferredTier: "puppet",
        puppet: undefined,
      }),
    );
    await new Promise((r) => setTimeout(r, 10));
    expect(managerOk.currentTier).toBe("puppet");
    expect(domOk.getSurface()?.dataset.rigVersion).toBe("2");
    expect(eventsOk.some((e) => e.state === "ready" && e.tier === "puppet")).toBe(true);
    await managerOk.unmount();

    // 3. Asset failure on required core layer ("face_base") degrades cleanly to loop_pack without crashing or blank canvas!
    const domFail = setupRig25DDom({ failImageMatch: "front/face_base.webp" });
    const eventsFail: VideoDriverStatusEvent[] = [];
    const managerFail = new VideoDriverManager({ onStatusChange: (e) => eventsFail.push(e) });
    await managerFail.mount(
      domFail.container,
      makeRig25DConfig({
        preferredTier: "puppet",
        puppet: undefined,
      }),
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(
      eventsFail.some(
        (e) =>
          e.state === "degraded" &&
          e.code === "puppet_assets_failed" &&
          e.fallbackTier === "loop_pack",
      ),
    ).toBe(true);
    expect(managerFail.currentTier).toBe("loop_pack");
    await managerFail.unmount();
  });

  it("locks facial feature anchors 100% onto deformed face_base under simultaneous roll + yaw + pitch + side blend (Defect 1 regression)", () => {
    const manifest = makeRig25DManifest();
    const engine = new Rig25DEngine(manifest, () => 0.45);

    // 1. First turn strongly toward the board (~25+ deg yaw, active side blend)
    engine.setBoardTarget({ active: true, x: 0.92, y: -0.25, mode: "point", targetId: "b1.2", layout: "split" }, 2);
    let timeSec = 0;
    let snap = engine.evaluate({
      timeSec,
      dtSec: 0.02,
      situation: "speaking_board",
      pose: "board_guiding",
      emotion: "curious",
      activePuppetAction: null,
      actionProgress: 0,
      activeStill: "focused",
      reducedMotion: false,
    });
    for (let i = 1; i <= 35; i += 1) {
      timeSec = i * 0.02;
      snap = engine.evaluate({
        timeSec,
        dtSec: 0.02,
        situation: "speaking_board",
        pose: "board_guiding",
        emotion: "curious",
        activePuppetAction: null,
        actionProgress: 0,
        activeStill: "focused",
        reducedMotion: false,
      });
    }

    // 2. Trigger thinking head-tilt roll (+5.4 deg) and step cleanly into the [15°, 19°] handoff zone
    engine.triggerClassroomAction("thinking", 3);
    for (let i = 1; i <= 120; i += 1) {
      timeSec += 0.005;
      snap = engine.evaluate({
        timeSec,
        dtSec: 0.005,
        situation: "speaking_board",
        pose: "thinking",
        emotion: "curious",
        activePuppetAction: null,
        actionProgress: 0,
        activeStill: "thinking",
        reducedMotion: false,
      });
      const bw = snap.rig25d?.sideBlendWeight ?? 0;
      if (bw > 0.25 && bw < 0.85) break;
    }

    const r = snap.rig25d!;
    expect(Math.abs(r.headRollDeg)).toBeGreaterThan(2.5);
    expect(Math.abs(r.headYawDeg)).toBeGreaterThan(15.0);
    expect(r.sideBlendWeight).toBeGreaterThan(0.15);
    expect(r.sideBlendWeight).toBeLessThan(0.99);

    const geom = engine.computeRenderGeometry(snap)!;
    expect(geom).not.toBeNull();

    // Every interior facial landmark on front & side TPS face_base meshes must align pixel-for-pixel (< 0.001 px)
    // AND lock identically onto geom.faceAnchor(key) under simultaneous roll + yaw + pitch + mid-handoff!
    for (const key of ["eye_l", "eye_r", "nose", "mouth", "chin"] as const) {
      const fPt = geom.deformFaceMeshPoint("front", geom.frontView.landmarks[key][0], geom.frontView.landmarks[key][1], 0);
      const sPt = geom.deformFaceMeshPoint(geom.sideKey, geom.sideLandmarks[key][0], geom.sideLandmarks[key][1], 0);
      expect(fPt.x).toBeCloseTo(sPt.x, 3);
      expect(fPt.y).toBeCloseTo(sPt.y, 3);
      const anchor = geom.faceAnchor(key);
      expect(anchor.x).toBeCloseTo(fPt.x, 3);
      expect(anchor.y).toBeCloseTo(fPt.y, 3);
    }
    for (const key of ["ear_l", "ear_r"] as const) {
      const activeEarView = r.sideBlendWeight >= 0.5 ? geom.sideKey : "front";
      const refEar = activeEarView === "front" ? geom.frontView.landmarks[key] : geom.sideLandmarks[key];
      const expected = geom.deformFaceMeshPoint(activeEarView, refEar[0], refEar[1], 0);
      const anchor = geom.faceAnchor(key);
      expect(anchor.x).toBeCloseTo(expected.x, 3);
      expect(anchor.y).toBeCloseTo(expected.y, 3);
    }

    // Under positive roll, left and right eye anchors tilt vertically together with face_base
    const eyeL = geom.faceAnchor("eye_l");
    const eyeR = geom.faceAnchor("eye_r");
    expect(Math.abs(eyeR.y - eyeL.y)).toBeGreaterThan(12);
  });

  it("shares identical torso vertical weighting across cropped collar, full body, brooch, and pinned neck bottom (Defect 2 regression)", () => {
    const manifest = makeRig25DManifest();
    // Give body full torso bounds and collar a tightly cropped upper-chest bbox (realistic packed rig)
    manifest.rig_25d.viewpoints.front.layers.body.bounds = [140, 1060, 800, 860];
    manifest.rig_25d.viewpoints.front.layers.collar.bounds = [260, 1060, 560, 320];
    manifest.rig_25d.viewpoints.front.layers.neck.bounds = [440, 920, 200, 180];
    manifest.rig_25d.viewpoints.front.layers.brooch.pivot = [820, 1265];

    const engine = new Rig25DEngine(manifest, () => 0.45);
    engine.setBoardTarget({ active: true, x: 0.92, y: 0, mode: "point", targetId: "b1.2", layout: "split" }, 2);

    let snap = engine.evaluate({
      timeSec: 0,
      dtSec: 0.02,
      situation: "speaking_board",
      pose: "board_guiding",
      emotion: "focused",
      activePuppetAction: null,
      actionProgress: 0,
      activeStill: "focused",
      reducedMotion: false,
    });
    // Step to ~0.9s where both shoulderYawDeg and breatheSin are non-zero
    for (let i = 1; i <= 45; i += 1) {
      snap = engine.evaluate({
        timeSec: i * 0.02,
        dtSec: 0.02,
        situation: "speaking_board",
        pose: "board_guiding",
        emotion: "focused",
        activePuppetAction: null,
        actionProgress: 0,
        activeStill: "focused",
        reducedMotion: false,
      });
    }

    expect(snap.rig25d!.shoulderYawDeg).toBeGreaterThan(6);
    const geom = engine.computeRenderGeometry(snap)!;

    // 1. Neck bottom must have zero extra bottomYawShiftX and land 100% on shared collar/body point at neck_base
    expect(geom.neckParams.bottomYawShiftX).toBe(0);
    const [nbX, nbY] = geom.frontView.landmarks.neck_base;
    const collarAtNeckBase = geom.torsoPoint(nbX, nbY);
    const neckBottomVertex = deformNeckVertex(
      { u: 0.5, v: 1, x: nbX, y: nbY },
      geom.neckParams,
    );
    expect(neckBottomVertex.x).toBeCloseTo(collarAtNeckBase.x, 4);
    expect(neckBottomVertex.y).toBeCloseTo(collarAtNeckBase.y, 4);

    // 2. Shared point (540, 1220) lies at collar local v=0.5 but body local v≈0.186;
    // both body and collar evaluate via geom.torsoPoint using body's bounds -> exact 0 px shear!
    const sharedBodyCollarPt = geom.torsoPoint(540, 1220);
    const directBodyEval = evaluateTorsoCollarPoint(
      540,
      1220,
      (1220 - 1060) / 860,
      geom.torsoParams,
    );
    expect(sharedBodyCollarPt.x).toBeCloseTo(directBodyEval.x, 4);
    expect(sharedBodyCollarPt.y).toBeCloseTo(directBodyEval.y, 4);

    // 3. Brooch anchor at (820, 1265) shares exact same torso/collar deformation (zero gap)
    const broochPt = geom.torsoPoint(820, 1265);
    const collarAtBrooch = evaluateTorsoCollarPoint(
      820,
      1265,
      (1265 - 1060) / 860,
      geom.torsoParams,
    );
    expect(broochPt.x).toBeCloseTo(collarAtBrooch.x, 4);
    expect(broochPt.y).toBeCloseTo(collarAtBrooch.y, 4);
  });

  it("morphs front and side silhouettes & landmarks onto identical pixels via TPS and contour-cage handoff (zero double ghosting)", () => {
    // 1. Direct contour-cage symmetry: front(morphT = t) === side(morphT = 1 - t) for every (u, v)
    const frontBox = { x: 184, y: 303, w: 689, h: 696 };
    const sideBox = { x: 131, y: 302, w: 735, h: 697 };
    for (const t of [0, 0.25, 0.5, 0.75, 1]) {
      for (const [u, v] of [[0, 0], [0.5, 0.5], [1, 1], [0.2, 0.8]] as const) {
        const pf = deformContourCagePoint(u, v, { srcBounds: frontBox, dstBounds: sideBox, morphT: t });
        const ps = deformContourCagePoint(u, v, { srcBounds: sideBox, dstBounds: frontBox, morphT: 1 - t });
        expect(pf.x).toBeCloseTo(ps.x, 6);
        expect(pf.y).toBeCloseTo(ps.y, 6);
      }
    }

    // 2. Direct TPS exactness across 9 anchors
    const src = [
      { x: 354, y: 465 }, { x: 747, y: 465 }, { x: 354, y: 780 }, { x: 747, y: 780 },
      { x: 441, y: 748 }, { x: 648, y: 725 }, { x: 560, y: 848 }, { x: 568, y: 912 }, { x: 577, y: 1020 },
    ];
    const dst = [
      { x: 390, y: 465 }, { x: 777, y: 465 }, { x: 390, y: 778 }, { x: 777, y: 778 },
      { x: 530, y: 736 }, { x: 712, y: 720 }, { x: 668, y: 835 }, { x: 642, y: 902 }, { x: 638, y: 1016 },
    ];
    const mid = src.map((p, i) => ({ x: (p.x + dst[i]!.x) * 0.5, y: (p.y + dst[i]!.y) * 0.5 }));
    const tpsFront = fitThinPlateSpline(src, mid)!;
    const tpsSide = fitThinPlateSpline(dst, mid)!;
    expect(tpsFront).not.toBeNull();
    expect(tpsSide).not.toBeNull();
    for (let i = 0; i < src.length; i += 1) {
      const f = evaluateThinPlateSpline(tpsFront, src[i]!.x, src[i]!.y);
      const s = evaluateThinPlateSpline(tpsSide, dst[i]!.x, dst[i]!.y);
      expect(f.x).toBeCloseTo(mid[i]!.x, 2);
      expect(f.y).toBeCloseTo(mid[i]!.y, 2);
      expect(s.x).toBeCloseTo(mid[i]!.x, 2);
      expect(s.y).toBeCloseTo(mid[i]!.y, 2);
    }

    // 3. Engine tightens wide [12, 24] manifest blend windows to pure front at ±10°/±15° and pure side at ±20°
    const manifest = makeRig25DManifest();
    manifest.rig_25d.physics!.view_blend_range_deg = [12, 24];
    const engine = new Rig25DEngine(manifest, () => 0.45);
    const evalAtYaw = (deg: number) => {
      engine.reset(() => 0.45);
      engine.setBoardTarget({ active: true, x: deg / 34, y: 0, mode: "point", targetId: "qa" }, 2);
      let s = engine.evaluate({
        timeSec: 0, dtSec: 0.02, situation: "speaking_board", pose: "board_guiding",
        emotion: "focused", activePuppetAction: null, actionProgress: 0, activeStill: "focused", reducedMotion: false,
      });
      for (let i = 1; i <= 75; i += 1) {
        s = engine.evaluate({
          timeSec: i * 0.02, dtSec: 0.02, situation: "speaking_board", pose: "board_guiding",
          emotion: "focused", activePuppetAction: null, actionProgress: 0, activeStill: "focused", reducedMotion: false,
        });
      }
      return s.rig25d!;
    };
    expect(evalAtYaw(10).sideBlendWeight).toBe(0);
    expect(evalAtYaw(15).sideBlendWeight).toBe(0);
    expect(evalAtYaw(20).sideBlendWeight).toBe(1);
    expect(evalAtYaw(-20).sideBlendWeight).toBe(1);
  });
});
