import type { AudioLipSyncFrame, LipSyncViseme } from "@companion-space/avatar-engine/types";

export const SILENT_LIPSYNC_FRAME: Readonly<AudioLipSyncFrame> = Object.freeze({
  rms: 0,
  open: 0,
  spread: 0,
  round: 0,
  sibilant: 0,
  viseme: "sil",
  voiced: false,
  emphasis: 0,
  audioTimeMs: 0,
});

export interface VisemeAnalyzerOptions {
  /** RMS threshold above which speech gate opens. */
  openThreshold?: number;
  /** RMS threshold below which speech gate starts hangover countdown. */
  closeThreshold?: number;
  /** Milliseconds to hold voiced state across brief micro-pauses/plosives. */
  hangoverMs?: number;
  /** Fast attack smoothing factor (0..1). */
  attack?: number;
  /** Release smoothing factor (0..1). */
  release?: number;
}

const DEFAULT_OPEN_THRESHOLD = 0.022;
const DEFAULT_CLOSE_THRESHOLD = 0.012;
const DEFAULT_HANGOVER_MS = 60;
const DEFAULT_ATTACK = 0.58;
const DEFAULT_RELEASE = 0.30;

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return value < 0 ? 0 : value > 1 ? 1 : value;
}

function smooth(prev: number, target: number, attack: number, release: number): number {
  const coeff = target >= prev ? attack : release;
  return prev + (target - prev) * coeff;
}

function bandEnergy(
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
  let sumSq = 0;
  let count = 0;
  for (let i = start; i <= end; i += 1) {
    const db = freqDb[i];
    if (Number.isFinite(db) && db > -100) {
      const mag = Math.pow(10, db / 20);
      sumSq += mag * mag;
    }
    count += 1;
  }
  return count > 0 ? Math.sqrt(sumSq / count) : 0;
}

function computeTimeDomainFeatures(samples: Float32Array): { rms: number; zcr: number } {
  if (!samples.length) return { rms: 0, zcr: 0 };
  let energy = 0;
  let crossings = 0;
  let prev = samples[0] ?? 0;
  energy += prev * prev;
  for (let i = 1; i < samples.length; i += 1) {
    const cur = samples[i] ?? 0;
    energy += cur * cur;
    if ((cur >= 0 && prev < 0) || (cur < 0 && prev >= 0)) {
      crossings += 1;
    }
    prev = cur;
  }
  const rms = Math.sqrt(energy / samples.length);
  const zcr = samples.length > 1 ? crossings / (samples.length - 1) : 0;
  return { rms, zcr };
}

/**
 * Real-time formant/spectral-band lip-sync & viseme analyzer.
 * Uses a 4-band spectral split (120-450Hz round, 450-1000Hz F1 jaw-open,
 * 1000-2600Hz F2 vowel spread, 3000-7500Hz fricative/sibilant) + ZCR +
 * hysteresis silence gate with ~60ms hangover for crisp breath closures.
 */
export class AudioVisemeAnalyzer {
  private readonly openThreshold: number;
  private readonly closeThreshold: number;
  private readonly hangoverMs: number;
  private readonly attack: number;
  private readonly release: number;

  private voiced = false;
  private lastAboveCloseMs = -Infinity;
  private prevOpen = 0;
  private prevSpread = 0;
  private prevRound = 0;
  private prevSibilant = 0;
  private prevEmphasis = 0;
  private slowRms = 0;

  private timeBuf: Float32Array<ArrayBuffer> | null = null;
  private freqBuf: Float32Array<ArrayBuffer> | null = null;

  constructor(options: VisemeAnalyzerOptions = {}) {
    this.openThreshold = options.openThreshold ?? DEFAULT_OPEN_THRESHOLD;
    this.closeThreshold = options.closeThreshold ?? DEFAULT_CLOSE_THRESHOLD;
    this.hangoverMs = options.hangoverMs ?? DEFAULT_HANGOVER_MS;
    this.attack = options.attack ?? DEFAULT_ATTACK;
    this.release = options.release ?? DEFAULT_RELEASE;
  }

  reset(): AudioLipSyncFrame {
    this.voiced = false;
    this.lastAboveCloseMs = -Infinity;
    this.prevOpen = 0;
    this.prevSpread = 0;
    this.prevRound = 0;
    this.prevSibilant = 0;
    this.prevEmphasis = 0;
    this.slowRms = 0;
    return { ...SILENT_LIPSYNC_FRAME };
  }

  sampleFromAnalyser(
    analyser: AnalyserNode,
    sampleRate: number,
    audioTimeMs: number,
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

    return this.analyzeSamples(this.timeBuf, freqDb, sampleRate, audioTimeMs);
  }

