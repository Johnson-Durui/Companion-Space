import type {
  FocusAggregates,
  FocusSource,
  FocusState,
  FocusTransitionEvent,
  IdleDetectionStatus,
  SupervisionIntensity,
} from "./types";

interface IdleDetectorLike extends EventTarget {
  userState?: "active" | "idle";
  screenState?: "locked" | "unlocked";
  start(options?: { threshold?: number; signal?: AbortSignal }): Promise<void>;
}

interface IdleDetectorConstructorLike {
  new (): IdleDetectorLike;
  requestPermission?: () => Promise<"granted" | "denied" | string>;
}

export interface FocusMonitorOptions {
  intensity?: SupervisionIntensity;
  driftingThresholdMs?: number;
  awayThresholdMs?: number;
  inactivityDriftingMs?: number;
  inactivityAwayMs?: number;
  latencyDriftingMs?: number;
  tickIntervalMs?: number;
  enableIdleDetector?: boolean;
  now?: () => number;
  onStateChange?: (event: FocusTransitionEvent) => void;
  onIdleStatusChange?: (status: IdleDetectionStatus) => void;
}

const BASE_DRIFTING_MS = 10_000;
const BASE_AWAY_MS = 30_000;
const BASE_INACTIVITY_DRIFT_MS = 60_000;
const BASE_INACTIVITY_AWAY_MS = 120_000;
const BASE_LATENCY_DRIFT_MS = 45_000;

export class FocusMonitor {
  private intensity: SupervisionIntensity;
  private readonly baseDriftingMs: number;
  private readonly baseAwayMs: number;
  private readonly baseInactivityDriftMs: number;
  private readonly baseInactivityAwayMs: number;
  private readonly baseLatencyDriftMs: number;
  private readonly tickIntervalMs: number;
  private readonly enableIdleDetector: boolean;
  private readonly now: () => number;
  private readonly onStateChange?: (event: FocusTransitionEvent) => void;
  private readonly onIdleStatusChange?: (status: IdleDetectionStatus) => void;

  private running = false;
  private state: FocusState = "present";
  private source: FocusSource = "visibility";
  private idleStatus: IdleDetectionStatus = "unsupported";
  private hiddenSince: number | null = null;
  private blurSince: number | null = null;
  private awayStartedAt: number | null = null;
  private lastActivityAt: number;
  private promptShownAt: number | null = null;
  private systemIdle = false;

  private awayCount = 0;
  private accumulatedAwayMs = 0;
  private driftCount = 0;

  private tickTimer: number | null = null;
  private idleAbortController: AbortController | null = null;
  private idleDetector: IdleDetectorLike | null = null;

  constructor(options: FocusMonitorOptions = {}) {
    this.intensity = options.intensity ?? "standard";
    this.baseDriftingMs = options.driftingThresholdMs ?? BASE_DRIFTING_MS;
    this.baseAwayMs = options.awayThresholdMs ?? BASE_AWAY_MS;
    this.baseInactivityDriftMs = options.inactivityDriftingMs ?? BASE_INACTIVITY_DRIFT_MS;
    this.baseInactivityAwayMs = options.inactivityAwayMs ?? BASE_INACTIVITY_AWAY_MS;
    this.baseLatencyDriftMs = options.latencyDriftingMs ?? BASE_LATENCY_DRIFT_MS;
    this.tickIntervalMs = Math.max(250, options.tickIntervalMs ?? 1000);
    this.enableIdleDetector = options.enableIdleDetector ?? true;
    this.now = options.now ?? (() => Date.now());
    this.onStateChange = options.onStateChange;
    this.onIdleStatusChange = options.onIdleStatusChange;
    this.lastActivityAt = this.now();
  }

  private get scaleFactor(): number {
    return this.intensity === "strict" ? 0.5 : 1;
  }

  getState(): FocusState {
    return this.state;
  }

  getIdleStatus(): IdleDetectionStatus {
    return this.idleStatus;
  }

  setIntensity(intensity: SupervisionIntensity): void {
    this.intensity = intensity;
    if (this.running) {
      this.evaluate();
    }
  }

