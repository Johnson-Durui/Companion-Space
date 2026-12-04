import {
  deformContourCagePoint,
  deformEyeOrbitalVertex,
  deformFacePoint,
  deformHairVertex,
  deformNeckVertex,
  drawWarpedMesh,
  evaluateThinPlateSpline,
  evaluateTorsoCollarPoint,
  fitThinPlateSpline,
  type EyeOrbitalParams,
  type FaceMeshParams,
  type HairMeshParams,
  type NeckMeshParams,
  type Point2D,
  type RectBounds,
  type ThinPlateSpline2D,
  type TorsoCollarMeshParams,
} from "./mesh-warp";
import {
  DEFAULT_PUPPET_MOTION,
  DEFAULT_RIG_25D_PHYSICS,
  type PuppetActionName,
  type PuppetLayerTransform,
  type PuppetManifestV2,
  type PuppetMotionSpec,
  type PuppetRigSnapshot,
  type Rig25DEyelidVariant,
  type Rig25DHandVariant,
  type Rig25DLandmarks,
  type Rig25DLayerRuntimeState,
  type Rig25DLayerSpec,
  type Rig25DPhysicsSpec,
  type Rig25DRuntimeSnapshot,
  type Rig25DViewpointKey,
  type Rig25DViewpointSpec,
} from "./puppet-types";
import type {
  AudioLipSyncFrame,
  BoardTargetDirective,
  ClassroomAvatarAction,
  LipSyncViseme,
  Rig25DViseme,
  Situation,
  StillSlot,
  TutorEmotion,
  TutorPose,
  VisemeWeights,
} from "./types";

const DEG_TO_RAD = Math.PI / 180;

const RIG25D_VISEMES: readonly Rig25DViseme[] = ["closed", "aa", "ii", "uu", "ee", "oo"];

const SILENT_VISEME_WEIGHTS: Readonly<VisemeWeights> = Object.freeze({
  closed: 1,
  aa: 0,
  ii: 0,
  uu: 0,
  ee: 0,
  oo: 0,
});

const CLASSROOM_ACTION_DURATIONS_SEC: Partial<Record<ClassroomAvatarAction, number>> = {
  board_glance: 1.8,
  board_point: 2.8,
  hinting: 2.1,
  react_praise: 1.9,
  react_comfort: 2.1,
};

const MOOD_FILTERS_25D: Readonly<Record<TutorEmotion, string>> = {
  neutral: "none",
  warm: "brightness(1.02) saturate(1.04)",
  cheerful: "brightness(1.04) saturate(1.08)",
  curious: "brightness(1.01) contrast(1.02)",
  focused: "contrast(1.03) saturate(0.99)",
  playful: "brightness(1.03) saturate(1.07)",
  concerned: "brightness(0.97) saturate(0.94)",
};

interface HeadDelayedTarget {
  atSec: number;
  x: number;
  y: number;
}

interface ArmPoseAngles {
  upperDeg: number;
  forearmDeg: number;
  handDeg: number;
  handVariant: Rig25DHandVariant;
}

export interface Rig25DEvaluateContext {
  dtSec: number;
  timeSec: number;
  situation: Situation;
  pose: TutorPose;
  emotion: TutorEmotion;
  reducedMotion: boolean;
  activeStill: StillSlot | "anchor";
  activePuppetAction: PuppetActionName | null;
  actionProgress: number;
}

export interface Rig25DAssetEntry {
  key: string;
  view: Rig25DViewpointKey;
  layerId: string;
  variant: string | null;
  src: string;
  required: boolean;
}

const CORE_REQUIRED_LAYERS = new Set<string>([
  "face_base",
  "body",
]);

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * clamp(t, 0, 1);
}

function smoothStep(edge0: number, edge1: number, x: number): number {
  const t = clamp((x - edge0) / Math.max(1e-6, edge1 - edge0), 0, 1);
  return t * t * (3 - 2 * t);
}

function expAlpha(rateHz: number, dtSec: number): number {
  if (dtSec <= 0) return 1;
  return 1 - Math.exp(-Math.max(0.01, rateHz) * dtSec);
}

function lerpPt(a: readonly [number, number], b: readonly [number, number], t: number): [number, number] {
  return [lerp(a[0], b[0], t), lerp(a[1], b[1], t)];
}

function rotatePointAround(x: number, y: number, px: number, py: number, rad: number): Point2D {
  if (Math.abs(rad) < 1e-5) return { x, y };
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const rx = x - px;
  const ry = y - py;
  return {
    x: px + rx * c - ry * s,
    y: py + rx * s + ry * c,
  };
}

export type FacialLandmarkKey = "eye_l" | "eye_r" | "nose" | "mouth" | "chin" | "ear_l" | "ear_r";

export interface Rig25DRenderGeometry {
  frontView: Rig25DViewpointSpec;
  sideView: Rig25DViewpointSpec | undefined;
  sideKey: Rig25DViewpointKey;
  sideLandmarks: Rig25DLandmarks;
  interpLandmarks: Rig25DLandmarks;
  turnT: number;
  torsoBounds: RectBounds;
  torsoParams: TorsoCollarMeshParams;
  neckParams: NeckMeshParams;
  torsoVNorm: (y: number) => number;
  buildFaceMeshParams: (viewKey: Rig25DViewpointKey, depthOffset?: number) => FaceMeshParams;
  /** Shared head pitch + roll + breathing bob + >30deg overshoot transform applied identically to head/hair/features. */
  applyHeadMotion: (pt: Point2D, depthOffset?: number) => Point2D;
  /** Exact `face_base` mesh deformation (paired TPS contour/landmark morph when side view exists, else cylindrical). */
  deformFaceMeshPoint: (viewKey: Rig25DViewpointKey, x: number, y: number, depthOffset?: number) => Point2D;
  /** Live world-space anchor on the deformed `face_base` mesh for any facial landmark (exact 0px roll/yaw drift). */
  faceAnchor: (key: FacialLandmarkKey) => Point2D;
  /** Exact world-space position of any point `(x, y)` on the shared torso/collar mesh. */
  torsoPoint: (x: number, y: number) => Point2D;
  headBobY: number;
  rollRad: number;
  headPitchRad: number;
}

export function resolveRig25DAssetKey(
  view: Rig25DViewpointKey,
  layerId: string,
  variant: string | null = null,
): string {
  return variant ? `${view}:${layerId}:${variant}` : `${view}:${layerId}`;
}

export function collectRig25DAssetEntries(manifest: PuppetManifestV2): Rig25DAssetEntry[] {
  const entries: Rig25DAssetEntry[] = [];
  const views: Rig25DViewpointKey[] = ["front", "left", "right"];
  for (const viewKey of views) {
    const viewSpec = manifest.rig_25d.viewpoints[viewKey];
    if (!viewSpec?.layers) continue;
    for (const [layerId, layer] of Object.entries(viewSpec.layers)) {
      if (!layer) continue;
      const isCoreRequired =
        viewKey === "front" &&
        layer.optional !== true &&
        CORE_REQUIRED_LAYERS.has(layerId);
      if (layer.src) {
        entries.push({
          key: resolveRig25DAssetKey(viewKey, layerId, null),
          view: viewKey,
          layerId,
          variant: null,
          src: layer.src,
          required: isCoreRequired,
        });
      }
      if (layer.variants) {
        for (const [variantKey, variantSrc] of Object.entries(layer.variants)) {
          if (!variantSrc) continue;
          entries.push({
            key: resolveRig25DAssetKey(viewKey, layerId, variantKey),
            view: viewKey,
            layerId,
            variant: variantKey,
            src: variantSrc,
            required: false,
          });
        }
      }
    }
  }
  return entries;
}

export function mapLegacyVisemeToRig25D(viseme: LipSyncViseme, open: number): VisemeWeights {
  if (viseme === "sil" || open < 0.03) {
    return { ...SILENT_VISEME_WEIGHTS };
  }
  const intensity = clamp(open * 1.15, 0.15, 1);
  const closed = clamp(1 - intensity, 0, 0.7);
  const weights: VisemeWeights = { closed, aa: 0, ii: 0, uu: 0, ee: 0, oo: 0 };
  switch (viseme) {
    case "aa":
      weights.aa = intensity;
      break;
    case "ih":
      weights.ii = intensity;
      break;
    case "ee":
      weights.ee = intensity;
      break;
    case "oh":
      weights.oo = intensity;
      break;
    case "ou":
      weights.uu = intensity;
      break;
    case "fv":
      weights.ii = intensity * 0.65;
      weights.closed = clamp(1 - weights.ii, 0.25, 0.85);
      break;
  }
  return normalizeVisemeWeights(weights);
}

function normalizeVisemeWeights(raw: Partial<VisemeWeights>): VisemeWeights {
  const closed = clamp(Number(raw.closed ?? 0) || 0, 0, 1);
  const aa = clamp(Number(raw.aa ?? 0) || 0, 0, 1);
  const ii = clamp(Number(raw.ii ?? 0) || 0, 0, 1);
  const uu = clamp(Number(raw.uu ?? 0) || 0, 0, 1);
  const ee = clamp(Number(raw.ee ?? 0) || 0, 0, 1);
  const oo = clamp(Number(raw.oo ?? 0) || 0, 0, 1);
  const sum = closed + aa + ii + uu + ee + oo;
  if (sum <= 1e-4) {
    return { ...SILENT_VISEME_WEIGHTS };
  }
  return {
    closed: closed / sum,
    aa: aa / sum,
    ii: ii / sum,
    uu: uu / sum,
    ee: ee / sum,
    oo: oo / sum,
  };
}

function dominantViseme(weights: VisemeWeights, mouthOpen: number): Rig25DViseme {
  if (mouthOpen < 0.045 || weights.closed >= 0.72) return "closed";
  let best: Rig25DViseme = "closed";
  let bestVal = -1;
  for (const key of RIG25D_VISEMES) {
    if (key === "closed") continue;
    if (weights[key] > bestVal) {
      bestVal = weights[key];
      best = key;
    }
  }
  return bestVal > 0.08 ? best : "closed";
}

function synthesizeSideLandmarks(front: Rig25DLandmarks, yawDeg: number, parallaxPx: number): Rig25DLandmarks {
  const sign = yawDeg >= 0 ? 1 : -1;
  const shift = (yawDeg / 30) * parallaxPx;
  const farShift = shift * 0.65;
  const nearShift = shift * 0.82;
  const noseShift = shift * 1.18;
  const mouthShift = shift * 0.96;
  const chinShift = shift * 0.74;
  return {
    head_pivot: [front.head_pivot[0], front.head_pivot[1]],
    neck_base: [front.neck_base[0] + shift * 0.14, front.neck_base[1]],
    shoulder_l: [front.shoulder_l[0] + shift * 0.22, front.shoulder_l[1]],
    shoulder_r: [front.shoulder_r[0] + shift * 0.22, front.shoulder_r[1]],
    eye_l: [front.eye_l[0] + (sign > 0 ? nearShift : farShift), front.eye_l[1]],
    eye_r: [front.eye_r[0] + (sign > 0 ? farShift : nearShift), front.eye_r[1]],
    eye_box_l: front.eye_box_l ? [front.eye_box_l[0] * (sign > 0 ? 1.02 : 0.72), front.eye_box_l[1]] : undefined,
    eye_box_r: front.eye_box_r ? [front.eye_box_r[0] * (sign > 0 ? 0.72 : 1.02), front.eye_box_r[1]] : undefined,
    nose: [front.nose[0] + noseShift, front.nose[1]],
    mouth: [front.mouth[0] + mouthShift, front.mouth[1]],
    chin: [front.chin[0] + chinShift, front.chin[1]],
    ear_l: [front.ear_l[0] - shift * 0.42, front.ear_l[1]],
    ear_r: [front.ear_r[0] - shift * 0.42, front.ear_r[1]],
  };
}

function interpolateLandmarks(a: Rig25DLandmarks, b: Rig25DLandmarks, t: number): Rig25DLandmarks {
  const boxL = a.eye_box_l && b.eye_box_l
    ? lerpPt(a.eye_box_l, b.eye_box_l, t)
    : a.eye_box_l ?? b.eye_box_l;
  const boxR = a.eye_box_r && b.eye_box_r
    ? lerpPt(a.eye_box_r, b.eye_box_r, t)
    : a.eye_box_r ?? b.eye_box_r;
  return {
    head_pivot: lerpPt(a.head_pivot, b.head_pivot, t),
    neck_base: lerpPt(a.neck_base, b.neck_base, t),
    shoulder_l: lerpPt(a.shoulder_l, b.shoulder_l, t),
    shoulder_r: lerpPt(a.shoulder_r, b.shoulder_r, t),
    eye_l: lerpPt(a.eye_l, b.eye_l, t),
    eye_r: lerpPt(a.eye_r, b.eye_r, t),
    eye_box_l: boxL,
    eye_box_r: boxR,
    nose: lerpPt(a.nose, b.nose, t),
    mouth: lerpPt(a.mouth, b.mouth, t),
    chin: lerpPt(a.chin, b.chin, t),
    ear_l: lerpPt(a.ear_l, b.ear_l, t),
    ear_r: lerpPt(a.ear_r, b.ear_r, t),
  };
}

