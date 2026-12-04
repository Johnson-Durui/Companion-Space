// Apache-2.0 — Natural barge-in controller with adaptive AEC echo-gate, pre-roll ring buffer,
// and monotonic-generation double-interruption idempotency.
import type { AudioLipSyncFrame } from "@companion-space/avatar-engine/types";
import { createSilentLipSyncFrame } from "./voice-lip-sync-analyser";

export type InterruptSource = "vad" | "button" | "keyboard" | "text";
export type BargeInState = "idle" | "tentative" | "capturing";

export interface BargeInConfig {
  /** Input audio sample rate in Hz (default 16000 for SenseVoice STT). */
  sampleRate?: number;
  /** Pre-roll ring buffer length in ms to preserve initial consonants/words (default 400). */
  preRollMs?: number;
  /** RMS threshold for normal speech onset when tutor is silent (default 0.014). */
  idleRmsThreshold?: number;
  /** VAD probability threshold when tutor is silent (default 0.45). */
  idleVadThreshold?: number;
  /** Confirmation duration in ms when tutor is silent (default 64). */
  idleConfirmMs?: number;
  /** Minimum mic RMS required to interrupt an actively speaking tutor (default 0.028). */
  bargeInRmsThreshold?: number;
  /** Minimum VAD speech probability required while tutor is speaking (default 0.72). */
  bargeInVadThreshold?: number;
  /** Sustained speech duration in ms before confirming barge-in (default 160; well under 600ms). */
  bargeInConfirmMs?: number;
  /** Multiplier applied to live tutor playback RMS for residual AEC echo-bleed rejection (default 1.65). */
  echoMarginRatio?: number;
  /** Short acoustic room-reverb guard after tutor stops speaking (default 150). */
  echoTailGuardMs?: number;
  /** Silence redemption window before finalizing STT utterance (default 650). */
  redemptionMs?: number;
  /** Gentle tutor volume ducking multiplier during tentative onset (default 0.35). */
  duckingGain?: number;
  /** Short inter-syllable dip tolerance in ms during tentative onset confirmation (default 80). */
  tentativeGraceMs?: number;
}

export interface BargeInInterruptEvent {
  epoch: number;
  cancelledGen: number;
  minValidGen: number;
  source: InterruptSource;
  timestampMs: number;
  onsetToInterruptMs: number | null;
}

export interface BargeInCaptureStartMeta {
  interrupted: boolean;
  epoch: number;
  preRollMs: number;
}

export interface BargeInCaptureCompleteMeta {
  epoch: number;
  interrupted: boolean;
  totalSamples: number;
  durationMs: number;
}

export interface BargeInCallbacks {
  onStopTutorAudio?: (cancelledGen: number, epoch: number) => void;
  onCancelPendingTts?: (cancelledGen: number, epoch: number) => void;
  onAvatarInterrupt?: (cancelledGen: number, silentFrame: AudioLipSyncFrame, epoch: number) => void;
  onDuckTutorAudio?: (gainMultiplier: number) => void;
  onCaptureStart?: (meta: BargeInCaptureStartMeta) => void;
  onCaptureFrame?: (samples: Float32Array, epoch: number) => void;
  onCaptureComplete?: (meta: BargeInCaptureCompleteMeta) => void;
  onCaptureCancel?: (epoch: number) => void;
  onInterruptEvent?: (event: BargeInInterruptEvent) => void;
}

export interface TutorPlaybackStatus {
  speaking: boolean;
  rms?: number;
  gen?: number;
  nowMs?: number;
}

export interface MicFrameOptions {
  vadProbability?: number;
  nowMs?: number;
}

export interface MicFrameOutcome {
  state: BargeInState;
  triggeredInterrupt: boolean;
  rms: number;
  echoGated: boolean;
}

/** Fixed-duration ring buffer of PCM float frames preserving pre-onset syllables. */
export class PreRollRingBuffer {
  private readonly maxSamples: number;
  private readonly sampleRate: number;
  private frames: Float32Array[] = [];
  private sampleCount = 0;

