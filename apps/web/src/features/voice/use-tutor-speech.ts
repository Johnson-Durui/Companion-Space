import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AudioLipSyncFrame,
  DecodedSpeechChunk,
  WordTiming,
} from "@companion-space/avatar-engine/types";
import type { components } from "@companion-space/api-client/schema";
import { api, bodyOf } from "../../app/api";
import { voiceOnThisDevice, whenVoicesAreListed } from "../../audio/browser-voice";
import { buildVoicePresenceInput, resampleBufferToPcm16_24k } from "../../audio/speech-output";
import {
  createSilentLipSyncFrame,
  WebAudioLipSyncSession,
} from "./voice-lip-sync-analyser";
import t from "../../locales/zh-CN.json";

export interface SpeakResult {
  kind: "audio" | "unavailable";
  text: string;
  engine: string;
  format?: "pcm_s16le" | "mp3" | null;
  sample_rate_hz?: number | null;
  audio_b64?: string | null;
  warning?: string | null;
  reason_code?: string | null;
  word_timings?: WordTiming[] | null;
  degraded_from?: string | null;
}

export type VoiceEngine = NonNullable<components["schemas"]["VoiceSpeakRequest"]["engine"]>;

export interface SpeakParams {
  characterId?: string;
  text?: string;
  voiceId?: string;
  /** Let the learner hear a voice before choosing it. The server then speaks its own sample line. */
  engine?: VoiceEngine;
  playbackRate?: number;
  recordedSampleSeq?: number;
  recordedSampleTrack?: string;
  /** Only play browser SpeechSynthesis on server TTS failure when explicitly requested. */
  allowBrowserFallback?: boolean;
}

export interface SpeakCallbacks {
  onStart?: () => void;
  onEnd?: () => void;
  onError?: () => void;
  onLevel?: (level: number) => void;
  onAudioTelemetry?: (frame: AudioLipSyncFrame) => void;
  onSpeechChunk?: (chunk: DecodedSpeechChunk) => void;
  onWordTimings?: (timings: WordTiming[], startAtMs: number) => void;
}

export interface PlayEncodedSpeechOptions extends SpeakCallbacks {
  playbackRate?: number;
  gen?: number;
  onError?: () => void;
}

interface TutorSpeechCallbacks extends Omit<SpeakCallbacks, "onStart"> {
  onStart?: (result: SpeakResult) => void;
}

const PCM_24K_CHUNK_MS = 40;
const PCM_24K_CHUNK_BYTES = 24000 * 2 * (PCM_24K_CHUNK_MS / 1000);

let sharedPlaybackAudioCtx: AudioContext | null = null;
let sharedPlaybackAudioCtor: typeof AudioContext | null = null;

function getAudioContextCtor(): typeof AudioContext | undefined {
  if (typeof window === "undefined") return undefined;
  return (
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  );
}

function acquirePlaybackAudioContext(AudioCtx: typeof AudioContext): {
  ctx: AudioContext;
  shared: boolean;
} {
  const isNativeBrowserCtor =
    AudioCtx.name === "AudioContext" || AudioCtx.name === "webkitAudioContext";
  if (!isNativeBrowserCtor) {
    return { ctx: new AudioCtx(), shared: false };
  }
  if (
    sharedPlaybackAudioCtx &&
    sharedPlaybackAudioCtor === AudioCtx &&
    sharedPlaybackAudioCtx.state !== "closed"
  ) {
    return { ctx: sharedPlaybackAudioCtx, shared: true };
  }
  sharedPlaybackAudioCtx = new AudioCtx();
  sharedPlaybackAudioCtor = AudioCtx;
  return { ctx: sharedPlaybackAudioCtx, shared: true };
}

function warmPlaybackAudioContext(): void {
  const AudioCtx = getAudioContextCtor();
  if (!AudioCtx) return;
  const isNativeBrowserCtor =
    AudioCtx.name === "AudioContext" || AudioCtx.name === "webkitAudioContext";
  if (!isNativeBrowserCtor) return;
  try {
    const { ctx } = acquirePlaybackAudioContext(AudioCtx);
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
  } catch {
    // ignore autoplay/browser restriction before user gesture
  }
}

