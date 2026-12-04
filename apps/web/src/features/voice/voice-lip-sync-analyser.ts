// Apache-2.0 — Original real-audio Web Audio lip-sync & vowel viseme analyser.
import type {
  AudioLipSyncFrame,
  LipSyncViseme,
  VisemeWeights,
} from "@companion-space/avatar-engine/types";

export const SILENT_VISEME_WEIGHTS: Readonly<VisemeWeights> = Object.freeze({
  closed: 1,
  aa: 0,
  ii: 0,
  uu: 0,
  ee: 0,
  oo: 0,
});

export const SILENT_VOICE_LIPSYNC_FRAME: Readonly<AudioLipSyncFrame> = Object.freeze({
  rms: 0,
  open: 0,
  spread: 0,
  round: 0,
  sibilant: 0,
  viseme: "sil",
  voiced: false,
  emphasis: 0,
  audioTimeMs: 0,
  visemeWeights: SILENT_VISEME_WEIGHTS,
  playing: false,
});

export function createSilentLipSyncFrame(gen?: number): AudioLipSyncFrame {
  const frame: AudioLipSyncFrame = {
    rms: 0,
    open: 0,
    spread: 0,
    round: 0,
    sibilant: 0,
    viseme: "sil",
    voiced: false,
    emphasis: 0,
    audioTimeMs: 0,
    visemeWeights: { closed: 1, aa: 0, ii: 0, uu: 0, ee: 0, oo: 0 },
    playing: false,
  };
  if (gen !== undefined) {
    frame.gen = gen;
  }
  return frame;
}

export interface VoiceLipSyncOptions {
  /** RMS threshold above which the speech gate opens. */
  openThreshold?: number;
  /** RMS threshold below which the speech gate begins closing hangover. */
  closeThreshold?: number;
  /** Milliseconds to hold voiced state across brief stop-consonant closures. */
  hangoverMs?: number;
  /** Fast onset smoothing factor in [0..1] for low sound-start -> mouth-motion latency. */
  attack?: number;
  /** Release smoothing factor in [0..1] during voiced speech. */
  release?: number;
  /** Rapid closure smoothing factor in [0..1] during unvoiced pauses. */
  silenceRelease?: number;
}

export interface AnalyzeFrameContext {
  playing?: boolean;
  gen?: number;
}

const DEFAULT_OPEN_THRESHOLD = 0.02;
const DEFAULT_CLOSE_THRESHOLD = 0.011;
const DEFAULT_HANGOVER_MS = 55;
const DEFAULT_ATTACK = 0.64;
const DEFAULT_RELEASE = 0.32;
const DEFAULT_SILENCE_RELEASE = 0.72;

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return value < 0 ? 0 : value > 1 ? 1 : value;
}

function approach(prev: number, target: number, attack: number, release: number): number {
  const coeff = target >= prev ? attack : release;
  const next = prev + (target - prev) * coeff;
  return next < 0.004 ? 0 : next;
}

function computeBandRms(
  freqDb: Float32Array,
  sampleRate: number,
  fftSize: number,
  lowHz: number,
  highHz: number,
): number {
  const binHz = sampleRate / fftSize;
  if (!(binHz > 0) || !freqDb.length) return 0;
  const start = Math.max(1, Math.floor(lowHz / binHz));
  const end = Math.min(freqDb.length - 1, Math.ceil(highHz / binHz));
  if (end < start) return 0;
  let powerSum = 0;
  let bins = 0;
  for (let idx = start; idx <= end; idx += 1) {
    const db = freqDb[idx];
    if (Number.isFinite(db) && db > -100) {
      const mag = Math.pow(10, db / 20);
      powerSum += mag * mag;
    }
    bins += 1;
  }
  return bins > 0 ? Math.sqrt(powerSum / bins) : 0;
}