  constructor(preRollMs = 400, sampleRate = 16000) {
    this.sampleRate = Math.max(1000, sampleRate);
    this.maxSamples = Math.max(320, Math.round((this.sampleRate * Math.max(32, preRollMs)) / 1000));
  }

  push(samples: Float32Array): void {
    if (!samples.length) return;
    const copy = samples.slice();
    this.frames.push(copy);
    this.sampleCount += copy.length;
    while (this.frames.length > 1 && this.sampleCount - this.frames[0]!.length >= this.maxSamples) {
      const removed = this.frames.shift()!;
      this.sampleCount -= removed.length;
    }
  }

  drain(): Float32Array[] {
    const out = this.frames;
    this.frames = [];
    this.sampleCount = 0;
    return out;
  }

  clear(): void {
    this.frames = [];
    this.sampleCount = 0;
  }

  totalSamples(): number {
    return this.sampleCount;
  }

  durationMs(): number {
    return (this.sampleCount / this.sampleRate) * 1000;
  }
}

export function computeFrameRms(samples: Float32Array): number {
  if (!samples.length) return 0;
  let energy = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const v = samples[i] ?? 0;
    energy += v * v;
  }
  return Math.sqrt(energy / samples.length);
}

/**
 * Coordinates natural hands-free barge-in, adaptive AEC echo-gating, pre-roll syllable preservation,
 * button-fallback interrupts, and strict monotonic generation tokens for double-interruption safety.
 */
export class BargeInController {
  private readonly sampleRate: number;
  private readonly idleRmsThreshold: number;
  private readonly idleVadThreshold: number;
  private readonly idleConfirmMs: number;
  private readonly bargeInRmsThreshold: number;
  private readonly bargeInVadThreshold: number;
  private readonly bargeInConfirmMs: number;
  private readonly echoMarginRatio: number;
  private readonly echoTailGuardMs: number;
  private readonly redemptionMs: number;
  private readonly duckingGain: number;
  private readonly tentativeGraceMs: number;

  private readonly preRoll: PreRollRingBuffer;
  private readonly cancelledGens = new Set<number>();
  private readonly pendingAbortControllers = new Map<number, Set<AbortController>>();

  private state: BargeInState = "idle";
  private tutorSpeaking = false;
  private tutorRms = 0;
  private tutorStoppedAtMs = -Infinity;
  private currentGen = 0;
  private minValidGen = 0;
  private interruptEpoch = 0;
  private ambientFloorRms = 0.004;

  private tentativeStartedAtMs: number | null = null;
  private tentativeSpeechMs = 0;
  private tentativeGapMs = 0;
  private ducked = false;

  private captureEpoch = 0;
  private captureInterrupted = false;
  private captureTotalSamples = 0;
  private silenceAccumMs = 0;
  private lastFrameAtMs = 0;

  constructor(
    private readonly callbacks: BargeInCallbacks = {},
    config: BargeInConfig = {},
  ) {
    this.sampleRate = config.sampleRate ?? 16000;
    this.idleRmsThreshold = config.idleRmsThreshold ?? 0.014;
    this.idleVadThreshold = config.idleVadThreshold ?? 0.45;
    this.idleConfirmMs = config.idleConfirmMs ?? 64;
    this.bargeInRmsThreshold = config.bargeInRmsThreshold ?? 0.028;
    this.bargeInVadThreshold = config.bargeInVadThreshold ?? 0.72;
    this.bargeInConfirmMs = config.bargeInConfirmMs ?? 160;
    this.echoMarginRatio = config.echoMarginRatio ?? 1.65;
    this.echoTailGuardMs = config.echoTailGuardMs ?? 150;
    this.redemptionMs = config.redemptionMs ?? 650;
    this.duckingGain = config.duckingGain ?? 0.35;
    this.tentativeGraceMs = config.tentativeGraceMs ?? 80;
    this.preRoll = new PreRollRingBuffer(config.preRollMs ?? 400, this.sampleRate);
  }

