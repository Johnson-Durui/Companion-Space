import type { CameraPresenceState } from "./types";

interface DetectedFaceLike {
  boundingBox: {
    x: number;
    y: number;
    width: number;
    height: number;
  };
}

interface FaceDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedFaceLike[]>;
}

interface FaceDetectorConstructorLike {
  new (options?: { fastMode?: boolean; maxDetectedFaces?: number }): FaceDetectorLike;
}

export interface CameraPresenceStartOptions {
  consentGranted: boolean;
  sampleFps?: number;
}

export interface CameraPresenceCallbacks {
  onStateChange?: (state: CameraPresenceState) => void;
  onError?: (code: CameraPresenceErrorCode) => void;
}

export type CameraPresenceErrorCode =
  | "consent_required"
  | "camera_unsupported"
  | "camera_denied";

export interface FrameLumaSample {
  meanLuma: number;
  centerVariance: number;
  motionDelta: number;
}

export function classifyLocalPresence(
  sample: FrameLumaSample,
  stillFrames: number,
  absentFrames: number,
): CameraPresenceState {
  if (sample.meanLuma < 14 || (sample.centerVariance < 8 && absentFrames >= 4)) {
    return "looking_away";
  }
  if (stillFrames >= 8 && sample.motionDelta < 1.2 && sample.meanLuma < 52) {
    return "eyes_closed";
  }
  return "present";
}

export function clampSampleFps(fps?: number): number {
  const value = typeof fps === "number" && Number.isFinite(fps) ? fps : 3;
  return Math.max(2, Math.min(4, Math.round(value)));
}

export class CameraPresenceDetector {
  private readonly callbacks: CameraPresenceCallbacks;
  private stream: MediaStream | null = null;
  private video: HTMLVideoElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private sampleTimer: number | null = null;
  private faceDetector: FaceDetectorLike | null = null;
  private active = false;
  private sampling = false;
  private currentState: CameraPresenceState = "present";
  private previousLuma: Uint8Array | null = null;
  private stillFrames = 0;
  private absentFrames = 0;

  constructor(callbacks: CameraPresenceCallbacks = {}) {
    this.callbacks = callbacks;
  }

  isActive(): boolean {
    return this.active;
  }

  getState(): CameraPresenceState {
    return this.currentState;
  }

  async start(options: CameraPresenceStartOptions): Promise<boolean> {
    if (!options.consentGranted) {
      this.callbacks.onError?.("consent_required");
      return false;
    }
    if (this.active) {
      return true;
    }

    const mediaDevices = typeof navigator !== "undefined" ? navigator.mediaDevices : undefined;
    if (!mediaDevices || typeof mediaDevices.getUserMedia !== "function") {
      this.callbacks.onError?.("camera_unsupported");
      return false;
    }

    let stream: MediaStream;
    try {
      stream = await mediaDevices.getUserMedia({
        video: {
          facingMode: "user",
          width: { ideal: 320 },
          height: { ideal: 240 },
          frameRate: { ideal: 4, max: 6 },
        },
        audio: false,
      });
    } catch {
      this.stop();
      this.callbacks.onError?.("camera_denied");
      return false;
    }

    this.stream = stream;
    this.active = true;
    this.stillFrames = 0;
    this.absentFrames = 0;
    this.previousLuma = null;

    const FaceCtor = (globalThis as { FaceDetector?: FaceDetectorConstructorLike }).FaceDetector;
    if (FaceCtor) {
      try {
        this.faceDetector = new FaceCtor({ fastMode: true, maxDetectedFaces: 1 });
      } catch {
        this.faceDetector = null;
      }
    }

    if (typeof document !== "undefined") {
      try {
        const video = document.createElement("video");
        video.muted = true;
        video.playsInline = true;
        try {
          video.srcObject = stream;
        } catch {
          // Environments without MediaStream media-element binding keep stream in memory only.
        }
        if (typeof video.play === "function") {
          await Promise.resolve(video.play()).catch(() => undefined);
        }
        this.video = video;

        const canvas = document.createElement("canvas");
        canvas.width = 64;
        canvas.height = 48;
        this.canvas = canvas;
      } catch {
        this.video = null;
        this.canvas = null;
      }
    }

    const fps = clampSampleFps(options.sampleFps);
    const intervalMs = Math.round(1000 / fps);
    this.sampleTimer = window.setInterval(() => {
      void this.sampleOnce();
    }, intervalMs);

    this.emitState("present", true);
    return true;
  }

