import type { ClipSlot, StillSlot } from "./catalog";
import type { PuppetRuntimeConfig } from "./puppet-types";

export {
  ACTIVE_CLIP_SLOTS,
  CLIP_CATALOG,
  CLIP_SLOTS,
  LEGACY_CLIP_SLOTS,
  STILL_LOCATIONS,
  STILL_SLOTS,
  type ClipCatalogEntry,
  type ClipGroup,
  type ClipKind,
  type ClipMissingBehavior,
  type ClipSlot,
  type StillLocation,
  type StillSlot,
} from "./catalog";

export type VideoAvatarTier = "static" | "puppet" | "loop_pack" | "local_sidecar" | "cloud_live";

export type TutorPose =
  | "greeting"
  | "lecturing"
  | "board_guiding"
  | "listening_empathy"
  | "thinking"
  | "feedback_reaction"
  | "idle_companion";

export type LessonPhase =
  | "loading"
  | "preparing"
  | "lobby"
  | "connecting"
  | "thinking"
  | "buffering"
  | "speaking"
  | "listening"
  | "awaiting"
  | "judging"
  | "feedback"
  | "paused"
  | "reconnecting"
  | "ending"
  | "ended"
  | "failed";

export type Situation =
  | "loading"
  | "preparing"
  | "idle"
  | "thinking"
  | "speaking"
  | "speaking_board"
  | "listening"
  | "wait"
  | "review"
  | "paused"
  | "frozen"
  | "ended";

export type OneShotKind =
  | "greet"
  | "praise"
  | "surprise"
  | "comfort"
  | "encourage"
  | "hint"
  | "ack"
  | "board_glance"
  | "board_point"
  | "farewell"
  | "celebrate";

export type InstantAction =
  | "greet"
  | "empathy_nod"
  | "think_chin"
  | "praise_thumbs_up"
  | "praise_clap"
  | "gentle_encourage"
  | "board_point"
  | "farewell";

export type TutorEmotion =
  | "neutral"
  | "warm"
  | "cheerful"
  | "curious"
  | "focused"
  | "playful"
  | "concerned";

export interface PackCanvas {
  width: number;
  height: number;
  fps: number;
}

export interface ClipMeta {
  settleMs?: number;
  durationMs?: number;
  activeStartMs?: number;
  activeEndMs?: number;
}

export interface PackMediaInfo {
  generator?: string;
  aiGenerated?: boolean;
  imageGenerator?: string | null;
  videoGenerator?: string | null;
}

export interface LoopPackConfig {
  crossfadeMs: number;
  canvas?: PackCanvas;
  clips: Partial<Record<ClipSlot, string>>;
  clipMeta?: Partial<Record<ClipSlot, ClipMeta>>;
  stills?: Partial<Record<StillSlot, string>>;
  media?: PackMediaInfo;
  lipsyncUrl?: string | null;
}

export interface LocalSidecarConfig {
  driverId: string | null;
  fps: number;
  resolution: string;
}

export interface CloudLiveConfig {
  connectionId: string | null;
  model: string | null;
  idleSuspendSec: number;
  maxSessionMinutes: number;
  maxSessionCostCny: number;
  costPerMinuteCny?: number;
  actionPrompts?: Record<string, string>;
}

export interface VideoAvatarRuntimeConfig {
  characterId: string;
  name: string;
  aspectRatio: "9:16" | "3:4";
  preferredTier: VideoAvatarTier;
  anchorImage: string;
  loopPack: LoopPackConfig;
  puppet?: PuppetRuntimeConfig;
  localSidecar?: LocalSidecarConfig;
  cloudLive?: CloudLiveConfig;
  reducedMotion?: boolean;
  /** Injectable PRNG returning [0, 1) for deterministic testing of idle scheduler & speaking rotation. */
  random?: () => number;
  /** Disable idle insertion scheduler in compact / non-classroom surfaces (§4.2). */
  disableIdleScheduler?: boolean;
}

export interface VideoDriverCapabilities {
  tier: VideoAvatarTier;
  lipSyncQuality: "ambient" | "mouth_overlay" | "realtime_neural";
  supportsInstantActions: readonly InstantAction[];
  supportsCustomActionPrompt: boolean;
  hasMeteredCost: boolean;
}

export type VideoDriverDegradedCode =
  | "puppet_manifest_unavailable"
  | "puppet_assets_failed"
  | "portrait_unavailable"
  | "loop_pack_empty"
  | "loop_pack_playback_failed"
  | "sidecar_timeout"
  | "sidecar_connect_failed"
  | "sidecar_disconnected"
  | "sidecar_stream_error"
  | "sidecar_unavailable"
  | "sidecar_remote_error"
  | "sidecar_heartbeat_timeout"
  | "cloud_live_unavailable"
  | "switched_to_free";

export interface VideoDriverStatusEvent {
  state: "connecting" | "ready" | "suspended" | "degraded";
  tier: VideoAvatarTier;
  code?: VideoDriverDegradedCode;
  reason?: string;
  fallbackTier?: VideoAvatarTier;
}

export interface VideoDriverCostEvent {
  activeSec: number;
  estimatedCostCny?: number;
  suspended: boolean;
}

export type LipSyncViseme = "sil" | "aa" | "ih" | "ee" | "oh" | "ou" | "fv";