  getState(): BargeInState {
    return this.state;
  }

  getInterruptEpoch(): number {
    return this.interruptEpoch;
  }

  getMinValidGen(): number {
    return this.minValidGen;
  }

  getCurrentGen(): number {
    return this.currentGen;
  }

  /**
   * Registers an in-flight TTS fetch/prefetch AbortController under `gen`.
   * If `gen` is already cancelled, aborts immediately and returns false.
   */
  registerTtsController(gen: number, controller: AbortController): boolean {
    if (!this.isGenerationAllowed(gen)) {
      controller.abort();
      return false;
    }
    let set = this.pendingAbortControllers.get(gen);
    if (!set) {
      set = new Set();
      this.pendingAbortControllers.set(gen, set);
    }
    set.add(controller);
    return true;
  }

  unregisterTtsController(gen: number, controller: AbortController): void {
    const set = this.pendingAbortControllers.get(gen);
    if (!set) return;
    set.delete(controller);
    if (!set.size) this.pendingAbortControllers.delete(gen);
  }

  /** Returns true iff `gen` has not been superseded or cancelled by any interruption. */
  isGenerationAllowed(gen: number): boolean {
    if (!Number.isFinite(gen)) return false;
    if (gen < this.minValidGen) return false;
    return !this.cancelledGens.has(gen);
  }

  /** Updates live tutor playback envelope & active generation (ignores stale cancelled gens). */
  updateTutorPlayback(status: TutorPlaybackStatus): void {
    const nowMs = status.nowMs ?? Date.now();
    if (status.gen !== undefined) {
      if (!this.isGenerationAllowed(status.gen)) {
        return;
      }
      if (status.gen > this.currentGen) {
        this.currentGen = status.gen;
      }
    }
    const wasSpeaking = this.tutorSpeaking;
    this.tutorSpeaking = status.speaking;
    if (status.speaking) {
      const rms = Number.isFinite(status.rms) ? Math.max(0, status.rms!) : this.tutorRms;
      this.tutorRms = rms;
    } else {
      this.tutorRms = 0;
      if (wasSpeaking) {
        this.tutorStoppedAtMs = nowMs;
      }
    }
  }

  /**
   * Unified immediate interrupt path used by BOTH hands-free VAD onset AND push-to-interrupt button.
   * Safe under rapid double consecutive interruptions: strictly advances monotonic tokens,
   * aborts all registered TTS controllers <= cancelledGen, stops active audio, and resets avatar.
   */
  triggerInterrupt(
    source: InterruptSource,
    nowMs = Date.now(),
    explicitGen?: number,
    onsetToInterruptMs: number | null = null,
  ): BargeInInterruptEvent {
    const targetGen = explicitGen ?? Math.max(this.currentGen, this.minValidGen);
    const epoch = ++this.interruptEpoch;
    this.cancelledGens.add(targetGen);
    this.minValidGen = Math.max(this.minValidGen, targetGen + 1);
    if (targetGen >= this.currentGen) {
      this.currentGen = targetGen;
    }

    // Abort every pending/prefetched TTS request from this or any earlier generation
    for (const [gen, controllers] of Array.from(this.pendingAbortControllers.entries())) {
      if (gen <= targetGen) {
        for (const controller of controllers) {
          controller.abort();
        }
        this.pendingAbortControllers.delete(gen);
      }
    }

    this.tutorSpeaking = false;
    this.tutorRms = 0;
    this.tutorStoppedAtMs = -Infinity;
    this.restoreDucking();

    const silentFrame = createSilentLipSyncFrame(targetGen);
    this.callbacks.onStopTutorAudio?.(targetGen, epoch);
    this.callbacks.onCancelPendingTts?.(targetGen, epoch);
    this.callbacks.onAvatarInterrupt?.(targetGen, silentFrame, epoch);

    const event: BargeInInterruptEvent = {
      epoch,
      cancelledGen: targetGen,
      minValidGen: this.minValidGen,
      source,
      timestampMs: nowMs,
      onsetToInterruptMs,
    };
    this.callbacks.onInterruptEvent?.(event);
    return event;
  }

