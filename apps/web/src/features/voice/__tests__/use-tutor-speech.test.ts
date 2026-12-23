// @vitest-environment happy-dom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AudioLipSyncFrame, WordTiming } from "@companion-space/avatar-engine/types";
import { api } from "../../../app/api";
import {
  playEncodedSpeech,
  prepareTutorSpeech,
  useTutorSpeech,
  type SpeakResult,
  type UseTutorSpeechReturn,
} from "../use-tutor-speech";

it("binds a prerecorded utterance to its course when sequence numbers overlap", async () => {
  const urls: URL[] = [];
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    urls.push(new URL(String(input), "http://localhost"));
    return Response.json({ kind: "audio" });
  });
  try {
    await prepareTutorSpeech({ recordedSampleSeq: 3, recordedSampleTrack: "probability" }).result;
    expect(urls[0]?.searchParams.get("audio")).toBe("3");
    expect(urls[0]?.searchParams.get("track")).toBe("probability");
  } finally {
    fetchSpy.mockRestore();
  }
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLDivElement | null = null;

function mountHook(): { get: () => UseTutorSpeechReturn } {
  let latest!: UseTutorSpeechReturn;
  function Harness() {
    latest = useTutorSpeech();
    return null;
  }
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => {
    root!.render(createElement(Harness));
  });
  return { get: () => latest };
}

class RichAudioSource {
  buffer: AudioBuffer | null = null;
  playbackRate = { value: 1 };
  onended: (() => void) | null = null;
  startedAt: number | null = null;
  stopped = false;
  connect(node: AudioNode) {
    return node;
  }
  start(when = 0) {
    this.startedAt = when;
  }
  stop() {
    this.stopped = true;
  }
  finish() {
    this.onended?.();
  }
}

class RichAudioContext {
  static lastInstance: RichAudioContext | null = null;
  currentTime = 0;
  sampleRate = 24000;
  baseLatency = 0;
  outputLatency = 0;
  state: AudioContextState = "running";
  destination = {} as AudioDestinationNode;
  sources: RichAudioSource[] = [];
  decodedCalls = 0;

  constructor() {
    RichAudioContext.lastInstance = this;
  }

  createAnalyser() {
    return {
      fftSize: 1024,
      frequencyBinCount: 512,
      smoothingTimeConstant: 0.25,
      connect() {},
      getFloatTimeDomainData(buf: Float32Array) {
        buf.fill(0.2);
      },
      getFloatFrequencyData(buf: Float32Array) {
        buf.fill(-60);
        for (let i = 20; i < 45; i += 1) buf[i] = -6;
      },
    } as unknown as AnalyserNode;
  }

  createBuffer(_channels: number, length: number, sampleRate: number) {
    const data = new Float32Array(length);
    data.fill(0.15);
    return {
      length,
      sampleRate,
      duration: length / sampleRate,
      getChannelData: () => data,
    } as unknown as AudioBuffer;
  }

  createBufferSource() {
    const src = new RichAudioSource();
    this.sources.push(src);
    return src as unknown as AudioBufferSourceNode;
  }

  decodeAudioData() {
    this.decodedCalls += 1;
    // 120ms @ 24kHz -> 2880 samples -> 3 paced 40ms PCM chunks
    return Promise.resolve(this.createBuffer(1, 2880, 24000));
  }

  resume() {
    return Promise.resolve();
  }

