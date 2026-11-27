export type AmbientTrackId = "rain" | "fireplace" | "library" | "wind";

export interface AmbientTrackOption {
  id: AmbientTrackId;
  label: string;
}

export const AMBIENT_TRACKS: AmbientTrackOption[] = [
  { id: "rain", label: "微雨窗檐" },
  { id: "fireplace", label: "壁炉暖火" },
  { id: "library", label: "图书馆翻书" },
  { id: "wind", label: "夏夜风声" },
];

type AudioContextCtor = typeof AudioContext;

function resolveAudioContextCtor(): AudioContextCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as Window & {
    AudioContext?: AudioContextCtor;
    webkitAudioContext?: AudioContextCtor;
  };
  return win.AudioContext ?? win.webkitAudioContext ?? null;
}

function createNoiseBuffer(ctx: AudioContext, kind: "pink" | "brown"): AudioBuffer {
  const sampleRate = ctx.sampleRate || 44100;
  const length = sampleRate * 2;
  const buffer = ctx.createBuffer(1, length, sampleRate);
  const data = buffer.getChannelData(0);

  if (kind === "brown") {
    let last = 0;
    for (let i = 0; i < length; i += 1) {
      const white = Math.random() * 2 - 1;
      last = (last + 0.02 * white) / 1.02;
      data[i] = Math.max(-1, Math.min(1, last * 3.2));
    }
  } else {
    let b0 = 0;
    let b1 = 0;
    let b2 = 0;
    for (let i = 0; i < length; i += 1) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99765 * b0 + white * 0.099046;
      b1 = 0.963 * b1 + white * 0.2965164;
      b2 = 0.57 * b2 + white * 1.0526913;
      data[i] = Math.max(-1, Math.min(1, (b0 + b1 + b2 + white * 0.1848) * 0.11));
    }
  }
  return buffer;
}

export class AmbientAudioEngine {
  private ctx: AudioContext | null = null;
  private source: AudioBufferSourceNode | null = null;
  private lfo: OscillatorNode | null = null;
  private masterGain: GainNode | null = null;
  private track: AmbientTrackId | null = null;
  private volume = 0.45;
  private muted = false;
  private playing = false;

  getTrack(): AmbientTrackId | null {
    return this.track;
  }

  isPlaying(): boolean {
    return this.playing;
  }

  getVolume(): number {
    return this.volume;
  }

  isMuted(): boolean {
    return this.muted;
  }

  play(track: AmbientTrackId): boolean {
    this.stopNodes();
    this.track = track;
    this.playing = true;

    const Ctor = resolveAudioContextCtor();
    if (!Ctor) {
      return true;
    }

    try {
      if (!this.ctx || this.ctx.state === "closed") {
        this.ctx = new Ctor();
      }
      if (this.ctx.state === "suspended") {
        void this.ctx.resume().catch(() => undefined);
      }

      const noiseKind = track === "rain" ? "pink" : "brown";
      const source = this.ctx.createBufferSource();
      source.buffer = createNoiseBuffer(this.ctx, noiseKind);
      source.loop = true;

      const filter = this.ctx.createBiquadFilter();
      if (track === "rain") {
        filter.type = "bandpass";
        filter.frequency.value = 1100;
        filter.Q.value = 0.6;
      } else if (track === "fireplace") {
        filter.type = "lowpass";
        filter.frequency.value = 340;
      } else if (track === "library") {
        filter.type = "lowpass";
        filter.frequency.value = 240;
      } else {
        filter.type = "bandpass";
        filter.frequency.value = 520;
        filter.Q.value = 1.4;
      }

      const gain = this.ctx.createGain();
      gain.gain.value = this.muted ? 0 : this.volume * 0.35;

      source.connect(filter);
      filter.connect(gain);
      gain.connect(this.ctx.destination);

      if (track === "wind" || track === "fireplace") {
        const lfo = this.ctx.createOscillator();
        const lfoGain = this.ctx.createGain();
        lfo.frequency.value = track === "wind" ? 0.14 : 0.8;
        lfoGain.gain.value = track === "wind" ? 180 : 65;
        lfo.connect(lfoGain);
        lfoGain.connect(filter.frequency);
        lfo.start();
        this.lfo = lfo;
      }

      source.start();
      this.source = source;
      this.masterGain = gain;
      return true;
    } catch {
      this.stopNodes();
      return false;
    }
  }

  setVolume(nextVolume: number): void {
    const clamped = Math.max(0, Math.min(1, nextVolume));
    this.volume = clamped;
    if (this.masterGain && !this.muted) {
      this.masterGain.gain.value = clamped * 0.35;
    }
  }

  setMuted(nextMuted: boolean): void {
    this.muted = nextMuted;
    if (this.masterGain) {
      this.masterGain.gain.value = nextMuted ? 0 : this.volume * 0.35;
    }
  }

  stop(): void {
    this.stopNodes();
    this.playing = false;
    this.track = null;
  }

  dispose(): void {
    this.stop();
    if (this.ctx && this.ctx.state !== "closed") {
      void this.ctx.close().catch(() => undefined);
    }
    this.ctx = null;
  }

  private stopNodes(): void {
    if (this.source) {
      try {
        this.source.stop();
        this.source.disconnect();
      } catch {
        // Ignore already-stopped node.
      }
      this.source = null;
    }
    if (this.lfo) {
      try {
        this.lfo.stop();
        this.lfo.disconnect();
      } catch {
        // Ignore already-stopped LFO.
      }
      this.lfo = null;
    }
    if (this.masterGain) {
      try {
        this.masterGain.disconnect();
      } catch {
        // Ignore disconnect error.
      }
      this.masterGain = null;
    }
  }
}