  analyzeSamples(
    timeDomain: Float32Array,
    freqDb: Float32Array | null,
    sampleRate: number,
    audioTimeMs: number,
  ): AudioLipSyncFrame {
    const safeTimeMs = Number.isFinite(audioTimeMs) ? Math.max(0, audioTimeMs) : 0;
    const { rms, zcr } = computeTimeDomainFeatures(timeDomain);

    // Hysteresis silence gate with hangover so lips snap shut on breaths/pauses
    // without chattering during brief stop-consonant closures.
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
    const energyLinear = clamp01((rms - this.closeThreshold * 0.6) / 0.16);
    const energy = voiced ? Math.pow(energyLinear, 0.72) : 0;

    // Track slow loudness baseline for stress/emphasis detection
    this.slowRms = voiced
      ? this.slowRms + (rms - this.slowRms) * 0.08
      : this.slowRms * 0.85;

    let rLow = 0.25;
    let rMidLow = 0.35;
    let rMidHigh = 0.25;
    let rHigh = 0.15;
    let hasSpectrum = false;

    if (freqDb && freqDb.length > 0 && sampleRate > 0) {
      const fftSize = freqDb.length * 2;
      const low = bandEnergy(freqDb, sampleRate, fftSize, 120, 450);
      const midLow = bandEnergy(freqDb, sampleRate, fftSize, 450, 1000);
      const midHigh = bandEnergy(freqDb, sampleRate, fftSize, 1000, 2600);
      const high = bandEnergy(freqDb, sampleRate, fftSize, 3000, 7500);
      const total = low + midLow + midHigh + high;
      if (total > 1e-6) {
        rLow = low / total;
        rMidLow = midLow / total;
        rMidHigh = midHigh / total;
        rHigh = high / total;
        hasSpectrum = true;
      }
    }

    if (!hasSpectrum) {
      // Fallback heuristic when frequency spectrum is unavailable (e.g., stubbed test AudioContext):
      // high ZCR leans sibilant/spread, low ZCR leans open/round.
      rHigh = clamp01(zcr * 1.6);
      rMidHigh = clamp01(zcr * 1.1);
      rMidLow = clamp01(0.55 - zcr * 0.5);
      rLow = clamp01(0.35 - zcr * 0.3);
      const total = rLow + rMidLow + rMidHigh + rHigh + 1e-6;
      rLow /= total;
      rMidLow /= total;
      rMidHigh /= total;
      rHigh /= total;
    }

    const rawOpen = voiced ? clamp01(energy * (0.48 + 0.85 * rMidLow + 0.28 * rLow)) : 0;
    const rawSpread = voiced ? clamp01(energy * (0.12 + 1.38 * rMidHigh - 0.32 * rLow)) : 0;
    const rawRound = voiced ? clamp01(energy * (0.12 + 1.48 * rLow - 0.32 * rMidHigh)) : 0;
    const rawSibilant = voiced
      ? clamp01((rHigh * 1.45 + Math.max(0, zcr - 0.14) * 1.7) * Math.min(1, energy * 1.5))
      : 0;
    const rawEmphasis = voiced
      ? clamp01((rms - this.slowRms * 1.12) * 5.5 + Math.max(0, energy - 0.62) * 1.2)
      : 0;

    // Fast mouth closure when unvoiced so breath pauses visibly close lips.
    const releaseCoeff = voiced ? this.release : 0.68;
    const open = voiced ? smooth(this.prevOpen, rawOpen, this.attack, releaseCoeff) : smooth(this.prevOpen, 0, this.attack, releaseCoeff);
    const spread = smooth(this.prevSpread, rawSpread, this.attack, releaseCoeff);
    const round = smooth(this.prevRound, rawRound, this.attack, releaseCoeff);
    const sibilant = smooth(this.prevSibilant, rawSibilant, this.attack, releaseCoeff);
    const emphasis = smooth(this.prevEmphasis, rawEmphasis, 0.45, 0.22);

    this.prevOpen = open < 0.005 ? 0 : open;
    this.prevSpread = spread < 0.005 ? 0 : spread;
    this.prevRound = round < 0.005 ? 0 : round;
    this.prevSibilant = sibilant < 0.005 ? 0 : sibilant;
    this.prevEmphasis = emphasis < 0.005 ? 0 : emphasis;

    const viseme = this.classifyViseme(voiced, this.prevOpen, rLow, rMidLow, rMidHigh, rHigh, this.prevSibilant);

    return {
      rms: clamp01(rms),
      open: this.prevOpen,
      spread: this.prevSpread,
      round: this.prevRound,
      sibilant: this.prevSibilant,
      viseme,
      voiced,
      emphasis: this.prevEmphasis,
      audioTimeMs: safeTimeMs,
    };
  }

  private classifyViseme(
    voiced: boolean,
    open: number,
    rLow: number,
    rMidLow: number,
    rMidHigh: number,
    rHigh: number,
    sibilant: number,
  ): LipSyncViseme {
    if (!voiced || open < 0.025) return "sil";
    if (sibilant >= 0.40 && rHigh >= 0.26 && rMidLow < 0.36) return "fv";
    if (rMidLow >= 0.34 && open >= 0.36) return "aa";
    if (rLow >= 0.36 && rLow > rMidHigh * 1.15) {
      return open >= 0.38 ? "oh" : "ou";
    }
    if (rMidHigh >= 0.34 && rMidHigh > rLow * 1.10) {
      return open >= 0.34 ? "ee" : "ih";
    }
    if (open >= 0.48) return "aa";
    if (open >= 0.22) return "ih";
    return "ou";
  }
}