function computeTimeFeatures(samples: Float32Array): { rms: number; zcr: number } {
  const len = samples.length;
  if (!len) return { rms: 0, zcr: 0 };
  let sumSq = 0;
  let zeroCrossings = 0;
  let prev = samples[0] ?? 0;
  sumSq += prev * prev;
  for (let idx = 1; idx < len; idx += 1) {
    const cur = samples[idx] ?? 0;
    sumSq += cur * cur;
    if ((cur >= 0 && prev < 0) || (cur < 0 && prev >= 0)) {
      zeroCrossings += 1;
    }
    prev = cur;
  }
  return {
    rms: Math.sqrt(sumSq / len),
    zcr: len > 1 ? zeroCrossings / (len - 1) : 0,
  };
}

/**
 * Live Web Audio spectral-formant lip-sync analyser.
 * Extracts real-time RMS energy + 5 vowel viseme weights (`aa`, `ii`, `uu`, `ee`, `oo`)
 * plus `closed` on silence/pauses directly from active playing audio.
 */
export class VoiceLipSyncAnalyser {
  private readonly openThreshold: number;
  private readonly closeThreshold: number;
  private readonly hangoverMs: number;
  private readonly attack: number;
  private readonly release: number;
  private readonly silenceRelease: number;

  private voiced = false;
  private lastAboveCloseMs = -Infinity;
  private slowRms = 0;

  private prevOpen = 0;
  private prevSpread = 0;
  private prevRound = 0;
  private prevSibilant = 0;
  private prevEmphasis = 0;

  private prevWeights: VisemeWeights = { closed: 1, aa: 0, ii: 0, uu: 0, ee: 0, oo: 0 };

  private timeBuf: Float32Array<ArrayBuffer> | null = null;
  private freqBuf: Float32Array<ArrayBuffer> | null = null;

  constructor(options: VoiceLipSyncOptions = {}) {
    this.openThreshold = options.openThreshold ?? DEFAULT_OPEN_THRESHOLD;
    this.closeThreshold = options.closeThreshold ?? DEFAULT_CLOSE_THRESHOLD;
    this.hangoverMs = options.hangoverMs ?? DEFAULT_HANGOVER_MS;
    this.attack = options.attack ?? DEFAULT_ATTACK;
    this.release = options.release ?? DEFAULT_RELEASE;
    this.silenceRelease = options.silenceRelease ?? DEFAULT_SILENCE_RELEASE;
  }

  reset(gen?: number): AudioLipSyncFrame {
    this.voiced = false;
    this.lastAboveCloseMs = -Infinity;
    this.slowRms = 0;
    this.prevOpen = 0;
    this.prevSpread = 0;
    this.prevRound = 0;
    this.prevSibilant = 0;
    this.prevEmphasis = 0;
    this.prevWeights = { closed: 1, aa: 0, ii: 0, uu: 0, ee: 0, oo: 0 };
    return createSilentLipSyncFrame(gen);
  }

  sampleFromAnalyser(
    analyser: AnalyserNode,
    sampleRate: number,
    audioTimeMs: number,
    context?: AnalyzeFrameContext,
  ): AudioLipSyncFrame {
    const fftSize = Math.max(8, analyser.fftSize || 1024);
    if (!this.timeBuf || this.timeBuf.length !== fftSize) {
      this.timeBuf = new Float32Array(fftSize);
    }
    analyser.getFloatTimeDomainData(this.timeBuf);

    let freqDb: Float32Array | null = null;
    if (
      typeof analyser.getFloatFrequencyData === "function" &&
      typeof analyser.frequencyBinCount === "number" &&
      analyser.frequencyBinCount > 0
    ) {
      if (!this.freqBuf || this.freqBuf.length !== analyser.frequencyBinCount) {
        this.freqBuf = new Float32Array(analyser.frequencyBinCount);
      }
      analyser.getFloatFrequencyData(this.freqBuf);
      freqDb = this.freqBuf;
    }

    return this.analyzeSamples(this.timeBuf, freqDb, sampleRate, audioTimeMs, context);
  }

