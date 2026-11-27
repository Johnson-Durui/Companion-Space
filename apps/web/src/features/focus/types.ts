export type FocusState = "present" | "drifting" | "away";

export type FocusSource = "visibility" | "blur" | "idle" | "latency" | "camera";

export type SupervisionIntensity = "quiet" | "standard" | "strict";

export type CameraPresenceState = "present" | "looking_away" | "eyes_closed";

export type IdleDetectionStatus = "active" | "unsupported" | "permission_denied";

export interface FocusAggregates {
  awayCount: number;
  awaySeconds: number;
  driftCount: number;
}

export interface FocusTransitionEvent {
  state: FocusState;
  source: FocusSource;
  awayMs: number;
  aggregates: FocusAggregates;
}

export interface FocusWirePayload {
  state: FocusState;
  source: FocusSource;
  away_ms: number;
  intensity: SupervisionIntensity;
  camera_state?: CameraPresenceState;
  aggregates: {
    away_count: number;
    away_seconds: number;
    drift_count: number;
  };
}