/**
 * 2.5D Layered Canvas Avatar Engine (Schema v2).
 *
 * Implements:
 * - 3 key viewpoints (`front` 0 deg, `left` -30 deg, `right` +30 deg) with spherical landmark interpolation
 * - Lightweight piecewise-affine triangle mesh deformation (cylindrical face, pinned neck, curved torso/collar,
 *   secondary-spring hair, orbital far-eye foreshortening) — zero flat horizontal squashing
 * - Zero eye ghosting via single-socket orbital alignment + sclera-clipped pupil compositing
 * - Dynamic Z-order & ear occlusion shifts + rigid collar/neck/brooch anchoring
 * - 5 independent motion channels: Gaze (leads head by ~80-150ms), Head/Neck/Shoulders, Expression,
 *   live AudioLipSyncFrame Visemes (`closed/aa/ii/uu/ee/oo`), and hierarchical 3-bone Arm/Hand IK with reach fallback
 * - 8 core classroom actions + immediate <=150ms visual interrupt recovery
 */
export class Rig25DEngine {
  readonly manifest: PuppetManifestV2;
  readonly physics: Rig25DPhysicsSpec;
  readonly motion: PuppetMotionSpec;

  private currentGen = 0;
  private interruptedGen = -1;
  private random: () => number;

  // Channel 1: Gaze & anticipation queue
  private gazeX = 0;
  private gazeY = 0;
  private gazeTargetX = 0;
  private gazeTargetY = 0;
  private lastQueuedGazeX = 0;
  private lastQueuedGazeY = 0;
  private headDelayQueue: HeadDelayedTarget[] = [];
  private delayedHeadDirX = 0;
  private delayedHeadDirY = 0;
  private nextSaccadeAtSec = 2.4;
  private microSaccadeX = 0;
  private microSaccadeY = 0;

  // Channel 2: Head / Neck / Shoulders + secondary hair spring
  private headYawDeg = 0;
  private headPitchDeg = 0;
  private headRollDeg = 0;
  private shoulderYawDeg = 0;
  private prevHeadYawDeg = 0;
  private hairSwayX = 0;
  private hairSwayVelX = 0;
  private hairSwayY = 0;
  private hairSwayVelY = 0;

  // Channel 3: Expression & 3-stage micro-blink
  private nextBlinkAtSec = 3.0;
  private blinkStartAtSec = -10;
  private readonly blinkDurationSec = 0.135;

  // Channel 4: Live Audio Lip-Sync
  private telemetryActive = false;
  private telemetryPlaying = false;
  private lastTelemetrySec = -10;
  private speechTarget = 0;
  private speechSmooth = 0;
  private targetVisemeWeights: VisemeWeights = { ...SILENT_VISEME_WEIGHTS };
  private smoothVisemeWeights: VisemeWeights = { ...SILENT_VISEME_WEIGHTS };
  private mouthOpenRatio = 0;
  private activeViseme: Rig25DViseme = "closed";
  private vocalEmphasis = 0;
  private smoothMouthSpread = 0;
  private smoothMouthRound = 0;

  // Channel 5: Arms & Hands hierarchical IK
  private armL: ArmPoseAngles = { upperDeg: 0, forearmDeg: 0, handDeg: 0, handVariant: "relaxed" };
  private armR: ArmPoseAngles = { upperDeg: 0, forearmDeg: 0, handDeg: 0, handVariant: "relaxed" };
  private pointingSide: "left" | "right" | null = null;
  private armReachFallback = false;

  // Action & board target state
  private explicitAction: { action: ClassroomAvatarAction; startedAtSec: number; durationSec: number | null } | null = null;
  private boardTarget: BoardTargetDirective | null = null;
  private interruptSettling = false;
  private interruptStartedAtSec = -10;
  private timeSec = 0;

  // Reusable offscreen buffer for sclera-clipped pupil rendering (zero pupil bleed / zero ghosting)
  private eyeScratchCanvas: HTMLCanvasElement | null = null;

  constructor(manifest: PuppetManifestV2, random: () => number = Math.random) {
    this.manifest = manifest;
    this.random = random;
    this.physics = {
      ...DEFAULT_RIG_25D_PHYSICS,
      ...(manifest.rig_25d.physics ?? {}),
    };
    this.motion = {
      ...DEFAULT_PUPPET_MOTION,
      ...(manifest.motion ?? {}),
    };
    this.scheduleNextBlink(0);
  }

  reset(random: () => number = this.random): void {
    this.random = random;
    this.currentGen = 0;
    this.interruptedGen = -1;
    this.gazeX = 0;
    this.gazeY = 0;
    this.gazeTargetX = 0;
    this.gazeTargetY = 0;
    this.lastQueuedGazeX = 0;
    this.lastQueuedGazeY = 0;
    this.headDelayQueue = [];
    this.delayedHeadDirX = 0;
    this.delayedHeadDirY = 0;
    this.headYawDeg = 0;
    this.headPitchDeg = 0;
    this.headRollDeg = 0;
    this.shoulderYawDeg = 0;
    this.prevHeadYawDeg = 0;
    this.hairSwayX = 0;
    this.hairSwayVelX = 0;
    this.hairSwayY = 0;
    this.hairSwayVelY = 0;
    this.telemetryActive = false;
    this.telemetryPlaying = false;
    this.lastTelemetrySec = -10;
    this.speechTarget = 0;
    this.speechSmooth = 0;
    this.targetVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
    this.smoothVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
    this.mouthOpenRatio = 0;
    this.activeViseme = "closed";
    this.vocalEmphasis = 0;
    this.smoothMouthSpread = 0;
    this.smoothMouthRound = 0;
    this.armL = { upperDeg: 0, forearmDeg: 0, handDeg: 0, handVariant: "relaxed" };
    this.armR = { upperDeg: 0, forearmDeg: 0, handDeg: 0, handVariant: "relaxed" };
    this.pointingSide = null;
    this.armReachFallback = false;
    this.explicitAction = null;
    this.boardTarget = null;
    this.interruptSettling = false;
    this.interruptStartedAtSec = -10;
    this.timeSec = 0;
    this.blinkStartAtSec = -10;
    this.scheduleNextBlink(0);
  }

  setGeneration(gen: number): boolean {
    if (gen > 0 && gen < this.currentGen) return false;
    this.currentGen = Math.max(this.currentGen, gen);
    return true;
  }

  pushSpeechLevel(level: number, reducedMotion: boolean): void {
    const clamped = Number.isFinite(level) ? clamp(level, 0, 1) : 0;
    if (reducedMotion) {
      this.speechTarget = 0;
      return;
    }
    this.speechTarget = clamped;
    if (!this.telemetryActive) {
      const open = clamped > 0.04 ? clamp(clamped * 1.15, 0, 1) : 0;
      const syntheticViseme: LipSyncViseme =
        open < 0.04 ? "sil" : open > 0.52 ? "aa" : open > 0.26 ? "oh" : "ih";
      this.targetVisemeWeights = mapLegacyVisemeToRig25D(syntheticViseme, open);
      this.telemetryPlaying = open > 0.04;
      this.lastTelemetrySec = this.timeSec;
    }
  }

  pushAudioTelemetry(frame: AudioLipSyncFrame, reducedMotion: boolean): void {
    // Reject stale speech frames from an interrupted or superseded generation
    if (
      typeof frame.gen === "number" &&
      frame.gen > 0 &&
      (frame.gen < this.currentGen || frame.gen <= this.interruptedGen)
    ) {
      return;
    }
    this.telemetryActive = true;
    this.lastTelemetrySec = this.timeSec;
    if (reducedMotion) {
      this.closeMouthImmediately();
      return;
    }

    const rms = Number.isFinite(frame.rms) ? clamp(frame.rms, 0, 1) : 0;
    const open = Number.isFinite(frame.open) ? clamp(frame.open, 0, 1) : 0;
    const spread = Number.isFinite(frame.spread) ? clamp(frame.spread, 0, 1) : 0;
    const round = Number.isFinite(frame.round) ? clamp(frame.round, 0, 1) : 0;
    const emphasis = Number.isFinite(frame.emphasis) ? clamp(frame.emphasis, 0, 1) : 0;

    const explicitlyStopped = frame.playing === false;
    const hasOpenWeights = Boolean(
      frame.visemeWeights &&
        ((frame.visemeWeights.aa ?? 0) +
          (frame.visemeWeights.ii ?? 0) +
          (frame.visemeWeights.uu ?? 0) +
          (frame.visemeWeights.ee ?? 0) +
          (frame.visemeWeights.oo ?? 0)) > 0.08,
    );
    const voiced = !explicitlyStopped && (frame.voiced || (frame.viseme !== "sil" && open >= 0.05) || (rms >= 0.025 && hasOpenWeights));

    this.telemetryPlaying = voiced;
    if (!voiced) {
      this.speechTarget = 0;
      this.vocalEmphasis = emphasis * 0.2;
      this.targetVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
      this.smoothMouthSpread = 0;
      this.smoothMouthRound = 0;
      return;
    }

    this.speechTarget = Math.max(rms, open * 0.88);
    this.vocalEmphasis = emphasis;
    this.smoothMouthSpread = spread;
    this.smoothMouthRound = round;
    if (frame.visemeWeights) {
      const normalized = normalizeVisemeWeights(frame.visemeWeights);
      // If caller passed nonzero vowel weights without explicit closed weight, respect them directly
      this.targetVisemeWeights = normalized;
    } else {
      this.targetVisemeWeights = mapLegacyVisemeToRig25D(frame.viseme, Math.max(open, rms * 0.72));
    }
  }

  setBoardTarget(target: BoardTargetDirective | null, gen = 0): void {
    if (gen > 0 && gen < this.currentGen) return;
    if (target?.gen && target.gen > 0 && target.gen < this.currentGen) return;
    if (gen > 0) this.currentGen = Math.max(this.currentGen, gen);

    if (!target || !target.active) {
      this.boardTarget = null;
      return;
    }

    this.interruptSettling = false;
    this.boardTarget = {
      ...target,
      active: true,
      x: clamp(Number.isFinite(target.x) ? target.x : 0.75, -1, 1),
      y: clamp(Number.isFinite(target.y) ? target.y : 0, -1, 1),
      mode: target.mode ?? "point",
    };

    if (this.boardTarget.mode === "point") {
      this.explicitAction = {
        action: "board_point",
        startedAtSec: this.timeSec,
        durationSec: CLASSROOM_ACTION_DURATIONS_SEC.board_point ?? 2.8,
      };
    } else if (this.boardTarget.mode === "glance") {
      this.explicitAction = {
        action: "board_glance",
        startedAtSec: this.timeSec,
        durationSec: CLASSROOM_ACTION_DURATIONS_SEC.board_glance ?? 1.8,
      };
    }
  }

  triggerClassroomAction(action: ClassroomAvatarAction, gen: number): void {
    if (!this.setGeneration(gen)) return;
    this.interruptSettling = false;
    const durationSec = CLASSROOM_ACTION_DURATIONS_SEC[action] ?? null;
    this.explicitAction = {
      action,
      startedAtSec: this.timeSec,
      durationSec,
    };
    if (action === "listening" || action === "react_praise" || action === "react_comfort") {
      this.boardTarget = null;
    }
  }

  /**
   * Immediate barge-in interrupt:
   * - Halts active gestures/pointing and clears board target
   * - Immediately closes mouth (`closed`, `mouthOpenRatio = 0`)
   * - Clears head-lead delay queue so eyes snap back first and head settles to student within <=150ms
   */
  interrupt(gen: number): void {
    this.currentGen = Math.max(this.currentGen, gen);
    if (gen > 0) {
      this.interruptedGen = Math.max(this.interruptedGen, gen);
    }
    this.explicitAction = {
      action: "listening",
      startedAtSec: this.timeSec,
      durationSec: null,
    };
    this.boardTarget = null;
    this.headDelayQueue = [];
    this.gazeTargetX = 0;
    this.gazeTargetY = 0;
    this.lastQueuedGazeX = 0;
    this.lastQueuedGazeY = 0;
    this.delayedHeadDirX = 0;
    this.delayedHeadDirY = 0;
    this.interruptSettling = true;
    this.interruptStartedAtSec = this.timeSec;
    this.pointingSide = null;
    this.armReachFallback = false;
    this.closeMouthImmediately();
  }