  analyzeSamples(
    timeDomain: Float32Array,
    freqDb: Float32Array | null,
    sampleRate: number,
    audioTimeMs: number,
    context?: AnalyzeFrameContext,
  ): AudioLipSyncFrame {
    const playing = context?.playing ?? true;
    const gen = context?.gen;
    if (!playing) {
      return this.reset(gen);
    }

    const safeTimeMs = Number.isFinite(audioTimeMs) ? Math.max(0, audioTimeMs) : 0;
    const { rms, zcr } = computeTimeFeatures(timeDomain);

    if (rms >= this.openThreshold) {
      this.voiced = true;
      this.lastAboveCloseMs = safeTimeMs;
    } else if (rms >= this.closeThreshold && this.voiced) {
      this.lastAboveCloseMs = safeTimeMs;
    } else if (this.voiced) {
      if (safeTimeMs - this.lastAboveCloseMs >= this.hangoverMs || safeTimeMs < this.lastAboveCloseMs) {
        this.voiced = false;
      }
    }

    const voiced = this.voiced;
    const energyLinear = clamp01((rms - this.closeThreshold * 0.55) / 0.155);
    const energy = voiced ? Math.pow(energyLinear, 0.72) : 0;

    this.slowRms = voiced
      ? this.slowRms + (rms - this.slowRms) * 0.08
      : this.slowRms * 0.85;

    // 5-band spectral energy ratios for vowel formant separation
    let rLowRound = 0.2;
    let rMidOpen = 0.3;
    let rMidSpread = 0.25;
    let rHighSpread = 0.15;
    let rFricative = 0.1;
    let hasSpectrum = false;

    if (freqDb && freqDb.length > 0 && sampleRate > 0) {
      const fftSize = freqDb.length * 2;
      const bLow = computeBandRms(freqDb, sampleRate, fftSize, 120, 420);
      const bOpen = computeBandRms(freqDb, sampleRate, fftSize, 420, 950);
      const bMid = computeBandRms(freqDb, sampleRate, fftSize, 950, 2200);
      const bHigh = computeBandRms(freqDb, sampleRate, fftSize, 2200, 4200);
      const bFric = computeBandRms(freqDb, sampleRate, fftSize, 4200, 8000);
      const total = bLow + bOpen + bMid + bHigh + bFric;
      if (total > 1e-6) {
        rLowRound = bLow / total;
        rMidOpen = bOpen / total;
        rMidSpread = bMid / total;
        rHighSpread = bHigh / total;
        rFricative = bFric / total;
        hasSpectrum = true;
      }
    }

    if (!hasSpectrum) {
      rFricative = clamp01(zcr * 1.4);
      rHighSpread = clamp01(zcr * 1.0);
      rMidSpread = clamp01(0.32 + zcr * 0.45);
      rMidOpen = clamp01(0.48 - zcr * 0.45);
      rLowRound = clamp01(0.3 - zcr * 0.25);
      const total = rLowRound + rMidOpen + rMidSpread + rHighSpread + rFricative + 1e-6;
      rLowRound /= total;
      rMidOpen /= total;
      rMidSpread /= total;
      rHighSpread /= total;
      rFricative /= total;
    }

    const rSpreadCombined = rMidSpread + rHighSpread;
    const rawOpen = voiced ? clamp01(energy * (0.45 + 0.9 * rMidOpen + 0.25 * rLowRound)) : 0;
    const rawSpread = voiced ? clamp01(energy * (0.1 + 1.35 * rSpreadCombined - 0.3 * rLowRound)) : 0;
    const rawRound = voiced ? clamp01(energy * (0.1 + 1.5 * rLowRound - 0.28 * rSpreadCombined)) : 0;
    const rawSibilant = voiced
      ? clamp01((rFricative * 1.5 + Math.max(0, zcr - 0.14) * 1.6) * Math.min(1, energy * 1.45))
      : 0;
    const rawEmphasis = voiced
      ? clamp01((rms - this.slowRms * 1.12) * 5.2 + Math.max(0, energy - 0.62) * 1.15)
      : 0;

    // 5-vowel continuous target weights (aa, ii, uu, ee, oo)
    let targetAa = 0;
    let targetIi = 0;
    let targetUu = 0;
    let targetEe = 0;
    let targetOo = 0;
    let targetClosed = 1;

    if (voiced && energy > 0.015) {
      const scoreAa = Math.max(0, rMidOpen * 1.65 - rFricative * 0.55 - rHighSpread * 0.25);
      const scoreOo = Math.max(0, (rLowRound * 0.95 + rMidOpen * 0.85) - rSpreadCombined * 0.45);
      const scoreUu = Math.max(0, rLowRound * 1.6 - rMidOpen * 0.45 - rSpreadCombined * 0.35);
      const scoreEe = Math.max(0, rMidSpread * 1.55 - rLowRound * 0.4);
      const scoreIi = Math.max(0, rHighSpread * 1.65 + rFricative * 0.45 - rMidOpen * 0.35);
      const sum = scoreAa + scoreOo + scoreUu + scoreEe + scoreIi;
      const openActivity = clamp01(energy * 1.12);
      if (sum > 1e-6) {
        targetAa = (scoreAa / sum) * openActivity;
        targetOo = (scoreOo / sum) * openActivity;
        targetUu = (scoreUu / sum) * openActivity;
        targetEe = (scoreEe / sum) * openActivity;
        targetIi = (scoreIi / sum) * openActivity;
      } else {
        targetAa = openActivity * 0.5;
        targetEe = openActivity * 0.5;
      }
      targetClosed = clamp01(1 - (targetAa + targetOo + targetUu + targetEe + targetIi));
    }

    const rel = voiced ? this.release : this.silenceRelease;
    this.prevOpen = approach(this.prevOpen, rawOpen, this.attack, rel);
    this.prevSpread = approach(this.prevSpread, rawSpread, this.attack, rel);
    this.prevRound = approach(this.prevRound, rawRound, this.attack, rel);
    this.prevSibilant = approach(this.prevSibilant, rawSibilant, this.attack, rel);
    this.prevEmphasis = approach(this.prevEmphasis, rawEmphasis, 0.45, 0.22);

    const wAa = approach(this.prevWeights.aa, targetAa, this.attack, rel);
    const wIi = approach(this.prevWeights.ii, targetIi, this.attack, rel);
    const wUu = approach(this.prevWeights.uu, targetUu, this.attack, rel);
    const wEe = approach(this.prevWeights.ee, targetEe, this.attack, rel);
    const wOo = approach(this.prevWeights.oo, targetOo, this.attack, rel);
    const vowelTotal = wAa + wIi + wUu + wEe + wOo;
    const wClosed = voiced ? clamp01(1 - vowelTotal) : clamp01(Math.max(1 - vowelTotal, targetClosed));

    this.prevWeights = voiced
      ? { closed: wClosed, aa: wAa, ii: wIi, uu: wUu, ee: wEe, oo: wOo }
      : vowelTotal < 0.02
        ? { closed: 1, aa: 0, ii: 0, uu: 0, ee: 0, oo: 0 }
        : { closed: wClosed, aa: wAa, ii: wIi, uu: wUu, ee: wEe, oo: wOo };

    const viseme = this.selectLegacyViseme(voiced, this.prevOpen, this.prevSibilant, rFricative, this.prevWeights);

    const frame: AudioLipSyncFrame = {
      rms: clamp01(rms),
      open: this.prevOpen,
      spread: this.prevSpread,
      round: this.prevRound,
      sibilant: this.prevSibilant,
      viseme,
      voiced,
      emphasis: this.prevEmphasis,
      audioTimeMs: safeTimeMs,
      visemeWeights: { ...this.prevWeights },
      playing: true,
    };
    if (gen !== undefined) {
      frame.gen = gen;
    }
    return frame;
  }