  getAggregates(): FocusAggregates {
    const activeAwayMs =
      this.awayStartedAt !== null ? Math.max(0, this.now() - this.awayStartedAt) : 0;
    return {
      awayCount: this.awayCount,
      awaySeconds: Math.round((this.accumulatedAwayMs + activeAwayMs) / 1000),
      driftCount: this.driftCount,
    };
  }

  markPromptShown(): void {
    this.promptShownAt = this.now();
  }

  markAnswerSubmitted(): void {
    this.promptShownAt = null;
    this.recordActivity();
  }

  recordActivity(): void {
    this.lastActivityAt = this.now();
    this.systemIdle = false;
    if (this.running && !this.isDocumentHidden() && this.blurSince === null) {
      this.transition("present", "idle", 0);
    }
  }

  start(): void {
    if (this.running) return;
    this.running = true;
    this.lastActivityAt = this.now();

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", this.handleVisibilityChange);
      if (this.isDocumentHidden()) {
        this.hiddenSince = this.now();
      }
    }

    if (typeof window !== "undefined") {
      window.addEventListener("blur", this.handleWindowBlur);
      window.addEventListener("focus", this.handleWindowFocus);
      window.addEventListener("keydown", this.handleUserActivity, { passive: true });
      window.addEventListener("pointerdown", this.handleUserActivity, { passive: true });
      window.addEventListener("pointermove", this.handleUserActivity, { passive: true });
      window.addEventListener("wheel", this.handleUserActivity, { passive: true });
      window.addEventListener("touchstart", this.handleUserActivity, { passive: true });
      this.tickTimer = window.setInterval(() => this.evaluate(), this.tickIntervalMs);
    }

    if (this.enableIdleDetector) {
      void this.initIdleDetection();
    } else {
      this.setIdleStatus("unsupported");
    }