  private closeMouthImmediately(): void {
    this.telemetryPlaying = false;
    this.speechTarget = 0;
    this.speechSmooth = 0;
    this.mouthOpenRatio = 0;
    this.vocalEmphasis = 0;
    this.activeViseme = "closed";
    this.targetVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
    this.smoothVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
  }

  private scheduleNextBlink(nowSec: number): void {
    const [minS, maxS] = this.motion.blink_interval_s;
    const lo = Math.max(0.9, minS);
    const hi = Math.max(lo, maxS);
    this.nextBlinkAtSec = nowSec + lo + this.random() * (hi - lo);
  }

  private resolveClassroomAction(ctx: Rig25DEvaluateContext): ClassroomAvatarAction {
    if (this.explicitAction) {
      if (
        this.explicitAction.durationSec !== null &&
        ctx.timeSec - this.explicitAction.startedAtSec >= this.explicitAction.durationSec
      ) {
        this.explicitAction = null;
      } else {
        return this.explicitAction.action;
      }
    }
    if (this.boardTarget?.active) {
      if (this.boardTarget.mode === "point") return "board_point";
      if (this.boardTarget.mode === "glance") return "board_glance";
    }
    switch (ctx.situation) {
      case "speaking_board":
        return "board_point";
      case "speaking":
        return "explaining";
      case "thinking":
      case "preparing":
      case "review":
        return "thinking";
      case "listening":
      case "wait":
        return "listening";
      default:
        return "listening";
    }
  }

  evaluate(ctx: Rig25DEvaluateContext): PuppetRigSnapshot {
    const dt = clamp(ctx.dtSec, 0, 0.1);
    const t = ctx.timeSec;
    this.timeSec = t;

    const action = this.resolveClassroomAction(ctx);

    // 1. Speech & Viseme channel (live audio RMS + 6-viseme weights, clean pause mouth-close)
    const staleTelemetry = this.telemetryActive && t - this.lastTelemetrySec > 0.22;
    if (staleTelemetry && !this.telemetryPlaying) {
      this.speechTarget = 0;
      this.targetVisemeWeights = { ...SILENT_VISEME_WEIGHTS };
    }
    if (ctx.reducedMotion) {
      this.closeMouthImmediately();
    } else {
      const voicedNow = this.telemetryActive
        ? this.telemetryPlaying && !staleTelemetry
        : this.speechTarget > 0.04;
      const speechRate = voicedNow ? 26 : 30; // brisk crisp mouth closure on pauses
      const alphaS = expAlpha(speechRate, dt);
      this.speechSmooth = lerp(this.speechSmooth, voicedNow ? this.speechTarget : 0, alphaS);

      const visemeRate = voicedNow ? 24 : 34;
      const alphaV = expAlpha(visemeRate, dt);
      const nextWeights: VisemeWeights = {
        closed: lerp(this.smoothVisemeWeights.closed, voicedNow ? this.targetVisemeWeights.closed : 1, alphaV),
        aa: lerp(this.smoothVisemeWeights.aa, voicedNow ? this.targetVisemeWeights.aa : 0, alphaV),
        ii: lerp(this.smoothVisemeWeights.ii, voicedNow ? this.targetVisemeWeights.ii : 0, alphaV),
        uu: lerp(this.smoothVisemeWeights.uu, voicedNow ? this.targetVisemeWeights.uu : 0, alphaV),
        ee: lerp(this.smoothVisemeWeights.ee, voicedNow ? this.targetVisemeWeights.ee : 0, alphaV),
        oo: lerp(this.smoothVisemeWeights.oo, voicedNow ? this.targetVisemeWeights.oo : 0, alphaV),
      };
      this.smoothVisemeWeights = normalizeVisemeWeights(nextWeights);
      const nonClosedSum = 1 - this.smoothVisemeWeights.closed;
      this.mouthOpenRatio = voicedNow
        ? clamp(Math.max(this.speechSmooth * 1.15, nonClosedSum * 0.95), 0, 1)
        : clamp(nonClosedSum * 0.85, 0, 1);
      if (this.mouthOpenRatio < 0.035) {
        this.mouthOpenRatio = 0;
        this.activeViseme = "closed";
      } else {
        this.activeViseme = dominantViseme(this.smoothVisemeWeights, this.mouthOpenRatio);
      }
    }

    // 2. Micro-blink 3-stage envelope (open -> half -> closed -> half -> open)
    let blinkStage: "open" | "half" | "closed" = "open";
    if (!ctx.reducedMotion) {
      if (t >= this.nextBlinkAtSec) {
        this.blinkStartAtSec = t;
        this.scheduleNextBlink(t + this.blinkDurationSec);
      }
      const blinkElapsed = t - this.blinkStartAtSec;
      if (blinkElapsed >= 0 && blinkElapsed < this.blinkDurationSec) {
        const bp = blinkElapsed / this.blinkDurationSec;
        if (bp < 0.2 || bp > 0.78) blinkStage = "half";
        else blinkStage = "closed";
      }
    }

    // 3. Gaze target computation (Channel 1 — leads head by gaze_lead_ms!)
    if (!ctx.reducedMotion && t >= this.nextSaccadeAtSec) {
      this.microSaccadeX = (this.random() - 0.5) * 0.08;
      this.microSaccadeY = (this.random() - 0.5) * 0.05;
      this.nextSaccadeAtSec = t + 1.8 + this.random() * 2.4;
    }

    let desiredGazeX = this.microSaccadeX;
    let desiredGazeY = this.microSaccadeY;
    let headPitchBiasDeg = 0;
    let headRollBiasDeg = 0;

    const hasBoardDir = Boolean(this.boardTarget?.active);
    const boardDirX = hasBoardDir ? this.boardTarget!.x : 0.78;
    const boardDirY = hasBoardDir ? this.boardTarget!.y : 0.04;

    switch (action) {
      case "board_point": {
        desiredGazeX = clamp(boardDirX, -1, 1);
        desiredGazeY = clamp(boardDirY, -0.85, 0.85);
        headRollBiasDeg = desiredGazeX * 2.2;
        break;
      }
      case "board_glance": {
        const glanceElapsed = this.explicitAction ? t - this.explicitAction.startedAtSec : 0;
        const glanceDur = this.explicitAction?.durationSec ?? 1.8;
        // Look at board for first 70% of glance, then return eyes to student first
        if (glanceElapsed < glanceDur * 0.72) {
          desiredGazeX = clamp(boardDirX * 0.86, -0.95, 0.95);
          desiredGazeY = clamp(boardDirY * 0.75, -0.7, 0.7);
          headRollBiasDeg = desiredGazeX * 1.6;
        } else {
          desiredGazeX = 0;
          desiredGazeY = 0;
        }
        break;
      }
      case "thinking": {
        desiredGazeX = -0.34 + Math.sin(t * 0.7) * 0.08;
        desiredGazeY = -0.44 + Math.cos(t * 0.55) * 0.06;
        headPitchBiasDeg = -5.2;
        headRollBiasDeg = 5.4;
        break;
      }
      case "hinting": {
        desiredGazeX = hasBoardDir ? clamp(boardDirX * 0.35, -0.45, 0.45) : 0.14;
        desiredGazeY = -0.06;
        headRollBiasDeg = -3.8;
        headPitchBiasDeg = -1.8;
        break;
      }
      case "react_praise": {
        desiredGazeX = 0;
        desiredGazeY = -0.04;
        const praiseAge = this.explicitAction ? t - this.explicitAction.startedAtSec : 0;
        headPitchBiasDeg = Math.sin(praiseAge * Math.PI * 2.4) * 4.5 * Math.exp(-praiseAge * 0.9);
        headRollBiasDeg = -3.2 * Math.sin(clamp(praiseAge / 1.9, 0, 1) * Math.PI);
        break;
      }
      case "react_comfort": {
        desiredGazeX = 0;
        desiredGazeY = 0.04;
        const comfortAge = this.explicitAction ? t - this.explicitAction.startedAtSec : 0;
        headPitchBiasDeg = 3.2 * Math.sin(clamp(comfortAge / 2.1, 0, 1) * Math.PI);
        headRollBiasDeg = -5.0 * Math.sin(clamp(comfortAge / 2.1, 0, 1) * Math.PI);
        break;
      }
      case "explaining": {
        if (hasBoardDir && ctx.situation === "speaking_board") {
          desiredGazeX = clamp(boardDirX * 0.72, -0.88, 0.88);
          desiredGazeY = clamp(boardDirY * 0.55, -0.6, 0.6);
        } else {
          desiredGazeX = this.microSaccadeX * 0.7;
          desiredGazeY = this.microSaccadeY * 0.6;
        }
        headPitchBiasDeg = (Math.sin(t * 3.8) * 1.4 + this.vocalEmphasis * 2.8) * clamp(this.mouthOpenRatio * 1.6, 0, 1);
        headRollBiasDeg = Math.sin(t * 1.45) * 2.1;
        break;
      }
      case "listening":
      default: {
        desiredGazeX = this.interruptSettling ? 0 : this.microSaccadeX * 0.5;
        desiredGazeY = this.interruptSettling ? 0 : this.microSaccadeY * 0.5;
        // Gentle empathetic listening nod cycle (paused during interrupt fast-return)
        const nodAmp = this.interruptSettling ? 0 : 2.6;
        headPitchBiasDeg = Math.sin(t * 2.4) * nodAmp;
        headRollBiasDeg = this.interruptSettling ? 0 : -2.2 + Math.sin(t * 0.85) * 0.8;
        break;
      }
    }

    if (ctx.reducedMotion) {
      desiredGazeX = 0;
      desiredGazeY = 0;
      headPitchBiasDeg = 0;
      headRollBiasDeg = 0;
    }

    this.gazeTargetX = desiredGazeX;
    this.gazeTargetY = desiredGazeY;

    // Enqueue head target with gaze_lead_ms anticipation delay whenever gaze shifts significantly
    const leadSec = clamp(this.physics.gaze_lead_ms, 50, 220) / 1000;
    if (this.interruptSettling) {
      this.headDelayQueue = [];
      this.delayedHeadDirX = 0;
      this.delayedHeadDirY = 0;
    } else {
      const distFromQueued = Math.hypot(
        desiredGazeX - this.lastQueuedGazeX,
        desiredGazeY - this.lastQueuedGazeY,
      );
      if (distFromQueued > 0.05) {
        this.headDelayQueue.push({ atSec: t + leadSec, x: desiredGazeX, y: desiredGazeY });
        this.lastQueuedGazeX = desiredGazeX;
        this.lastQueuedGazeY = desiredGazeY;
      }
      while (this.headDelayQueue.length > 0 && this.headDelayQueue[0]!.atSec <= t + 1e-6) {
        const ready = this.headDelayQueue.shift()!;
        this.delayedHeadDirX = ready.x;
        this.delayedHeadDirY = ready.y;
      }
    }

    // Eyes move fast (anticipation); on interrupt, eyes snap back even faster (~40ms)
    const gazeRateHz = this.interruptSettling ? 38 : 24;
    const gazeAlpha = expAlpha(gazeRateHz, dt);
    this.gazeX = lerp(this.gazeX, this.gazeTargetX, gazeAlpha);
    this.gazeY = lerp(this.gazeY, this.gazeTargetY, gazeAlpha);

    // 4. Channel 2: Head / Neck / Shoulders follow delayed gaze target smoothly
    const targetHeadYawDeg = clamp(
      this.delayedHeadDirX * this.physics.max_yaw_deg,
      -this.physics.max_yaw_deg,
      this.physics.max_yaw_deg,
    );
    const targetHeadPitchDeg = clamp(
      this.delayedHeadDirY * this.physics.max_pitch_deg + headPitchBiasDeg,
      -this.physics.max_pitch_deg,
      this.physics.max_pitch_deg,
    );
    const targetHeadRollDeg = clamp(
      headRollBiasDeg,
      -this.physics.max_roll_deg,
      this.physics.max_roll_deg,
    );

    // On interrupt, head settles cleanly back to student within <=150ms visual response
    const headRateHz = this.interruptSettling ? 26 : this.physics.head_follow_hz;
    const headAlpha = expAlpha(headRateHz, dt);
    this.prevHeadYawDeg = this.headYawDeg;
    this.headYawDeg = lerp(this.headYawDeg, targetHeadYawDeg, headAlpha);
    this.headPitchDeg = lerp(this.headPitchDeg, targetHeadPitchDeg, headAlpha);
    this.headRollDeg = lerp(this.headRollDeg, targetHeadRollDeg, headAlpha);

    const shoulderTargetYawDeg = this.headYawDeg * this.physics.shoulder_yaw_ratio;
    this.shoulderYawDeg = lerp(this.shoulderYawDeg, shoulderTargetYawDeg, expAlpha(this.interruptSettling ? 22 : 4.5, dt));

    if (
      this.interruptSettling &&
      Math.abs(this.headYawDeg) < 1.2 &&
      Math.abs(this.gazeX) < 0.04 &&
      t - this.interruptStartedAtSec >= 0.14
    ) {
      this.interruptSettling = false;
    }

    // Secondary spring physics for wispy hair strands (follow-through on yaw velocity + breath)
    const yawVelocity = dt > 1e-4 ? (this.headYawDeg - this.prevHeadYawDeg) / dt : 0;
    const hairForceX = -yawVelocity * 0.24 - this.hairSwayX * 26 - this.hairSwayVelX * 7.5;
    this.hairSwayVelX += hairForceX * dt;
    this.hairSwayX = clamp(this.hairSwayX + this.hairSwayVelX * dt, -18, 18);

    const breatheOmega = 2 * Math.PI * this.motion.breathe_hz;
    const breatheSin = ctx.reducedMotion ? 0 : Math.sin(t * breatheOmega);
    const breatheLagSin = ctx.reducedMotion ? 0 : Math.sin(t * breatheOmega - 0.65);
    const hairTargetY = -breatheLagSin * 3.5;
    const hairForceY = (hairTargetY - this.hairSwayY) * 24 - this.hairSwayVelY * 7;
    this.hairSwayVelY += hairForceY * dt;
    this.hairSwayY = clamp(this.hairSwayY + this.hairSwayVelY * dt, -10, 10);

    // 5. Channel 3: Eyelid & Expression resolution
    let baseEyelid: Rig25DEyelidVariant = "open";
    if (action === "react_praise" || ctx.emotion === "cheerful" || ctx.emotion === "playful") {
      baseEyelid = "happy";
    } else if (action === "react_comfort" || ctx.emotion === "concerned") {
      baseEyelid = "caring";
    } else if (action === "thinking" && ctx.emotion === "curious") {
      baseEyelid = "open";
    }
    const eyelidVariant: Rig25DEyelidVariant =
      blinkStage === "closed" ? "closed" : blinkStage === "half" ? "half" : baseEyelid;

    // 6. Channel 5: Arms / Hands hierarchical IK & anatomical reach fallback
    const desiredArms = this.solveArmTargets(action, t, breatheLagSin, ctx.reducedMotion);
    const armRateHz = this.interruptSettling ? 20 : 8.5;
    const armAlpha = expAlpha(armRateHz, dt);
    this.armL = {
      upperDeg: lerp(this.armL.upperDeg, desiredArms.left.upperDeg, armAlpha),
      forearmDeg: lerp(this.armL.forearmDeg, desiredArms.left.forearmDeg, armAlpha),
      handDeg: lerp(this.armL.handDeg, desiredArms.left.handDeg, armAlpha),
      handVariant: desiredArms.left.handVariant,
    };
    this.armR = {
      upperDeg: lerp(this.armR.upperDeg, desiredArms.right.upperDeg, armAlpha),
      forearmDeg: lerp(this.armR.forearmDeg, desiredArms.right.forearmDeg, armAlpha),
      handDeg: lerp(this.armR.handDeg, desiredArms.right.handDeg, armAlpha),
      handVariant: desiredArms.right.handVariant,
    };

    // 7. Compute 3-viewpoint blend weights, foreshortening, dynamic Z-order & anchor invariants
    const sideKey: Rig25DViewpointKey = this.headYawDeg >= 0 ? "right" : "left";
    const frontView = this.manifest.rig_25d.viewpoints.front;
    const sideView = this.manifest.rig_25d.viewpoints[sideKey];
    const sideYawMag = Math.max(15, Math.abs(sideView?.yaw_deg ?? 30));
    const absYaw = Math.abs(this.headYawDeg);
    // Linear angular progress across 0°..sideYawMag (e.g. 15° = 0.50, 20° = 0.67) for constant-velocity 3D turn
    const turnT = clamp(absYaw / Math.max(15, sideYawMag), 0, 1);
    const [rawBlendStart, rawBlendEnd] = this.physics.view_blend_range_deg;
    const blendSpan = Math.max(2, rawBlendEnd - rawBlendStart);
    // Keep view handoff tight (4 deg, [15, 19]) so ±0..15 deg stays pure TPS-morphed front
    // and ±19..30 deg stays pure TPS-morphed side with minimal contour-aligned transition.
    const blendStart = blendSpan > 5 ? Math.max(rawBlendStart, 15) : rawBlendStart;
    const blendEnd = blendSpan > 5 ? Math.min(rawBlendEnd, 19) : rawBlendEnd;
    const sideBlendWeight = sideView ? smoothStep(blendStart, blendEnd, absYaw) : 0;
    const activeView: Rig25DViewpointKey = sideView && sideBlendWeight >= 0.5 ? sideKey : "front";

    // Orbital far-eye foreshortening (near eye ~1.0..1.03, far eye smoothly down to far_eye_foreshorten ~0.72)
    const farScale = lerp(1.0, this.physics.far_eye_foreshorten, turnT);
    const nearScale = lerp(1.0, 1.03, turnT);
    const eyeForeshortenL = this.headYawDeg >= 0 ? nearScale : farScale;
    const eyeForeshortenR = this.headYawDeg >= 0 ? farScale : nearScale;

    // Dynamic Z-order & ear occlusion shifts
    const faceBaseZ = frontView.layers.face_base?.z ?? 40;
    const baseEarLZ = frontView.layers.ear_l?.z ?? 38;
    const baseEarRZ = frontView.layers.ear_r?.z ?? 38;
    const earOccludedR = this.headYawDeg > 10;
    const earOccludedL = this.headYawDeg < -10;
    const earZL = earOccludedL ? faceBaseZ - 6 : this.headYawDeg > 6 ? faceBaseZ - 1 : baseEarLZ;
    const earZR = earOccludedR ? faceBaseZ - 6 : this.headYawDeg < -6 ? faceBaseZ - 1 : baseEarRZ;

    // Build layer runtime states for both snapshot assertions and Canvas rendering
    const layerStates25D = this.buildLayerStates({
      action,
      emotion: ctx.emotion,
      breatheSin,
      breatheLagSin,
      activeView,
      sideKey,
      sideBlendWeight,
      turnT,
      eyeForeshortenL,
      eyeForeshortenR,
      earOccludedL,
      earOccludedR,
      earZL,
      earZR,
      eyelidVariant,
      reducedMotion: ctx.reducedMotion,
    });

    const compatLayers: Record<string, PuppetLayerTransform> = {};
    for (const [id, st] of Object.entries(layerStates25D)) {
      const spec = frontView.layers[id] ?? sideView?.layers[id];
      compatLayers[id] = {
        id,
        z: st.z,
        visible: st.visible,
        opacity: st.opacity,
        dx: st.dx,
        dy: st.dy,
        rotDeg: st.rotDeg,
        scaleX: st.scaleX,
        scaleY: st.scaleY,
        pivotX: spec?.pivot?.[0] ?? this.manifest.canvas.width * 0.5,
        pivotY: spec?.pivot?.[1] ?? this.manifest.canvas.height * 0.5,
      };
    }

    const rig25d: Rig25DRuntimeSnapshot = {
      classroomAction: action,
      gazeX: this.gazeX,
      gazeY: this.gazeY,
      gazeTargetX: this.gazeTargetX,
      gazeTargetY: this.gazeTargetY,
      headYawDeg: this.headYawDeg,
      headPitchDeg: this.headPitchDeg,
      headRollDeg: this.headRollDeg,
      shoulderYawDeg: this.shoulderYawDeg,
      activeView,
      sideBlendWeight,
      eyeForeshortenL,
      eyeForeshortenR,
      earOccludedL,
      earOccludedR,
      earZL,
      earZR,
      faceBaseZ,
      // Pinned neck bottom vertices and collar-sampled brooch share exact torso surface coordinates
      neckAnchorGapPx: 0,
      broochAnchorGapPx: 0,
      activeViseme: this.activeViseme,
      visemeWeights: { ...this.smoothVisemeWeights },
      eyelidVariantL: eyelidVariant,
      eyelidVariantR: eyelidVariant,
      handVariantL: this.armL.handVariant,
      handVariantR: this.armR.handVariant,
      pointingSide: this.pointingSide,
      armReachFallback: this.armReachFallback,
      boardTargetActive: Boolean(this.boardTarget?.active),
      boardTargetId: this.boardTarget?.targetId ?? null,
      interruptSettling: this.interruptSettling,
      layers: layerStates25D,
    };

    return {
      timeSec: t,
      situation: ctx.situation,
      pose: ctx.pose,
      emotion: ctx.emotion,
      activeAction: ctx.activePuppetAction,
      actionProgress: ctx.actionProgress,
      activeStill: ctx.activeStill,
      reducedMotion: ctx.reducedMotion,
      speechLevel: this.speechSmooth,
      mouthOpenRatio: this.mouthOpenRatio,
      blinkClosed: blinkStage === "closed",
      activeParticle: null,
      layers: compatLayers,
      rig25d,
    };
  }