  stop(): void {
    this.active = false;
    this.sampling = false;
    if (this.sampleTimer !== null) {
      window.clearInterval(this.sampleTimer);
      this.sampleTimer = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }
    if (this.video) {
      try {
        if (typeof this.video.pause === "function") {
          this.video.pause();
        }
        this.video.srcObject = null;
      } catch {
        // Ignore media-element teardown quirks in headless DOMs.
      }
      this.video = null;
    }
    // Discard all in-memory pixel buffers immediately (G-I6).
    this.canvas = null;
    this.previousLuma = null;
    this.faceDetector = null;
  }

  private emitState(next: CameraPresenceState, force = false): void {
    if (!force && next === this.currentState && this.active) {
      return;
    }
    this.currentState = next;
    this.callbacks.onStateChange?.(next);
  }

  private async sampleOnce(): Promise<void> {
    if (!this.active || this.sampling || !this.video) return;
    this.sampling = true;
    try {
      if (this.faceDetector && this.video.readyState >= 2) {
        const faces = await this.faceDetector.detect(this.video);
        if (faces.length === 0) {
          this.absentFrames += 1;
          if (this.absentFrames >= 3) {
            this.emitState("looking_away");
          }
          return;
        }
        this.absentFrames = 0;
        const box = faces[0].boundingBox;
        const videoWidth = this.video.videoWidth || 320;
        const centerX = (box.x + box.width / 2) / videoWidth;
        if (centerX < 0.16 || centerX > 0.84) {
          this.emitState("looking_away");
        } else {
          this.emitState("present");
        }
        return;
      }

      if (!this.canvas || this.video.readyState < 2) {
        return;
      }
      const ctx = this.canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) return;

      const w = this.canvas.width;
      const h = this.canvas.height;
      ctx.drawImage(this.video, 0, 0, w, h);
      const pixels = ctx.getImageData(0, 0, w, h).data;
      const total = w * h;
      const luma = new Uint8Array(total);
      let sum = 0;
      let diffSum = 0;

      for (let i = 0; i < total; i += 1) {
        const offset = i * 4;
        const y = Math.round(
          0.299 * pixels[offset] + 0.587 * pixels[offset + 1] + 0.114 * pixels[offset + 2],
        );
        luma[i] = y;
        sum += y;
        if (this.previousLuma) {
          diffSum += Math.abs(y - this.previousLuma[i]);
        }
      }

      const meanLuma = sum / total;
      let varianceSum = 0;
      let centerCount = 0;
      for (let row = 12; row < h - 12; row += 1) {
        for (let col = 16; col < w - 16; col += 1) {
          const delta = luma[row * w + col] - meanLuma;
          varianceSum += delta * delta;
          centerCount += 1;
        }
      }
      const centerVariance = centerCount > 0 ? Math.sqrt(varianceSum / centerCount) : 0;
      const motionDelta = this.previousLuma ? diffSum / total : 5;
      this.previousLuma = luma;

      if (centerVariance < 8) {
        this.absentFrames += 1;
      } else {
        this.absentFrames = 0;
      }

      if (motionDelta < 1.2) {
        this.stillFrames += 1;
      } else {
        this.stillFrames = 0;
      }

      const next = classifyLocalPresence(
        { meanLuma, centerVariance, motionDelta },
        this.stillFrames,
        this.absentFrames,
      );
      this.emitState(next);
    } catch {
      // Never propagate transient canvas/video read errors.
    } finally {
      this.sampling = false;
    }
  }
}
