// @vitest-environment happy-dom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AudioLipSyncFrame } from "@companion-space/avatar-engine/types";
import {
  BargeInController,
  PreRollRingBuffer,
  VoiceLipSyncAnalyser,
  WebAudioLipSyncSession,
  useBargeInController,
  type UseBargeInControllerReturn,
} from "../index";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeSine(sampleRate: number, freqHz: number, amplitude: number, length = 1024): Float32Array {
  const out = new Float32Array(length);
  for (let i = 0; i < length; i += 1) {
    out[i] = amplitude * Math.sin((2 * Math.PI * freqHz * i) / sampleRate);
  }
  return out;
}

function makeSpectrumBand(
  sampleRate: number,
  fftSize: number,
  lowHz: number,
  highHz: number,
  peakDb = -5,
  floorDb = -84,
): Float32Array {
  const bins = new Float32Array(fftSize / 2);
  bins.fill(floorDb);
  const binHz = sampleRate / fftSize;
  const start = Math.max(1, Math.floor(lowHz / binHz));
  const end = Math.min(bins.length - 1, Math.ceil(highHz / binHz));
  for (let i = start; i <= end; i += 1) {
    bins[i] = peakDb;
  }
  return bins;
}

let root: Root | null = null;
let host: HTMLDivElement | null = null;

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  host?.remove();
  host = null;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("VoiceLipSyncAnalyser & WebAudioLipSyncSession", () => {
  const sampleRate = 24000;
  const fftSize = 1024;

  it("extracts distinct 5-vowel visemeWeights (aa/ii/uu/ee/oo) and snaps closed on sentence pauses", () => {
    const cases: Array<{ expected: "aa" | "ii" | "uu" | "ee" | "oo"; lowHz: number; highHz: number; toneHz: number }> = [
      { expected: "aa", lowHz: 500, highHz: 900, toneHz: 680 },
      { expected: "uu", lowHz: 150, highHz: 360, toneHz: 240 },
      { expected: "ee", lowHz: 1100, highHz: 2000, toneHz: 1500 },
      { expected: "ii", lowHz: 2400, highHz: 3900, toneHz: 3000 },
    ];

    for (const item of cases) {
      const analyser = new VoiceLipSyncAnalyser({ hangoverMs: 55 });
      const wave = makeSine(sampleRate, item.toneHz, 0.24, fftSize);
      const spec = makeSpectrumBand(sampleRate, fftSize, item.lowHz, item.highHz, -4);
      const frame = analyser.analyzeSamples(wave, spec, sampleRate, 16, { playing: true, gen: 7 });
      expect(frame.playing).toBe(true);
      expect(frame.gen).toBe(7);
      expect(frame.voiced).toBe(true);
      expect(frame.visemeWeights).toBeDefined();
      const weights = frame.visemeWeights!;
      const dominant = (["aa", "ii", "uu", "ee", "oo"] as const).reduce((best, key) =>
        (weights[key] ?? 0) > (weights[best] ?? 0) ? key : best,
      );
      expect(dominant).toBe(item.expected);
      expect(weights[item.expected]!).toBeGreaterThan(0.25);
    }

    // Combined low + F1 bands activate rounded open "oo"
    const ooAnalyser = new VoiceLipSyncAnalyser();
    const ooSpec = new Float32Array(fftSize / 2).fill(-84);
    const binHz = sampleRate / fftSize;
    for (let i = Math.floor(200 / binHz); i <= Math.ceil(780 / binHz); i += 1) ooSpec[i] = -5;
    const ooFrame = ooAnalyser.analyzeSamples(makeSine(sampleRate, 460, 0.24, fftSize), ooSpec, sampleRate, 16, {
      playing: true,
      gen: 8,
    });
    expect((ooFrame.visemeWeights?.oo ?? 0)).toBeGreaterThan(0.18);

    // Sentence pause closes mouth cleanly after hangoverMs
    const pauseAnalyser = new VoiceLipSyncAnalyser({ hangoverMs: 55 });
    const speech = makeSine(sampleRate, 680, 0.25, fftSize);
    const speechSpec = makeSpectrumBand(sampleRate, fftSize, 500, 900, -4);
    const active = pauseAnalyser.analyzeSamples(speech, speechSpec, sampleRate, 20, { playing: true, gen: 9 });
    expect(active.voiced).toBe(true);

    const silence = new Float32Array(fftSize);
    pauseAnalyser.analyzeSamples(silence, null, sampleRate, 90, { playing: true, gen: 9 });
    const settled = pauseAnalyser.analyzeSamples(silence, null, sampleRate, 140, { playing: true, gen: 9 });
    expect(settled.voiced).toBe(false);
    expect(settled.viseme).toBe("sil");
    expect(settled.visemeWeights?.closed).toBeGreaterThanOrEqual(0.95);
  });

  it("WebAudioLipSyncSession emits live frames while playing and immediately emits playing=false closed frame on stop", () => {
    const rafQueue: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      rafQueue.push(cb);
      return rafQueue.length;
    });
    vi.stubGlobal("cancelAnimationFrame", vi.fn());

    const stubAnalyser = {
      fftSize: 1024,
      frequencyBinCount: 512,
      getFloatTimeDomainData(buf: Float32Array) {
        buf.fill(0.22);
      },
      getFloatFrequencyData(buf: Float32Array) {
        buf.fill(-80);
        for (let i = 22; i < 40; i += 1) buf[i] = -5;
      },
    } as unknown as AnalyserNode;

    const frames: AudioLipSyncFrame[] = [];
    const levels: number[] = [];
    const session = new WebAudioLipSyncSession();
    session.start({
      analyser: stubAnalyser,
      sampleRate: 24000,
      getAudioTimeMs: () => 25,
      gen: 4,
      onFrame: (f) => frames.push(f),
      onLevel: (l) => levels.push(l),
    });

    expect(session.isActive()).toBe(true);
    rafQueue.shift()?.(16);
    expect(frames).toHaveLength(1);
    expect(frames[0]?.playing).toBe(true);
    expect(frames[0]?.voiced).toBe(true);
    expect(frames[0]?.gen).toBe(4);
    expect(levels[0]).toBeGreaterThan(0.5);

    // Stop synchronously closes mouth and sets playing=false
    session.stop(4);
    expect(session.isActive()).toBe(false);
    const lastFrame = frames[frames.length - 1]!;
    expect(lastFrame.playing).toBe(false);
    expect(lastFrame.voiced).toBe(false);
    expect(lastFrame.viseme).toBe("sil");
    expect(lastFrame.visemeWeights?.closed).toBe(1);
    expect(levels[levels.length - 1]).toBe(0);
  });
});