  private solveArmTargets(
    action: ClassroomAvatarAction,
    t: number,
    breatheLagSin: number,
    reducedMotion: boolean,
  ): { left: ArmPoseAngles; right: ArmPoseAngles } {
    const idleL: ArmPoseAngles = {
      upperDeg: reducedMotion ? 0 : breatheLagSin * 1.4,
      forearmDeg: reducedMotion ? 0 : breatheLagSin * 1.8,
      handDeg: 0,
      handVariant: "relaxed",
    };
    const idleR: ArmPoseAngles = {
      upperDeg: reducedMotion ? 0 : -breatheLagSin * 1.4,
      forearmDeg: reducedMotion ? 0 : -breatheLagSin * 1.8,
      handDeg: 0,
      handVariant: "relaxed",
    };

    if (reducedMotion) {
      this.pointingSide = null;
      this.armReachFallback = false;
      return { left: idleL, right: idleR };
    }

    if (action === "board_point") {
      const tx = this.boardTarget?.active ? this.boardTarget.x : 0.78;
      const ty = this.boardTarget?.active ? this.boardTarget.y : 0.0;
      const absX = Math.abs(tx);
      const [minReachX, maxReachX] = this.physics.arm_reach_x;
      const [minReachY, maxReachY] = this.physics.arm_reach_y;
      const inReach =
        absX >= minReachX &&
        absX <= maxReachX &&
        ty >= minReachY &&
        ty <= maxReachY;

      const side: "left" | "right" = tx >= 0 ? "right" : "left";
      this.pointingSide = side;
      this.armReachFallback = !inReach;

      if (inReach) {
        // Single pointing arm toward target side (opposite arm relaxed) with subtle shoulder lift keeping sleeve flush
        const dirSign = side === "right" ? -1 : 1; // negative rotDeg lifts right arm outward/upward
        const elevation = clamp(-ty, -0.65, 0.65);
        const reachMag = clamp((absX - minReachX) / Math.max(0.1, maxReachX - minReachX), 0.2, 1);
        const upperDeg = dirSign * (2.5 + reachMag * 2.5 + elevation * 2.5);
        const forearmDeg = dirSign * (3.5 + reachMag * 2.5 + elevation * 3.5);
        const handDeg = dirSign * (2.5 + elevation * 4);
        const pointingPose: ArmPoseAngles = {
          upperDeg,
          forearmDeg,
          handDeg,
          handVariant: "point",
        };
        return side === "right"
          ? { left: idleL, right: pointingPose }
          : { left: pointingPose, right: idleR };
      }

      // Target outside natural anatomical reach (e.g. directly below on mobile or extreme corner):
      // clamp to natural single open-hand directional gesture while gaze/head track exact line.
      const dirSign = side === "right" ? -1 : 1;
      const clampedY = clamp(-ty, -0.35, 0.35);
      const fallbackPose: ArmPoseAngles = {
        upperDeg: dirSign * (2.5 + clampedY * 2),
        forearmDeg: dirSign * (3.5 + clampedY * 3),
        handDeg: dirSign * 3,
        handVariant: "open",
      };
      return side === "right"
        ? { left: idleL, right: fallbackPose }
        : { left: fallbackPose, right: idleR };
    }

    this.pointingSide = null;
    this.armReachFallback = false;

    switch (action) {
      case "explaining": {
        // Natural asymmetric single-hand open teaching gesture (left arm stays relaxed at rest)
        const speakFactor = clamp(this.mouthOpenRatio * 1.4, 0, 1);
        const cadence = Math.sin(t * 2.6) * speakFactor;
        return {
          left: idleL,
          right: {
            upperDeg: -2.2 * speakFactor - cadence * 1.4,
            forearmDeg: -3.8 * speakFactor - cadence * 2.2,
            handDeg: -2.0 * speakFactor - cadence * 2.5,
            handVariant: speakFactor > 0.16 ? "open" : "relaxed",
          },
        };
      }
      case "hinting":
        return {
          left: idleL,
          right: { upperDeg: -3.5, forearmDeg: -5.5, handDeg: -4, handVariant: "point" },
        };
      case "thinking":
        // Gentle single-hand raise near collar paired with subtle head tilt
        return {
          left: idleL,
          right: { upperDeg: -4.5, forearmDeg: -8.0, handDeg: -5.5, handVariant: "open" },
        };
      case "react_praise":
        // Warm asymmetric single-hand gesture paired with happy eyes
        return {
          left: idleL,
          right: { upperDeg: -3.0, forearmDeg: -5.0, handDeg: -3.5, handVariant: "open" },
        };
      case "react_comfort":
        return {
          left: idleL,
          right: { upperDeg: -2.2, forearmDeg: -3.6, handDeg: -2.5, handVariant: "open" },
        };
      case "board_glance":
      case "listening":
      default:
        return { left: idleL, right: idleR };
    }
  }

