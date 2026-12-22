import {
  legacyPoseActionToStill,
  oneShotToInstantAction,
  resolveDesiredStill,
  resolveStillUrl,
  situationToTutorPose,
} from "./choreographer";
import {
  DEFAULT_PUPPET_MOTION,
  isPuppetManifestV2,
  type PuppetActionKeyframe,
  type PuppetActionName,
  type PuppetAvatarRuntimeConfig,
  type PuppetLayerSpec,
  type PuppetLayerTransform,
  type PuppetManifest,
  type PuppetMotionSpec,
  type PuppetParticleKind,
  type PuppetRigSnapshot,
} from "./puppet-types";
import { collectRig25DAssetEntries, Rig25DEngine } from "./rig-25d-engine";
import type {
  AudioLipSyncFrame,
  BoardTargetDirective,
  ClassroomAvatarAction,
  ClipSlot,
  InstantAction,
  ITutorVideoDriver,
  LipSyncViseme,
  OneShotKind,
  SemanticCueDirective,
  Situation,
  StillSlot,
  TutorEmotion,
  TutorPose,
  VideoAvatarRuntimeConfig,
  VideoDriverCapabilities,
  VideoDriverStatusEvent,
  WordTiming,
} from "./types";

const PUPPET_INSTANT_ACTIONS: readonly InstantAction[] = [
  "greet",
  "empathy_nod",
  "think_chin",
  "praise_thumbs_up",
  "praise_clap",
  "gentle_encourage",
  "board_point",
  "farewell",
];

const ACTION_DURATIONS_SEC: Readonly<Record<PuppetActionName, number>> = {
  celebrate: 1.65,
  comfort: 1.85,
  curious: 1.45,
  ack: 0.95,
  hint: 1.6,
  greet: 1.55,
  farewell: 1.7,
  transform: 2.3,
  sleepy: 3.4,
};

const MOOD_FILTERS: Readonly<Record<TutorEmotion, string>> = {
  neutral: "none",
  warm: "brightness(1.03) saturate(1.06)",
  cheerful: "brightness(1.06) saturate(1.12)",
  curious: "brightness(1.02) contrast(1.03)",
  focused: "contrast(1.05) saturate(0.98)",
  playful: "brightness(1.05) saturate(1.1)",
  concerned: "brightness(0.96) saturate(0.9)",
};

const DEG_TO_RAD = Math.PI / 180;

interface LayerDelta {
  dx: number;
  dy: number;
  rotDeg: number;
  scaleX: number;
  scaleY: number;
  opacity: number;
}

interface ActiveActionState {
  name: PuppetActionName;
  startedAtSec: number;
  durationSec: number;
  sourceOneShot: OneShotKind | null;
}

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

function resolveAssetUrl(baseUrl: string, rel: string): string {
  if (!rel) return "";
  if (/^(https?:|data:|blob:|\/)/i.test(rel)) return rel;
  const trimmedBase = baseUrl.replace(/\/+$/, "");
  const trimmedRel = rel.replace(/^\/+/, "");
  const raw = trimmedBase ? `${trimmedBase}/${trimmedRel}` : trimmedRel;
  // Normalize relative ".." and "." segments while preserving leading slash or scheme
  const hasLeadingSlash = raw.startsWith("/");
  const parts = raw.split("/");
  const stack: string[] = [];
  for (const part of parts) {
    if (!part || part === ".") continue;
    if (part === "..") {
      if (stack.length > 0 && stack[stack.length - 1] !== "..") {
        stack.pop();
      }
    } else {
      stack.push(part);
    }
  }
  return (hasLeadingSlash ? "/" : "") + stack.join("/");
}

function dirnameUrl(url: string): string {
  const idx = url.lastIndexOf("/");
  return idx >= 0 ? url.slice(0, idx) : "";
}

function detectPrefersReducedMotion(explicit?: boolean): boolean {
  if (typeof explicit === "boolean") return explicit;
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    try {
      return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch {
      return false;
    }
  }
  return false;
}

export function oneShotToPuppetAction(kind: OneShotKind): PuppetActionName {
  switch (kind) {
    case "praise":
    case "celebrate":
    case "surprise":
      return "celebrate";
    case "comfort":
    case "encourage":
      return "comfort";
    case "hint":
    case "board_point":
      return "hint";
    case "board_glance":
      return "curious";
    case "ack":
      return "ack";
    case "greet":
      return "greet";
    case "farewell":
      return "farewell";
  }
}

export function instantActionToPuppetAction(action: InstantAction): PuppetActionName {
  switch (action) {
    case "praise_thumbs_up":
    case "praise_clap":
      return "celebrate";
    case "gentle_encourage":
      return "comfort";
    case "think_chin":
      return "curious";
    case "empathy_nod":
      return "ack";
    case "board_point":
      return "hint";
    case "greet":
      return "greet";
    case "farewell":
      return "farewell";
  }
}

export function puppetActionToStill(action: PuppetActionName): StillSlot | "anchor" {
  switch (action) {
    case "celebrate":
      return "praise";
    case "comfort":
    case "sleepy":
      return "caring";
    case "curious":
      return "curious";
    case "hint":
      return "playful";
    case "greet":
      return "cheerful";
    case "transform":
      return "focused";
    case "ack":
    case "farewell":
      return "anchor";
  }
}

export function oneShotToClassroomAction(kind: OneShotKind): ClassroomAvatarAction | null {
  switch (kind) {
    case "praise":
    case "celebrate":
    case "surprise":
      return "react_praise";
    case "comfort":
    case "encourage":
      return "react_comfort";
    case "hint":
      return "hinting";
    case "board_point":
      return "board_point";
    case "board_glance":
      return "board_glance";
    case "ack":
      return "listening";
    case "greet":
    case "farewell":
      return "explaining";
  }
}

export function instantActionToClassroomAction(action: InstantAction): ClassroomAvatarAction | null {
  switch (action) {
    case "praise_thumbs_up":
    case "praise_clap":
      return "react_praise";
    case "gentle_encourage":
      return "react_comfort";
    case "think_chin":
      return "thinking";
    case "board_point":
      return "board_point";
    case "empathy_nod":
      return "listening";
    case "greet":
    case "farewell":
      return "explaining";
  }
}

export function clipSlotToPuppetDirective(
  slot: ClipSlot,
): { situation?: Situation; action?: PuppetActionName } {
  switch (slot) {
    case "speak_calm":
    case "speak_explain_a":
    case "speak_explain_b":
    case "intro_voice":
      return { situation: "speaking" };
    case "speak_board":
      return { situation: "speaking_board" };
    case "listen_nod":
    case "listen_tilt":
      return { situation: "listening" };
    case "think_gaze":
    case "think_chin":
      return { situation: "thinking" };
    case "prepare_notes":
      return { situation: "preparing" };
    case "read_answer":
      return { situation: "review" };
    case "wait_gentle":
      return { situation: "wait" };
    case "idle_breathe":
    case "idle_glance":
    case "idle_fidget":
      return { situation: "idle" };
    case "greet_wave":
      return { action: "greet" };
    case "farewell_wave":
      return { action: "farewell" };
    case "react_praise":
    case "react_clap":
    case "react_surprise":
    case "react_celebrate":
      return { action: "celebrate" };
    case "react_comfort":
    case "react_encourage":
      return { action: "comfort" };
    case "hint_finger":
    case "board_point":
      return { action: "hint" };
    case "board_glance":
      return { action: "curious" };
    case "nod_yes":
      return { action: "ack" };
    default:
      return { situation: "idle" };
  }
}

/**
 * Layered Canvas 2D procedural rig driver implementing ITutorVideoDriver (Appendix E).
 * Renders soft squash-and-stretch breathing, blinking, speech bounce, hierarchical ear/arm
 * follow-through, mood variants, one-shot/companion actions, and prefers-reduced-motion static fallback.
 */
export class PuppetVideoDriver implements ITutorVideoDriver {
  readonly id = "puppet-canvas-2d";

  private root: HTMLDivElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private stillImgs: [HTMLImageElement, HTMLImageElement] | null = null;
  private activeImgIndex: 0 | 1 = 0;

  private manifest: PuppetManifest | null = null;
  private rig25d: Rig25DEngine | null = null;
  private hasFallbackLoopClips = false;
  private rig25dRequiredTotal = 0;
  private rig25dRequiredLoaded = 0;
  private rig25dDegraded = false;
  private baseUrl = "";
  private anchorImage = "";
  private stills: Partial<Record<StillSlot, string>> = {};
  private loadedImages = new Map<string, HTMLImageElement>();
  private orderedLayers: PuppetLayerSpec[] = [];
  private layerMap = new Map<string, PuppetLayerSpec>();

