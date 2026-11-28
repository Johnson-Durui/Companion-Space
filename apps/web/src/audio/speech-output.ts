import { CSA1_FLAG_LAST, OrderedGenerationQueue, parseCsa1Frame } from "./protocol";
import { AudioVisemeAnalyzer, SILENT_LIPSYNC_FRAME } from "./viseme-analyzer";
import type {
  AudioLipSyncFrame,
  DecodedSpeechChunk,
  WordTiming,
} from "@companion-space/avatar-engine/types";

export type SpeechFormat = "mp3" | "pcm_s16le";

export interface SpeechFrameMetadata {
  format: SpeechFormat;
  last?: boolean;
  sampleRate?: number;
  wordTimings?: WordTiming[];
}

export interface BrowserVoice {
  lang?: string;
  pitch?: number;
  rate?: number;
  voiceId?: string;
}

export interface PlayOptions {
  browserVoice?: BrowserVoice;
  text?: string;
  wordTimings?: WordTiming[];
}

export interface SpeechOutputCallbacks {
  onError?: (error: Error) => void;
  onLevel?: (level: number) => void;
  onAudioTelemetry?: (frame: AudioLipSyncFrame) => void;
  onWordTimings?: (timings: WordTiming[], startAtMs: number) => void;
  onSpeechChunk?: (chunk: DecodedSpeechChunk) => void;
  onSegmentEnd?: (gen: number, seg: number) => void;
  onSegmentStart?: (gen: number, seg: number) => void;
}

interface AudioPacket extends SpeechFrameMetadata {
  gen: number;
  payload: ArrayBuffer;
  seg: number;
}

interface SegmentState {
  ended: boolean;
  pending: number;
  started: boolean;
  startAtSec: number;
  wordTimings?: WordTiming[];
}

interface ActivePlayback {
  cleanup?: () => void;
  gen: number;
  processing: Promise<void>;
  reject: (error: Error) => void;
  resolve: () => void;
  seg: number;
}

const PCM_24K_CHUNK_MS = 40;
const PCM_24K_CHUNK_BYTES = 24000 * 2 * (PCM_24K_CHUNK_MS / 1000); // 1920 bytes = 960 Int16 samples

function decodePcm16(context: AudioContext, payload: ArrayBuffer, sampleRate: number) {
  if (payload.byteLength % 2) throw new Error("PCM16 audio contains a partial sample.");
  const buffer = context.createBuffer(1, payload.byteLength / 2, sampleRate);
  const output = buffer.getChannelData(0);
  const input = new DataView(payload);
  for (let index = 0; index < output.length; index += 1) {
    const sample = input.getInt16(index * 2, true);
    output[index] = sample < 0 ? sample / 0x8000 : sample / 0x7fff;
  }
  return buffer;
}

export function resampleBufferToPcm16_24k(buffer: AudioBuffer): ArrayBuffer {
  const source = buffer.getChannelData(0);
  const sourceRate = buffer.sampleRate || 24000;
  const targetRate = 24000;
  if (!source.length) return new ArrayBuffer(0);
  const targetLength = sourceRate === targetRate
    ? source.length
    : Math.max(1, Math.round((source.length * targetRate) / sourceRate));
  const pcm = new Int16Array(targetLength);
  const ratio = sourceRate / targetRate;
  for (let index = 0; index < targetLength; index += 1) {
    const position = index * ratio;
    const low = Math.min(source.length - 1, Math.floor(position));
    const high = Math.min(source.length - 1, low + 1);
    const frac = position - low;
    const sample = source[low] * (1 - frac) + source[high] * frac;
    const clamped = Math.max(-1, Math.min(1, sample));
    pcm[index] = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
  }
  return pcm.buffer;
}

/**
 * Build a subtle close-mic presence WebAudio chain (`lowshelf` warmth +
 * `peaking` vocal presence + gentle `DynamicsCompressorNode`) when supported by
 * the host AudioContext. Placed BEFORE `analyser` so `analyser -> gain -> dest`
 * stays invariant and telemetry reflects the exact rendered voice signal.
 */