export async function requestTutorSpeech(params: {
  characterId?: string;
  text?: string;
  voiceId?: string;
  engine?: VoiceEngine;
}, signal?: AbortSignal): Promise<SpeakResult> {
  warmPlaybackAudioContext();
  return bodyOf(
    await api.POST("/api/v2/voice/speak", {
      signal,
      body: {
        character_id: params.characterId ?? null,
        text: params.text ? params.text.slice(0, 240) : null,
        voice_id: params.voiceId ?? null,
        engine: params.engine ?? null,
      },
    }),
  ) as SpeakResult;
}

export function prepareTutorSpeech(params: SpeakParams, after?: Promise<unknown>) {
  const controller = new AbortController();
  const start = () => {
    controller.signal.throwIfAborted();
    if (params.recordedSampleSeq === undefined) return requestTutorSpeech(params, controller.signal);
    const query = new URLSearchParams({ audio: String(params.recordedSampleSeq) });
    if (params.recordedSampleTrack) query.set("track", params.recordedSampleTrack);
    return fetch(`/api/v2/sample-lesson?${query}`, { signal: controller.signal })
      .then(async (response): Promise<SpeakResult> => {
        if (!response.ok) throw new Error("Sample narration unavailable");
        return response.json();
      });
  };
  const result = after ? after.then(start, start) : start();
  // A speculative request may fail before the player reaches it.
  result.catch(() => undefined);
  return { result, cancel: () => controller.abort() };
}

