import type { AudioLipSyncFrame, ClipSlot, LipSyncViseme, WordTiming } from "./types";

export type AtlasVisemeKey = "sil" | "ih" | "aa" | "oh" | "ou" | "ee";

/** Compact tracked sample per keyframe: [tMs, dx, dy, scale, rotDeg, occluded]. */
export type LipSyncTrackSample = readonly [number, number, number, number, number, number];

export interface LipSyncClipTrack {
  durationMs: number;
  activeStartMs: number;
  activeEndMs: number;
  nativeMouthOpen: boolean;
  tracks: readonly LipSyncTrackSample[];
}

export interface LipSyncRigData {
  schema_version: number;
  characterId: string;
  canvas: { width: number; height: number };
  atlasUrl: string;
  visemes: readonly AtlasVisemeKey[];
  mouth: {
    cx: number;
    cy: number;
    width: number;
    height: number;
    ringRgb: readonly [number, number, number];
  };
  clips: Record<string, LipSyncClipTrack>;
}

export interface SampledTrackPose {
  dx: number;
  dy: number;
  scale: number;
  rotDeg: number;
  occluded: number;
}

export interface LipSyncPlaybackSnapshot {
  activeVideo: HTMLVideoElement | null;
  activeSlot: ClipSlot | null;
  outgoingVideo: HTMLVideoElement | null;
  outgoingSlot: ClipSlot | null;
  /** 1 when fully settled on activeVideo, 0..1 during A/B crossfade. */
  crossfadeProgress: number;
  isSpeakingSituation: boolean;
  hasActiveOneShot: boolean;
  isVisible: boolean;
  isFrozen: boolean;
  isReducedMotion: boolean;
}

export interface LipSyncMicroCadence {
  /** Subtle audio-coupled vertical nod offset in pixels. */
  nodYPx: number;
  /** Subtle emphasis tilt angle in degrees. */
  tiltDeg: number;
  /** Normalized smoothed emphasis boost [0, 1]. */
  emphasis: number;
}

export interface LipSyncRenderDiagnostics {
  ready: boolean;
  activeViseme: AtlasVisemeKey;
  overlayOpacity: number;
  mouthOpen: number;
  occluded: number;
  drawX: number;
  drawY: number;
  drawScale: number;
  drawRotDeg: number;
}

const DEFAULT_VISEME_ORDER: readonly AtlasVisemeKey[] = ["sil", "ih", "aa", "oh", "ou", "ee"];
const TELEMETRY_STALE_MS = 180;
const VISEME_CROSSFADE_MS = 52;
const ANTICIPATION_LEAD_MS = 55;

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/** Resolve an atlas path relative to the directory containing `lipsyncUrl`. */
export function resolveRigRelativeUrl(lipsyncUrl: string, relPath: string): string {
  if (!relPath) return "";
  if (/^(https?:|data:|blob:|\/)/i.test(relPath)) return relPath;
  const qIdx = lipsyncUrl.indexOf("?");
  const basePath = qIdx >= 0 ? lipsyncUrl.slice(0, qIdx) : lipsyncUrl;
  const query = qIdx >= 0 ? lipsyncUrl.slice(qIdx) : "";
  const slash = basePath.lastIndexOf("/");
  const dir = slash >= 0 ? basePath.slice(0, slash + 1) : "";
  return `${dir}${relPath.replace(/^\.?\//, "")}${query}`;
}

/** Linearly interpolate mouth pose [dx, dy, scale, rotDeg, occluded] at `timeMs`. */
export function sampleClipTrack(clip: LipSyncClipTrack | undefined, timeMs: number): SampledTrackPose {
  if (!clip || !clip.tracks || clip.tracks.length === 0) {
    return { dx: 0, dy: 0, scale: 1, rotDeg: 0, occluded: 0 };
  }
  const tracks = clip.tracks;
  if (tracks.length === 1 || timeMs <= tracks[0]![0]) {
    const s = tracks[0]!;
    return { dx: s[1], dy: s[2], scale: s[3], rotDeg: s[4], occluded: s[5] };
  }
  const last = tracks[tracks.length - 1]!;
  if (timeMs >= last[0]) {
    return { dx: last[1], dy: last[2], scale: last[3], rotDeg: last[4], occluded: last[5] };
  }

  // Binary search for bracketing keyframes
  let lo = 0;
  let hi = tracks.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (tracks[mid]![0] <= timeMs) lo = mid;
    else hi = mid;
  }
  const a = tracks[lo]!;
  const b = tracks[hi]!;
  const span = Math.max(1, b[0] - a[0]);
  const t = clamp((timeMs - a[0]) / span, 0, 1);
  return {
    dx: lerp(a[1], b[1], t),
    dy: lerp(a[2], b[2], t),
    scale: lerp(a[3], b[3], t),
    rotDeg: lerp(a[4], b[4], t),
    occluded: lerp(a[5], b[5], t),
  };
}