  /** Filters an outgoing AudioLipSyncFrame so stale post-interrupt frames never move the avatar. */
  filterAudioTelemetry(frame: AudioLipSyncFrame): AudioLipSyncFrame | null {
    if (frame.gen !== undefined && !this.isGenerationAllowed(frame.gen)) {
      return null;
    }
    return frame;
  }

  /** Processes a 16 kHz mono microphone frame with echo-aware VAD gating and pre-roll retention. */
  processMicFrame(samples: Float32Array, options: MicFrameOptions = {}): MicFrameOutcome {
    const frameDurationMs = (samples.length / this.sampleRate) * 1000;
    const nowMs = options.nowMs ?? (this.lastFrameAtMs ? this.lastFrameAtMs + frameDurationMs : Date.now());
    this.lastFrameAtMs = nowMs;

    const rms = computeFrameRms(samples);
    const vadProb = options.vadProbability;
    const inEchoGuard = this.tutorSpeaking || nowMs - this.tutorStoppedAtMs <= this.echoTailGuardMs;

    if (this.state === "capturing") {
      this.captureTotalSamples += samples.length;
      this.callbacks.onCaptureFrame?.(samples, this.captureEpoch);
      const stillVoice =
        rms >= this.idleRmsThreshold * 0.85 &&
        (vadProb === undefined || vadProb >= this.idleVadThreshold * 0.75);
      if (stillVoice) {
        this.silenceAccumMs = 0;
      } else {
        this.silenceAccumMs += frameDurationMs;
        if (this.silenceAccumMs >= this.redemptionMs) {
          const totalSamples = this.captureTotalSamples;
          const epoch = this.captureEpoch;
          const interrupted = this.captureInterrupted;
          this.state = "idle";
          this.silenceAccumMs = 0;
          this.captureTotalSamples = 0;
          this.captureInterrupted = false;
          this.callbacks.onCaptureComplete?.({
            epoch,
            interrupted,
            totalSamples,
            durationMs: (totalSamples / this.sampleRate) * 1000,
          });
        }
      }
      return { state: this.state, triggeredInterrupt: false, rms, echoGated: false };
    }

    // Always retain pre-roll before speech is confirmed so the very first word is preserved.
    this.preRoll.push(samples);

    let qualifies: boolean;
    let echoGated = false;

    if (inEchoGuard) {
      const effectiveTutorRms = this.ducked ? this.tutorRms * this.duckingGain : this.tutorRms;
      const dynamicEchoFloor = effectiveTutorRms * this.echoMarginRatio + this.ambientFloorRms * 2.5;
      const requiredRms = Math.max(this.bargeInRmsThreshold, dynamicEchoFloor);
      const rmsPass = rms >= requiredRms;
      const vadPass = vadProb === undefined || vadProb >= this.bargeInVadThreshold;
      qualifies = rmsPass && vadPass;
      if (!qualifies && rms >= this.idleRmsThreshold) {
        echoGated = true;
      }
    } else {
      const requiredRms = Math.max(this.idleRmsThreshold, this.ambientFloorRms * 2.2);
      const rmsPass = rms >= requiredRms;
      const vadPass = vadProb === undefined || vadProb >= this.idleVadThreshold;
      qualifies = rmsPass && vadPass;
      if (!qualifies) {
        // Track quiet room floor slowly when neither tutor nor student is speaking
        this.ambientFloorRms = this.ambientFloorRms * 0.96 + Math.min(rms, 0.02) * 0.04;
      }
    }

    if (!qualifies) {
      if (this.state === "tentative") {
        this.tentativeGapMs += frameDurationMs;
        if (this.tentativeGapMs > this.tentativeGraceMs) {
          this.state = "idle";
          this.tentativeStartedAtMs = null;
          this.tentativeSpeechMs = 0;
          this.tentativeGapMs = 0;
          this.restoreDucking();
        }
      }
      return { state: this.state, triggeredInterrupt: false, rms, echoGated };
    }

    this.tentativeGapMs = 0;
    if (this.state === "idle") {
      this.state = "tentative";
      this.tentativeStartedAtMs = nowMs;
      this.tentativeSpeechMs = frameDurationMs;
      if (this.tutorSpeaking && !this.ducked) {
        this.ducked = true;
        this.callbacks.onDuckTutorAudio?.(this.duckingGain);
      }
    } else {
      this.tentativeSpeechMs += frameDurationMs;
    }

    const confirmTargetMs = inEchoGuard ? this.bargeInConfirmMs : this.idleConfirmMs;
    if (this.tentativeSpeechMs < confirmTargetMs) {
      return { state: this.state, triggeredInterrupt: false, rms, echoGated: false };
    }

    // Speech onset confirmed!
    const onsetAt = this.tentativeStartedAtMs ?? nowMs;
    const onsetToInterruptMs = Math.max(0, nowMs - onsetAt);
    const shouldInterrupt = this.tutorSpeaking;
    let triggeredInterrupt = false;
    let activeEpoch = this.interruptEpoch;

    if (shouldInterrupt) {
      const event = this.triggerInterrupt("vad", nowMs, undefined, onsetToInterruptMs);
      triggeredInterrupt = true;
      activeEpoch = event.epoch;
    } else {
      this.restoreDucking();
    }

    this.state = "capturing";
    this.tentativeStartedAtMs = null;
    this.tentativeSpeechMs = 0;
    this.tentativeGapMs = 0;
    this.silenceAccumMs = 0;
    this.captureEpoch = activeEpoch;
    this.captureInterrupted = triggeredInterrupt;
    this.captureTotalSamples = 0;

    const preRollFrames = this.preRoll.drain();
    const preRollMs =
      (preRollFrames.reduce((sum, f) => sum + f.length, 0) / this.sampleRate) * 1000;
    this.callbacks.onCaptureStart?.({
      interrupted: triggeredInterrupt,
      epoch: activeEpoch,
      preRollMs,
    });
    for (const bufferedFrame of preRollFrames) {
      this.captureTotalSamples += bufferedFrame.length;
      this.callbacks.onCaptureFrame?.(bufferedFrame, activeEpoch);
    }

    return { state: this.state, triggeredInterrupt, rms, echoGated: false };
  }