function decodeBase64Bytes(b64: string): Uint8Array {
  const binary = window.atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

function playViaHtmlAudioElement(
  result: SpeakResult,
  options: PlayEncodedSpeechOptions | undefined,
  isStopped: () => boolean,
  notifyStart: () => void,
): () => void {
  const audio = new Audio(`data:audio/mpeg;base64,${result.audio_b64}`);
  if (options?.playbackRate) audio.playbackRate = options.playbackRate;
  audio.onplaying = notifyStart;
  audio.onended = () => {
    options?.onLevel?.(0);
    options?.onAudioTelemetry?.(createSilentLipSyncFrame(options?.gen));
    if (!isStopped()) options?.onEnd?.();
  };
  audio.onerror = () => {
    options?.onLevel?.(0);
    options?.onAudioTelemetry?.(createSilentLipSyncFrame(options?.gen));
    if (!isStopped()) options?.onError?.();
  };
  void audio.play().then(notifyStart).catch(() => {
    if (!isStopped()) options?.onError?.();
  });
  return () => {
    audio.onplaying = null;
    audio.onended = null;
    audio.onerror = null;
    audio.pause();
    audio.src = "";
    options?.onLevel?.(0);
    options?.onAudioTelemetry?.(createSilentLipSyncFrame(options?.gen));
  };
}

export function playEncodedSpeech(
  result: SpeakResult,
  options?: PlayEncodedSpeechOptions,
): () => void {
  if (result.kind !== "audio" || !result.audio_b64) {
    options?.onError?.();
    return () => {};
  }

  let stopped = false;
  let started = false;
  const timers = new Set<number>();
  let fallbackCleanup: (() => void) | null = null;
  const lipSyncSession = new WebAudioLipSyncSession();
  const gen = options?.gen;

  const scheduleTimer = (fn: () => void, delayMs: number) => {
    const handle: { id?: number } = {};
    let fired = false;
    handle.id = window.setTimeout(() => {
      fired = true;
      if (handle.id !== undefined) timers.delete(handle.id);
      if (!stopped) fn();
    }, Math.max(0, delayMs));
    if (!fired) timers.add(handle.id);
  };

  const clearAllTimers = () => {
    for (const id of timers) {
      if (typeof window !== "undefined" && typeof window.clearTimeout === "function") {
        window.clearTimeout(id);
      }
    }
    timers.clear();
  };

  const stopTelemetry = () => {
    if (lipSyncSession.isActive()) {
      lipSyncSession.stop(gen);
    } else {
      options?.onLevel?.(0);
      options?.onAudioTelemetry?.(createSilentLipSyncFrame(gen));
    }
  };

  const notifyStart = () => {
    if (stopped || started) return;
    started = true;
    options?.onStart?.();
    if (result.word_timings?.length) {
      options?.onWordTimings?.(result.word_timings, Date.now());
    }
  };

  const AudioCtx = getAudioContextCtor();
  const canUseWebAudioForMp3 =
    Boolean(AudioCtx) &&
    typeof AudioCtx?.prototype?.decodeAudioData === "function";

  // In environments without WebAudio (or minimal test stubs without decodeAudioData),
  // fall back to HTMLAudioElement for MP3 while PCM16 requires WebAudio.
  if (result.format !== "pcm_s16le" && !canUseWebAudioForMp3) {
    const htmlCleanup = playViaHtmlAudioElement(result, options, () => stopped, notifyStart);
    return () => {
      stopped = true;
      clearAllTimers();
      htmlCleanup();
    };
  }

  if (!AudioCtx) {
    options?.onError?.();
    return () => {};
  }

  const { ctx, shared: isSharedCtx } = acquirePlaybackAudioContext(AudioCtx);
  let source: AudioBufferSourceNode | null = null;
  let activeAnalyser: AnalyserNode | null = null;

  const releaseNodes = () => {
    try {
      source?.disconnect();
    } catch {
      // ignore disconnect errors
    }
    try {
      activeAnalyser?.disconnect();
    } catch {
      // ignore disconnect errors
    }
    activeAnalyser = null;
    if (!isSharedCtx) {
      void ctx.close().catch(() => {});
    }
  };

  const startWebAudioBuffer = (buffer: AudioBuffer) => {
    if (stopped) return;
    const analyser = typeof ctx.createAnalyser === "function" ? ctx.createAnalyser() : null;
    activeAnalyser = analyser;
    if (analyser) {
      analyser.fftSize = 1024;
      if ("smoothingTimeConstant" in analyser) {
        try {
          analyser.smoothingTimeConstant = 0.22;
        } catch {
          // ignore read-only stub property
        }
      }
      analyser.connect(ctx.destination);
    }

    const inputNode = analyser ? buildVoicePresenceInput(ctx, analyser) : ctx.destination;
    const node = ctx.createBufferSource();
    source = node;
    node.buffer = buffer;
    const rate = options?.playbackRate && options.playbackRate > 0 ? options.playbackRate : 1;
    if (rate !== 1 && node.playbackRate) node.playbackRate.value = rate;
    node.connect(inputNode);

    const outputLatency = (ctx as AudioContext & { outputLatency?: number }).outputLatency ?? 0;
    const hwLatencySec = Math.min(0.4, Math.max(0, outputLatency + (ctx.baseLatency ?? 0)));
    const startAtSec = ctx.currentTime + 0.01;
    const audibleDelayMs = Math.max(0, (startAtSec - ctx.currentTime + hwLatencySec) * 1000);

    if (options?.onSpeechChunk) {
      const pcm16 = resampleBufferToPcm16_24k(buffer);
      const totalSlices = Math.max(1, Math.ceil(pcm16.byteLength / PCM_24K_CHUNK_BYTES));
      const sliceDelayMs = PCM_24K_CHUNK_MS / rate;
      for (let i = 0; i < totalSlices; i += 1) {
        const byteStart = i * PCM_24K_CHUNK_BYTES;
        const byteEnd = Math.min(pcm16.byteLength, byteStart + PCM_24K_CHUNK_BYTES);
        const slice = pcm16.slice(byteStart, byteEnd);
        const isLast = i === totalSlices - 1;
        scheduleTimer(() => {
          options.onSpeechChunk?.({
            gen: gen ?? 1,
            seg: 1,
            pcm16: slice,
            sampleRate: 24000,
            last: isLast,
          });
        }, audibleDelayMs + i * sliceDelayMs);
      }
    }

    node.onended = () => {
      clearAllTimers();
      stopTelemetry();
      releaseNodes();
      if (!stopped) options?.onEnd?.();
    };

    const startTelemetryLoop = () => {
      if (!analyser || (!options?.onLevel && !options?.onAudioTelemetry)) return;
      lipSyncSession.start({
        analyser,
        sampleRate: ctx.sampleRate || 24000,
        getAudioTimeMs: () => Math.max(0, (ctx.currentTime - startAtSec - hwLatencySec) * 1000),
        gen,
        onFrame: (frame) => options?.onAudioTelemetry?.(frame),
        onLevel: options?.onLevel,
      });
    };

    node.start(startAtSec);
    startTelemetryLoop();
    if (audibleDelayMs <= 4) {
      notifyStart();
    } else {
      scheduleTimer(notifyStart, audibleDelayMs);
    }
  };

  const run = async () => {
    try {
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      if (stopped) return;

      const bytes = decodeBase64Bytes(result.audio_b64!);
      if (result.format === "pcm_s16le") {
        const sampleCount = Math.floor(bytes.byteLength / 2);
        const view = new DataView(bytes.buffer, bytes.byteOffset, sampleCount * 2);
        const sampleRate = result.sample_rate_hz || 24000;
        const buffer = ctx.createBuffer(1, Math.max(1, sampleCount), sampleRate);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < sampleCount; i += 1) {
          channel[i] = view.getInt16(i * 2, true) / 32768;
        }
        startWebAudioBuffer(buffer);
        return;
      }

      const rawCopy = new Uint8Array(bytes).buffer;
      let decoded: AudioBuffer;
      try {
        decoded = await ctx.decodeAudioData(rawCopy);
      } catch {
        // If WebAudio cannot decode (e.g., stub bytes in tests or codec edge case),
        // gracefully fall back to HTMLAudioElement without failing valid audio playback.
        releaseNodes();
        if (!stopped) {
          fallbackCleanup = playViaHtmlAudioElement(result, options, () => stopped, notifyStart);
        }
        return;
      }
      if (stopped) return;
      startWebAudioBuffer(decoded);
    } catch {
      stopTelemetry();
      releaseNodes();
      if (!stopped) options?.onError?.();
    }
  };

  void run();

  return () => {
    stopped = true;
    clearAllTimers();
    stopTelemetry();
    fallbackCleanup?.();
    fallbackCleanup = null;
    try {
      source?.stop();
    } catch {
      // already stopped
    }
    releaseNodes();
  };
}