export function buildVoicePresenceInput(
  context: AudioContext,
  destinationNode: AudioNode,
): AudioNode {
  if (typeof context.createBiquadFilter !== "function") {
    return destinationNode;
  }
  try {
    const warmth = context.createBiquadFilter();
    warmth.type = "lowshelf";
    warmth.frequency.value = 180;
    warmth.gain.value = 1.8;

    const presence = context.createBiquadFilter();
    presence.type = "peaking";
    presence.frequency.value = 2800;
    presence.Q.value = 1.1;
    presence.gain.value = 1.6;

    warmth.connect(presence);
    if (typeof context.createDynamicsCompressor === "function") {
      const compressor = context.createDynamicsCompressor();
      compressor.threshold.value = -18;
      compressor.knee.value = 18;
      compressor.ratio.value = 2.4;
      compressor.attack.value = 0.008;
      compressor.release.value = 0.14;
      presence.connect(compressor);
      compressor.connect(destinationNode);
    } else {
      presence.connect(destinationNode);
    }
    return warmth;
  } catch {
    return destinationNode;
  }
}

function getHardwareLatencySec(context: AudioContext): number {
  const outputLatency = (context as AudioContext & { outputLatency?: number }).outputLatency ?? 0;
  const baseLatency = context.baseLatency ?? 0;
  return Math.min(0.4, Math.max(0, outputLatency + baseLatency));
}

export class SpeechOutput {
  private context: AudioContext | null = null;
  private inputNode: AudioNode | null = null;
  private active: ActivePlayback | null = null;
  private readonly buffered = new Map<number, AudioPacket[]>();
  private readonly completeSegments = new Set<number>();
  private readonly finishingSegments = new Set<number>();
  private generation = 0;
  private readonly mp3 = new Map<number, Uint8Array[]>();
  private readonly mp3Timings = new Map<number, WordTiming[]>();
  private readonly segmentTimings = new Map<number, WordTiming[]>();
  private readonly order = new OrderedGenerationQueue<AudioPacket>();
  private scheduledUntil = 0;
  private readonly segments = new Map<number, SegmentState>();
  private readonly sources = new Set<AudioBufferSourceNode>();
  private readonly pendingTimers = new Set<number>();
  private utterance: SpeechSynthesisUtterance | null = null;
  private playbackToken = 0;
  private levelFrame = 0;
  private levelSamples: Float32Array<ArrayBuffer> | null = null;
  private readonly visemeAnalyzer = new AudioVisemeAnalyzer();
  private activeAudioStartSec = 0;
  private volume = 1;
  private muted = false;

  analyser: AnalyserNode | null = null;
  gainNode: GainNode | null = null;

  constructor(private readonly callbacks: SpeechOutputCallbacks = {}) {}

  setVolume(volume: number) {
    this.volume = Number.isFinite(volume) ? Math.max(0, Math.min(1, volume)) : 1;
    this.applyGain();
  }

  setMuted(muted: boolean) {
    this.muted = Boolean(muted);
    this.applyGain();
  }

  private applyGain() {
    if (this.gainNode) {
      this.gainNode.gain.value = this.muted ? 0 : this.volume;
    }
  }

  async prepare() {
    const context = this.getContext();
    if (context.state === "suspended") await context.resume();
  }

  setGeneration(gen: number, firstSeg = 1) {
    if (gen < this.generation) return false;
    if (gen !== this.generation || firstSeg !== 1) {
      this.stop();
      this.generation = gen;
      this.order.reset(gen, firstSeg);
    }
    return true;
  }

  resetGeneration(gen: number, firstSeg = 1) {
    if (gen < this.generation) return false;
    this.stop();
    this.generation = gen;
    this.order.reset(gen, firstSeg);
    return true;
  }

  setSegmentWordTimings(gen: number, seg: number, timings: WordTiming[]) {
    if (gen !== this.generation || !timings.length) return false;
    this.segmentTimings.set(seg, timings);
    const state = this.segments.get(seg);
    if (state) state.wordTimings = timings;
    return true;
  }