/** Map 7-viseme AudioLipSyncFrame tag to the 6-tile atlas key plus subtle geometric stretch. */
export function mapVisemeToAtlasKey(viseme: LipSyncViseme): {
  key: AtlasVisemeKey;
  stretchX: number;
  stretchY: number;
} {
  switch (viseme) {
    case "sil":
      return { key: "sil", stretchX: 1, stretchY: 1 };
    case "fv":
      return { key: "ih", stretchX: 1.04, stretchY: 0.78 };
    case "ih":
      return { key: "ih", stretchX: 1, stretchY: 1 };
    case "ee":
      return { key: "ee", stretchX: 1.03, stretchY: 0.96 };
    case "aa":
      return { key: "aa", stretchX: 1, stretchY: 1 };
    case "oh":
      return { key: "oh", stretchX: 0.98, stretchY: 1.02 };
    case "ou":
      return { key: "ou", stretchX: 0.95, stretchY: 1 };
  }
}

/** Heuristic viseme cue for fallback word-timing-only playback (no audio telemetry streaming). */
export function inferWordTimingViseme(text: string, progress01: number): AtlasVisemeKey {
  const clean = text.trim().toLowerCase();
  if (!clean) return "sil";
  if (/[ouôōóǒò]/i.test(clean) || /[我哦喔多国说活过所做错落]/.test(clean)) {
    return progress01 < 0.5 ? "oh" : "ou";
  }
  if (/[uūúǔùü]/i.test(clean) || /[不步数图度出主住书读初]/.test(clean)) {
    return "ou";
  }
  if (/[eiīíǐìēéěè]/i.test(clean) || /[一你里几题比计义理细第]/.test(clean)) {
    return progress01 < 0.55 ? "ee" : "ih";
  }
  if (/[aāáǎà]/i.test(clean) || /[大把那加发查画答法马]/.test(clean)) {
    return "aa";
  }
  // Rhythmic alternation for general CJK/Latin syllables
  const code = clean.charCodeAt(0) % 4;
  if (code === 0) return "aa";
  if (code === 1) return "oh";
  if (code === 2) return "ee";
  return "ih";
}

/**
 * 60fps Canvas mouth compositor overlaid in rigid lockstep over LoopPackVideoDriver's `<video>` pair.
 *
 * - Draws ONLY the feathered art-matched mouth tile (zero full-frame video copy cost).
 * - Uses an offscreen `pw × ph` scratch canvas with `source-atop` so cross-blending between
 *   consecutive visemes preserves exact single-pass elliptical feather alpha (zero double-halo).
 * - Locks cleanly to `"sil"` on silence (hiding unsynchronized mouths on `speak_*` clips, and
 *   rendering at 0 opacity on closed-mouth gesture clips so native frames stay untouched).
 * - Attenuates smoothly by `(1 - occluded)` when hands cross the chin/mouth (`think_chin`, etc.).
 */
export class LoopPackLipSyncCompositor {
  private rig: LipSyncRigData | null = null;
  private atlasImage: HTMLImageElement | null = null;
  private atlasLoaded = false;
  private loadAbort: AbortController | null = null;
  private rafId: number | null = null;
  private running = false;
  private lastRafMs = 0;

  // Offscreen scratch canvas for single-pass viseme cross-blending (pw x ph)
  private blendCanvas: HTMLCanvasElement | null = null;
  // Tiny 16x12 luminance sampler canvas for optional local skin-tone exposure lock
  private sampleCanvas: HTMLCanvasElement | null = null;
  private sampleFrameCounter = 0;
  private localBrightnessGain = 1.0;

  // Real-time audio telemetry & word-timing state
  private lastTelemetryAtMs = -10_000;
  private targetVoiced = false;
  private targetViseme: LipSyncViseme = "sil";
  private targetOpen = 0;
  private targetSpread = 0;
  private targetRound = 0;
  private targetEmphasis = 0;
  private fallbackSpeechLevel = 0;
  private fallbackPhase = 0;

  private wordTimings: WordTiming[] = [];
  private wordTimingsStartMs = 0;

  // Smoothed rendering channels
  private smoothOpen = 0;
  private smoothSpread = 0;
  private smoothRound = 0;
  private smoothEmphasis = 0;
  private smoothOverlayAlpha = 0;
  private prevAtlasViseme: AtlasVisemeKey = "sil";
  private currAtlasViseme: AtlasVisemeKey = "sil";
  private visemeBlendT = 1;
  private visemeStretchX = 1;
  private visemeStretchY = 1;