export type Rig25DViseme = "closed" | "aa" | "ii" | "uu" | "ee" | "oo";

export interface VisemeWeights {
  closed: number;
  aa: number;
  ii: number;
  uu: number;
  ee: number;
  oo: number;
}

export interface AudioLipSyncFrame {
  rms: number;
  open: number;
  spread: number;
  round: number;
  sibilant: number;
  viseme: LipSyncViseme;
  voiced: boolean;
  emphasis: number;
  audioTimeMs: number;
  /** Optional continuous 6-viseme spectral weights [0..1] for 2.5D layered rigs. */
  visemeWeights?: Partial<VisemeWeights>;
  /** Optional active playback flag (false forces immediate mouth closure on pause/stop). */
  playing?: boolean;
  /** Optional monotonic speech generation token for stale-frame rejection on barge-in. */
  gen?: number;
}

export type ClassroomAvatarAction =
  | "listening"
  | "thinking"
  | "explaining"
  | "hinting"
  | "board_glance"
  | "board_point"
  | "react_praise"
  | "react_comfort";

export type BoardTargetMode = "glance" | "point" | "focus";

export interface BoardTargetDirective {
  /** Whether the avatar should actively direct gaze, head, and gesture toward a board target. */
  active: boolean;
  /** Normalized horizontal direction from avatar center to board target in [-1, 1] (+1 = viewer's right). */
  x: number;
  /** Normalized vertical direction from avatar eye-line to board target in [-1, 1] (+1 = downward). */
  y: number;
  /** Interaction mode ("glance" | "point" | "focus"). */
  mode?: BoardTargetMode;
  /** Optional whiteboard line or block identifier (e.g. "b1.2"). */
  targetId?: string;
  /** Optional active responsive layout bucket. */
  layout?: "split" | "board-first" | "mobile";
  /** Optional generation token for stale-command rejection. */
  gen?: number;
}

export interface WordTiming {
  offsetMs: number;
  durationMs: number;
  text: string;
}

export interface DecodedSpeechChunk {
  gen: number;
  seg: number;
  pcm16: ArrayBuffer;
  sampleRate: 24000;
  last?: boolean;
}

export interface SemanticCueDirective {
  /** Optional mood / expression shift. */
  emotion?: TutorEmotion;
  /** Optional compatibility pose hint (e.g. board_guiding vs lecturing). */
  pose?: TutorPose;
  /** Optional gaze target hint ("board" | "student"). */
  look?: "board" | "student";
  /** Optional immediate one-shot gesture or reaction. */
  oneShot?: OneShotKind;
  /** Optional preferred speaking clip for current or upcoming speech clause. */
  preferredSpeakSlot?: ClipSlot;
  /** Optional preferred continuous loop variant (e.g. think_gaze, listen_tilt). */
  preferredLoopSlot?: ClipSlot;
  /** Optional legacy instant action compatibility token. */
  instantAction?: InstantAction | null;
  /** Optional explicit 2.5D classroom action directive. */
  classroomAction?: ClassroomAvatarAction;
  /** Optional whiteboard target vector for gaze/head/hand coordination. */
  boardTarget?: BoardTargetDirective | null;
  /** Optional event sequence number for deduplication. */
  seq?: number;
}

export interface SidecarSessionHandle {
  sessionId: string;
  transport: "webrtc" | "ws_frames";
  sdpAnswer?: string | null;
  streamUrl: string;
  wsProtocols?: string[];
  close: () => Promise<void>;
}

export interface SidecarSessionConnector {
  openSession: (params: {
    characterId: string;
    driverId: string | null;
    aspectRatio: "9:16" | "3:4";
    fps: number;
    resolution: string;
    sdpOffer?: string;
  }) => Promise<SidecarSessionHandle>;
}

export interface ITutorVideoDriver {
  readonly id: string;
  getCapabilities(): VideoDriverCapabilities;
  mount(container: HTMLElement, config: VideoAvatarRuntimeConfig): Promise<void>;
  unmount(): Promise<void>;
  pushSpeechLevel(level: number): void;
  pushAudioTelemetry?(frame: AudioLipSyncFrame): void;
  pushWordTimings?(timings: WordTiming[], startAtMs?: number): void;
  pushSpeechChunk?(chunk: DecodedSpeechChunk): void;
  setPose(pose: TutorPose, gen: number): void;
  setMood(emotion: TutorEmotion, intensity: number, gen: number): void;
  triggerInstantAction(action: InstantAction, gen: number): void;
  setSituation?(situation: Situation, sentenceSeq: number, gen: number): void;
  triggerOneShot?(kind: OneShotKind, gen: number): void;
  triggerClassroomAction?(action: ClassroomAvatarAction, gen: number): void;
  setBoardTarget?(target: BoardTargetDirective | null, gen?: number): void;
  applySemanticCue?(cue: SemanticCueDirective, gen: number): void;
  playClip?(slot: ClipSlot, gen: number): void;
  showStill?(still: StillSlot | "anchor"): void;
  interrupt(gen: number): void;
  suspend?(reason: string): Promise<void>;
  resume?(): Promise<void>;
  onStatusChange(cb: (event: VideoDriverStatusEvent) => void): () => void;
  onCostTick?(cb: (event: VideoDriverCostEvent) => void): () => void;
}