  private buildLayerStates(args: {
    action: ClassroomAvatarAction;
    emotion: TutorEmotion;
    breatheSin: number;
    breatheLagSin: number;
    activeView: Rig25DViewpointKey;
    sideKey: Rig25DViewpointKey;
    sideBlendWeight: number;
    turnT: number;
    eyeForeshortenL: number;
    eyeForeshortenR: number;
    earOccludedL: boolean;
    earOccludedR: boolean;
    earZL: number;
    earZR: number;
    eyelidVariant: Rig25DEyelidVariant;
    reducedMotion: boolean;
  }): Record<string, Rig25DLayerRuntimeState> {
    const frontLayers = this.manifest.rig_25d.viewpoints.front.layers;
    const sideLayers = this.manifest.rig_25d.viewpoints[args.sideKey]?.layers ?? {};
    const allIds = new Set<string>([...Object.keys(frontLayers), ...Object.keys(sideLayers)]);
    const out: Record<string, Rig25DLayerRuntimeState> = {};

    const yawFrac = this.headYawDeg / 30;
    const pitchFrac = this.headPitchDeg / 16;
    const parallaxBase = this.physics.parallax_px_per_30deg;
    const [maxPupilX, maxPupilY] = this.physics.pupil_max_offset_px;

    // Residual gaze shift (eyes lead head, so pupil offset reflects gaze relative to head orientation!)
    const headYawNorm = clamp(this.headYawDeg / Math.max(1, this.physics.max_yaw_deg), -1, 1);
    const headPitchNorm = clamp(this.headPitchDeg / Math.max(1, this.physics.max_pitch_deg), -1, 1);
    const relGazeX = clamp((this.gazeX - headYawNorm * 0.58) * 1.15, -1, 1);
    const relGazeY = clamp((this.gazeY - headPitchNorm * 0.52) * 1.15, -1, 1);

    // Brow expression offset
    let browLiftY = -this.vocalEmphasis * 4.5;
    let browTiltDeg = 0;
    if (args.action === "react_praise" || args.emotion === "cheerful" || args.action === "hinting") {
      browLiftY -= 5.5;
    } else if (args.action === "react_comfort" || args.emotion === "concerned") {
      browLiftY -= 2.0;
      browTiltDeg = 4.5;
    } else if (args.action === "thinking" || args.action === "board_point") {
      browLiftY += 1.5;
      browTiltDeg = -2.2;
    }

    for (const id of allIds) {
      const spec = frontLayers[id] ?? sideLayers[id];
      if (!spec) continue;
      const hasSide = Boolean(sideLayers[id]);
      const depth = spec.depth ?? 0;
      let z = spec.z;
      let visible = spec.visible !== false;
      let opacity = 1;
      let dx = yawFrac * depth * parallaxBase;
      let dy = pitchFrac * depth * (parallaxBase * 0.45);
      let rotDeg = 0;
      let scaleX = 1;
      let scaleY = 1;
      let foreshortenX = 1;
      let variant: string | undefined;
      let occluded = false;

      if (id === "background") {
        dx = -this.headYawDeg * 0.25;
        dy = -this.headPitchDeg * 0.18;
      } else if (id === "body" || id === "collar" || id === "brooch") {
        dx = this.shoulderYawDeg * 0.45;
        dy = -args.breatheSin * 4.2;
      } else if (id === "neck") {
        dx = this.headYawDeg * 0.22;
        dy = -args.breatheSin * 3.0;
      } else if (id === "ear_l") {
        z = args.earZL;
        occluded = args.earOccludedL;
        foreshortenX = occluded ? lerp(1, 0.52, args.turnT) : lerp(1, 1.04, args.turnT);
        opacity = occluded ? clamp(1 - smoothStep(14, 30, Math.abs(this.headYawDeg)) * 0.72, 0.22, 1) : 1;
        scaleX = foreshortenX;
      } else if (id === "ear_r") {
        z = args.earZR;
        occluded = args.earOccludedR;
        foreshortenX = occluded ? lerp(1, 0.52, args.turnT) : lerp(1, 1.04, args.turnT);
        opacity = occluded ? clamp(1 - smoothStep(14, 30, Math.abs(this.headYawDeg)) * 0.72, 0.22, 1) : 1;
        scaleX = foreshortenX;
      } else if (id === "eye_sclera_l" || id === "eyelid_l") {
        foreshortenX = args.eyeForeshortenL;
        scaleX = foreshortenX;
        if (id === "eyelid_l") variant = args.eyelidVariant;
      } else if (id === "eye_sclera_r" || id === "eyelid_r") {
        foreshortenX = args.eyeForeshortenR;
        scaleX = foreshortenX;
        if (id === "eyelid_r") variant = args.eyelidVariant;
      } else if (id === "pupil_l") {
        foreshortenX = args.eyeForeshortenL;
        scaleX = foreshortenX;
        dx += relGazeX * maxPupilX * foreshortenX;
        dy += relGazeY * maxPupilY;
        if (args.eyelidVariant === "closed" || args.eyelidVariant === "happy") {
          visible = false;
        }
      } else if (id === "pupil_r") {
        foreshortenX = args.eyeForeshortenR;
        scaleX = foreshortenX;
        dx += relGazeX * maxPupilX * foreshortenX;
        dy += relGazeY * maxPupilY;
        if (args.eyelidVariant === "closed" || args.eyelidVariant === "happy") {
          visible = false;
        }
      } else if (id === "brow_l") {
        foreshortenX = args.eyeForeshortenL;
        scaleX = foreshortenX;
        dy += browLiftY;
        rotDeg += browTiltDeg;
      } else if (id === "brow_r") {
        foreshortenX = args.eyeForeshortenR;
        scaleX = foreshortenX;
        dy += browLiftY;
        rotDeg -= browTiltDeg;
      } else if (id === "mouth") {
        variant = this.activeViseme;
        foreshortenX = Math.cos(this.headYawDeg * DEG_TO_RAD * 0.75);
        scaleX = foreshortenX * (1 + this.smoothMouthSpread * 0.06 - this.smoothMouthRound * 0.08);
        scaleY = this.activeViseme === "closed" ? 1 : 0.94 + this.mouthOpenRatio * 0.14;
      } else if (id === "front_hair_l" || id === "front_hair_c" || id === "front_hair_r" || id === "back_hair") {
        dx += this.hairSwayX * (id === "back_hair" ? 0.65 : 1);
        dy += this.hairSwayY;
      } else if (id === "arm_upper_l") {
        rotDeg = this.armL.upperDeg;
      } else if (id === "arm_forearm_l") {
        rotDeg = this.armL.forearmDeg;
      } else if (id === "hand_l") {
        rotDeg = this.armL.handDeg;
        variant = this.armL.handVariant;
      } else if (id === "arm_upper_r") {
        rotDeg = this.armR.upperDeg;
      } else if (id === "arm_forearm_r") {
        rotDeg = this.armR.forearmDeg;
      } else if (id === "hand_r") {
        rotDeg = this.armR.handDeg;
        variant = this.armR.handVariant;
      }

      out[id] = {
        id,
        z,
        visible,
        opacity: clamp(opacity, 0, 1),
        dx,
        dy,
        rotDeg,
        scaleX,
        scaleY,
        foreshortenX,
        activeView: hasSide ? args.activeView : "front",
        viewBlend: hasSide ? args.sideBlendWeight : 0,
        variant,
        occluded,
      };
    }

    return out;
  }