  private currentStill: StillSlot | "anchor" = "anchor";
  private currentSituation: Situation = "idle";
  private currentPose: TutorPose = "idle_companion";
  private currentEmotion: TutorEmotion = "neutral";
  private useSituationMode = false;
  private reducedMotion = false;
  private suspended = false;
  private visible = true;
  private renderScale = 1;
  private sizeObserver: ResizeObserver | null = null;
  private showingStillOverride = false;
  private currentGen = 0;
  private random: () => number = Math.random;

  private speechTarget = 0;
  private speechSmooth = 0;
  private mouthOpenRatio = 0;
  private telemetryActive = false;
  private telemetryVoiced = false;
  private telemetryViseme: LipSyncViseme = "sil";
  private telemetryOpen = 0;
  private telemetrySpread = 0;
  private telemetryRound = 0;
  private smoothMouthSpread = 0;
  private smoothMouthRound = 0;

  // Smoothed continuous pose channels (spring-like damping for organic plush softness)
  private smoothLeanY = 0;
  private smoothLeanScale = 1;
  private smoothLeanX = 0;
  private smoothHeadTilt = 0;
  private smoothHeadNod = 0;
  private smoothEyeLookX = 0;
  private smoothEyeLookY = 0;
  private smoothEarPerk = 0;
  private smoothArmRaise = 0;

  // Clock, blink & action timers
  private timeSec = 0;
  private lastRafMs: number | null = null;
  private rafId: number | null = null;
  private nextBlinkAtSec = 3.2;
  private blinkEndAtSec = -1;
  private activeAction: ActiveActionState | null = null;
  private reducedStillTimer: number | null = null;
  private observer: IntersectionObserver | null = null;
  private mountSeq = 0;

  private lastSnapshot: PuppetRigSnapshot | null = null;
  private listeners = new Set<(event: VideoDriverStatusEvent) => void>();

  getCapabilities(): VideoDriverCapabilities {
    return {
      tier: "puppet",
      lipSyncQuality: "mouth_overlay",
      supportsInstantActions: PUPPET_INSTANT_ACTIONS,
      supportsCustomActionPrompt: false,
      hasMeteredCost: false,
    };
  }

  async mount(container: HTMLElement, rawConfig: VideoAvatarRuntimeConfig): Promise<void> {
    await this.unmount();
    const seq = ++this.mountSeq;
    const config = rawConfig as PuppetAvatarRuntimeConfig;

    this.anchorImage = config.anchorImage;
    this.hasFallbackLoopClips = Boolean(config.loopPack?.clips?.idle_breathe);
    this.reducedMotion = detectPrefersReducedMotion(config.reducedMotion);
    this.random = config.random ?? Math.random;
    this.currentStill = "anchor";
    this.currentSituation = "idle";
    this.currentPose = "idle_companion";
    this.currentEmotion = "neutral";
    this.useSituationMode = false;
    this.suspended = false;
    this.showingStillOverride = false;
    this.speechTarget = 0;
    this.speechSmooth = 0;
    this.mouthOpenRatio = 0;
    this.timeSec = 0;
    this.lastRafMs = null;
    this.activeAction = null;
    this.rig25d = null;
    this.rig25dRequiredTotal = 0;
    this.rig25dRequiredLoaded = 0;
    this.rig25dDegraded = false;
    this.resetSmoothChannels();

    const loaded = await this.loadManifest(config);
    if (seq !== this.mountSeq) return;
    if (!loaded) {
      this.emitStatus({
        state: "degraded",
        tier: "puppet",
        code: "puppet_manifest_unavailable",
        reason: "Puppet rig manifest is unavailable.",
        fallbackTier: this.hasFallbackLoopClips ? "loop_pack" : "static",
      });
      return;
    }

    this.manifest = loaded.manifest;
    this.baseUrl = loaded.baseUrl;
    const isV2 = isPuppetManifestV2(loaded.manifest);
    if (isPuppetManifestV2(loaded.manifest)) {
      this.rig25d = new Rig25DEngine(loaded.manifest, this.random);
      this.orderedLayers = [];
      this.layerMap = new Map();
    } else {
      this.rig25d = null;
      this.orderedLayers = [...loaded.manifest.layers].sort((a, b) => a.z - b.z);
      this.layerMap = new Map(this.orderedLayers.map((layer) => [layer.id, layer]));
    }

    // Merge stills from loopPack and puppet manifest
    const mergedStills: Partial<Record<StillSlot, string>> = {
      ...(config.loopPack?.stills ?? {}),
    };
    if (loaded.manifest.stills) {
      for (const [slot, rel] of Object.entries(loaded.manifest.stills)) {
        if (typeof rel === "string" && rel) {
          mergedStills[slot as StillSlot] = resolveAssetUrl(this.baseUrl, rel);
        }
      }
    }
    this.stills = mergedStills;

    const root = document.createElement("div");
    root.className = isV2 ? "tvb-surface tvb-puppet tvb-puppet-25d" : "tvb-surface tvb-puppet";
    root.dataset.tier = "puppet";
    root.dataset.rigVersion = isV2 ? "2" : "1";
    root.dataset.pose = this.currentPose;
    root.dataset.situation = this.currentSituation;
    root.dataset.emotion = this.currentEmotion;
    root.dataset.still = "anchor";
    root.dataset.reducedMotion = this.reducedMotion ? "true" : "false";
    root.style.setProperty("--speech-level", "0");
    root.style.setProperty("--speech-presence", "0");

    const hasBrowserImages = typeof Image !== "undefined";
    const deferCanvasReveal = isV2 && !this.reducedMotion && hasBrowserImages;

    const imgA = document.createElement("img");
    imgA.className = "tvb-anchor tvb-still-layer";
    imgA.src = this.anchorImage;
    imgA.alt = config.name;
    imgA.decoding = "async";
    imgA.style.opacity = this.reducedMotion || deferCanvasReveal ? "1" : "0";
    imgA.style.zIndex = "2";

    const imgB = document.createElement("img");
    imgB.className = "tvb-anchor tvb-still-layer";
    imgB.src = this.anchorImage;
    imgB.alt = "";
    imgB.setAttribute("aria-hidden", "true");
    imgB.decoding = "async";
    imgB.style.opacity = "0";
    imgB.style.zIndex = "1";

    const canvas = document.createElement("canvas");
    canvas.className = isV2 ? "tvb-canvas tvb-puppet-canvas tvb-puppet-25d-canvas" : "tvb-canvas tvb-puppet-canvas";
    canvas.width = loaded.manifest.canvas.width;
    canvas.height = loaded.manifest.canvas.height;
    canvas.setAttribute("aria-hidden", "true");
    canvas.style.opacity = this.reducedMotion || deferCanvasReveal ? "0" : "1";

    const halo = document.createElement("span");
    halo.className = "tvb-halo";
    halo.setAttribute("aria-hidden", "true");

    root.append(imgA, imgB, canvas, halo);
    container.replaceChildren(root);

    this.root = root;
    this.stillImgs = [imgA, imgB];
    this.activeImgIndex = 0;
    this.canvas = canvas;
    this.visible = true;

    this.scheduleNextBlink(0);
    this.preloadLayerImages();
    this.attachVisibilityObserver(root);
    this.measureCanvas();
    if (typeof ResizeObserver !== "undefined") {
      this.sizeObserver = new ResizeObserver(() => this.measureCanvas());
      this.sizeObserver.observe(root);
    }

    this.advanceFrame(0);
    if (!this.reducedMotion) {
      this.startLoop();
    } else {
      this.applyStill("anchor");
    }

    this.emitStatus({ state: "ready", tier: "puppet" });
  }

  async unmount(): Promise<void> {
    this.mountSeq += 1;
    this.stopLoop();
    if (this.reducedStillTimer !== null) {
      window.clearTimeout(this.reducedStillTimer);
      this.reducedStillTimer = null;
    }
    this.observer?.disconnect();
    this.observer = null;
    this.sizeObserver?.disconnect();
    this.sizeObserver = null;
    this.loadedImages.clear();
    this.orderedLayers = [];
    this.layerMap.clear();
    this.manifest = null;
    this.rig25d = null;
    this.rig25dRequiredTotal = 0;
    this.rig25dRequiredLoaded = 0;
    this.rig25dDegraded = false;
    this.canvas = null;
    this.stillImgs = null;
    this.activeAction = null;
    if (this.root) {
      this.root.remove();
      this.root = null;
    }
  }

  pushSpeechLevel(level: number): void {
    const clamped = Number.isFinite(level) ? clamp(level, 0, 1) : 0;
    this.speechTarget = this.reducedMotion ? 0 : clamped;
    this.rig25d?.pushSpeechLevel(clamped, this.reducedMotion);
    if (!this.telemetryActive) {
      this.telemetryOpen = this.speechTarget;
      this.telemetryVoiced = this.speechTarget > 0.04;
    }
    if (this.root) {
      this.root.style.setProperty("--speech-level", clamped.toFixed(3));
      this.root.style.setProperty("--speech-presence", this.reducedMotion ? "0" : clamped.toFixed(3));
    }
  }