  // Micro-cadence (head nod / tilt coupled to vocal emphasis)
  private nodPhase = 0;
  private lastCadence: LipSyncMicroCadence = { nodYPx: 0, tiltDeg: 0, emphasis: 0 };
  private lastDiagnostics: LipSyncRenderDiagnostics = {
    ready: false,
    activeViseme: "sil",
    overlayOpacity: 0,
    mouthOpen: 0,
    occluded: 0,
    drawX: 0,
    drawY: 0,
    drawScale: 1,
    drawRotDeg: 0,
  };

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly getPlayback: () => LipSyncPlaybackSnapshot,
    private readonly onCadenceUpdate?: (cadence: LipSyncMicroCadence) => void,
  ) {}

  isReady(): boolean {
    return Boolean(this.rig && this.atlasLoaded);
  }

  getRig(): LipSyncRigData | null {
    return this.rig;
  }

  getActiveWindowMs(slot: ClipSlot): { startMs: number; endMs: number } | null {
    const track = this.rig?.clips?.[slot];
    if (!track) return null;
    if (track.activeEndMs > track.activeStartMs + 800) {
      return { startMs: track.activeStartMs, endMs: track.activeEndMs };
    }
    return null;
  }

  getDiagnostics(): LipSyncRenderDiagnostics {
    return this.lastDiagnostics;
  }

  /** Fetch `lipsync.json` and preload `mouth_atlas.webp`. Safe to call without blocking mount. */
  async load(lipsyncUrl: string): Promise<boolean> {
    this.cancelLoad();
    if (!lipsyncUrl || typeof fetch !== "function") return false;

    const controller = new AbortController();
    this.loadAbort = controller;
    try {
      const response = await fetch(lipsyncUrl, {
        signal: controller.signal,
        credentials: "same-origin",
      });
      if (!response.ok) return false;
      const parsed = (await response.json()) as LipSyncRigData;
      if (
        !parsed ||
        parsed.schema_version !== 1 ||
        !parsed.mouth ||
        !parsed.canvas ||
        !parsed.clips
      ) {
        return false;
      }
      if (controller.signal.aborted) return false;
      this.rig = parsed;
      this.configureCanvasGeometry(parsed);

      const atlasUrl = resolveRigRelativeUrl(lipsyncUrl, parsed.atlasUrl || "mouth_atlas.webp");
      const loaded = await this.loadAtlasImage(atlasUrl, controller.signal);
      if (!loaded || controller.signal.aborted) return false;
      this.atlasLoaded = true;
      this.canvas.style.opacity = "1";
      this.start();
      return true;
    } catch {
      return false;
    } finally {
      if (this.loadAbort === controller) {
        this.loadAbort = null;
      }
    }
  }

  /** Inject an already-loaded rig + atlas directly (useful for deterministic headless unit tests). */
  attachLoadedRig(rig: LipSyncRigData, atlas: HTMLImageElement): void {
    this.rig = rig;
    this.atlasImage = atlas;
    this.atlasLoaded = true;
    this.configureCanvasGeometry(rig);
    this.canvas.style.opacity = "1";
  }

  pushAudioTelemetry(frame: AudioLipSyncFrame, nowMs = Date.now()): void {
    this.lastTelemetryAtMs = nowMs;
    const rms = Number.isFinite(frame.rms) ? clamp(frame.rms, 0, 1) : 0;
    const open = Number.isFinite(frame.open) ? clamp(frame.open, 0, 1) : 0;
    const spread = Number.isFinite(frame.spread) ? clamp(frame.spread, 0, 1) : 0;
    const round = Number.isFinite(frame.round) ? clamp(frame.round, 0, 1) : 0;
    const emphasis = Number.isFinite(frame.emphasis) ? clamp(frame.emphasis, 0, 1) : 0;

    if (frame.playing === false) {
      this.targetVoiced = false;
      this.targetViseme = "sil";
      this.targetOpen = 0;
      this.targetSpread = 0;
      this.targetRound = 0;
      this.targetEmphasis = 0;
      return;
    }

    // Hysteresis silence gate prevents lip chatter on breath noise while closing cleanly on pauses
    if (this.targetVoiced) {
      this.targetVoiced = frame.voiced || open >= 0.055 || rms >= 0.035;
    } else {
      this.targetVoiced = frame.voiced || open >= 0.09 || rms >= 0.048;
    }

    if (!this.targetVoiced || frame.viseme === "sil") {
      this.targetViseme = "sil";
      this.targetOpen = 0;
      this.targetSpread = 0;
      this.targetRound = 0;
      this.targetEmphasis = emphasis * 0.25;
      return;
    }

    let resolvedViseme: Exclude<LipSyncViseme, "sil"> = frame.viseme;
    if (frame.visemeWeights && resolvedViseme !== "fv") {
      const w = frame.visemeWeights;
      const candidates: Array<[Exclude<LipSyncViseme, "sil">, number | undefined]> = [
        ["aa", w.aa],
        ["ih", w.ii],
        ["ou", w.uu],
        ["ee", w.ee],
        ["oh", w.oo],
      ];
      let bestViseme: Exclude<LipSyncViseme, "sil"> = resolvedViseme;
      let bestWeight = 0.08;
      for (const [vis, weight] of candidates) {
        if (typeof weight === "number" && Number.isFinite(weight) && weight > bestWeight) {
          bestWeight = weight;
          bestViseme = vis;
        }
      }
      resolvedViseme = bestViseme;
    }

    this.targetViseme = resolvedViseme;
    this.targetOpen = Math.max(open, rms * 0.65);
    this.targetSpread = spread;
    this.targetRound = round;
    this.targetEmphasis = emphasis;
  }

  pushWordTimings(timings: WordTiming[], startAtMs?: number): void {
    this.wordTimings = Array.isArray(timings) ? [...timings] : [];
    const nowEpoch = Date.now();
    if (typeof startAtMs !== "number" || !Number.isFinite(startAtMs)) {
      this.wordTimingsStartMs = nowEpoch;
      return;
    }
    // Defensively normalize monotonic performance.now() timestamps into the Date.now() epoch domain
    // so both performance.now() and Date.now() callers keep exact sub-ms word alignment.
    if (
      Math.abs(nowEpoch - startAtMs) > 86_400_000 &&
      startAtMs >= 0 &&
      startAtMs < 1_000_000_000_000 &&
      typeof performance !== "undefined" &&
      typeof performance.now === "function"
    ) {
      this.wordTimingsStartMs = nowEpoch + (startAtMs - performance.now());
      return;
    }
    this.wordTimingsStartMs = startAtMs;
  }

  pushSpeechLevel(level: number, nowMs = Date.now()): void {
    const clamped = Number.isFinite(level) ? clamp(level, 0, 1) : 0;
    this.fallbackSpeechLevel = clamped;
    // Only drive targets from scalar level if real-time formant telemetry is not streaming
    if (nowMs - this.lastTelemetryAtMs < TELEMETRY_STALE_MS) return;

    if (clamped < 0.045) {
      this.targetVoiced = false;
      this.targetViseme = "sil";
      this.targetOpen = 0;
      this.targetSpread = 0;
      this.targetRound = 0;
      this.targetEmphasis = 0;
      return;
    }

    this.targetVoiced = true;
    this.targetOpen = clamp(clamped * 1.15, 0.08, 1);
    this.targetEmphasis = clamp((clamped - 0.35) * 1.4, 0, 1);
    this.fallbackPhase += 0.32;
    if (clamped >= 0.56) {
      this.targetViseme = "aa";
      this.targetRound = 0.25;
      this.targetSpread = 0.2;
    } else if (clamped >= 0.28) {
      const cyc = Math.floor(this.fallbackPhase) % 3;
      this.targetViseme = cyc === 0 ? "oh" : cyc === 1 ? "ee" : "ou";
      this.targetRound = this.targetViseme === "ou" ? 0.8 : this.targetViseme === "oh" ? 0.5 : 0.1;
      this.targetSpread = this.targetViseme === "ee" ? 0.75 : 0.2;
    } else {
      this.targetViseme = "ih";
      this.targetRound = 0.15;
      this.targetSpread = 0.35;
    }
  }

  resetSpeech(): void {
    this.targetVoiced = false;
    this.targetViseme = "sil";
    this.targetOpen = 0;
    this.targetSpread = 0;
    this.targetRound = 0;
    this.targetEmphasis = 0;
    this.fallbackSpeechLevel = 0;
    this.wordTimings = [];
    this.smoothOpen = 0;
    this.smoothSpread = 0;
    this.smoothRound = 0;
    this.smoothEmphasis = 0;
    this.smoothOverlayAlpha = 0;
    this.prevAtlasViseme = "sil";
    this.currAtlasViseme = "sil";
    this.visemeBlendT = 1;
    this.lastCadence = { nodYPx: 0, tiltDeg: 0, emphasis: 0 };
    this.onCadenceUpdate?.(this.lastCadence);
    this.clearCanvas();
  }

  start(): void {
    if (this.running || !this.rig || !this.atlasLoaded) return;
    if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") return;
    this.running = true;
    this.lastRafMs = 0;
    const tick = (rafNow: number) => {
      if (!this.running) return;
      const dtMs = this.lastRafMs > 0 ? clamp(rafNow - this.lastRafMs, 1, 64) : 16.67;
      this.lastRafMs = rafNow;
      this.stepAndRender(dtMs, Date.now());
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  stop(): void {
    this.running = false;
    if (this.rafId !== null && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(this.rafId);
    }
    this.rafId = null;
  }

  dispose(): void {
    this.cancelLoad();
    this.stop();
    this.resetSpeech();
    this.atlasImage = null;
    this.atlasLoaded = false;
    this.rig = null;
    this.blendCanvas = null;
    this.sampleCanvas = null;
  }

  /** Deterministic frame update + draw (callable from RAF or unit tests). */
  stepAndRender(dtMs: number, nowMs = Date.now()): LipSyncRenderDiagnostics {
    const playback = this.getPlayback();
    if (!this.rig || !this.atlasLoaded || !this.atlasImage) {
      this.lastDiagnostics = {
        ready: false,
        activeViseme: "sil",
        overlayOpacity: 0,
        mouthOpen: 0,
        occluded: 0,
        drawX: 0,
        drawY: 0,
        drawScale: 1,
        drawRotDeg: 0,
      };
      return this.lastDiagnostics;
    }

    if (playback.isReducedMotion || !playback.isVisible || playback.isFrozen) {
      this.clearCanvas();
      this.lastDiagnostics = {
        ready: true,
        activeViseme: "sil",
        overlayOpacity: 0,
        mouthOpen: 0,
        occluded: 0,
        drawX: this.rig.mouth.cx,
        drawY: this.rig.mouth.cy,
        drawScale: 1,
        drawRotDeg: 0,
      };
      return this.lastDiagnostics;
    }

    const dtSec = clamp(dtMs / 1000, 0.001, 0.08);

    // 1. Decay stale telemetry cleanly back to closed silence so mouth never freezes open
    const telemetryFresh = nowMs - this.lastTelemetryAtMs <= TELEMETRY_STALE_MS;
    let desiredViseme: LipSyncViseme = this.targetViseme;
    let desiredOpen = this.targetOpen;
    let desiredSpread = this.targetSpread;
    let desiredRound = this.targetRound;
    let desiredEmphasis = this.targetEmphasis;
    let isAudiblySpeaking = this.targetVoiced;

    if (!telemetryFresh && this.fallbackSpeechLevel < 0.045) {
      // Check co-articulation word timing lookahead / fallback
      const timingCue = this.evaluateWordTimingCue(nowMs);
      if (timingCue) {
        isAudiblySpeaking = timingCue.voiced;
        desiredViseme = timingCue.viseme;
        desiredOpen = timingCue.open;
        desiredSpread = timingCue.viseme === "ee" ? 0.6 : 0.2;
        desiredRound = timingCue.viseme === "ou" ? 0.75 : timingCue.viseme === "oh" ? 0.45 : 0.1;
        desiredEmphasis = timingCue.voiced ? 0.25 : 0;
      } else {
        isAudiblySpeaking = false;
        desiredViseme = "sil";
        desiredOpen = 0;
        desiredSpread = 0;
        desiredRound = 0;
        desiredEmphasis = 0;
      }
    } else if (!isAudiblySpeaking) {
      // Subtle pre-speech co-articulation (55ms anticipation before next word starts)
      const anticipation = this.evaluateWordAnticipation(nowMs);
      if (anticipation > 0) {
        isAudiblySpeaking = true;
        desiredViseme = "ih";
        desiredOpen = Math.max(desiredOpen, anticipation * 0.16);
      }
    }

    // 2. Smooth attack/release envelopes (fast 35ms open, organic 75ms close)
    const openRate = desiredOpen > this.smoothOpen ? 28 : 14;
    const openAlpha = 1 - Math.exp(-openRate * dtSec);
    this.smoothOpen = lerp(this.smoothOpen, desiredOpen, openAlpha);
    this.smoothSpread = lerp(this.smoothSpread, desiredSpread, 1 - Math.exp(-18 * dtSec));
    this.smoothRound = lerp(this.smoothRound, desiredRound, 1 - Math.exp(-18 * dtSec));
    this.smoothEmphasis = lerp(
      this.smoothEmphasis,
      desiredEmphasis,
      1 - Math.exp(-(desiredEmphasis > this.smoothEmphasis ? 16 : 7) * dtSec),
    );

    // Resolve target atlas viseme key and advance 52ms crossfade when viseme switches
    const mapped = mapVisemeToAtlasKey(isAudiblySpeaking || this.smoothOpen >= 0.04 ? desiredViseme : "sil");
    if (mapped.key !== this.currAtlasViseme) {
      this.prevAtlasViseme = this.currAtlasViseme;
      this.currAtlasViseme = mapped.key;
      this.visemeBlendT = 0;
    } else if (this.visemeBlendT < 1) {
      this.visemeBlendT = clamp(this.visemeBlendT + dtMs / VISEME_CROSSFADE_MS, 0, 1);
    }
    this.visemeStretchX = lerp(this.visemeStretchX, mapped.stretchX, 1 - Math.exp(-22 * dtSec));
    this.visemeStretchY = lerp(this.visemeStretchY, mapped.stretchY, 1 - Math.exp(-22 * dtSec));

    // 3. Update audio-coupled micro-head cadence (emphasis nods + subtle organic sway)
    this.nodPhase += dtSec * (3.8 + this.smoothEmphasis * 2.4);
    const activeSpeakFactor = isAudiblySpeaking ? clamp(this.smoothOpen * 1.4, 0, 1) : 0;
    const nextNodY = activeSpeakFactor * (Math.sin(this.nodPhase) * 1.15 + this.smoothEmphasis * 1.1);
    const nextTiltDeg = activeSpeakFactor * Math.sin(this.nodPhase * 0.52) * (0.42 + this.smoothEmphasis * 0.35);
    if (
      Math.abs(nextNodY - this.lastCadence.nodYPx) > 0.03 ||
      Math.abs(nextTiltDeg - this.lastCadence.tiltDeg) > 0.015 ||
      Math.abs(this.smoothEmphasis - this.lastCadence.emphasis) > 0.015
    ) {
      this.lastCadence = {
        nodYPx: nextNodY,
        tiltDeg: nextTiltDeg,
        emphasis: this.smoothEmphasis,
      };
      this.onCadenceUpdate?.(this.lastCadence);
    }

    // 4. Sample tracked mouth pose from active clip (and blend smoothly during A/B crossfade)
    const activeTrack = playback.activeSlot ? this.rig.clips[playback.activeSlot] : undefined;
    const activeTimeMs = (playback.activeVideo?.currentTime ?? 0) * 1000;
    let pose = sampleClipTrack(activeTrack, activeTimeMs);
    let nativeMouthOpen = Boolean(activeTrack?.nativeMouthOpen);

    if (
      playback.crossfadeProgress < 0.99 &&
      playback.outgoingSlot &&
      playback.outgoingSlot !== playback.activeSlot
    ) {
      const outTrack = this.rig.clips[playback.outgoingSlot];
      const outTimeMs = (playback.outgoingVideo?.currentTime ?? 0) * 1000;
      const outPose = sampleClipTrack(outTrack, outTimeMs);
      const t = clamp(playback.crossfadeProgress, 0, 1);
      const jumpDist = Math.hypot(pose.dx - outPose.dx, pose.dy - outPose.dy);
      pose = {
        dx: lerp(outPose.dx, pose.dx, t),
        dy: lerp(outPose.dy, pose.dy, t),
        scale: lerp(outPose.scale, pose.scale, t),
        rotDeg: lerp(outPose.rotDeg, pose.rotDeg, t),
        occluded: Math.max(
          lerp(outPose.occluded, pose.occluded, t),
          jumpDist > 22 ? Math.sin(t * Math.PI) * 0.65 : 0,
        ),
      };
      nativeMouthOpen = nativeMouthOpen || Boolean(outTrack?.nativeMouthOpen);
    }

    // 5. Compute overlay opacity:
    // - On nativeMouthOpen clips (speak_*): ALWAYS cover with synchronized viseme (or 'sil' when silent)
    //   so baked unsynchronized video mouth never leaks through pauses or mismatches speech!
    // - On naturally closed-mouth clips (nod_yes, hint_finger, react_praise, board_point, etc.):
    //   0 opacity during silence (100% untouched video!), instant smooth ramp to 1 at t=0 of speech!
    // - On strong 3/4 head turns (|dx| / canvasW > 0.045), apply horizontal perspective foreshortening
    //   and attenuate extreme profile turns so the feathered tile never overflows the turned jawline.
    const canvasW = Math.max(1, this.rig.canvas.width || 576);
    const absDxNorm = Math.abs(pose.dx) / canvasW;
    const yawForeshortenX =
      absDxNorm > 0.045 ? clamp(1 - (absDxNorm - 0.045) * 4.4, 0.6, 1) : 1;
    const yawVisibility =
      absDxNorm > 0.095 ? clamp(1 - (absDxNorm - 0.095) / 0.055, 0, 1) : 1;
    const visibilityFactor = clamp(1 - pose.occluded, 0, 1) * (nativeMouthOpen ? 1 : yawVisibility);
    const desiredOverlayAlpha = nativeMouthOpen
      ? visibilityFactor
      : isAudiblySpeaking || this.smoothOpen >= 0.03
        ? clamp(Math.max(isAudiblySpeaking ? 1 : 0, this.smoothOpen * 6.5), 0, 1) * visibilityFactor
        : 0;
    const alphaRate = desiredOverlayAlpha > this.smoothOverlayAlpha ? 32 : 18;
    this.smoothOverlayAlpha = lerp(
      this.smoothOverlayAlpha,
      desiredOverlayAlpha,
      1 - Math.exp(-alphaRate * dtSec),
    );

    const drawX = this.rig.mouth.cx + pose.dx;
    const drawY = this.rig.mouth.cy + pose.dy;

    // 6. Render feathered viseme onto canvas
    const ctx = this.safeGet2dContext(this.canvas);
    if (!ctx) {
      this.lastDiagnostics = {
        ready: true,
        activeViseme: this.currAtlasViseme,
        overlayOpacity: this.smoothOverlayAlpha,
        mouthOpen: this.smoothOpen,
        occluded: pose.occluded,
        drawX,
        drawY,
        drawScale: pose.scale,
        drawRotDeg: pose.rotDeg,
      };
      return this.lastDiagnostics;
    }

    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);

    if (this.smoothOverlayAlpha > 0.015) {
      // Optional 15 Hz subtle local exposure lock against the live video mouth region
      this.sampleFrameCounter = (this.sampleFrameCounter + 1) % 4;
      if (this.sampleFrameCounter === 0 && playback.activeVideo) {
        this.updateLocalExposureGain(playback.activeVideo, drawX, drawY);
      }

      const pw = this.rig.mouth.width;
      const ph = this.rig.mouth.height;
      const visemes = this.rig.visemes?.length ? this.rig.visemes : DEFAULT_VISEME_ORDER;
      const currIdx = Math.max(0, visemes.indexOf(this.currAtlasViseme));
      const prevIdx = Math.max(0, visemes.indexOf(this.prevAtlasViseme));

      // Subtle elastic mouth-shape modulation strictly bounded to avoid feather border stretch
      const dynScaleX =
        this.currAtlasViseme === "sil"
          ? 1
          : clamp(this.visemeStretchX * (0.97 + this.smoothSpread * 0.08 - this.smoothRound * 0.07), 0.9, 1.1);
      const dynScaleY =
        this.currAtlasViseme === "sil"
          ? 1
          : clamp(this.visemeStretchY * (0.92 + this.smoothOpen * 0.16), 0.86, 1.12);

      const totalScaleX = pose.scale * dynScaleX * yawForeshortenX;
      const totalScaleY = pose.scale * dynScaleY;

      ctx.save();
      ctx.globalAlpha = clamp(this.smoothOverlayAlpha, 0, 1);
      if ("filter" in ctx && Math.abs(this.localBrightnessGain - 1.0) > 0.015) {
        ctx.filter = `brightness(${this.localBrightnessGain.toFixed(3)})`;
      }
      ctx.translate(drawX, drawY);
      if (Math.abs(pose.rotDeg) > 0.04) {
        ctx.rotate((pose.rotDeg * Math.PI) / 180);
      }
      if (Math.abs(totalScaleX - 1) > 0.002 || Math.abs(totalScaleY - 1) > 0.002) {
        ctx.scale(totalScaleX, totalScaleY);
      }

      if (this.visemeBlendT >= 0.98 || prevIdx === currIdx) {
        ctx.drawImage(this.atlasImage, currIdx * pw, 0, pw, ph, -pw * 0.5, -ph * 0.5, pw, ph);
      } else {
        const blended = this.composeBlendedTile(prevIdx, currIdx, pw, ph, this.visemeBlendT);
        if (blended) {
          ctx.drawImage(blended, 0, 0, pw, ph, -pw * 0.5, -ph * 0.5, pw, ph);
        } else {
          ctx.drawImage(this.atlasImage, currIdx * pw, 0, pw, ph, -pw * 0.5, -ph * 0.5, pw, ph);
        }
      }
      ctx.restore();
    }

    this.lastDiagnostics = {
      ready: true,
      activeViseme: this.currAtlasViseme,
      overlayOpacity: this.smoothOverlayAlpha,
      mouthOpen: this.smoothOpen,
      occluded: pose.occluded,
      drawX,
      drawY,
      drawScale: pose.scale,
      drawRotDeg: pose.rotDeg,
    };
    return this.lastDiagnostics;
  }

  private configureCanvasGeometry(rig: LipSyncRigData): void {
    const w = rig.canvas.width || 576;
    const h = rig.canvas.height || 1024;
    if (this.canvas.width !== w) this.canvas.width = w;
    if (this.canvas.height !== h) this.canvas.height = h;
    if (typeof document !== "undefined") {
      const blend = document.createElement("canvas");
      blend.width = rig.mouth.width;
      blend.height = rig.mouth.height;
      this.blendCanvas = blend;

      const sampler = document.createElement("canvas");
      sampler.width = 16;
      sampler.height = 12;
      this.sampleCanvas = sampler;
    }
  }

  private composeBlendedTile(
    prevIdx: number,
    currIdx: number,
    pw: number,
    ph: number,
    blendT: number,
  ): HTMLCanvasElement | null {
    if (!this.blendCanvas || !this.atlasImage) return null;
    const bctx = this.safeGet2dContext(this.blendCanvas);
    if (!bctx) return null;
    if (this.blendCanvas.width !== pw) this.blendCanvas.width = pw;
    if (this.blendCanvas.height !== ph) this.blendCanvas.height = ph;

    bctx.save();
    bctx.globalCompositeOperation = "source-over";
    bctx.globalAlpha = 1;
    bctx.clearRect(0, 0, pw, ph);
    bctx.drawImage(this.atlasImage, prevIdx * pw, 0, pw, ph, 0, 0, pw, ph);
    // source-atop crossfades ONLY RGB pixels inside the exact single-pass elliptical feather mask!
    bctx.globalCompositeOperation = "source-atop";
    bctx.globalAlpha = clamp(blendT, 0, 1);
    bctx.drawImage(this.atlasImage, currIdx * pw, 0, pw, ph, 0, 0, pw, ph);
    bctx.restore();
    return this.blendCanvas;
  }

  private updateLocalExposureGain(video: HTMLVideoElement, drawX: number, drawY: number): void {
    if (!this.rig || !this.sampleCanvas || video.readyState < 2) return;
    const sctx = this.safeGet2dContext(this.sampleCanvas);
    if (!sctx || typeof sctx.getImageData !== "function") return;
    const pw = this.rig.mouth.width;
    const ph = this.rig.mouth.height;
    const sx = clamp(drawX - pw * 0.5, 0, Math.max(0, this.rig.canvas.width - pw));
    const sy = clamp(drawY - ph * 0.5, 0, Math.max(0, this.rig.canvas.height - ph));
    try {
      sctx.drawImage(video, sx, sy, pw, ph, 0, 0, 16, 12);
      const data = sctx.getImageData(0, 0, 16, 12).data;
      // Sample only the outer 1-pixel perimeter (skin ring around mouth, avoiding lips/interior)
      let sumLuma = 0;
      let count = 0;
      for (let y = 0; y < 12; y += 1) {
        for (let x = 0; x < 16; x += 1) {
          if (x > 1 && x < 14 && y > 1 && y < 10) continue;
          const idx = (y * 16 + x) * 4;
          sumLuma += 0.299 * data[idx]! + 0.587 * data[idx + 1]! + 0.114 * data[idx + 2]!;
          count += 1;
        }
      }
      if (count === 0) return;
      const curLuma = sumLuma / count;
      const [rr, rg, rb] = this.rig.mouth.ringRgb;
      const refLuma = Math.max(20, 0.299 * rr + 0.587 * rg + 0.114 * rb);
      const rawGain = clamp(curLuma / refLuma, 0.92, 1.08);
      this.localBrightnessGain = lerp(this.localBrightnessGain, rawGain, 0.25);
    } catch {
      // Cross-origin or headless DOM without pixel readback: stay cleanly at neutral gain 1.0
      this.localBrightnessGain = 1.0;
    }
  }

  private evaluateWordTimingCue(
    nowMs: number,
  ): { voiced: boolean; viseme: LipSyncViseme; open: number } | null {
    if (this.wordTimings.length === 0) return null;
    const elapsed = nowMs - this.wordTimingsStartMs;
    if (elapsed < 0) return null;
    for (const word of this.wordTimings) {
      const start = word.offsetMs;
      const end = word.offsetMs + Math.max(40, word.durationMs);
      if (elapsed >= start && elapsed <= end) {
        const p = clamp((elapsed - start) / Math.max(1, end - start), 0, 1);
        const env = Math.sin(p * Math.PI);
        return {
          voiced: env > 0.12,
          viseme: inferWordTimingViseme(word.text, p),
          open: clamp(0.16 + env * 0.58, 0, 0.85),
        };
      }
    }
    return null;
  }

  private evaluateWordAnticipation(nowMs: number): number {
    if (this.wordTimings.length === 0) return 0;
    const elapsed = nowMs - this.wordTimingsStartMs;
    for (const word of this.wordTimings) {
      const gap = word.offsetMs - elapsed;
      if (gap > 0 && gap <= ANTICIPATION_LEAD_MS) {
        return clamp(1 - gap / ANTICIPATION_LEAD_MS, 0, 1);
      }
    }
    return 0;
  }

  private loadAtlasImage(url: string, signal: AbortSignal): Promise<boolean> {
    if (typeof Image === "undefined") return Promise.resolve(false);
    return new Promise<boolean>((resolve) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        if (signal.aborted) {
          resolve(false);
          return;
        }
        this.atlasImage = img;
        resolve(true);
      };
      img.onerror = () => resolve(false);
      img.src = url;
    });
  }

  private cancelLoad(): void {
    if (this.loadAbort) {
      this.loadAbort.abort();
      this.loadAbort = null;
    }
  }

  private clearCanvas(): void {
    const ctx = this.safeGet2dContext(this.canvas);
    ctx?.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  private safeGet2dContext(canvas: HTMLCanvasElement): CanvasRenderingContext2D | null {
    if (!canvas || typeof canvas.getContext !== "function") return null;
    try {
      return canvas.getContext("2d");
    } catch {
      return null;
    }
  }
}