  /** Cancels an active voice capture (e.g., VAD misfire or manual cancel) without sending to STT. */
  cancelCapture(): void {
    if (this.state !== "capturing" && this.state !== "tentative") return;
    const epoch = this.captureEpoch;
    const wasCapturing = this.state === "capturing";
    this.state = "idle";
    this.tentativeStartedAtMs = null;
    this.tentativeSpeechMs = 0;
    this.tentativeGapMs = 0;
    this.silenceAccumMs = 0;
    this.captureTotalSamples = 0;
    this.captureInterrupted = false;
    this.restoreDucking();
    this.preRoll.clear();
    if (wasCapturing) {
      this.callbacks.onCaptureCancel?.(epoch);
    }
  }

  reset(): void {
    for (const controllers of this.pendingAbortControllers.values()) {
      for (const controller of controllers) controller.abort();
    }
    this.pendingAbortControllers.clear();
    this.cancelledGens.clear();
    this.preRoll.clear();
    this.state = "idle";
    this.tutorSpeaking = false;
    this.tutorRms = 0;
    this.tutorStoppedAtMs = -Infinity;
    this.currentGen = 0;
    this.minValidGen = 0;
    this.interruptEpoch = 0;
    this.tentativeStartedAtMs = null;
    this.tentativeSpeechMs = 0;
    this.tentativeGapMs = 0;
    this.silenceAccumMs = 0;
    this.captureTotalSamples = 0;
    this.captureInterrupted = false;
    this.restoreDucking();
  }

  private restoreDucking(): void {
    if (!this.ducked) return;
    this.ducked = false;
    this.callbacks.onDuckTutorAudio?.(1);
  }
}