  pushAudioTelemetry(frame: AudioLipSyncFrame): void {
    if (typeof frame.gen === "number" && frame.gen > 0 && frame.gen < this.currentGen) {
      return;
    }
    this.telemetryActive = true;
    this.rig25d?.pushAudioTelemetry(frame, this.reducedMotion);
    const rms = Number.isFinite(frame.rms) ? clamp(frame.rms, 0, 1) : 0;
    const open = Number.isFinite(frame.open) ? clamp(frame.open, 0, 1) : 0;
    const spread = Number.isFinite(frame.spread) ? clamp(frame.spread, 0, 1) : 0;
    const round = Number.isFinite(frame.round) ? clamp(frame.round, 0, 1) : 0;
    const playing = frame.playing !== false;
    this.telemetryVoiced =
      !this.reducedMotion && playing && (frame.voiced || (frame.viseme !== "sil" && open >= 0.06));
    this.telemetryViseme = this.telemetryVoiced ? frame.viseme : "sil";
    this.telemetryOpen = this.telemetryVoiced ? Math.max(open, rms * 0.65) : 0;
    this.telemetrySpread = this.telemetryVoiced ? spread : 0;
    this.telemetryRound = this.telemetryVoiced ? round : 0;
    this.speechTarget = this.reducedMotion ? 0 : this.telemetryVoiced ? Math.max(rms, open * 0.85) : 0;
    if (this.root) {
      this.root.style.setProperty("--speech-level", rms.toFixed(3));
      this.root.style.setProperty(
        "--speech-presence",
        this.reducedMotion ? "0" : (this.telemetryVoiced ? this.speechTarget : 0).toFixed(3),
      );
    }
  }

  pushWordTimings(_timings: WordTiming[], _startAtMs?: number): void {
    // Puppet speech envelope is driven directly by pushAudioTelemetry / pushSpeechLevel.
  }

  setPose(pose: TutorPose, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    this.currentPose = pose;
    if (this.root) this.root.dataset.pose = pose;
    if (!this.useSituationMode) {
      this.currentSituation = this.poseToSituation(pose);
      if (this.root) this.root.dataset.situation = this.currentSituation;
    }
    if (this.reducedMotion && !this.useSituationMode) {
      this.applyStill(legacyPoseActionToStill(pose, null));
    }
  }

  setMood(emotion: TutorEmotion, _intensity: number, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    this.currentEmotion = emotion;
    if (this.root) this.root.dataset.emotion = emotion;
    if (this.reducedMotion) {
      const moodStill = this.emotionToStill(emotion);
      if (moodStill) this.applyStill(moodStill);
    } else {
      this.renderCurrentFrame();
    }
  }

  setSituation(situation: Situation, _sentenceSeq: number, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    this.useSituationMode = true;
    this.currentSituation = situation;
    const legacyPose = situationToTutorPose(situation);
    this.currentPose = legacyPose;

    if (this.root) {
      this.root.dataset.situation = situation;
      this.root.dataset.pose = legacyPose;
    }

    if (situation === "paused" || situation === "frozen" || situation === "loading") {
      this.activeAction = null;
      if (this.root) delete this.root.dataset.action;
    }

    if (this.reducedMotion) {
      this.applyStill(resolveDesiredStill(situation, this.activeAction?.sourceOneShot ?? null));
      return;
    }

    this.showingStillOverride = situation === "loading";
    this.syncSurfaceVisibility();
    if (situation === "frozen" || situation === "loading") {
      this.stopLoop();
      if (situation === "loading") this.applyStill("anchor");
    } else if (!this.suspended && this.visible) {
      this.startLoop();
    }
  }

  triggerOneShot(kind: OneShotKind, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    this.useSituationMode = true;
    const actionName = oneShotToPuppetAction(kind);
    const legacy = oneShotToInstantAction(kind);
    if (this.root) {
      this.root.dataset.action = legacy ?? actionName;
      this.root.dataset.puppetAction = actionName;
    }

    if (this.reducedMotion) {
      this.activeAction = {
        name: actionName,
        startedAtSec: this.timeSec,
        durationSec: ACTION_DURATIONS_SEC[actionName],
        sourceOneShot: kind,
      };
      this.applyStill(resolveDesiredStill(this.currentSituation, kind));
      this.armReducedStillReset();
      return;
    }

    this.showingStillOverride = false;
    this.syncSurfaceVisibility();
    const classroomAction = oneShotToClassroomAction(kind);
    if (classroomAction) {
      this.rig25d?.triggerClassroomAction(classroomAction, this.currentGen);
    }
    this.startAction(actionName, kind);
  }

  triggerInstantAction(action: InstantAction, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    const puppetAction = instantActionToPuppetAction(action);
    if (this.root) {
      this.root.dataset.action = action;
      this.root.dataset.puppetAction = puppetAction;
    }

    if (this.reducedMotion) {
      this.applyStill(legacyPoseActionToStill(this.currentPose, action));
      this.armReducedStillReset();
      return;
    }

    this.showingStillOverride = false;
    this.syncSurfaceVisibility();
    const classroomAction = instantActionToClassroomAction(action);
    if (classroomAction) {
      this.rig25d?.triggerClassroomAction(classroomAction, this.currentGen);
    }
    this.startAction(puppetAction, null);
  }

  /** Direct 2.5D classroom action trigger for all 8 core teaching actions. */
  triggerClassroomAction(action: ClassroomAvatarAction, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    this.rig25d?.triggerClassroomAction(action, this.currentGen);
    if (this.root) {
      this.root.dataset.classroomAction = action;
    }
    if (this.reducedMotion) {
      if (action === "react_praise") this.applyStill("praise");
      else if (action === "react_comfort") this.applyStill("caring");
      else if (action === "thinking") this.applyStill("thinking");
      else if (action === "hinting") this.applyStill("playful");
      else if (action === "board_point" || action === "board_glance") this.applyStill("focused");
      else this.applyStill("anchor");
      return;
    }
    this.showingStillOverride = false;
    this.syncSurfaceVisibility();
    this.advanceFrame(0);
    if (!this.suspended && this.visible) {
      this.startLoop();
    }
  }

  /** Bind live whiteboard normalized target direction for 2.5D gaze-leads-head and hierarchical pointing. */
  setBoardTarget(target: BoardTargetDirective | null, gen = 0): void {
    if (gen > 0 && gen < this.currentGen) return;
    if (gen > 0) this.currentGen = Math.max(this.currentGen, gen);
    this.rig25d?.setBoardTarget(target, this.currentGen);
    if (this.root) {
      if (target?.active) {
        this.root.dataset.boardTarget = target.targetId ?? `${target.x.toFixed(2)},${target.y.toFixed(2)}`;
      } else {
        delete this.root.dataset.boardTarget;
      }
    }
    if (!this.reducedMotion && !this.showingStillOverride) {
      this.advanceFrame(0);
    }
  }

  /** Direct procedural puppet action trigger (supports companion actions `transform` & `sleepy`). */
  triggerPuppetAction(action: PuppetActionName, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    if (this.root) {
      this.root.dataset.action = action;
      this.root.dataset.puppetAction = action;
    }

    if (this.reducedMotion) {
      this.activeAction = {
        name: action,
        startedAtSec: this.timeSec,
        durationSec: ACTION_DURATIONS_SEC[action],
        sourceOneShot: null,
      };
      this.applyStill(puppetActionToStill(action));
      this.armReducedStillReset();
      return;
    }

    this.showingStillOverride = false;
    this.syncSurfaceVisibility();
    this.startAction(action, null);
  }

  applySemanticCue(cue: SemanticCueDirective, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    if (cue.emotion) {
      this.setMood(cue.emotion, 1, this.currentGen);
    }
    if (cue.boardTarget !== undefined) {
      this.setBoardTarget(cue.boardTarget, this.currentGen);
    }
    if (cue.classroomAction) {
      this.triggerClassroomAction(cue.classroomAction, this.currentGen);
      return;
    }
    if (cue.oneShot) {
      this.triggerOneShot(cue.oneShot, this.currentGen);
      return;
    }
    if (cue.instantAction) {
      this.triggerInstantAction(cue.instantAction, this.currentGen);
      return;
    }
    if (cue.look === "board") {
      this.setSituation("speaking_board", 0, this.currentGen);
      return;
    }
    if (cue.look === "student") {
      this.setBoardTarget(null, this.currentGen);
    }
    if (cue.pose) {
      this.setPose(cue.pose, this.currentGen);
    }
  }