  close() {
    this.state = "closed";
    return Promise.resolve();
  }
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  host?.remove();
  host = null;
  RichAudioContext.lastInstance = null;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("playEncodedSpeech & useTutorSpeech telemetry and honest degradation", () => {
  it("routes MP3 through WebAudio AnalyserNode, streams AudioLipSyncFrame + paced 40ms chunks + wordTimings", async () => {
    vi.useFakeTimers();
    const rafRef: { cb: FrameRequestCallback | null } = { cb: null };
    vi.stubGlobal("AudioContext", RichAudioContext);
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      rafRef.cb = cb;
      return 42;
    });
    vi.stubGlobal("cancelAnimationFrame", vi.fn());

    const frames: AudioLipSyncFrame[] = [];
    const chunks: ArrayBuffer[] = [];
    const receivedTimings: Array<{ timings: WordTiming[]; startAtMs: number }> = [];
    const onStart = vi.fn();
    const onEnd = vi.fn();

    const result: SpeakResult = {
      kind: "audio",
      text: "你好世界",
      engine: "edge",
      format: "mp3",
      audio_b64: "SUQzAw==",
      word_timings: [
        { offsetMs: 0, durationMs: 200, text: "你好" },
        { offsetMs: 200, durationMs: 220, text: "世界" },
      ],
    };

    const cleanup = playEncodedSpeech(result, {
      onStart,
      onEnd,
      onAudioTelemetry: (frame) => frames.push(frame),
      onSpeechChunk: (chunk) => chunks.push(chunk.pcm16),
      onWordTimings: (timings, startAtMs) => receivedTimings.push({ timings, startAtMs }),
    });

    await Promise.resolve();
    await Promise.resolve();
    expect(RichAudioContext.lastInstance?.decodedCalls).toBe(1);

    // Audible start fires after startAt delay (10ms)
    vi.advanceTimersByTime(15);
    expect(onStart).toHaveBeenCalledOnce();
    expect(receivedTimings).toHaveLength(1);
    expect(receivedTimings[0]?.timings[0]?.text).toBe("你好");
    expect(Math.abs((receivedTimings[0]?.startAtMs ?? 0) - Date.now())).toBeLessThan(5_000);

    // 1st 40ms chunk emitted at audible start, 2nd at +40ms, 3rd at +80ms
    expect(chunks.length).toBe(1);
    vi.advanceTimersByTime(45);
    expect(chunks.length).toBe(2);
    vi.advanceTimersByTime(45);
    expect(chunks.length).toBe(3);

    // Telemetry frame emitted from AnalyserNode
    rafRef.cb?.(16);
    expect(frames.length).toBeGreaterThanOrEqual(1);
    expect(frames[0]?.voiced).toBe(true);

    // End resets telemetry to silent
    RichAudioContext.lastInstance?.sources[0]?.finish();
    expect(onEnd).toHaveBeenCalledOnce();
    expect(frames[frames.length - 1]?.viseme).toBe("sil");
    cleanup();
  });

  it("never silently triggers robotic window.speechSynthesis on tts_unavailable unless explicitly allowed", async () => {
    const speakSpy = vi.fn();
    vi.stubGlobal("SpeechSynthesisUtterance", class {
      constructor(public text: string) {}
    });
    vi.stubGlobal("speechSynthesis", { speak: speakSpy, cancel: vi.fn() });
    vi.spyOn(api, "POST").mockResolvedValue({
      data: {
        kind: "unavailable",
        text: "你好，欢迎回来。",
        engine: "browser",
        warning: "Online TTS unreachable",
        reason_code: "tts_unavailable",
        degraded_from: "edge",
      },
      response: { ok: true, status: 200 },
    } as never);

    const hook = mountHook();
    let ok = true;
    await act(async () => {
      ok = await hook.get().speak({ characterId: "tutor-tangling", text: "你好，欢迎回来。" });
    });

    expect(ok).toBe(false);
    expect(speakSpy).not.toHaveBeenCalled();
    expect(hook.get().unavailable).toBe(true);
    expect(hook.get().browserFallback).toBe(false);
    expect(hook.get().degradedFrom).toBe("edge");
    expect(hook.get().degradedReason).toBe("tts_unavailable");
  });

  it("still allows browser speechSynthesis when explicitly selected (browser_engine)", async () => {
    const utterances: Array<{ onstart?: () => void; onend?: () => void }> = [];
    vi.stubGlobal("SpeechSynthesisUtterance", class {
      lang = "";
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: ((ev: { error: string }) => void) | null = null;
      constructor(public text: string) {}
    });
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [{ name: "Huihui", voiceURI: "huihui", lang: "zh-CN", localService: true }],
      speak: vi.fn((u) => {
        utterances.push(u);
        u.onstart?.();
      }),
      cancel: vi.fn(),
    });
    vi.spyOn(api, "POST").mockResolvedValue({
      data: {
        kind: "unavailable",
        text: "你好，欢迎回来。",
        engine: "browser",
        reason_code: "browser_engine",
      },
      response: { ok: true, status: 200 },
    } as never);

    const hook = mountHook();
    let ok = false;
    await act(async () => {
      ok = await hook.get().speak({ characterId: "tutor-tangling", text: "你好，欢迎回来。" });
    });

    expect(ok).toBe(true);
    expect(utterances).toHaveLength(1);
    expect(hook.get().speaking).toBe(true);
    expect(hook.get().browserFallback).toBe(false);
    expect(hook.get().unavailable).toBe(false);
  });
});