  private selectLegacyViseme(
    voiced: boolean,
    open: number,
    sibilant: number,
    rFricative: number,
    weights: VisemeWeights,
  ): LipSyncViseme {
    if (!voiced || open < 0.025) return "sil";
    if (sibilant >= 0.42 && rFricative >= 0.24 && weights.aa < 0.35) return "fv";
    const candidates: Array<[LipSyncViseme, number]> = [
      ["aa", weights.aa],
      ["ih", weights.ii],
      ["ou", weights.uu],
      ["ee", weights.ee],
      ["oh", weights.oo],
    ];
    let best: LipSyncViseme = "aa";
    let bestScore = -1;
    for (const [label, score] of candidates) {
      if (score > bestScore) {
        best = label;
        bestScore = score;
      }
    }
    return bestScore > 0.02 ? best : "sil";
  }
}

export interface LipSyncTapParams {
  analyser: AnalyserNode;
  sampleRate: number;
  getAudioTimeMs: () => number;
  gen?: number;
  onFrame: (frame: AudioLipSyncFrame) => void;
  onLevel?: (level: number) => void;
}

/**
 * Coordinates rAF-driven lip-sync sampling against an active Web Audio AnalyserNode
 * with strict monotonic generation tokens and guaranteed silent mouth-close on stop/end.
 */