  playClip(slot: ClipSlot, gen: number): void {
    if (gen > 0 && gen < this.currentGen) return;
    this.currentGen = Math.max(this.currentGen, gen);
    const mapped = clipSlotToPuppetDirective(slot);
    if (mapped.action) {
      this.triggerPuppetAction(mapped.action, this.currentGen);
    } else if (mapped.situation) {
      this.setSituation(mapped.situation, 0, this.currentGen);
    }
  }

  showStill(still: StillSlot | "anchor"): void {
    if (this.reducedStillTimer !== null) {
      window.clearTimeout(this.reducedStillTimer);
      this.reducedStillTimer = null;
    }
    this.activeAction = null;
    this.showingStillOverride = true;
    this.syncSurfaceVisibility();
    this.applyStill(still);
  }

  interrupt(gen: number): void {
    this.currentGen = Math.max(this.currentGen, gen);
    if (this.reducedStillTimer !== null) {
      window.clearTimeout(this.reducedStillTimer);
      this.reducedStillTimer = null;
    }
    this.activeAction = null;
    this.speechTarget = 0;
    this.speechSmooth = 0;
    this.mouthOpenRatio = 0;
    this.telemetryVoiced = false;
    this.telemetryViseme = "sil";
    this.telemetryOpen = 0;
    this.telemetrySpread = 0;
    this.telemetryRound = 0;
    this.smoothMouthSpread = 0;
    this.smoothMouthRound = 0;
    this.showingStillOverride = false;
    this.currentPose = "listening_empathy";
    this.currentSituation = "listening";
    this.rig25d?.interrupt(this.currentGen);
    if (this.root) {
      delete this.root.dataset.action;
      delete this.root.dataset.puppetAction;
      delete this.root.dataset.boardTarget;
      this.root.dataset.pose = "listening_empathy";
      this.root.dataset.situation = "listening";
      this.root.style.setProperty("--speech-level", "0");
      this.root.style.setProperty("--speech-presence", "0");
    }
    if (this.reducedMotion) {
      this.applyStill("anchor");
    } else {
      this.syncSurfaceVisibility();
      this.advanceFrame(0);
    }
  }

  async suspend(_reason: string): Promise<void> {
    this.suspended = true;
    this.stopLoop();
    this.emitStatus({ state: "suspended", tier: "puppet" });
  }

  async resume(): Promise<void> {
    this.suspended = false;
    if (!this.reducedMotion && this.visible && !this.showingStillOverride) {
      this.startLoop();
    }
    this.emitStatus({ state: "ready", tier: "puppet" });
  }

  onStatusChange(cb: (event: VideoDriverStatusEvent) => void): () => void {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  }

  /** Deterministic frame step used both by requestAnimationFrame and headless unit tests. */
  advanceFrame(dtSec: number): PuppetRigSnapshot {
    const dt = Number.isFinite(dtSec) ? clamp(dtSec, 0, 0.1) : 0;
    if (!this.reducedMotion) {
      this.timeSec += dt;
    }
    const snapshot = this.evaluateRig(dt);
    this.lastSnapshot = snapshot;
    if (!this.reducedMotion && !this.showingStillOverride) {
      this.drawSnapshot(snapshot);
    }
    return snapshot;
  }

  getRigSnapshot(): PuppetRigSnapshot | null {
    return this.lastSnapshot;
  }

  getActiveAction(): PuppetActionName | null {
    return this.activeAction?.name ?? null;
  }

  getActiveStill(): StillSlot | "anchor" {
    return this.currentStill;
  }

  getActiveSituation(): Situation {
    return this.currentSituation;
  }

  private startAction(name: PuppetActionName, sourceOneShot: OneShotKind | null): void {
    this.activeAction = {
      name,
      startedAtSec: this.timeSec,
      durationSec: ACTION_DURATIONS_SEC[name],
      sourceOneShot,
    };
    this.advanceFrame(0);
    if (!this.reducedMotion && !this.suspended && this.visible) {
      this.startLoop();
    }
  }

  private resetSmoothChannels(): void {
    this.smoothLeanY = 0;
    this.smoothLeanScale = 1;
    this.smoothLeanX = 0;
    this.smoothHeadTilt = 0;
    this.smoothHeadNod = 0;
    this.smoothEyeLookX = 0;
    this.smoothEyeLookY = 0;
    this.smoothEarPerk = 0;
    this.smoothArmRaise = 0;
  }

  private async loadManifest(
    config: PuppetAvatarRuntimeConfig,
  ): Promise<{ manifest: PuppetManifest; baseUrl: string } | null> {
    if (config.puppet?.manifest) {
      const base =
        config.puppet.baseUrl ??
        (config.puppet.manifestUrl
          ? dirnameUrl(config.puppet.manifestUrl)
          : `/static/avatars/packs/${config.characterId}`);
      return { manifest: config.puppet.manifest, baseUrl: base };
    }
    const manifestUrl =
      config.puppet?.manifestUrl ?? `/static/avatars/packs/${config.characterId}/puppet.json`;
    const baseUrl = config.puppet?.baseUrl ?? dirnameUrl(manifestUrl);
    if (typeof fetch !== "function") return null;
    try {
      const response = await fetch(manifestUrl, { credentials: "same-origin" });
      if (!response.ok) return null;
      const parsed = (await response.json()) as PuppetManifest;
      const validV1 = parsed && parsed.schema_version === 1 && Array.isArray(parsed.layers);
      const validV2 = isPuppetManifestV2(parsed);
      if (!validV1 && !validV2) {
        return null;
      }
      return { manifest: parsed, baseUrl };
    } catch {
      return null;
    }
  }