export function playBrowserSpeech(
  text: string,
  callbacks?: {
    onStart?: () => void;
    onEnd?: () => void;
    onError?: () => void;
  },
): () => void {
  const cleaned = text.trim();
  const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
  if (!cleaned || !synth || typeof SpeechSynthesisUtterance === "undefined") {
    callbacks?.onError?.();
    return () => {};
  }

  let stopped = false;
  let started = false;
  const utterance = new SpeechSynthesisUtterance(cleaned);
  utterance.onstart = () => {
    if (stopped || started) return;
    started = true;
    callbacks?.onStart?.();
  };
  utterance.onend = () => {
    if (!stopped) callbacks?.onEnd?.();
  };
  utterance.onerror = (event) => {
    if (stopped) return;
    if (started && event && (event.error === "canceled" || event.error === "interrupted")) {
      callbacks?.onEnd?.();
      return;
    }
    callbacks?.onError?.();
  };

  whenVoicesAreListed(() => {
    if (stopped) return;
    const speaker = voiceOnThisDevice();
    if (!speaker) {
      callbacks?.onError?.();
      return;
    }
    utterance.voice = speaker;
    utterance.lang = speaker.lang;
    try {
      synth.cancel();
      synth.speak(utterance);
    } catch {
      if (!stopped) callbacks?.onError?.();
    }
  });

  return () => {
    stopped = true;
    utterance.onstart = null;
    utterance.onend = null;
    utterance.onerror = null;
    try {
      synth.cancel();
    } catch {
      // ignore cancel failure during cleanup
    }
  };
}

export interface UseTutorSpeechReturn {
  speak: (
    params: SpeakParams,
    callbacks?: TutorSpeechCallbacks,
    prepared?: ReturnType<typeof prepareTutorSpeech>,
  ) => Promise<boolean>;
  stop: () => void;
  loading: boolean;
  speaking: boolean;
  unavailable: boolean;
  browserFallback: boolean;
  warning: string | null;
  engine: string | null;
  degradedFrom: string | null;
  degradedReason: string | null;
}

/** Say why there is no sound. Not having chosen a voice yet, or having chosen captions, is no fault. */
export function silenceReason(reason: string | null): string {
  if (reason === "voice_not_chosen") return t.speech.notChosen;
  if (reason === "captions_only") return t.speech.captionsOnly;
  return t.speech.unavailable;
}

/**
 * Unified out-of-classroom tutor speech hook.
 * Marks `speaking = true` strictly when audible playback begins (`onStart`),
 * streams real-time WebAudio viseme/energy telemetry (`onAudioTelemetry`),
 * and NEVER silently falls back to robotic browser SpeechSynthesis unless
 * browser engine was explicitly configured or `allowBrowserFallback: true`.
 */