export class WebAudioLipSyncSession {
  private readonly analyserEngine: VoiceLipSyncAnalyser;
  private rafId = 0;
  private active = false;
  private sessionToken = 0;
  private currentGen: number | undefined;
  private lastOnFrame: ((frame: AudioLipSyncFrame) => void) | null = null;
  private lastOnLevel: ((level: number) => void) | null = null;

  constructor(options?: VoiceLipSyncOptions) {
    this.analyserEngine = new VoiceLipSyncAnalyser(options);
  }

  isActive(): boolean {
    return this.active;
  }

  activeGen(): number | undefined {
    return this.currentGen;
  }

  start(params: LipSyncTapParams): number {
    this.stopInternal(false);
    const token = ++this.sessionToken;
    this.active = true;
    this.currentGen = params.gen;
    this.lastOnFrame = params.onFrame;
    this.lastOnLevel = params.onLevel ?? null;

    if (typeof requestAnimationFrame !== "function") {
      return token;
    }

    const tick = () => {
      if (!this.active || this.sessionToken !== token) return;
      const frame = this.analyserEngine.sampleFromAnalyser(
        params.analyser,
        params.sampleRate || 24000,
        params.getAudioTimeMs(),
        { playing: true, gen: params.gen },
      );
      params.onFrame(frame);
      params.onLevel?.(Math.min(1, frame.rms * 4));
      this.rafId = requestAnimationFrame(tick);
    };

    this.rafId = requestAnimationFrame(tick);
    return token;
  }

  /** Immediately halts sampling and emits a closed/silent frame (`playing: false`). */
  stop(genOverride?: number): void {
    this.stopInternal(true, genOverride);
  }

  private stopInternal(emitSilence: boolean, genOverride?: number): void {
    this.sessionToken += 1;
    const wasActive = this.active;
    this.active = false;
    if (this.rafId && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(this.rafId);
    }
    this.rafId = 0;
    const targetGen = genOverride ?? this.currentGen;
    const silentFrame = this.analyserEngine.reset(targetGen);
    if (emitSilence && (wasActive || this.lastOnFrame || this.lastOnLevel)) {
      this.lastOnLevel?.(0);
      this.lastOnFrame?.(silentFrame);
    }
    if (emitSilence) {
      this.lastOnFrame = null;
      this.lastOnLevel = null;
      this.currentGen = undefined;
    }
  }
}