  pushFrame(data: ArrayBuffer, metadata: SpeechFrameMetadata) {
    const frame = parseCsa1Frame(data);
    if (frame.gen !== this.generation) return false;
    if (metadata.wordTimings?.length) {
      this.segmentTimings.set(frame.seg, metadata.wordTimings);
    }
    const last = metadata.last || Boolean(frame.flags & CSA1_FLAG_LAST);
    const ready = this.order.push(frame.gen, frame.seg, {
      ...metadata,
      gen: frame.gen,
      last,
      payload: frame.payload,
      seg: frame.seg,
    }, last);
    for (const entry of ready) {
      if (entry.value) {
        entry.value.last ||= entry.last;
        this.accept(entry.value);
      }
    }
    return true;
  }

  finishSegment(gen: number, seg: number) {
    if (gen !== this.generation) return false;
    const ready = this.order.push(gen, seg, null, true);
    for (const entry of ready) {
      if (entry.value) {
        entry.value.last ||= entry.last;
        this.accept(entry.value);
      } else this.completeIncoming(entry.seg);
    }
    return true;
  }

  skipSegment(gen: number, seg: number) {
    if (gen !== this.generation) return false;
    const ready = this.order.push(gen, seg, null, true);
    for (const entry of ready) {
      if (entry.value) {
        entry.value.last ||= entry.last;
        this.accept(entry.value);
      }
    }
    return true;
  }

  play(gen: number, seg: number, options: PlayOptions = {}, signal?: AbortSignal) {
    if (gen !== this.generation) return Promise.reject(new DOMException("Stale audio generation", "AbortError"));
    if (this.active) return Promise.reject(new Error("Another speech segment is already active."));
    if (options.wordTimings?.length) {
      this.segmentTimings.set(seg, options.wordTimings);
    }
    return new Promise<void>((resolve, reject) => {
      const active: ActivePlayback = { gen, seg, processing: Promise.resolve(), reject, resolve };
      this.active = active;
      const abort = () => this.stop(gen);
      signal?.addEventListener("abort", abort, { once: true });
      active.cleanup = () => signal?.removeEventListener("abort", abort);
      const packets = this.buffered.get(seg) ?? [];
      this.buffered.delete(seg);
      for (const packet of packets) this.processActive(active, packet);
      if (this.completeSegments.has(seg)) this.finishActiveAfterPackets(active);
      if (options.text && options.browserVoice) this.startBrowserSpeech(active, options.text, options.browserVoice);
      const state = this.segments.get(seg);
      if (state?.ended && state.pending === 0) this.completeSegment(seg, state);
    });
  }

  useBrowser(gen: number, seg: number, text: string, voice: BrowserVoice = {}, signal?: AbortSignal) {
    return this.play(gen, seg, { browserVoice: voice, text }, signal);
  }