export function useTutorSpeech(): UseTutorSpeechReturn {
  const [loading, setLoading] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [browserFallback, setBrowserFallback] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);
  const [engine, setEngine] = useState<string | null>(null);
  const [degradedFrom, setDegradedFrom] = useState<string | null>(null);
  const [degradedReason, setDegradedReason] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const seqRef = useRef(0);

  const stop = useCallback(() => {
    seqRef.current += 1;
    stopRef.current?.();
    stopRef.current = null;
    setLoading(false);
    setSpeaking(false);
  }, []);

  useEffect(() => stop, [stop]);

  const speak = useCallback(
    async (
      params: SpeakParams,
      callbacks?: TutorSpeechCallbacks,
      prepared?: ReturnType<typeof prepareTutorSpeech>,
    ) => {
      stop();
      const mySeq = seqRef.current;
      setLoading(true);
      setUnavailable(false);
      setBrowserFallback(false);
      setWarning(null);
      setEngine(null);
      setDegradedFrom(null);
      setDegradedReason(null);
      try {
        const request = prepared ?? prepareTutorSpeech(params);
        stopRef.current = request.cancel;
        const result = await request.result;
        if (seqRef.current !== mySeq) return false;
        setEngine(result.engine || null);
        if (result.warning) setWarning(result.warning);
        if (result.degraded_from) setDegradedFrom(result.degraded_from);

        const runPlayback = (
          startPlayback: (handlers: {
            onStart: () => void;
            onEnd: () => void;
            onError: () => void;
          }) => () => void,
          isDegradedBrowserFallback = false,
        ) =>
          new Promise<boolean>((resolve) => {
            let settled = false;
            const settle = (ok: boolean) => {
              if (settled) return;
              settled = true;
              resolve(ok);
            };
            const cleanup = startPlayback({
              onStart: () => {
                if (seqRef.current !== mySeq) {
                  settle(false);
                  return;
                }
                setLoading(false);
                setSpeaking(true);
                setBrowserFallback(isDegradedBrowserFallback);
                callbacks?.onStart?.(result);
                settle(true);
              },
              onEnd: () => {
                if (seqRef.current === mySeq) {
                  setLoading(false);
                  setSpeaking(false);
                  callbacks?.onEnd?.();
                }
                settle(true);
              },
              onError: () => {
                if (seqRef.current === mySeq) {
                  setLoading(false);
                  setSpeaking(false);
                  setBrowserFallback(false);
                  setUnavailable(true);
                  setDegradedReason("audio_playback_failed");
                  callbacks?.onError?.();
                }
                settle(false);
              },
            });
            stopRef.current = () => {
              cleanup();
              settle(false);
            };
          });

        if (result.kind !== "audio" || !result.audio_b64) {
          const fallbackText = result.text?.trim();
          const explicitBrowser = result.reason_code === "browser_engine";
          const allowFallback = !["offline_tts_unavailable", "captions_only"].includes(result.reason_code ?? "") &&
            (explicitBrowser || params.allowBrowserFallback === true);
          if (!fallbackText || !allowFallback) {
            setLoading(false);
            setSpeaking(false);
            setBrowserFallback(false);
            setUnavailable(true);
            setDegradedReason(result.reason_code || "tts_unavailable");
            return false;
          }
          const isDegradedFallback = !explicitBrowser;
          if (isDegradedFallback) {
            setDegradedReason(result.reason_code || "tts_unavailable");
          }
          return await runPlayback(
            (handlers) => playBrowserSpeech(fallbackText, handlers),
            isDegradedFallback,
          );
        }

        return await runPlayback(
          (handlers) =>
            playEncodedSpeech(result, {
              ...handlers,
              playbackRate: params.playbackRate,
              gen: mySeq,
              onLevel: callbacks?.onLevel,
              onAudioTelemetry: callbacks?.onAudioTelemetry,
              onSpeechChunk: callbacks?.onSpeechChunk,
              onWordTimings: callbacks?.onWordTimings,
            }),
          false,
        );
      } catch {
        if (seqRef.current !== mySeq) return false;
        setLoading(false);
        setSpeaking(false);
        setBrowserFallback(false);
        setUnavailable(true);
        setDegradedReason("tts_request_failed");
        return false;
      }
    },
    [stop],
  );

  return {
    speak,
    stop,
    loading,
    speaking,
    unavailable,
    browserFallback,
    warning,
    engine,
    degradedFrom,
    degradedReason,
  };
}