    this.evaluate();
  }

  stop(): void {
    if (!this.running) return;
    this.running = false;

    if (this.awayStartedAt !== null) {
      this.accumulatedAwayMs += Math.max(0, this.now() - this.awayStartedAt);
      this.awayStartedAt = null;
    }

    if (typeof document !== "undefined") {
      document.removeEventListener("visibilitychange", this.handleVisibilityChange);
    }

    if (typeof window !== "undefined") {
      window.removeEventListener("blur", this.handleWindowBlur);
      window.removeEventListener("focus", this.handleWindowFocus);
      window.removeEventListener("keydown", this.handleUserActivity);
      window.removeEventListener("pointerdown", this.handleUserActivity);
      window.removeEventListener("pointermove", this.handleUserActivity);
      window.removeEventListener("wheel", this.handleUserActivity);
      window.removeEventListener("touchstart", this.handleUserActivity);
      if (this.tickTimer !== null) {
        window.clearInterval(this.tickTimer);
        this.tickTimer = null;
      }
    }

    if (this.idleDetector) {
      this.idleDetector.removeEventListener("change", this.handleIdleChange);
      this.idleDetector = null;
    }
    if (this.idleAbortController) {
      this.idleAbortController.abort();
      this.idleAbortController = null;
    }
  }

  evaluate(): void {
    if (!this.running) return;
    const current = this.now();
    const scale = this.scaleFactor;
    const driftingMs = Math.round(this.baseDriftingMs * scale);
    const awayMs = Math.round(this.baseAwayMs * scale);
    const inactiveDriftMs = Math.round(this.baseInactivityDriftMs * scale);
    const inactiveAwayMs = Math.round(this.baseInactivityAwayMs * scale);
    const latencyDriftMs = Math.round(this.baseLatencyDriftMs * scale);

    if (this.hiddenSince !== null) {
      const elapsed = Math.max(0, current - this.hiddenSince);
      if (elapsed >= awayMs) {
        this.transition("away", "visibility", elapsed);
      } else if (elapsed >= driftingMs) {
        this.transition("drifting", "visibility", elapsed);
      }
      return;
    }

    if (this.blurSince !== null) {
      const elapsed = Math.max(0, current - this.blurSince);
      if (elapsed >= awayMs) {
        this.transition("away", "blur", elapsed);
      } else if (elapsed >= driftingMs) {
        this.transition("drifting", "blur", elapsed);
      }
      return;
    }

    if (this.systemIdle) {
      const elapsed = Math.max(0, current - this.lastActivityAt);
      this.transition("away", "idle", elapsed);
      return;
    }

    const inactiveElapsed = Math.max(0, current - this.lastActivityAt);
    if (inactiveElapsed >= inactiveAwayMs) {
      this.transition("away", "idle", inactiveElapsed);
      return;
    }

    if (this.promptShownAt !== null) {
      const answerLatency = Math.max(0, current - this.promptShownAt);
      if (answerLatency >= latencyDriftMs) {
        this.transition("drifting", "latency", answerLatency);
        return;
      }
    }

    if (inactiveElapsed >= inactiveDriftMs) {
      this.transition("drifting", "idle", inactiveElapsed);
      return;
    }

    this.transition("present", this.source, 0);
  }

  private isDocumentHidden(): boolean {
    if (typeof document === "undefined") return false;
    return Boolean(document.hidden || document.visibilityState === "hidden");
  }

  private setIdleStatus(status: IdleDetectionStatus): void {
    if (this.idleStatus === status) return;
    this.idleStatus = status;
    this.onIdleStatusChange?.(status);
  }

  private async initIdleDetection(): Promise<void> {
    const ctor = (globalThis as { IdleDetector?: IdleDetectorConstructorLike }).IdleDetector;
    if (!ctor) {
      this.setIdleStatus("unsupported");
      return;
    }

    try {
      if (typeof ctor.requestPermission === "function") {
        const perm = await ctor.requestPermission();
        if (perm !== "granted") {
          this.setIdleStatus("permission_denied");
          return;
        }
      }
      if (!this.running) return;
      const detector = new ctor();
      const controller = new AbortController();
      this.idleDetector = detector;
      this.idleAbortController = controller;
      detector.addEventListener("change", this.handleIdleChange);
      await detector.start({
        threshold: Math.max(60_000, Math.round(this.baseInactivityAwayMs * this.scaleFactor)),
        signal: controller.signal,
      });
      this.setIdleStatus("active");
    } catch {
      this.setIdleStatus("permission_denied");
    }
  }

  private transition(nextState: FocusState, nextSource: FocusSource, awayMs: number): void {
    const prevState = this.state;
    const current = this.now();

    if (prevState !== "away" && nextState === "away") {
      this.awayCount += 1;
      this.awayStartedAt = current;
    } else if (prevState === "away" && nextState !== "away" && this.awayStartedAt !== null) {
      this.accumulatedAwayMs += Math.max(0, current - this.awayStartedAt);
      this.awayStartedAt = null;
    }

    if (prevState === "present" && nextState === "drifting") {
      this.driftCount += 1;
    }

    const changed = prevState !== nextState || this.source !== nextSource;
    this.state = nextState;
    this.source = nextSource;

    if (changed) {
      this.onStateChange?.({
        state: nextState,
        source: nextSource,
        awayMs: Math.max(0, Math.round(awayMs)),
        aggregates: this.getAggregates(),
      });
    }
  }

  private readonly handleVisibilityChange = (): void => {
    if (this.isDocumentHidden()) {
      this.hiddenSince = this.now();
    } else {
      const elapsed = this.hiddenSince !== null ? Math.max(0, this.now() - this.hiddenSince) : 0;
      this.hiddenSince = null;
      this.lastActivityAt = this.now();
      this.transition("present", "visibility", elapsed);
    }
    this.evaluate();
  };

  private readonly handleWindowBlur = (): void => {
    if (this.blurSince === null) {
      this.blurSince = this.now();
    }
    this.evaluate();
  };

  private readonly handleWindowFocus = (): void => {
    const elapsed = this.blurSince !== null ? Math.max(0, this.now() - this.blurSince) : 0;
    this.blurSince = null;
    this.lastActivityAt = this.now();
    if (!this.isDocumentHidden()) {
      this.transition("present", "blur", elapsed);
    }
    this.evaluate();
  };

  private readonly handleUserActivity = (): void => {
    const current = this.now();
    if (current - this.lastActivityAt < 400) return;
    this.lastActivityAt = current;
    this.systemIdle = false;
    if (this.state !== "present" && this.hiddenSince === null && this.blurSince === null) {
      this.transition("present", "idle", 0);
    }
  };

  private readonly handleIdleChange = (): void => {
    if (!this.idleDetector) return;
    this.systemIdle =
      this.idleDetector.userState === "idle" || this.idleDetector.screenState === "locked";
    this.evaluate();
  };
}