  stop(gen?: number) {
    if (gen !== undefined && gen !== this.generation) return false;
    this.playbackToken += 1;
    this.clearPendingTimers();
    for (const source of this.sources) {
      source.onended = null;
      try {
        source.stop();
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "InvalidStateError")) throw error;
      }
    }
    this.sources.clear();
    this.segments.clear();
    this.buffered.clear();
    this.completeSegments.clear();
    this.finishingSegments.clear();
    this.mp3.clear();
    this.mp3Timings.clear();
    this.segmentTimings.clear();
    if (this.context) this.scheduledUntil = this.context.currentTime;
    this.order.reset(this.generation);
    this.stopLevelMeter();
    this.cancelBrowserSpeech();
    const active = this.active;
    this.active = null;
    active?.cleanup?.();
    active?.reject(new DOMException("Speech playback was stopped", "AbortError"));
    return true;
  }

  async close() {
    this.stop();
    const context = this.context;
    this.context = null;
    this.inputNode = null;
    this.analyser = null;
    this.gainNode = null;
    if (context && context.state !== "closed") await context.close();
  }

  private scheduleTimer(callback: () => void, delayMs: number) {
    const handle: { id?: number } = {};
    let fired = false;
    handle.id = window.setTimeout(() => {
      fired = true;
      if (handle.id !== undefined) this.pendingTimers.delete(handle.id);
      callback();
    }, Math.max(0, delayMs));
    if (!fired) this.pendingTimers.add(handle.id);
  }

  private clearPendingTimers() {
    for (const id of this.pendingTimers) {
      if (typeof window !== "undefined" && typeof window.clearTimeout === "function") {
        window.clearTimeout(id);
      }
    }
    this.pendingTimers.clear();
  }

  private getContext() {
    if (!this.context) {
      this.context = new AudioContext();
      this.analyser = this.context.createAnalyser();
      this.analyser.fftSize = 1024;
      if ("smoothingTimeConstant" in this.analyser) {
        try {
          this.analyser.smoothingTimeConstant = 0.25;
        } catch {
          // ignore read-only stub properties
        }
      }
      this.inputNode = buildVoicePresenceInput(this.context, this.analyser);
      // GainNode sits AFTER analyser so avatar speech-level/viseme tap is unaffected by volume/mute.
      if (typeof this.context.createGain === "function") {
        this.gainNode = this.context.createGain();
        this.applyGain();
        this.analyser.connect(this.gainNode);
        this.gainNode.connect(this.context.destination);
      } else {
        this.analyser.connect(this.context.destination);
      }
      this.scheduledUntil = this.context.currentTime;
    }
    return this.context;
  }

  private async consume(packet: AudioPacket) {
    if (packet.gen !== this.generation) return;
    if (packet.format === "pcm_s16le") {
      const context = this.getContext();
      if (context.state === "suspended") await context.resume();
      if (packet.gen !== this.generation) return;
      const buffer = decodePcm16(context, packet.payload, packet.sampleRate ?? 24000);
      this.schedule(packet, buffer);
      return;
    }
    const chunks = this.mp3.get(packet.seg) ?? [];
    chunks.push(new Uint8Array(packet.payload));
    this.mp3.set(packet.seg, chunks);
    if (packet.wordTimings?.length) {
      this.mp3Timings.set(packet.seg, packet.wordTimings);
    }
  }

  private async decodeMp3(seg: number, gen: number) {
    const chunks = this.mp3.get(seg) ?? [];
    this.mp3.delete(seg);
    const timings = this.mp3Timings.get(seg) ?? this.segmentTimings.get(seg);
    this.mp3Timings.delete(seg);
    if (!chunks.length) return;
    const length = chunks.reduce((total, chunk) => total + chunk.byteLength, 0);
    const encoded = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) {
      encoded.set(chunk, offset);
      offset += chunk.byteLength;
    }
    const context = this.getContext();
    if (context.state === "suspended") await context.resume();
    const buffer = await context.decodeAudioData(encoded.buffer);
    if (gen === this.generation) {
      this.schedule(
        { format: "mp3", gen, last: true, payload: encoded.buffer, seg, wordTimings: timings },
        buffer,
      );
    }
  }

  private accept(packet: AudioPacket) {
    if (packet.last) this.completeSegments.add(packet.seg);
    const active = this.active;
    if (active && active.gen === packet.gen && active.seg === packet.seg) {
      this.processActive(active, packet);
      if (packet.last) this.finishActiveAfterPackets(active);
      return;
    }
    const packets = this.buffered.get(packet.seg) ?? [];
    packets.push(packet);
    this.buffered.set(packet.seg, packets);
  }

  private processActive(active: ActivePlayback, packet: AudioPacket) {
    active.processing = active.processing.then(() => this.consume(packet)).catch((error: unknown) => {
      if (this.active !== active) return;
      this.active = null;
      const reported = error instanceof Error ? error : new Error(String(error));
      active.reject(reported);
      this.callbacks.onError?.(reported);
    });
  }

  private completeIncoming(seg: number) {
    this.completeSegments.add(seg);
    const active = this.active;
    if (active?.seg === seg) this.finishActiveAfterPackets(active);
  }

  private finishActiveAfterPackets(active: ActivePlayback) {
    if (this.finishingSegments.has(active.seg)) return;
    this.finishingSegments.add(active.seg);
    active.processing = active.processing.then(async () => {
      if (this.active !== active) return;
      await this.decodeMp3(active.seg, active.gen);
      this.markSegmentEnded(active.seg);
    }).finally(() => this.finishingSegments.delete(active.seg));
  }

  private schedule(packet: AudioPacket, buffer: AudioBuffer) {
    if (!buffer.length || packet.gen !== this.generation) return;
    const context = this.getContext();
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.inputNode ?? this.analyser!);

    const startAt = Math.max(context.currentTime + 0.01, this.scheduledUntil);
    const token = this.playbackToken;
    this.scheduledUntil = startAt + buffer.duration;
    const hwLatencySec = getHardwareLatencySec(context);
    const audibleDelayMs = Math.max(0, (startAt - context.currentTime + hwLatencySec) * 1000);

    const state = this.segments.get(packet.seg) ?? {
      ended: false,
      pending: 0,
      started: false,
      startAtSec: startAt + hwLatencySec,
      wordTimings: packet.wordTimings ?? this.segmentTimings.get(packet.seg),
    };
    if (!state.wordTimings && (packet.wordTimings || this.segmentTimings.has(packet.seg))) {
      state.wordTimings = packet.wordTimings ?? this.segmentTimings.get(packet.seg);
    }
    state.pending += 1;
    this.segments.set(packet.seg, state);
    if (this.sources.size === 0) {
      this.activeAudioStartSec = startAt + hwLatencySec;
    }

    if (this.callbacks.onSpeechChunk) {
      const pcm16 =
        packet.format === "pcm_s16le" && (packet.sampleRate ?? 24000) === 24000
          ? packet.payload
          : resampleBufferToPcm16_24k(buffer);
      if (pcm16.byteLength <= PCM_24K_CHUNK_BYTES) {
        this.scheduleTimer(() => {
          if (token === this.playbackToken && packet.gen === this.generation) {
            this.callbacks.onSpeechChunk?.({
              gen: packet.gen,
              seg: packet.seg,
              pcm16,
              sampleRate: 24000,
              last: packet.last,
            });
          }
        }, audibleDelayMs);
      } else {
        const totalSlices = Math.ceil(pcm16.byteLength / PCM_24K_CHUNK_BYTES);
        for (let i = 0; i < totalSlices; i += 1) {
          const byteStart = i * PCM_24K_CHUNK_BYTES;
          const byteEnd = Math.min(pcm16.byteLength, byteStart + PCM_24K_CHUNK_BYTES);
          const slice = pcm16.slice(byteStart, byteEnd);
          const isLastSlice = Boolean(packet.last) && i === totalSlices - 1;
          this.scheduleTimer(() => {
            if (token === this.playbackToken && packet.gen === this.generation) {
              this.callbacks.onSpeechChunk?.({
                gen: packet.gen,
                seg: packet.seg,
                pcm16: slice,
                sampleRate: 24000,
                last: isLastSlice,
              });
            }
          }, audibleDelayMs + i * PCM_24K_CHUNK_MS);
        }
      }
    }

    source.onended = () => {
      this.sources.delete(source);
      if (!this.sources.size) this.stopLevelMeter();
      state.pending -= 1;
      if (state.ended && state.pending === 0) this.completeSegment(packet.seg, state);
    };
    this.sources.add(source);
    this.startLevelMeter();
    source.start(startAt);

    this.scheduleTimer(() => {
      if (token === this.playbackToken && packet.gen === this.generation && !state.started) {
        state.started = true;
        this.activeAudioStartSec = state.startAtSec;
        this.callbacks.onSegmentStart?.(packet.gen, packet.seg);
        if (state.wordTimings?.length) {
          this.callbacks.onWordTimings?.(state.wordTimings, Date.now());
        }
      }
    }, audibleDelayMs);
  }

  private markSegmentEnded(seg: number) {
    const state = this.segments.get(seg) ?? {
      ended: false,
      pending: 0,
      started: false,
      startAtSec: this.context?.currentTime ?? 0,
    };
    state.ended = true;
    this.segments.set(seg, state);
    if (state.pending === 0) this.completeSegment(seg, state);
  }

  private completeSegment(seg: number, state: SegmentState) {
    if (this.segments.get(seg) !== state) return;
    this.segments.delete(seg);
    this.completeSegments.delete(seg);
    this.segmentTimings.delete(seg);
    this.callbacks.onSegmentEnd?.(this.generation, seg);
    if (this.active?.seg === seg) {
      const active = this.active;
      this.active = null;
      active.cleanup?.();
      active.resolve();
    }
  }

  private startBrowserSpeech(active: ActivePlayback, text: string, voice: BrowserVoice) {
    if (!("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") {
      const error = new Error("Browser speech synthesis is unavailable.");
      active.reject(error);
      this.callbacks.onError?.(error);
      this.active = null;
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = voice.lang ?? "zh-CN";
    utterance.pitch = voice.pitch ?? 1;
    utterance.rate = voice.rate ?? 1;
    utterance.volume = this.muted ? 0 : this.volume;
    utterance.voice = window.speechSynthesis.getVoices().find((candidate) =>
      candidate.voiceURI === voice.voiceId || candidate.name === voice.voiceId
    ) ?? null;
    utterance.onstart = () => {
      if (this.utterance === utterance) this.callbacks.onSegmentStart?.(active.gen, active.seg);
    };
    utterance.onend = () => this.finishBrowserSpeech(utterance, active.gen, active.seg);
    utterance.onerror = (event) => {
      if (["canceled", "interrupted"].includes(event.error)) return;
      this.failBrowserSpeech(utterance, new Error(`Browser speech failed: ${event.error}`));
    };
    this.utterance = utterance;
    try {
      window.speechSynthesis.speak(utterance);
    } catch (error) {
      this.failBrowserSpeech(utterance, error instanceof Error ? error : new Error(String(error)));
    }
  }

  private cancelBrowserSpeech() {
    if (!this.utterance) return;
    this.utterance = null;
    window.speechSynthesis.cancel();
  }

  private finishBrowserSpeech(utterance: SpeechSynthesisUtterance, gen: number, seg: number) {
    if (this.utterance !== utterance) return;
    this.utterance = null;
    if (gen === this.generation) {
      this.callbacks.onSegmentEnd?.(gen, seg);
      const active = this.active;
      if (active?.gen === gen && active.seg === seg) {
        this.active = null;
        active.cleanup?.();
        active.resolve();
      }
    }
  }

  private failBrowserSpeech(utterance: SpeechSynthesisUtterance, error: Error) {
    if (this.utterance !== utterance) return;
    this.utterance = null;
    const active = this.active;
    this.active = null;
    active?.cleanup?.();
    active?.reject(error);
    this.callbacks.onError?.(error);
  }

  private startLevelMeter() {
    const needsMeter = Boolean(this.callbacks.onLevel || this.callbacks.onAudioTelemetry);
    if (!needsMeter || this.levelFrame || !this.analyser) return;
    if (!this.levelSamples || this.levelSamples.length !== this.analyser.fftSize) {
      this.levelSamples = new Float32Array(this.analyser.fftSize);
    }
    const sample = () => {
      if (!this.sources.size || !this.analyser || !this.levelSamples) {
        this.stopLevelMeter();
        return;
      }
      const context = this.context;
      const sampleRate = context?.sampleRate || 24000;
      const audioTimeMs = context
        ? Math.max(0, (context.currentTime - this.activeAudioStartSec) * 1000)
        : 0;

      if (this.callbacks.onAudioTelemetry) {
        const frame = this.visemeAnalyzer.sampleFromAnalyser(this.analyser, sampleRate, audioTimeMs);
        this.callbacks.onAudioTelemetry(frame);
        this.callbacks.onLevel?.(Math.min(1, frame.rms * 4));
      } else {
        this.analyser.getFloatTimeDomainData(this.levelSamples);
        let energy = 0;
        for (const value of this.levelSamples) energy += value * value;
        this.callbacks.onLevel?.(Math.min(1, Math.sqrt(energy / this.levelSamples.length) * 4));
      }
      this.levelFrame = requestAnimationFrame(sample);
    };
    this.levelFrame = requestAnimationFrame(sample);
  }

  private stopLevelMeter() {
    if (this.levelFrame) cancelAnimationFrame(this.levelFrame);
    this.levelFrame = 0;
    this.visemeAnalyzer.reset();
    this.callbacks.onLevel?.(0);
    this.callbacks.onAudioTelemetry?.({ ...SILENT_LIPSYNC_FRAME });
  }
}