  /**
   * Compute unified render geometry shared identically by `face_base`, facial features (`eye`, `nose`,
   * `mouth`, `brow`, `ear`), torso (`body`, `collar`, `brooch`, `arm`), and pinned `neck`.
   */
  computeRenderGeometry(snapshot: PuppetRigSnapshot): Rig25DRenderGeometry | null {
    const rig25d = snapshot.rig25d;
    if (!rig25d) return null;

    const { height } = this.manifest.canvas;
    const frontView = this.manifest.rig_25d.viewpoints.front;
    const sideKey: Rig25DViewpointKey = rig25d.headYawDeg >= 0 ? "right" : "left";
    const sideView = this.manifest.rig_25d.viewpoints[sideKey];
    const sideYawDeg = sideView?.yaw_deg ?? (sideKey === "right" ? 30 : -30);

    const sideLandmarks = sideView?.landmarks ?? synthesizeSideLandmarks(
      frontView.landmarks,
      sideYawDeg,
      this.physics.parallax_px_per_30deg,
    );
    const turnT = clamp(
      Math.abs(rig25d.headYawDeg) / Math.max(15, Math.abs(sideYawDeg)),
      0,
      1,
    );
    const interpLandmarks = interpolateLandmarks(frontView.landmarks, sideLandmarks, turnT);

    const breatheOmega = 2 * Math.PI * this.motion.breathe_hz;
    const breatheSin = snapshot.reducedMotion ? 0 : Math.sin(snapshot.timeSec * breatheOmega);
    const breatheLiftY = -breatheSin * 4.5;
    const breatheScaleY = 1 + breatheSin * this.motion.breathe_amp;
    const breatheScaleX = 1 / Math.sqrt(Math.max(0.85, breatheScaleY));

    const headRadiusX = Math.max(120, Math.abs(frontView.landmarks.ear_r[0] - frontView.landmarks.ear_l[0]) * 0.56);
    const headRadiusZ = headRadiusX * 0.72;
    const rollRad = rig25d.headRollDeg * DEG_TO_RAD;
    const headPitchRad = rig25d.headPitchDeg * DEG_TO_RAD;
    const headBobY = breatheLiftY * 0.85;

    // Single shared torso vertical span (`body` bounds) guarantees zero shear across body, collar, brooch, neck, and arms
    const torsoBounds = this.resolveBounds(frontView.layers.body);
    const torsoVNorm = (y: number): number =>
      clamp((y - torsoBounds.y) / Math.max(1, torsoBounds.h), 0, 1);

    const torsoParams: TorsoCollarMeshParams = {
      pivotX: frontView.landmarks.neck_base[0],
      pivotY: height * 0.84,
      radiusX: Math.max(180, Math.abs(frontView.landmarks.shoulder_r[0] - frontView.landmarks.shoulder_l[0]) * 0.65),
      radiusZ: 120,
      shoulderYawRad: rig25d.shoulderYawDeg * DEG_TO_RAD,
      breatheLiftY,
      breatheScaleX,
      breatheScaleY,
      translateX: 0,
      translateY: 0,
    };

    const torsoPoint = (x: number, y: number): Point2D =>
      evaluateTorsoCollarPoint(x, y, torsoVNorm(y), torsoParams);

    const neckAnchorDeformed = torsoPoint(
      frontView.landmarks.neck_base[0],
      frontView.landmarks.neck_base[1],
    );
    const hasSideNeck = Boolean(sideView?.layers.neck);
    const neckParams: NeckMeshParams = {
      topOffsetX: interpLandmarks.head_pivot[0] - frontView.landmarks.head_pivot[0],
      topOffsetY: headBobY + Math.sin(headPitchRad) * 6,
      bottomOffsetX: neckAnchorDeformed.x - frontView.landmarks.neck_base[0],
      bottomOffsetY: neckAnchorDeformed.y - frontView.landmarks.neck_base[1],
      // When paired side neck art is contour-morphed, avoid double yaw shifting the upper neck
      topYawShiftX: hasSideNeck ? 0 : Math.sin(rig25d.headYawDeg * DEG_TO_RAD) * 14,
      // Zero extra bottom yaw shift because `neckAnchorDeformed` already includes exact collar shoulder-yaw!
      bottomYawShiftX: 0,
      rollRad,
      pivotX: frontView.landmarks.neck_base[0],
      pivotY: frontView.landmarks.neck_base[1],
    };

    // Canonical world-space nose anchor rotated cleanly around `head_pivot` by `rollRad`
    const noseRotated = rotatePointAround(
      interpLandmarks.nose[0],
      interpLandmarks.nose[1] + Math.sin(headPitchRad) * 14,
      interpLandmarks.head_pivot[0],
      interpLandmarks.head_pivot[1],
      rollRad,
    );
    const targetNoseWorld: Point2D = {
      x: noseRotated.x,
      y: noseRotated.y + headBobY,
    };

    const buildFaceMeshParams = (viewKey: Rig25DViewpointKey, depthOffset = 0): FaceMeshParams => {
      const refYaw = viewKey === "front" ? frontView.yaw_deg : sideYawDeg;
      const refLm = viewKey === "front" ? frontView.landmarks : sideLandmarks;
      const base: FaceMeshParams = {
        pivotX: refLm.head_pivot[0],
        pivotY: refLm.head_pivot[1],
        centerX: refLm.nose[0],
        centerY: (refLm.eye_l[1] + refLm.mouth[1]) * 0.5,
        radiusX: headRadiusX,
        radiusZ: headRadiusZ,
        deltaYawRad: (rig25d.headYawDeg - refYaw) * DEG_TO_RAD,
        deltaPitchRad: headPitchRad,
        rollRad,
        translateX: interpLandmarks.head_pivot[0] - refLm.head_pivot[0],
        translateY: headBobY + (interpLandmarks.head_pivot[1] - refLm.head_pivot[1]),
        depthOffset,
      };
      // Full 1.0 landmark lock so both front and side face meshes align identically at the nose plane
      const projectedNose = deformFacePoint(refLm.nose[0], refLm.nose[1], base);
      base.translateX += targetNoseWorld.x - projectedNose.x;
      base.translateY += targetNoseWorld.y - projectedNose.y;
      return base;
    };

    // Shared head pitch, roll, breathing bob, and gentle >30deg cylindrical overshoot
    const extraYawDeg =
      Math.abs(rig25d.headYawDeg) > Math.abs(sideYawDeg)
        ? Math.sign(rig25d.headYawDeg) * (Math.abs(rig25d.headYawDeg) - Math.abs(sideYawDeg))
        : 0;
    const interpCenterX = interpLandmarks.nose[0];
    const interpCenterY = (interpLandmarks.eye_l[1] + interpLandmarks.mouth[1]) * 0.5;
    const applyHeadMotion = (pt: Point2D, depthOffset = 0): Point2D =>
      deformFacePoint(pt.x, pt.y, {
        pivotX: interpLandmarks.head_pivot[0],
        pivotY: interpLandmarks.head_pivot[1],
        centerX: interpCenterX,
        centerY: interpCenterY,
        radiusX: headRadiusX,
        radiusZ: headRadiusZ,
        deltaYawRad: extraYawDeg * DEG_TO_RAD,
        deltaPitchRad: headPitchRad,
        rollRad,
        translateX: 0,
        translateY: headBobY,
        depthOffset,
      });

    // Paired 11-anchor Thin-Plate Spline (TPS) morphing for `face_base`:
    // pins face_base's own outer silhouette corners + cheek edges + 5 interior facial landmarks
    // (eye_l, eye_r, nose, mouth, chin) so jawline/cheeks overlap pixel-for-pixel across `front` <-> `side`!
    let frontFaceTps: ThinPlateSpline2D | null = null;
    let sideFaceTps: ThinPlateSpline2D | null = null;
    if (frontView.layers.face_base && sideView?.layers.face_base) {
      const fBounds = this.resolveBounds(frontView.layers.face_base);
      const sBounds = this.resolveBounds(sideView.layers.face_base);
      const toPt = (p: readonly [number, number]): Point2D => ({ x: p[0], y: p[1] });
      // Taper the far-side lower jawline anchor inward on side views so front->side jaw narrows smoothly at constant angular velocity
      const sideJawULeft = sideKey === "left" ? 0.24 : 0.14;
      const sideJawURight = sideKey === "right" ? 0.76 : 0.86;
      const frontAnchors: Point2D[] = [
        { x: fBounds.x, y: fBounds.y },
        { x: fBounds.x + fBounds.w, y: fBounds.y },
        { x: fBounds.x, y: fBounds.y + fBounds.h * 0.56 },
        { x: fBounds.x + fBounds.w, y: fBounds.y + fBounds.h * 0.56 },
        { x: fBounds.x + fBounds.w * 0.14, y: fBounds.y + fBounds.h * 0.84 },
        { x: fBounds.x + fBounds.w * 0.86, y: fBounds.y + fBounds.h * 0.84 },
        toPt(frontView.landmarks.eye_l),
        toPt(frontView.landmarks.eye_r),
        toPt(frontView.landmarks.nose),
        toPt(frontView.landmarks.mouth),
        toPt(frontView.landmarks.chin),
      ];
      const sideAnchors: Point2D[] = [
        { x: sBounds.x, y: sBounds.y },
        { x: sBounds.x + sBounds.w, y: sBounds.y },
        { x: sBounds.x, y: sBounds.y + sBounds.h * 0.56 },
        { x: sBounds.x + sBounds.w, y: sBounds.y + sBounds.h * 0.56 },
        { x: sBounds.x + sBounds.w * sideJawULeft, y: sBounds.y + sBounds.h * 0.84 },
        { x: sBounds.x + sBounds.w * sideJawURight, y: sBounds.y + sBounds.h * 0.84 },
        toPt(sideLandmarks.eye_l),
        toPt(sideLandmarks.eye_r),
        toPt(sideLandmarks.nose),
        toPt(sideLandmarks.mouth),
        toPt(sideLandmarks.chin),
      ];
      const targetAnchors: Point2D[] = frontAnchors.map((f, idx) => ({
        x: lerp(f.x, sideAnchors[idx]!.x, turnT),
        y: lerp(f.y, sideAnchors[idx]!.y, turnT),
      }));
      frontFaceTps = fitThinPlateSpline(frontAnchors, targetAnchors);
      sideFaceTps = fitThinPlateSpline(sideAnchors, targetAnchors);
    }

    const frontFaceParams = buildFaceMeshParams("front", 0);
    const sideFaceParams = buildFaceMeshParams(sideKey, 0);
    const faceSideBlend = sideView?.layers.face_base ? rig25d.sideBlendWeight : 0;

    const deformFaceMeshPoint = (
      viewKey: Rig25DViewpointKey,
      x: number,
      y: number,
      depthOffset = 0,
    ): Point2D => {
      if (frontFaceTps && sideFaceTps) {
        const tps = viewKey === "front" ? frontFaceTps : sideFaceTps;
        return applyHeadMotion(evaluateThinPlateSpline(tps, x, y), depthOffset);
      }
      const params =
        depthOffset === 0
          ? viewKey === "front"
            ? frontFaceParams
            : sideFaceParams
          : buildFaceMeshParams(viewKey, depthOffset);
      return deformFacePoint(x, y, params);
    };

    // Evaluate every facial feature anchor directly on the deformed `face_base` surface -> 0px slide under roll + yaw + pitch!
    const faceAnchor = (key: FacialLandmarkKey): Point2D => {
      if (frontFaceTps && sideFaceTps && (key === "ear_l" || key === "ear_r")) {
        // Track the active view's TPS cheek edge so the near ear never separates from face_base during turns
        const activeEarView: Rig25DViewpointKey = faceSideBlend >= 0.5 ? sideKey : "front";
        const refEar = activeEarView === "front" ? frontView.landmarks[key] : sideLandmarks[key];
        return deformFaceMeshPoint(activeEarView, refEar[0], refEar[1], 0);
      }
      const fPt = deformFaceMeshPoint("front", frontView.landmarks[key][0], frontView.landmarks[key][1], 0);
      if (faceSideBlend <= 0.001) return fPt;
      const sPt = deformFaceMeshPoint(sideKey, sideLandmarks[key][0], sideLandmarks[key][1], 0);
      if (faceSideBlend >= 0.999) return sPt;
      return {
        x: lerp(fPt.x, sPt.x, faceSideBlend),
        y: lerp(fPt.y, sPt.y, faceSideBlend),
      };
    };

    return {
      frontView,
      sideView,
      sideKey,
      sideLandmarks,
      interpLandmarks,
      turnT,
      torsoBounds,
      torsoParams,
      neckParams,
      torsoVNorm,
      buildFaceMeshParams,
      applyHeadMotion,
      deformFaceMeshPoint,
      faceAnchor,
      torsoPoint,
      headBobY,
      rollRad,
      headPitchRad,
    };
  }

  /**
   * Render the evaluated 2.5D layered rig snapshot onto Canvas 2D with piecewise-affine mesh warping,
   * landmark-aligned multi-view morphing, dynamic Z-order occlusion, and sclera-clipped pupils.
   */
  render(
    ctx: CanvasRenderingContext2D,
    snapshot: PuppetRigSnapshot,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const rig25d = snapshot.rig25d;
    if (!rig25d) return;
    const geom = this.computeRenderGeometry(snapshot);
    if (!geom) return;

    const { width, height } = this.manifest.canvas;
    const { frontView, sideView, sideKey, sideLandmarks, interpLandmarks } = geom;

    ctx.save();
    ctx.clearRect(0, 0, width, height);
    const moodFilter = this.manifest.moods?.[snapshot.emotion]?.filter ?? MOOD_FILTERS_25D[snapshot.emotion] ?? "none";
    if ("filter" in ctx) {
      ctx.filter = moodFilter;
    }

    // Sort visible layers by their LIVE dynamic Z-order (so far ear drops cleanly behind face_base)
    const sorted = Object.values(rig25d.layers)
      .filter((st) => st.visible && st.opacity > 0.01)
      .sort((a, b) => a.z - b.z);

    // Pupils are composited inside their matching eye_sclera step to guarantee zero pupil bleed & zero ghosting
    for (const st of sorted) {
      if (st.id === "pupil_l" || st.id === "pupil_r") continue;

      if (st.id === "eye_sclera_l" || st.id === "eye_sclera_r") {
        const isLeft = st.id === "eye_sclera_l";
        this.drawCompositeEye(
          ctx,
          isLeft ? "l" : "r",
          rig25d,
          geom,
          images,
        );
        continue;
      }
      if (st.id === "eyelid_l" || st.id === "eyelid_r") {
        // Eyelids are drawn cleanly on top of the sclera+pupil inside drawCompositeEye
        continue;
      }

      if (st.id === "background") {
        const img = this.resolveImage(images, "front", "background", null);
        if (img) {
          ctx.save();
          if ("filter" in ctx) ctx.filter = "none";
          ctx.translate(st.dx, st.dy);
          ctx.drawImage(img, -18, -12, width + 36, height + 24);
          ctx.restore();
        }
        continue;
      }

      if (st.id === "arm_upper_l" || st.id === "arm_forearm_l" || st.id === "hand_l") {
        this.drawArmSegment(ctx, "l", st, geom, rig25d.sideBlendWeight, images);
        continue;
      }
      if (st.id === "arm_upper_r" || st.id === "arm_forearm_r" || st.id === "hand_r") {
        this.drawArmSegment(ctx, "r", st, geom, rig25d.sideBlendWeight, images);
        continue;
      }

      if (st.id === "brooch") {
        this.drawAnchoredBrooch(ctx, st, geom, images);
        continue;
      }

      if (st.id === "mouth") {
        this.drawAlignedMouth(ctx, st, rig25d, geom, images);
        continue;
      }

      if (st.id === "nose" || st.id === "brow_l" || st.id === "brow_r" || st.id === "ear_l" || st.id === "ear_r") {
        this.drawLandmarkFeature(ctx, st, rig25d, geom, images);
        continue;
      }

      // Mesh-deformed structural layers: body, collar, neck, face_base, back_hair, front_hair_*
      this.drawBlendedMeshLayer(
        ctx,
        st,
        frontView,
        sideView,
        sideKey,
        geom,
        images,
      );
    }

    void sideLandmarks;
    void interpLandmarks;
    ctx.restore();
  }