describe("BargeInController: echo-gate, pre-roll, button fallback, and double-interruption idempotency", () => {
  const sampleRate = 16000;
  const frameLen = 512; // 32 ms @ 16 kHz

  it("achieves 0 false barge-ins over a full 5-minute tutor-only monologue with realistic speaker AEC bleed", () => {
    const onStopTutorAudio = vi.fn();
    const onAvatarInterrupt = vi.fn();
    const controller = new BargeInController({ onStopTutorAudio, onAvatarInterrupt });
    controller.updateTutorPlayback({ speaking: true, rms: 0.16, gen: 1, nowMs: 0 });

    const totalMs = 5 * 60 * 1000; // 300,000 ms (5 full minutes!)
    const totalFrames = Math.ceil(totalMs / 32);
    let falseInterrupts = 0;

    for (let i = 0; i < totalFrames; i += 1) {
      const nowMs = i * 32;
      // Modulate tutor playback envelope naturally across clauses
      const tutorRms = 0.08 + 0.16 * Math.abs(Math.sin(i * 0.07));
      controller.updateTutorPlayback({ speaking: true, rms: tutorRms, gen: 1, nowMs });

      // Simulate speaker bleed through AEC (20%-35% residual bleed) + occasional brief 96ms cough/click burst
      const isBriefClick = i % 700 >= 0 && i % 700 < 3; // 96ms < 180ms confirm window
      const bleedAmp = isBriefClick ? 0.12 : tutorRms * 0.35;
      const micFrame = makeSine(sampleRate, 320, bleedAmp, frameLen);
      const outcome = controller.processMicFrame(micFrame, {
        vadProbability: isBriefClick ? 0.85 : 0.45,
        nowMs,
      });
      if (outcome.triggeredInterrupt) {
        falseInterrupts += 1;
      }
    }

    expect(falseInterrupts).toBe(0);
    expect(onStopTutorAudio).not.toHaveBeenCalled();
    expect(onAvatarInterrupt).not.toHaveBeenCalled();
  });

  it("preserves initial word via 400ms pre-roll ring buffer and silences tutor within <=600ms across 20 headphone + 20 speaker trials", () => {
    const latenciesHeadphone: number[] = [];
    const latenciesSpeaker: number[] = [];

    for (const mode of ["headphone", "speaker"] as const) {
      for (let trial = 0; trial < 20; trial += 1) {
        let stopLatencyMs: number | null = null;
        const capturedFrames: Float32Array[] = [];
        let captureCompleted = 0;
        let avatarClosed = false;

        const controller = new BargeInController({
          onStopTutorAudio: () => {},
          onAvatarInterrupt: (_gen, silentFrame) => {
            avatarClosed = silentFrame.playing === false && silentFrame.visemeWeights?.closed === 1;
          },
          onInterruptEvent: (ev) => {
            stopLatencyMs = ev.onsetToInterruptMs;
          },
          onCaptureFrame: (samples) => {
            capturedFrames.push(samples);
          },
          onCaptureComplete: () => {
            captureCompleted += 1;
          },
        });

        const tutorRms = mode === "headphone" ? 0.01 : 0.08;
        controller.updateTutorPlayback({ speaking: true, rms: tutorRms, gen: trial + 1, nowMs: 0 });

        // 400ms of quiet / mild bleed before student starts saying "等一下，这一步为什么"
        let t = 0;
        for (let i = 0; i < 12; i += 1) {
          const preNoise = makeSine(sampleRate, 200, mode === "headphone" ? 0.004 : 0.02, frameLen);
          controller.processMicFrame(preNoise, { vadProbability: 0.1, nowMs: t });
          t += 32;
        }

        // Student says first syllable ("等") tagged with distinct marker amplitude on sample 0
        const firstWordMarker = 0.777;
        for (let i = 0; i < 14; i += 1) {
          const speech = makeSine(sampleRate, 440, 0.28, frameLen);
          if (i === 0) speech[0] = firstWordMarker;
          controller.processMicFrame(speech, { vadProbability: 0.94, nowMs: t });
          t += 32;
        }

        // Post-speech silence for redemptionMs (700ms) -> final STT emit once
        for (let i = 0; i < 24; i += 1) {
          controller.processMicFrame(new Float32Array(frameLen), { vadProbability: 0.05, nowMs: t });
          t += 32;
        }

        expect(stopLatencyMs).not.toBeNull();
        expect(stopLatencyMs!).toBeLessThanOrEqual(300); // strict margin inside <= 600ms target
        expect(avatarClosed).toBe(true);
        expect(captureCompleted).toBe(1);
        // Verify first syllable ("等") was preserved via pre-roll ring buffer!
        const preservedFirstWord = capturedFrames.some((f) => Math.abs((f[0] ?? 0) - firstWordMarker) < 1e-4);
        expect(preservedFirstWord).toBe(true);

        if (mode === "headphone") latenciesHeadphone.push(stopLatencyMs!);
        else latenciesSpeaker.push(stopLatencyMs!);
      }
    }

    const p95 = (arr: number[]) => [...arr].sort((a, b) => a - b)[Math.ceil(arr.length * 0.95) - 1]!;
    expect(latenciesHeadphone).toHaveLength(20);
    expect(latenciesSpeaker).toHaveLength(20);
    expect(p95(latenciesHeadphone)).toBeLessThanOrEqual(600);
    expect(p95(latenciesSpeaker)).toBeLessThanOrEqual(600);
  });

  it("handles push-to-interrupt button fallback and double consecutive interruption with zero resurrection", () => {
    const stoppedGens: number[] = [];
    const avatarInterrupts: Array<{ gen: number; playing: boolean | undefined; closed: number | undefined }> = [];

    const controller = new BargeInController({
      onStopTutorAudio: (gen) => stoppedGens.push(gen),
      onAvatarInterrupt: (gen, silentFrame) => {
        avatarInterrupts.push({
          gen,
          playing: silentFrame.playing,
          closed: silentFrame.visemeWeights?.closed,
        });
      },
    });

    // Generation 1 starts with 2 pending TTS requests
    const tts1a = new AbortController();
    const tts1b = new AbortController();
    controller.updateTutorPlayback({ speaking: true, rms: 0.14, gen: 1, nowMs: 100 });
    expect(controller.registerTtsController(1, tts1a)).toBe(true);
    expect(controller.registerTtsController(1, tts1b)).toBe(true);

    // Interrupt #1 via button fallback
    const ev1 = controller.triggerInterrupt("button", 200);
    expect(ev1.cancelledGen).toBe(1);
    expect(ev1.minValidGen).toBe(2);
    expect(tts1a.signal.aborted).toBe(true);
    expect(tts1b.signal.aborted).toBe(true);
    expect(controller.isGenerationAllowed(1)).toBe(false);

    // Late Generation 1 audio telemetry MUST be dropped
    expect(
      controller.filterAudioTelemetry({
        rms: 0.2,
        open: 0.7,
        spread: 0.2,
        round: 0.1,
        sibilant: 0,
        viseme: "aa",
        voiced: true,
        emphasis: 0.3,
        audioTimeMs: 500,
        playing: true,
        gen: 1,
      }),
    ).toBeNull();

    // Generation 2 starts immediately, then Student interrupts #2 rapidly (double consecutive interruption!)
    const tts2 = new AbortController();
    controller.updateTutorPlayback({ speaking: true, rms: 0.15, gen: 2, nowMs: 250 });
    expect(controller.registerTtsController(2, tts2)).toBe(true);

    const ev2 = controller.triggerInterrupt("vad", 310);
    expect(ev2.epoch).toBe(ev1.epoch + 1);
    expect(ev2.cancelledGen).toBe(2);
    expect(ev2.minValidGen).toBe(3);
    expect(tts2.signal.aborted).toBe(true);

    // Neither Gen 1 nor Gen 2 can EVER register new TTS or resurrect avatar actions/telemetry
    const staleTts1 = new AbortController();
    const staleTts2 = new AbortController();
    expect(controller.registerTtsController(1, staleTts1)).toBe(false);
    expect(controller.registerTtsController(2, staleTts2)).toBe(false);
    expect(staleTts1.signal.aborted).toBe(true);
    expect(staleTts2.signal.aborted).toBe(true);
    expect(controller.isGenerationAllowed(1)).toBe(false);
    expect(controller.isGenerationAllowed(2)).toBe(false);
    expect(controller.isGenerationAllowed(3)).toBe(true);

    // Both interrupts stopped audio and closed mouth synchronously
    expect(stoppedGens).toEqual([1, 2]);
    expect(avatarInterrupts).toEqual([
      { gen: 1, playing: false, closed: 1 },
      { gen: 2, playing: false, closed: 1 },
    ]);
  });

  it("exposes reactive state cleanly via useBargeInController hook and PreRollRingBuffer caps duration", () => {
    const ring = new PreRollRingBuffer(400, 16000);
    for (let i = 0; i < 30; i += 1) {
      ring.push(new Float32Array(512).fill(i));
    }
    expect(ring.durationMs()).toBeGreaterThanOrEqual(400);
    expect(ring.durationMs()).toBeLessThan(460);
    const drained = ring.drain();
    expect(drained[drained.length - 1]![0]).toBe(29);
    expect(ring.totalSamples()).toBe(0);

    let latest!: UseBargeInControllerReturn;
    const onStop = vi.fn();
    function Harness() {
      latest = useBargeInController({ onStopTutorAudio: onStop });
      return null;
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => {
      root!.render(createElement(Harness));
    });

    act(() => {
      latest.updateTutorPlayback({ speaking: true, rms: 0.12, gen: 5 });
      latest.triggerInterrupt("button");
    });

    expect(onStop).toHaveBeenCalledWith(5, 1);
    expect(latest.interruptEpoch).toBe(1);
    expect(latest.minValidGen).toBe(6);
    expect(latest.isGenerationAllowed(5)).toBe(false);
    expect(latest.isGenerationAllowed(6)).toBe(true);
  });
});