  private preloadLayerImages(): void {
    if (!this.manifest || typeof Image === "undefined") return;
    if (isPuppetManifestV2(this.manifest)) {
      const seq = this.mountSeq;
      const entries = collectRig25DAssetEntries(this.manifest);
      const requiredEntries = entries.filter((entry) => entry.required);
      this.rig25dRequiredTotal = requiredEntries.length;
      this.rig25dRequiredLoaded = 0;

      if (requiredEntries.length === 0) {
        this.syncSurfaceVisibility();
      }

      for (const entry of entries) {
        const url = resolveAssetUrl(this.baseUrl, entry.src);
        if (!url || this.loadedImages.has(entry.key)) continue;
        const img = new Image();
        img.decoding = "async";
        img.onload = () => {
          if (seq !== this.mountSeq || this.rig25dDegraded) return;
          if (entry.required) {
            this.rig25dRequiredLoaded += 1;
            if (this.rig25dRequiredLoaded >= this.rig25dRequiredTotal) {
              this.syncSurfaceVisibility();
            }
          }
          if (!this.reducedMotion && !this.showingStillOverride) {
            this.renderCurrentFrame();
          }
        };
        img.onerror = () => {
          if (seq !== this.mountSeq || this.rig25dDegraded) return;
          if (entry.required) {
            this.rig25dDegraded = true;
            this.stopLoop();
            this.emitStatus({
              state: "degraded",
              tier: "puppet",
              code: "puppet_assets_failed",
              reason: `2.5D rig layer "${entry.layerId}" failed to load.`,
              fallbackTier: this.hasFallbackLoopClips ? "loop_pack" : "static",
            });
          }
        };
        img.src = url;
        this.loadedImages.set(entry.key, img);
      }
      return;
    }

    for (const layer of this.orderedLayers) {
      const url = resolveAssetUrl(this.baseUrl, layer.src);
      if (!url || this.loadedImages.has(layer.id)) continue;
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        if (!this.reducedMotion && !this.showingStillOverride) {
          this.renderCurrentFrame();
        }
      };
      img.src = url;
      this.loadedImages.set(layer.id, img);
    }
  }

  private motionSpec(): PuppetMotionSpec {
    return {
      ...DEFAULT_PUPPET_MOTION,
      ...(this.manifest?.motion ?? {}),
    };
  }

  private scheduleNextBlink(nowSec: number): void {
    const [minS, maxS] = this.motionSpec().blink_interval_s;
    const lo = Math.max(0.8, minS);
    const hi = Math.max(lo, maxS);
    this.nextBlinkAtSec = nowSec + lo + this.random() * (hi - lo);
  }

  private evaluateRig(dt: number): PuppetRigSnapshot {
    if (this.rig25d) {
      let actionProgress = 0;
      if (this.activeAction && !this.reducedMotion) {
        const elapsed = this.timeSec - this.activeAction.startedAtSec;
        actionProgress = clamp(elapsed / this.activeAction.durationSec, 0, 1);
        if (elapsed >= this.activeAction.durationSec) {
          this.activeAction = null;
          if (this.root) {
            delete this.root.dataset.action;
            delete this.root.dataset.puppetAction;
          }
        }
      }
      const snap = this.rig25d.evaluate({
        dtSec: dt,
        timeSec: this.timeSec,
        situation: this.currentSituation,
        pose: this.currentPose,
        emotion: this.currentEmotion,
        reducedMotion: this.reducedMotion,
        activeStill: this.currentStill,
        activePuppetAction: this.activeAction?.name ?? null,
        actionProgress,
      });
      if (this.root && snap.rig25d) {
        this.root.dataset.classroomAction = snap.rig25d.classroomAction;
        this.root.dataset.yaw = snap.rig25d.headYawDeg.toFixed(1);
        this.root.dataset.viseme = snap.rig25d.activeViseme;
        this.root.dataset.activeView = snap.rig25d.activeView;
      }
      return snap;
    }

    const motion = this.motionSpec();
    const canvas = this.manifest?.canvas ?? { width: 1080, height: 1920 };
    const t = this.timeSec;

    // 1. Speech smoothing, silence gate & viseme-shaped squash-and-stretch
    const speechAttack = this.speechTarget > this.speechSmooth ? 22 : 13;
    const speechAlpha = dt > 0 ? 1 - Math.exp(-speechAttack * dt) : 1;
    this.speechSmooth = this.reducedMotion ? 0 : lerp(this.speechSmooth, this.speechTarget, speechAlpha);
    const shapeAlpha = dt > 0 ? 1 - Math.exp(-18 * dt) : 1;
    this.smoothMouthSpread = this.reducedMotion ? 0 : lerp(this.smoothMouthSpread, this.telemetrySpread, shapeAlpha);
    this.smoothMouthRound = this.reducedMotion ? 0 : lerp(this.smoothMouthRound, this.telemetryRound, shapeAlpha);

    let effectiveSpeech: number;
    if (this.telemetryActive) {
      // True audio-driven silence gate: zero synthetic jaw flapping when silent!
      const voicedOpen = this.telemetryVoiced ? Math.max(this.speechSmooth, this.telemetryOpen) : 0;
      effectiveSpeech = this.reducedMotion ? 0 : voicedOpen;
      this.mouthOpenRatio =
        !this.reducedMotion && this.telemetryVoiced ? clamp(effectiveSpeech * 1.18, 0, 1) : 0;
    } else {
      const speechActive =
        !this.reducedMotion &&
        (this.speechSmooth > 0.04 ||
          this.currentSituation === "speaking" ||
          this.currentSituation === "speaking_board");
      const cadenceFallback =
        !this.reducedMotion &&
        (this.currentSituation === "speaking" || this.currentSituation === "speaking_board") &&
        this.speechSmooth < 0.05
          ? 0.16 + 0.1 * Math.abs(Math.sin(t * 6.8))
          : 0;
      effectiveSpeech = Math.max(this.speechSmooth, cadenceFallback);
      this.mouthOpenRatio = speechActive ? clamp(effectiveSpeech * 1.25, 0, 1) : 0;
    }

    // 2. Blink scheduling
    let blinkClosed = false;
    if (!this.reducedMotion) {
      if (t >= this.nextBlinkAtSec) {
        this.blinkEndAtSec = t + 0.14;
        this.scheduleNextBlink(t + 0.14);
      }
      blinkClosed = t < this.blinkEndAtSec;
    }

    // 3. Situation target posture (Appendix E mapping)
    let targetLeanY = 0;
    let targetLeanScale = 1;
    let targetLeanX = 0;
    let targetHeadTilt = 0;
    let targetHeadNod = 0;
    let targetEyeLookX = 0;
    let targetEyeLookY = 0;
    let targetEarPerk = 0;
    let targetArmRaise = 0;
    let breatheScaleMul = 1;
    let breatheFreqMul = 1;

    switch (this.currentSituation) {
      case "speaking":
        targetLeanY = -12;
        targetLeanScale = 1.032;
        targetHeadTilt = Math.sin(t * 2.1) * 2.8;
        targetHeadNod = Math.sin(t * 4.2) * 2.2;
        targetEarPerk = 3.5;
        breatheScaleMul = 1.45;
        break;
      case "speaking_board":
        targetLeanY = -10;
        targetLeanScale = 1.028;
        targetLeanX = 16;
        targetHeadTilt = 3.8 + Math.sin(t * 2.0) * 1.6;
        targetEyeLookX = 11;
        targetEyeLookY = -2;
        targetArmRaise = 14;
        breatheScaleMul = 1.35;
        break;
      case "listening":
        targetLeanY = -5;
        targetLeanScale = 1.018;
        targetHeadTilt = -2.5;
        targetHeadNod = Math.sin(t * 3.1) * 5.2;
        targetEarPerk = 8.5;
        break;
      case "thinking":
      case "preparing":
      case "review":
        targetLeanY = 2;
        targetLeanScale = 1.005;
        targetHeadTilt = 7.5;
        targetEyeLookX = -9;
        targetEyeLookY = -12;
        targetEarPerk = -4.5;
        targetArmRaise = 8;
        break;
      case "wait":
      case "idle":
      case "paused":
      case "ended":
      case "loading":
      case "frozen":
        breatheFreqMul = 0.85;
        targetHeadTilt = Math.sin(t * 0.65) * 1.3;
        break;
    }

    const poseAlpha = dt > 0 ? 1 - Math.exp(-7.5 * dt) : 1;
    this.smoothLeanY = lerp(this.smoothLeanY, targetLeanY, poseAlpha);
    this.smoothLeanScale = lerp(this.smoothLeanScale, targetLeanScale, poseAlpha);
    this.smoothLeanX = lerp(this.smoothLeanX, targetLeanX, poseAlpha);
    this.smoothHeadTilt = lerp(this.smoothHeadTilt, targetHeadTilt, poseAlpha);
    this.smoothHeadNod = lerp(this.smoothHeadNod, targetHeadNod, poseAlpha);
    this.smoothEyeLookX = lerp(this.smoothEyeLookX, targetEyeLookX, poseAlpha);
    this.smoothEyeLookY = lerp(this.smoothEyeLookY, targetEyeLookY, poseAlpha);
    this.smoothEarPerk = lerp(this.smoothEarPerk, targetEarPerk, poseAlpha);
    this.smoothArmRaise = lerp(this.smoothArmRaise, targetArmRaise, poseAlpha);

    // 4. Active one-shot / companion action evaluation
    let actionProgress = 0;
    let activeParticle: PuppetParticleKind | null = null;
    const actionDeltas = new Map<string, LayerDelta>();
    const addActionDelta = (target: string, patch: Partial<LayerDelta>) => {
      const prev = actionDeltas.get(target) ?? {
        dx: 0,
        dy: 0,
        rotDeg: 0,
        scaleX: 1,
        scaleY: 1,
        opacity: 1,
      };
      actionDeltas.set(target, {
        dx: prev.dx + (patch.dx ?? 0),
        dy: prev.dy + (patch.dy ?? 0),
        rotDeg: prev.rotDeg + (patch.rotDeg ?? 0),
        scaleX: prev.scaleX * (patch.scaleX ?? 1),
        scaleY: prev.scaleY * (patch.scaleY ?? 1),
        opacity: prev.opacity * (patch.opacity ?? 1),
      });
    };

    if (this.activeAction && !this.reducedMotion) {
      const elapsed = t - this.activeAction.startedAtSec;
      const p = clamp(elapsed / this.activeAction.durationSec, 0, 1);
      actionProgress = p;
      if (elapsed >= this.activeAction.durationSec) {
        this.activeAction = null;
        if (this.root) {
          delete this.root.dataset.action;
          delete this.root.dataset.puppetAction;
        }
      } else {
        const name = this.activeAction.name;
        const manifestFrames = this.manifest?.actions?.[name];
        if (manifestFrames && manifestFrames.length > 0) {
          activeParticle = this.applyManifestKeyframes(manifestFrames, p, addActionDelta);
        }
        const proceduralParticle = this.applyProceduralAction(name, p, addActionDelta);
        activeParticle = activeParticle ?? proceduralParticle;
        if (name === "sleepy") {
          breatheFreqMul = 0.52;
          // Heavy droopy eyelids closed through most of sleepy cycle
          if (p > 0.15 && p < 0.88) blinkClosed = true;
        }
      }
    }

    // 5. Breathing + speech bounce (volume-preserving squash-and-stretch)
    const omega = 2 * Math.PI * motion.breathe_hz * breatheFreqMul;
    const breatheSin = this.reducedMotion ? 0 : Math.sin(t * omega);
    const breatheFollowSin = this.reducedMotion ? 0 : Math.sin(t * omega - 0.55);
    const breatheAmp = motion.breathe_amp * breatheScaleMul;

    const speechBounceWave = this.reducedMotion
      ? 0
      : effectiveSpeech * (0.62 + 0.38 * Math.abs(Math.sin(t * 11.5)));
    const stretchY = 1 + breatheSin * breatheAmp + speechBounceWave * motion.squash_max;
    const squashX = 1 / Math.sqrt(Math.max(0.75, stretchY));
    const speechHopY = -speechBounceWave * motion.bounce_px;
    const earJiggle = this.reducedMotion ? 0 : effectiveSpeech * Math.sin(t * 14.5) * 6.5;

    const rootAction = actionDeltas.get("root");
    const layerStates: Record<string, PuppetLayerTransform> = {};

    for (const layer of this.orderedLayers) {
      const pivotX = layer.pivot?.[0] ?? canvas.width * 0.5;
      const pivotY = layer.pivot?.[1] ?? canvas.height * 0.5;

      let dx = 0;
      let dy = 0;
      let rotDeg = 0;
      let scaleX = 1;
      let scaleY = 1;
      let opacity = 1;

      // Base visibility & mood/blink/mouth rules
      let visible = this.resolveLayerVisibility(layer, blinkClosed);

      // Base procedural channels per role / layer id
      const id = layer.id;
      const channels = layer.channels ?? [];
      if (!this.reducedMotion) {
        if (id === "body" || layer.role === "body") {
          dx += this.smoothLeanX + (rootAction?.dx ?? 0);
          dy += this.smoothLeanY + speechHopY - breatheSin * 5 + (rootAction?.dy ?? 0);
          rotDeg += (rootAction?.rotDeg ?? 0);
          scaleX *= this.smoothLeanScale * squashX * (rootAction?.scaleX ?? 1);
          scaleY *= this.smoothLeanScale * stretchY * (rootAction?.scaleY ?? 1);
        } else if (id === "head" || layer.role === "head") {
          dy += this.smoothHeadNod * 0.9 - breatheFollowSin * 3.5;
          rotDeg += this.smoothHeadTilt + this.smoothHeadNod * 0.35;
        } else if (id.startsWith("ear_l") || (layer.role === "ear" && id.endsWith("_l"))) {
          rotDeg += -this.smoothEarPerk - breatheFollowSin * 2.4 - earJiggle;
        } else if (id.startsWith("ear_r") || (layer.role === "ear" && id.endsWith("_r"))) {
          rotDeg += this.smoothEarPerk + breatheFollowSin * 2.4 + earJiggle;
        } else if (channels.includes("swing")) {
          rotDeg += Math.sin(t * omega - 0.7) * 3.5 + earJiggle * 0.5;
        } else if (id.startsWith("arm_r") || (layer.role === "arm" && id.endsWith("_r"))) {
          rotDeg += -this.smoothArmRaise - breatheFollowSin * 2.0;
        } else if (id.startsWith("arm_l") || (layer.role === "arm" && id.endsWith("_l"))) {
          rotDeg += breatheFollowSin * 2.0;
        } else if (id.startsWith("eyes_") || layer.role === "eyes_open" || layer.role === "eyes_closed" || layer.role === "eyes_mood") {
          dx += this.smoothEyeLookX;
          dy += this.smoothEyeLookY;
        } else if (id === "mouth_open" || layer.role === "mouth_open") {
          const visemeScaleY =
            this.telemetryViseme === "fv"
              ? 0.72
              : this.telemetryViseme === "ou"
                ? 0.88
                : this.telemetryViseme === "aa"
                  ? 1.12
                  : 1.0;
          const mScale = (0.52 + this.mouthOpenRatio * 0.68) * visemeScaleY;
          const widthShape = 1 + this.smoothMouthSpread * 0.18 - this.smoothMouthRound * 0.22;
          scaleY *= mScale;
          scaleX *= clamp(widthShape + this.mouthOpenRatio * 0.06, 0.72, 1.24);
          opacity *= clamp(this.mouthOpenRatio * 1.45, 0, 1);
        } else if (id === "accessory" || layer.role === "accessory") {
          dy += -breatheFollowSin * 2.2;
          rotDeg += Math.sin(t * omega - 0.9) * 1.8;
        }

        const specific = actionDeltas.get(id);
        if (specific) {
          dx += specific.dx;
          dy += specific.dy;
          rotDeg += specific.rotDeg;
          scaleX *= specific.scaleX;
          scaleY *= specific.scaleY;
          opacity *= specific.opacity;
        }
      }

      if (opacity <= 0.01) visible = false;

      layerStates[id] = {
        id,
        z: layer.z,
        visible,
        opacity: clamp(opacity, 0, 1),
        dx,
        dy,
        rotDeg,
        scaleX,
        scaleY,
        pivotX,
        pivotY,
      };
    }

    return {
      timeSec: t,
      situation: this.currentSituation,
      pose: this.currentPose,
      emotion: this.currentEmotion,
      activeAction: this.activeAction?.name ?? null,
      actionProgress,
      activeStill: this.currentStill,
      reducedMotion: this.reducedMotion,
      speechLevel: this.speechSmooth,
      mouthOpenRatio: this.mouthOpenRatio,
      blinkClosed,
      activeParticle,
      layers: layerStates,
    };
  }

  private resolveLayerVisibility(layer: PuppetLayerSpec, blinkClosed: boolean): boolean {
    const id = layer.id;
    const role = layer.role;

    // Blink / mood eye resolution
    const isEyesOpen = id === "eyes_open" || role === "eyes_open";
    const isEyesClosed = id === "eyes_closed" || role === "eyes_closed";
    const isEyesMood = role === "eyes_mood" || (id.startsWith("eyes_") && !isEyesOpen && !isEyesClosed);

    if (isEyesClosed) {
      return blinkClosed;
    }

    const moodVariant = this.manifest?.moods?.[this.currentEmotion];
    const hasActiveMoodEye = this.orderedLayers.some((candidate) => {
      if (candidate.id === "eyes_open" || candidate.id === "eyes_closed") return false;
      if (!candidate.id.startsWith("eyes_") && candidate.role !== "eyes_mood") return false;
      if (moodVariant?.showLayers?.includes(candidate.id)) return true;
      return Boolean(candidate.moods?.includes(this.currentEmotion));
    });

    if (isEyesMood) {
      if (blinkClosed) return false;
      if (moodVariant?.showLayers?.includes(id)) return true;
      if (moodVariant?.hideLayers?.includes(id)) return false;
      return Boolean(layer.moods?.includes(this.currentEmotion));
    }

    if (isEyesOpen) {
      if (blinkClosed) return false;
      if (moodVariant?.hideLayers?.includes(id)) return false;
      return !hasActiveMoodEye;
    }

    // Mouth open vs closed resolution
    if (id === "mouth_open" || role === "mouth_open") {
      return this.mouthOpenRatio > 0.08;
    }
    if (id === "mouth_closed" || role === "mouth_closed") {
      const hasMouthOpen = this.layerMap.has("mouth_open");
      return !hasMouthOpen || this.mouthOpenRatio <= 0.14;
    }

    if (moodVariant?.showLayers?.includes(id)) return true;
    if (moodVariant?.hideLayers?.includes(id)) return false;

    return layer.visible !== false;
  }

  private applyManifestKeyframes(
    frames: readonly PuppetActionKeyframe[],
    progress: number,
    addDelta: (target: string, patch: Partial<LayerDelta>) => void,
  ): PuppetParticleKind | null {
    // Group keyframes by target layer and linearly interpolate surrounding frames
    const grouped = new Map<string, PuppetActionKeyframe[]>();
    let particle: PuppetParticleKind | null = null;
    for (const kf of frames) {
      const target = kf.layer ?? "root";
      const list = grouped.get(target) ?? [];
      list.push(kf);
      grouped.set(target, list);
      if (kf.particles && progress >= kf.t - 0.15) {
        particle = kf.particles;
      }
    }

    for (const [target, list] of grouped.entries()) {
      const sorted = [...list].sort((a, b) => a.t - b.t);
      if (sorted.length === 1) {
        const only = sorted[0]!;
        const env = Math.sin(progress * Math.PI);
        addDelta(target, {
          dx: (only.dx ?? 0) * env,
          dy: (only.dy ?? 0) * env,
          rotDeg: (only.rotDeg ?? 0) * env,
          scaleX: lerp(1, only.scaleX ?? 1, env),
          scaleY: lerp(1, only.scaleY ?? 1, env),
          opacity: lerp(1, only.opacity ?? 1, env),
        });
        continue;
      }

      let prev = sorted[0]!;
      let next = sorted[sorted.length - 1]!;
      for (let i = 0; i < sorted.length - 1; i += 1) {
        const a = sorted[i]!;
        const b = sorted[i + 1]!;
        if (progress >= a.t && progress <= b.t) {
          prev = a;
          next = b;
          break;
        }
      }
      const span = Math.max(1e-4, next.t - prev.t);
      const localT = smoothStep(0, 1, (progress - prev.t) / span);
      addDelta(target, {
        dx: lerp(prev.dx ?? 0, next.dx ?? 0, localT),
        dy: lerp(prev.dy ?? 0, next.dy ?? 0, localT),
        rotDeg: lerp(prev.rotDeg ?? 0, next.rotDeg ?? 0, localT),
        scaleX: lerp(prev.scaleX ?? 1, next.scaleX ?? 1, localT),
        scaleY: lerp(prev.scaleY ?? 1, next.scaleY ?? 1, localT),
        opacity: lerp(prev.opacity ?? 1, next.opacity ?? 1, localT),
      });
    }
    return particle;
  }

  private applyProceduralAction(
    name: PuppetActionName,
    p: number,
    addDelta: (target: string, patch: Partial<LayerDelta>) => void,
  ): PuppetParticleKind | null {
    const env = Math.sin(p * Math.PI);
    switch (name) {
      case "celebrate": {
        const hops = Math.abs(Math.sin(p * Math.PI * 2));
        const squash = p < 0.12 ? 0.06 : hops < 0.15 ? 0.05 : -0.04 * hops;
        addDelta("root", {
          dy: -hops * 64,
          scaleX: 1 + squash,
          scaleY: 1 - squash,
        });
        addDelta("head", { rotDeg: Math.sin(p * Math.PI * 4) * 7 });
        addDelta("ear_l", { rotDeg: -14 * hops });
        addDelta("ear_r", { rotDeg: 14 * hops });
        addDelta("arm_l", { rotDeg: 32 * env });
        addDelta("arm_r", { rotDeg: -32 * env });
        return "confetti";
      }
      case "comfort": {
        addDelta("root", {
          dy: 14 * env,
          scaleX: 1 + 0.048 * env,
          scaleY: 1 + 0.048 * env,
        });
        addDelta("head", {
          dy: 18 * env,
          rotDeg: -6.5 * env + Math.sin(p * Math.PI * 2) * 2.5,
        });
        addDelta("ear_l", { rotDeg: 9 * env });
        addDelta("ear_r", { rotDeg: -9 * env });
        addDelta("arm_r", { rotDeg: -14 * env });
        return "hearts";
      }
      case "curious": {
        addDelta("root", { scaleX: 1 + 0.025 * env, scaleY: 1 + 0.025 * env });
        addDelta("head", { rotDeg: 11 * env, dy: -6 * env });
        addDelta("ear_l", { rotDeg: -12 * env });
        addDelta("ear_r", { rotDeg: 5 * env });
        return "sparks";
      }
      case "ack": {
        const nods = Math.sin(p * Math.PI * 2);
        addDelta("head", { dy: Math.max(0, nods) * 22, rotDeg: nods * 4.5 });
        addDelta("ear_l", { rotDeg: -5 * Math.max(0, nods) });
        addDelta("ear_r", { rotDeg: 5 * Math.max(0, nods) });
        return null;
      }
      case "hint": {
        addDelta("head", { rotDeg: -6 * env, dy: -8 * env });
        addDelta("arm_r", { rotDeg: -42 * env, dy: -26 * env });
        addDelta("accessory", { dy: -10 * env, scaleX: 1 + 0.06 * env, scaleY: 1 + 0.06 * env });
        return "idea";
      }
      case "greet": {
        const wave = Math.sin(p * Math.PI * 6) * env;
        addDelta("root", { dy: -22 * env });
        addDelta("head", { rotDeg: 5 * env });
        addDelta("arm_r", { rotDeg: -38 * env + wave * 18, dy: -24 * env });
        addDelta("ear_l", { rotDeg: -10 * env });
        addDelta("ear_r", { rotDeg: 10 * env });
        return "sparks";
      }
      case "farewell": {
        const wave = Math.sin(p * Math.PI * 5) * env;
        addDelta("head", { rotDeg: -5 * env });
        addDelta("arm_r", { rotDeg: -34 * env + wave * 16, dy: -18 * env });
        addDelta("arm_l", { rotDeg: 12 * env });
        return null;
      }
      case "transform": {
        // Charge crouch (0..0.28) -> heroic surge (0.28..0.78) -> proud settle (0.78..1)
        const charge = p < 0.28 ? Math.sin((p / 0.28) * Math.PI) : 0;
        const surge = p >= 0.22 ? Math.sin(clamp((p - 0.22) / 0.78, 0, 1) * Math.PI) : 0;
        addDelta("root", {
          dy: charge * 30 - surge * 58,
          scaleX: 1 + charge * 0.06 + surge * 0.04,
          scaleY: 1 - charge * 0.07 + surge * 0.06,
        });
        addDelta("arm_l", { rotDeg: 38 * surge, dy: -24 * surge });
        addDelta("arm_r", { rotDeg: -36 * surge, dy: -22 * surge });
        addDelta("accessory", {
          scaleX: 1 + 0.18 * surge,
          scaleY: 1 + 0.18 * surge,
          rotDeg: surge * 15,
        });
        return "hex_pulse";
      }
      case "sleepy": {
        const sway = Math.sin(p * Math.PI * 2) * 5.5 * env;
        addDelta("root", { dy: 22 * env, scaleX: 1 + 0.02 * env, scaleY: 1 - 0.03 * env });
        addDelta("head", { dy: 24 * env, rotDeg: 10 * env + sway });
        addDelta("ear_l", { rotDeg: 16 * env });
        addDelta("ear_r", { rotDeg: -16 * env });
        return "zzz";
      }
    }
  }

  private renderCurrentFrame(): void {
    if (this.lastSnapshot && !this.reducedMotion && !this.showingStillOverride) {
      this.drawSnapshot(this.lastSnapshot);
    }
  }

  private drawSnapshot(snapshot: PuppetRigSnapshot): void {
    if (!this.canvas || !this.manifest) return;
    let ctx: CanvasRenderingContext2D | null = null;
    try {
      ctx = this.canvas.getContext("2d");
    } catch {
      return;
    }
    if (!ctx) return;

    const { width, height } = this.manifest.canvas;
    const drawnWidth = Math.round(width * this.renderScale);
    const drawnHeight = Math.round(height * this.renderScale);
    if (this.canvas.width !== drawnWidth || this.canvas.height !== drawnHeight) {
      this.canvas.width = drawnWidth;
      this.canvas.height = drawnHeight;
    }
    // Everything below keeps drawing in the units of the manifest.
    ctx.save();
    if (this.renderScale !== 1) ctx.scale(this.renderScale, this.renderScale);

    if (this.rig25d && snapshot.rig25d) {
      this.rig25d.render(ctx, snapshot, this.loadedImages);
      ctx.restore();
      return;
    }

    ctx.clearRect(0, 0, width, height);

    const moodFilter =
      this.manifest.moods?.[snapshot.emotion]?.filter ?? MOOD_FILTERS[snapshot.emotion] ?? "none";
    if ("filter" in ctx) {
      ctx.filter = moodFilter;
    }

    // Draw each visible layer applying its full ancestor transform chain
    for (const layer of this.orderedLayers) {
      const state = snapshot.layers[layer.id];
      if (!state || !state.visible) continue;
      const img = this.loadedImages.get(layer.id);
      if (!img || !img.complete || img.naturalWidth === 0) continue;

      const chain = this.ancestorChain(layer.id);
      ctx.save();
      ctx.globalAlpha = state.opacity;
      for (const ancestorId of chain) {
        const t = snapshot.layers[ancestorId];
        if (!t) continue;
        ctx.translate(t.pivotX + t.dx, t.pivotY + t.dy);
        if (t.rotDeg !== 0) ctx.rotate(t.rotDeg * DEG_TO_RAD);
        if (t.scaleX !== 1 || t.scaleY !== 1) ctx.scale(t.scaleX, t.scaleY);
        ctx.translate(-t.pivotX, -t.pivotY);
      }
      ctx.drawImage(img, 0, 0, width, height);
      ctx.restore();
    }

    // Draw procedural celebratory / companion particle overlays (uses HSLA, zero hardcoded hex)
    if (snapshot.activeParticle && snapshot.actionProgress > 0 && snapshot.actionProgress < 1) {
      if ("filter" in ctx) ctx.filter = "none";
      this.drawParticles(ctx, width, height, snapshot.activeParticle, snapshot.actionProgress);
    }

    ctx.restore();
  }

  /**
   * Draw no more pixels than the screen shows. The rigs are painted at 1080 x 1920; at the size of
   * a classroom tutor that is ten times what is visible, too much for a laptop without a fast GPU.
   */
  private measureCanvas(): void {
    if (!this.canvas || !this.manifest) return;
    const { width, height } = this.manifest.canvas;
    const covered = Math.max((this.canvas.clientWidth || 0) / width, (this.canvas.clientHeight || 0) / height);
    const shown = covered * (window.devicePixelRatio || 1);
    // Steps of one eighth, so that a small change of size does not reallocate the canvas.
    this.renderScale = shown > 0 ? Math.min(1, Math.ceil(shown * 8) / 8) : 1;
  }

  private ancestorChain(layerId: string): string[] {
    const chain: string[] = [];
    const visited = new Set<string>();
    let cursor: string | null | undefined = layerId;
    while (cursor && !visited.has(cursor)) {
      visited.add(cursor);
      chain.unshift(cursor);
      cursor = this.layerMap.get(cursor)?.parent;
    }
    return chain;
  }

  private drawParticles(
    ctx: CanvasRenderingContext2D,
    w: number,
    h: number,
    kind: PuppetParticleKind,
    p: number,
  ): void {
    const fade = Math.sin(p * Math.PI);
    ctx.save();
    if (kind === "confetti") {
      const count = 18;
      for (let i = 0; i < count; i += 1) {
        const angle = (i / count) * Math.PI * 2 + 0.3;
        const speed = 180 + (i % 4) * 65;
        const x = w * 0.5 + Math.cos(angle) * speed * p;
        const y = h * 0.32 + Math.sin(angle) * speed * p * 0.7 - 120 * p + 220 * p * p;
        const hue = (i * 47 + 15) % 360;
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(p * 6 + i);
        ctx.fillStyle = `hsla(${hue}, 86%, 62%, ${(fade * 0.92).toFixed(3)})`;
        ctx.fillRect(-10, -6, 20, 12);
        ctx.restore();
      }
    } else if (kind === "hearts") {
      for (let i = 0; i < 6; i += 1) {
        const x = w * (0.28 + i * 0.09) + Math.sin(p * 5 + i) * 18;
        const y = h * 0.42 - p * (140 + i * 24);
        const r = 14 + (i % 3) * 4;
        ctx.fillStyle = `hsla(${345 + (i % 2) * 14}, 82%, 72%, ${(fade * 0.78).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(x - r * 0.4, y, r * 0.55, 0, Math.PI * 2);
        ctx.arc(x + r * 0.4, y, r * 0.55, 0, Math.PI * 2);
        ctx.moveTo(x - r * 0.92, y + r * 0.12);
        ctx.lineTo(x, y + r * 1.15);
        ctx.lineTo(x + r * 0.92, y + r * 0.12);
        ctx.fill();
      }
    } else if (kind === "hex_pulse") {
      // Heroic hexagonal energy shield rings expanding from torso/shield center
      const cx = w * 0.5;
      const cy = h * 0.48;
      for (let ring = 0; ring < 3; ring += 1) {
        const rp = clamp(p * 1.35 - ring * 0.16, 0, 1);
        if (rp <= 0 || rp >= 1) continue;
        const radius = 140 + rp * 340;
        const alpha = Math.sin(rp * Math.PI) * 0.75;
        ctx.strokeStyle =
          ring % 2 === 0
            ? `hsla(192, 95%, 64%, ${alpha.toFixed(3)})`
            : `hsla(44, 96%, 62%, ${alpha.toFixed(3)})`;
        ctx.lineWidth = 10 - ring * 2;
        ctx.beginPath();
        for (let s = 0; s < 6; s += 1) {
          const a = (s / 6) * Math.PI * 2 - Math.PI / 6;
          const hx = cx + Math.cos(a) * radius;
          const hy = cy + Math.sin(a) * radius;
          if (s === 0) ctx.moveTo(hx, hy);
          else ctx.lineTo(hx, hy);
        }
        ctx.closePath();
        ctx.stroke();
      }
    } else if (kind === "zzz") {
      ctx.font = "700 44px system-ui, sans-serif";
      for (let i = 0; i < 3; i += 1) {
        const lp = (p + i * 0.28) % 1;
        const x = w * 0.68 + i * 32 + Math.sin(lp * Math.PI * 2) * 14;
        const y = h * 0.34 - lp * 170;
        const alpha = Math.sin(lp * Math.PI) * 0.8;
        ctx.fillStyle = `hsla(222, 65%, 78%, ${alpha.toFixed(3)})`;
        ctx.fillText("Z", x, y);
      }
    } else if (kind === "idea" || kind === "sparks") {
      const cx = kind === "idea" ? w * 0.72 : w * 0.5;
      const cy = kind === "idea" ? h * 0.26 : h * 0.34;
      for (let i = 0; i < 8; i += 1) {
        const a = (i / 8) * Math.PI * 2 + p * 1.4;
        const dist = 42 + p * 85;
        const sx = cx + Math.cos(a) * dist;
        const sy = cy + Math.sin(a) * dist;
        ctx.fillStyle = `hsla(${46 + (i % 3) * 18}, 95%, 66%, ${(fade * 0.9).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(sx, sy, 7 + (i % 2) * 4, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  private startLoop(): void {
    if (this.rafId !== null || this.reducedMotion || this.suspended) return;
    if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") return;
    this.lastRafMs = null;
    const tick = (nowMs: number) => {
      this.rafId = null;
      if (!this.root || this.reducedMotion || this.suspended || !this.visible) return;
      const dtSec = this.lastRafMs === null ? 1 / 60 : (nowMs - this.lastRafMs) / 1000;
      this.lastRafMs = nowMs;
      this.advanceFrame(dtSec);
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  private stopLoop(): void {
    if (this.rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(this.rafId);
    }
    this.rafId = null;
    this.lastRafMs = null;
  }

  private syncSurfaceVisibility(): void {
    const waitingFor25DAssets =
      Boolean(this.rig25d) &&
      typeof Image !== "undefined" &&
      this.rig25dRequiredTotal > 0 &&
      this.rig25dRequiredLoaded < this.rig25dRequiredTotal;
    const showStill = this.reducedMotion || this.showingStillOverride || waitingFor25DAssets;
    if (this.canvas) {
      this.canvas.style.opacity = showStill ? "0" : "1";
    }
    if (this.stillImgs) {
      if (showStill) {
        this.stillImgs[this.activeImgIndex].style.opacity = "1";
      } else {
        this.stillImgs[0].style.opacity = "0";
        this.stillImgs[1].style.opacity = "0";
      }
    }
  }

  private applyStill(desired: StillSlot | "anchor"): void {
    if (!this.root || !this.stillImgs) return;
    const resolved = resolveStillUrl(this.stills, this.anchorImage, desired);
    this.root.dataset.still = resolved.still;
    const unchanged = resolved.still === this.currentStill;
    this.currentStill = resolved.still;
    if (unchanged && (this.reducedMotion || this.showingStillOverride)) {
      this.stillImgs[this.activeImgIndex].style.opacity = "1";
      return;
    }

    const prevIndex = this.activeImgIndex;
    const nextIndex: 0 | 1 = prevIndex === 0 ? 1 : 0;
    const prevImg = this.stillImgs[prevIndex];
    const nextImg = this.stillImgs[nextIndex];
    if (nextImg.getAttribute("src") !== resolved.url) {
      nextImg.src = resolved.url;
    }
    nextImg.style.zIndex = "2";
    prevImg.style.zIndex = "1";
    if (this.reducedMotion || this.showingStillOverride) {
      nextImg.style.opacity = "1";
      prevImg.style.opacity = "0";
    }
    this.activeImgIndex = nextIndex;
  }

  private armReducedStillReset(): void {
    if (this.reducedStillTimer !== null) window.clearTimeout(this.reducedStillTimer);
    this.reducedStillTimer = window.setTimeout(() => {
      this.reducedStillTimer = null;
      this.activeAction = null;
      if (this.root) {
        delete this.root.dataset.action;
        delete this.root.dataset.puppetAction;
      }
      if (this.useSituationMode) {
        this.applyStill(resolveDesiredStill(this.currentSituation, null));
      } else {
        this.applyStill(legacyPoseActionToStill(this.currentPose, null));
      }
    }, 2600);
  }

  private poseToSituation(pose: TutorPose): Situation {
    switch (pose) {
      case "greeting":
      case "lecturing":
        return "speaking";
      case "board_guiding":
        return "speaking_board";
      case "listening_empathy":
        return "listening";
      case "thinking":
        return "thinking";
      case "feedback_reaction":
      case "idle_companion":
        return "idle";
    }
  }

  private emotionToStill(emotion: TutorEmotion): StillSlot | null {
    switch (emotion) {
      case "cheerful":
        return "cheerful";
      case "warm":
      case "concerned":
        return "caring";
      case "curious":
        return "curious";
      case "focused":
        return "focused";
      case "playful":
        return "playful";
      case "neutral":
        return null;
    }
  }

  private attachVisibilityObserver(target: HTMLElement): void {
    if (typeof IntersectionObserver === "undefined") return;
    this.observer?.disconnect();
    this.observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        this.visible = entry.isIntersecting;
        if (!this.visible) {
          this.stopLoop();
        } else if (!this.reducedMotion && !this.suspended && !this.showingStillOverride) {
          this.startLoop();
        }
      },
      { threshold: 0.05 },
    );
    this.observer.observe(target);
  }

  private emitStatus(event: VideoDriverStatusEvent): void {
    for (const listener of this.listeners) listener(event);
  }
}