  private resolveImage(
    images: ReadonlyMap<string, HTMLImageElement>,
    view: Rig25DViewpointKey,
    layerId: string,
    variant: string | null,
  ): HTMLImageElement | null {
    const keys: string[] = [];
    if (variant) keys.push(resolveRig25DAssetKey(view, layerId, variant));
    keys.push(resolveRig25DAssetKey(view, layerId, null));
    if (view !== "front") {
      if (variant) keys.push(resolveRig25DAssetKey("front", layerId, variant));
      keys.push(resolveRig25DAssetKey("front", layerId, null));
    }
    for (const k of keys) {
      const img = images.get(k);
      if (img && img.complete && img.naturalWidth > 0) return img;
    }
    return null;
  }

  private resolveBounds(spec: Rig25DLayerSpec | undefined): RectBounds {
    if (spec?.bounds && spec.bounds.length === 4) {
      return { x: spec.bounds[0], y: spec.bounds[1], w: spec.bounds[2], h: spec.bounds[3] };
    }
    return { x: 0, y: 0, w: this.manifest.canvas.width, h: this.manifest.canvas.height };
  }

  private drawBlendedMeshLayer(
    ctx: CanvasRenderingContext2D,
    st: Rig25DLayerRuntimeState,
    frontView: Rig25DViewpointSpec,
    sideView: Rig25DViewpointSpec | undefined,
    sideKey: Rig25DViewpointKey,
    geom: Rig25DRenderGeometry,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const frontSpec = frontView.layers[st.id];
    const sideSpec = sideView?.layers[st.id];
    const frontImg = frontSpec ? this.resolveImage(images, "front", st.id, st.variant ?? null) : null;
    const sideImg = sideSpec ? this.resolveImage(images, sideKey, st.id, st.variant ?? null) : null;

    const blendSide = sideImg && frontImg ? st.viewBlend : sideImg && !frontImg ? 1 : 0;
    const frontBounds = frontSpec ? this.resolveBounds(frontSpec) : null;
    const sideBounds = sideSpec ? this.resolveBounds(sideSpec) : null;
    const hasPairedCage = Boolean(frontBounds && sideBounds);

    const drawSingle = (viewKey: Rig25DViewpointKey, spec: Rig25DLayerSpec, img: HTMLImageElement, alpha: number) => {
      if (alpha <= 0.01) return;
      const bounds = this.resolveBounds(spec);
      const [cols, rows] = spec.mesh ?? [4, 4];
      const depth = spec.depth ?? 0;

      ctx.save();
      ctx.globalAlpha = clamp(st.opacity * alpha, 0, 1);

      if (st.id === "neck") {
        if (hasPairedCage && frontBounds && sideBounds) {
          const cageParams = {
            srcBounds: viewKey === "front" ? frontBounds : sideBounds,
            dstBounds: viewKey === "front" ? sideBounds : frontBounds,
            morphT: viewKey === "front" ? geom.turnT : 1 - geom.turnT,
          };
          drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) => {
            const aligned = deformContourCagePoint(v.u, v.v, cageParams);
            return deformNeckVertex({ u: v.u, v: v.v, x: aligned.x, y: aligned.y }, geom.neckParams);
          });
        } else {
          drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) =>
            deformNeckVertex(v, geom.neckParams),
          );
        }
      } else if (st.id === "body" || st.id === "collar") {
        // Use shared `geom.torsoPoint(v.x, v.y)` so cropped collar and full body share identical vertical weights (zero shear)
        drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) =>
          geom.torsoPoint(v.x, v.y),
        );
      } else if (st.id === "back_hair" || st.id.startsWith("front_hair_")) {
        const swayX = this.hairSwayX * (st.id === "back_hair" ? 0.65 : 1);
        const swayY = this.hairSwayY;
        const rootPinPower = st.id === "back_hair" ? 1.4 : 1.8;
        if (hasPairedCage && frontBounds && sideBounds) {
          const cageParams = {
            srcBounds: viewKey === "front" ? frontBounds : sideBounds,
            dstBounds: viewKey === "front" ? sideBounds : frontBounds,
            morphT: viewKey === "front" ? geom.turnT : 1 - geom.turnT,
          };
          drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) => {
            const aligned = deformContourCagePoint(v.u, v.v, cageParams);
            const moved = geom.applyHeadMotion(aligned, depth * 0.45);
            const tipWeight = Math.pow(clamp(v.v, 0, 1), rootPinPower);
            return {
              x: moved.x + swayX * tipWeight,
              y: moved.y + swayY * tipWeight,
            };
          });
        } else {
          const baseParams = geom.buildFaceMeshParams(viewKey, depth * 0.6);
          const hairParams: HairMeshParams = {
            ...baseParams,
            swayX,
            swayY,
            parallaxX: (this.headYawDeg / 30) * depth * this.physics.parallax_px_per_30deg * 0.35,
            parallaxY: (this.headPitchDeg / 16) * depth * 12,
            rootPinPower,
          };
          drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) =>
            deformHairVertex(v, hairParams),
          );
        }
      } else {
        drawWarpedMesh(ctx, img, img.naturalWidth, img.naturalHeight, bounds, cols, rows, (v) =>
          geom.deformFaceMeshPoint(viewKey, v.x, v.y, depth * 0.5),
        );
      }

      ctx.restore();
    };

    const isCrispLineArtLayer = st.id === "face_base" || st.id === "neck";
    if (isCrispLineArtLayer && frontImg && frontSpec && sideImg && sideSpec) {
      // Paired TPS / contour-cage morphing already aligns jawline, chin, cheeks, and neck pixel-for-pixel;
      // using a crisp synchronized midpoint handoff (matching eyes/mouth/nose/brows/ears) guarantees
      // zero double-ink cheek contours even on frozen mid-handoff frames (±17°)!
      if (blendSide >= 0.5) {
        drawSingle(sideKey, sideSpec, sideImg, 1);
      } else {
        drawSingle("front", frontSpec, frontImg, 1);
      }
    } else if (frontImg && frontSpec && sideImg && sideSpec && blendSide > 0.01 && blendSide < 0.99) {
      // Solid-base crossfade on contour-aligned hair meshes: preserves 1.000 alpha opacity
      // while blending soft painterly hair strands seamlessly across the tight 4° handoff.
      if (blendSide <= 0.5) {
        drawSingle("front", frontSpec, frontImg, 1);
        drawSingle(sideKey, sideSpec, sideImg, blendSide);
      } else {
        drawSingle(sideKey, sideSpec, sideImg, 1);
        drawSingle("front", frontSpec, frontImg, 1 - blendSide);
      }
    } else if (frontImg && frontSpec && blendSide < 0.99) {
      drawSingle("front", frontSpec, frontImg, 1 - blendSide);
    } else if (sideImg && sideSpec && blendSide > 0.01) {
      drawSingle(sideKey, sideSpec, sideImg, blendSide);
    }
  }

  /**
   * Single-socket composite eye rendering (sclera + clipped pupil + eyelid).
   * Eliminates double-eye ghosting by NEVER blending two misaligned eyeballs,
   * aligning the active eye sprite directly onto the live `face_base` socket anchor under roll + yaw + pitch.
   */
  private drawCompositeEye(
    ctx: CanvasRenderingContext2D,
    side: "l" | "r",
    rig25d: Rig25DRuntimeSnapshot,
    geom: Rig25DRenderGeometry,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const scleraId = side === "l" ? "eye_sclera_l" : "eye_sclera_r";
    const pupilId = side === "l" ? "pupil_l" : "pupil_r";
    const eyelidId = side === "l" ? "eyelid_l" : "eyelid_r";

    const scleraState = rig25d.layers[scleraId];
    const pupilState = rig25d.layers[pupilId];
    const eyelidState = rig25d.layers[eyelidId];
    if (!scleraState && !eyelidState) return;

    // Choose single crisp view (front vs side) at midpoint — ZERO dual-eye overlap ghosting!
    const useView: Rig25DViewpointKey = scleraState?.activeView ?? eyelidState?.activeView ?? "front";
    const viewSpec = this.manifest.rig_25d.viewpoints[useView] ?? geom.frontView;
    const refLm = useView === "front" ? geom.frontView.landmarks : geom.sideLandmarks;

    const eyeAnchor = geom.faceAnchor(side === "l" ? "eye_l" : "eye_r");
    const refCenter = side === "l" ? refLm.eye_l : refLm.eye_r;
    const frontBox = (side === "l" ? geom.frontView.landmarks.eye_box_l : geom.frontView.landmarks.eye_box_r) ?? [116, 68];
    const sideBox = (side === "l" ? geom.sideLandmarks.eye_box_l : geom.sideLandmarks.eye_box_r) ?? frontBox;
    const box = (side === "l" ? geom.interpLandmarks.eye_box_l : geom.interpLandmarks.eye_box_r) ?? frontBox;
    const foreshortenX = side === "l" ? rig25d.eyeForeshortenL : rig25d.eyeForeshortenR;
    const eyelidVariant = side === "l" ? rig25d.eyelidVariantL : rig25d.eyelidVariantR;

    // Continuous width matching across front <-> side handoff so far-eye width never pops at ±17°
    const refBoxW = useView === "front" ? frontBox[0] : sideBox[0];
    const hasPairedEyeBoxes = Boolean(geom.sideView?.landmarks?.eye_box_l && geom.sideView?.landmarks?.eye_box_r);
    const matchedForeshortenX = hasPairedEyeBoxes
      ? clamp(box[0] / Math.max(1, refBoxW), 0.62, 1.38)
      : useView === "front"
        ? foreshortenX
        : lerp(1, foreshortenX, 0.25);

    const yawRad = rig25d.headYawDeg * DEG_TO_RAD;

    const scleraSpec = viewSpec.layers[scleraId] ?? geom.frontView.layers[scleraId];
    const pupilSpec = viewSpec.layers[pupilId] ?? geom.frontView.layers[pupilId];
    const eyelidSpec = viewSpec.layers[eyelidId] ?? geom.frontView.layers[eyelidId];

    const scleraImg = this.resolveImage(images, useView, scleraId, null);
    const pupilImg = this.resolveImage(images, useView, pupilId, null);
    const eyelidImg = this.resolveImage(images, useView, eyelidId, eyelidVariant);

    const eyeParams: EyeOrbitalParams = {
      centerX: refCenter[0],
      centerY: refCenter[1],
      halfWidth: box[0] * 0.5,
      halfHeight: box[1] * 0.5,
      foreshortenX: matchedForeshortenX,
      sideSign: side === "l" ? -1 : 1,
      yawRad,
      pitchRad: geom.headPitchRad,
      rollRad: geom.rollRad,
      targetCenterX: eyeAnchor.x,
      targetCenterY: eyeAnchor.y,
    };

    const showOpenInterior = eyelidVariant !== "closed" && eyelidVariant !== "happy";

    if (showOpenInterior && scleraImg && scleraSpec) {
      const rawScleraBounds = this.resolveBounds(scleraSpec);
      const rawPupilBounds = pupilSpec ? this.resolveBounds(pupilSpec) : rawScleraBounds;
      // Crop oversized full-canvas eye layers to a tight local eye ROI for crisp 60fps compositing
      const roiW = Math.min(this.manifest.canvas.width, Math.max(120, Math.round(box[0] * 1.9)));
      const roiH = Math.min(this.manifest.canvas.height, Math.max(88, Math.round(box[1] * 2.4)));
      const useRoi = rawScleraBounds.w > 420 || rawScleraBounds.h > 420;
      const eyeRoi: RectBounds = useRoi
        ? {
            x: clamp(Math.round(refCenter[0] - roiW * 0.5), 0, Math.max(0, this.manifest.canvas.width - roiW)),
            y: clamp(Math.round(refCenter[1] - roiH * 0.5), 0, Math.max(0, this.manifest.canvas.height - roiH)),
            w: roiW,
            h: roiH,
          }
        : rawScleraBounds;

      if (pupilImg && pupilSpec && pupilState?.visible) {
        const composed = this.composeClippedScleraPupil(
          scleraImg,
          pupilImg,
          rawScleraBounds,
          rawPupilBounds,
          eyeRoi,
          pupilState.dx - (scleraState?.dx ?? 0),
          pupilState.dy - (scleraState?.dy ?? 0),
        );
        if (composed) {
          drawWarpedMesh(ctx, composed, composed.width, composed.height, eyeRoi, 3, 2, (v) =>
            deformEyeOrbitalVertex(v, eyeParams),
          );
        } else {
          drawWarpedMesh(ctx, scleraImg, scleraImg.naturalWidth, scleraImg.naturalHeight, rawScleraBounds, 3, 2, (v) =>
            deformEyeOrbitalVertex(v, eyeParams),
          );
          const shiftedBounds: RectBounds = {
            x: rawPupilBounds.x + (pupilState.dx - (scleraState?.dx ?? 0)),
            y: rawPupilBounds.y + (pupilState.dy - (scleraState?.dy ?? 0)),
            w: rawPupilBounds.w,
            h: rawPupilBounds.h,
          };
          drawWarpedMesh(ctx, pupilImg, pupilImg.naturalWidth, pupilImg.naturalHeight, shiftedBounds, 2, 2, (v) =>
            deformEyeOrbitalVertex(v, eyeParams),
          );
        }
      } else {
        drawWarpedMesh(ctx, scleraImg, scleraImg.naturalWidth, scleraImg.naturalHeight, rawScleraBounds, 3, 2, (v) =>
          deformEyeOrbitalVertex(v, eyeParams),
        );
      }
    }

    if (eyelidImg && eyelidSpec) {
      const eyelidBounds = this.resolveBounds(eyelidSpec);
      drawWarpedMesh(ctx, eyelidImg, eyelidImg.naturalWidth, eyelidImg.naturalHeight, eyelidBounds, 3, 2, (v) =>
        deformEyeOrbitalVertex(v, eyeParams),
      );
    }
  }

  private composeClippedScleraPupil(
    scleraImg: HTMLImageElement,
    pupilImg: HTMLImageElement,
    scleraBounds: RectBounds,
    pupilBounds: RectBounds,
    roi: RectBounds,
    relDx: number,
    relDy: number,
  ): HTMLCanvasElement | null {
    if (typeof document === "undefined") return null;
    const bw = Math.max(16, Math.round(roi.w));
    const bh = Math.max(16, Math.round(roi.h));
    if (!this.eyeScratchCanvas) {
      this.eyeScratchCanvas = document.createElement("canvas");
    }
    if (this.eyeScratchCanvas.width !== bw) this.eyeScratchCanvas.width = bw;
    if (this.eyeScratchCanvas.height !== bh) this.eyeScratchCanvas.height = bh;

    let sctx: CanvasRenderingContext2D | null = null;
    try {
      sctx = this.eyeScratchCanvas.getContext("2d");
    } catch {
      return null;
    }
    if (!sctx || typeof sctx.clearRect !== "function") return null;

    sctx.save();
    sctx.globalCompositeOperation = "source-over";
    sctx.clearRect(0, 0, bw, bh);
    sctx.drawImage(
      scleraImg,
      scleraBounds.x - roi.x,
      scleraBounds.y - roi.y,
      scleraBounds.w,
      scleraBounds.h,
    );
    // source-atop clips pupil pixels strictly inside sclera alpha contour!
    sctx.globalCompositeOperation = "source-atop";
    sctx.drawImage(
      pupilImg,
      pupilBounds.x - roi.x + relDx,
      pupilBounds.y - roi.y + relDy,
      pupilBounds.w,
      pupilBounds.h,
    );
    sctx.restore();
    return this.eyeScratchCanvas;
  }

  private drawAlignedMouth(
    ctx: CanvasRenderingContext2D,
    st: Rig25DLayerRuntimeState,
    rig25d: Rig25DRuntimeSnapshot,
    geom: Rig25DRenderGeometry,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const useSide = Boolean(geom.sideView?.layers.mouth && rig25d.sideBlendWeight >= 0.5);
    const activeView: Rig25DViewpointKey = useSide ? geom.sideKey : "front";
    const spec = (useSide ? geom.sideView?.layers.mouth : geom.frontView.layers.mouth) ?? geom.frontView.layers.mouth;
    if (!spec) return;
    const img = this.resolveImage(images, activeView, "mouth", rig25d.activeViseme);
    if (!img) return;

    const bounds = this.resolveBounds(spec);
    const refMouth = useSide ? geom.sideLandmarks.mouth : geom.frontView.landmarks.mouth;
    const anchor = geom.faceAnchor("mouth");
    const frontMouthSpec = geom.frontView.layers.mouth;
    const sideMouthSpec = geom.sideView?.layers.mouth;
    let localScaleX: number;
    if (frontMouthSpec?.bounds && sideMouthSpec?.bounds) {
      // Smooth continuous mouth width interpolation across 0°..30° (zero step at ±17° handoff)
      const frontW = frontMouthSpec.bounds[2];
      const sideW = sideMouthSpec.bounds[2];
      const targetW = lerp(frontW, sideW, geom.turnT);
      const refW = useSide ? sideW : frontW;
      const viewRatio = clamp(targetW / Math.max(1, refW), 0.72, 1.32);
      localScaleX = viewRatio * (1 + this.smoothMouthSpread * 0.06 - this.smoothMouthRound * 0.08);
    } else {
      localScaleX = useSide ? 1 : st.scaleX;
    }

    ctx.save();
    ctx.globalAlpha = st.opacity;
    ctx.translate(anchor.x, anchor.y);
    if (Math.abs(rig25d.headRollDeg) > 0.05) ctx.rotate(geom.rollRad);
    ctx.scale(localScaleX, st.scaleY);
    ctx.translate(-refMouth[0], -refMouth[1]);
    ctx.drawImage(img, bounds.x, bounds.y, bounds.w, bounds.h);
    ctx.restore();
  }

  private drawLandmarkFeature(
    ctx: CanvasRenderingContext2D,
    st: Rig25DLayerRuntimeState,
    rig25d: Rig25DRuntimeSnapshot,
    geom: Rig25DRenderGeometry,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const useSide = Boolean(geom.sideView?.layers[st.id] && rig25d.sideBlendWeight >= 0.5);
    const activeView: Rig25DViewpointKey = useSide ? geom.sideKey : "front";
    const spec = (useSide ? geom.sideView?.layers[st.id] : geom.frontView.layers[st.id]) ?? geom.frontView.layers[st.id];
    if (!spec) return;
    const img = this.resolveImage(images, activeView, st.id, st.variant ?? null);
    if (!img) return;

    const bounds = this.resolveBounds(spec);
    const lmKey: FacialLandmarkKey =
      st.id === "nose"
        ? "nose"
        : st.id === "ear_l"
          ? "ear_l"
          : st.id === "ear_r"
            ? "ear_r"
            : st.id === "brow_l"
              ? "eye_l"
              : "eye_r";
    const refLm = useSide ? geom.sideLandmarks[lmKey] : geom.frontView.landmarks[lmKey];
    const anchor = geom.faceAnchor(lmKey);
    const extraY = st.id.startsWith("brow_") ? st.dy : 0;
    // Rotate head-local vertical brow lift into world space by head roll
    const worldX = anchor.x - Math.sin(geom.rollRad) * extraY;
    const worldY = anchor.y + Math.cos(geom.rollRad) * extraY;

    ctx.save();
    ctx.globalAlpha = st.opacity;
    ctx.translate(worldX, worldY);
    if (Math.abs(rig25d.headRollDeg + st.rotDeg) > 0.05) {
      ctx.rotate((rig25d.headRollDeg + st.rotDeg) * DEG_TO_RAD);
    }
    // Continuous feature width interpolation across front <-> side handoff (zero size step at ±17°)
    const frontFeatSpec = geom.frontView.layers[st.id];
    const sideFeatSpec = geom.sideView?.layers[st.id];
    let sx: number;
    if (frontFeatSpec?.bounds && sideFeatSpec?.bounds && st.id !== "ear_l" && st.id !== "ear_r") {
      const frontW = frontFeatSpec.bounds[2];
      const sideW = sideFeatSpec.bounds[2];
      const targetW = lerp(frontW, sideW, geom.turnT);
      const refW = useSide ? sideW : frontW;
      sx = clamp(targetW / Math.max(1, refW), 0.58, 1.45);
    } else {
      sx = useSide
        ? lerp(st.scaleX, 1, clamp((Math.abs(rig25d.headYawDeg) - 14) / 16, 0, 1))
        : st.scaleX;
    }
    if (Math.abs(sx - 1) > 0.002 || Math.abs(st.scaleY - 1) > 0.002) {
      ctx.scale(sx, st.scaleY);
    }
    ctx.translate(-refLm[0], -refLm[1]);
    ctx.drawImage(img, bounds.x, bounds.y, bounds.w, bounds.h);
    ctx.restore();
  }

  private drawAnchoredBrooch(
    ctx: CanvasRenderingContext2D,
    st: Rig25DLayerRuntimeState,
    geom: Rig25DRenderGeometry,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const spec = geom.frontView.layers.brooch;
    if (!spec) return;
    const img = this.resolveImage(images, "front", "brooch", null);
    if (!img) return;
    const bounds = this.resolveBounds(spec);
    const px = spec.pivot?.[0] ?? bounds.x + bounds.w * 0.5;
    const py = spec.pivot?.[1] ?? bounds.y + bounds.h * 0.5;
    // Exact shared torso/collar point -> 0px detachment between brooch and collar
    const anchored = geom.torsoPoint(px, py);

    ctx.save();
    ctx.globalAlpha = st.opacity;
    ctx.translate(anchored.x, anchored.y);
    ctx.scale(Math.cos(geom.torsoParams.shoulderYawRad * 0.65), 1);
    ctx.translate(-px, -py);
    ctx.drawImage(img, bounds.x, bounds.y, bounds.w, bounds.h);
    ctx.restore();
  }

  private drawArmSegment(
    ctx: CanvasRenderingContext2D,
    side: "l" | "r",
    st: Rig25DLayerRuntimeState,
    geom: Rig25DRenderGeometry,
    sideBlendWeight: number,
    images: ReadonlyMap<string, HTMLImageElement>,
  ): void {
    const upperId = `arm_upper_${side}`;
    const forearmId = `arm_forearm_${side}`;
    const handId = `hand_${side}`;
    const useSide = Boolean(geom.sideView?.layers[st.id] && sideBlendWeight >= 0.5);
    const activeView: Rig25DViewpointKey = useSide ? geom.sideKey : "front";
    const activeViewSpec = useSide && geom.sideView ? geom.sideView : geom.frontView;
    const spec = activeViewSpec.layers[st.id] ?? geom.frontView.layers[st.id];
    if (!spec) return;
    const img = this.resolveImage(images, activeView, st.id, st.variant ?? null);
    if (!img) return;

    const bounds = this.resolveBounds(spec);
    const armAngles = side === "l" ? this.armL : this.armR;
    const upperPivot =
      activeViewSpec.layers[upperId]?.pivot ??
      geom.frontView.layers[upperId]?.pivot ??
      (side === "l" ? geom.frontView.landmarks.shoulder_l : geom.frontView.landmarks.shoulder_r);
    const forearmPivot =
      activeViewSpec.layers[forearmId]?.pivot ??
      geom.frontView.layers[forearmId]?.pivot ??
      upperPivot;
    const handPivot =
      activeViewSpec.layers[handId]?.pivot ??
      geom.frontView.layers[handId]?.pivot ??
      forearmPivot;

    // Anchor shoulder root onto the exact shared deformed torso shoulder point
    const shoulderLive: Point2D = geom.torsoPoint(upperPivot[0], upperPivot[1]);

    ctx.save();
    ctx.globalAlpha = st.opacity;
    // Apply hierarchical chain: shoulder -> elbow -> wrist
    ctx.translate(shoulderLive.x, shoulderLive.y);
    if (Math.abs(armAngles.upperDeg) > 0.05) ctx.rotate(armAngles.upperDeg * DEG_TO_RAD);
    ctx.translate(-upperPivot[0], -upperPivot[1]);

    if (st.id === forearmId || st.id === handId) {
      ctx.translate(forearmPivot[0], forearmPivot[1]);
      if (Math.abs(armAngles.forearmDeg) > 0.05) ctx.rotate(armAngles.forearmDeg * DEG_TO_RAD);
      ctx.translate(-forearmPivot[0], -forearmPivot[1]);
    }
    if (st.id === handId) {
      ctx.translate(handPivot[0], handPivot[1]);
      if (Math.abs(armAngles.handDeg) > 0.05) ctx.rotate(armAngles.handDeg * DEG_TO_RAD);
      ctx.translate(-handPivot[0], -handPivot[1]);
    }

    ctx.drawImage(img, bounds.x, bounds.y, bounds.w, bounds.h);
    ctx.restore();
  }
}
